#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI METADATA CLEANER v1.2
========================
Removes the hidden C2PA / "Content Credentials" data and other AI-related
metadata that make Instagram, Facebook, YouTube and Pinterest show the
"AI info" / "Made with AI" label on your videos, images and audio.

100% LOCAL: no internet connection, no accounts, no upload limits.
Two cleaning strengths:

  FAST  - remuxes the file and drops every metadata track: C2PA boxes,
          uuid boxes, XMP, EXIF, chapters, tool names, creation time,
          plus every SEI data unit inside the video stream (encoder
          fingerprints and in-band provenance).
          Seconds of work, ZERO quality loss (no re-encoding).

  DEEP  - re-encodes the file (H.264 CRF 17, visually identical), which
          also destroys data hidden INSIDE the video stream itself.
          Use this when a platform still tags the FAST output.

Outputs keep the ORIGINAL file name (v1.2): platforms read the upload
file name as text, so a cleaned file must not look "processed".

Usage:
  python ai_metadata_cleaner.py                  -> interactive menu
  python ai_metadata_cleaner.py --web            -> local drag & drop web page
  python ai_metadata_cleaner.py --watch          -> auto-clean input/ folder
  python ai_metadata_cleaner.py --mode fast --input DIR --output DIR
  python ai_metadata_cleaner.py --files a.mp4 b.jpg
  python ai_metadata_cleaner.py --check file.mp4 -> report only, no changes
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import uuid as uuidlib
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

VERSION = "1.2"

# Be safe on old Windows consoles that cannot print some characters.
try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:
    pass

# ------------------------------------------------------------------ paths
APP_DIR = Path(__file__).resolve().parent
INPUT_DIR = APP_DIR / "input"
OUTPUT_DIR = APP_DIR / "output"
WEB_WORK = APP_DIR / "web_work"

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
ALL_EXT = VIDEO_EXT | AUDIO_EXT | IMAGE_EXT
MP4_FAMILY = {".mp4", ".mov", ".m4v", ".m4a", ".3gp"}

# C2PA / Content Credentials structures. Any hit means provenance data exists.
# v1.1: any XMP packet also counts - XMP is the main carrier for Content
# Credentials and AI tool names in images, and every XMP packet contains
# these two wrapper strings.
STRUCT_MARKERS = (b"JUMD", b"JUMBF", b"jumbf", b"urn:c2pa",
                  b"contentcredentials", b"content_credentials",
                  b"Content Credentials",
                  b"x:xmpmeta", b"adobe:ns:meta/")
# Weaker 4-byte markers: a single hit can be a random coincidence in a big
# file, two or more hits means real C2PA data.
SOFT_MARKERS = (b"c2pa", b"C2PA")

# Words that reveal which AI tool made the file (checked inside metadata tags).
AI_WORDS = ("sora", "veo", "firefly", "dall-e", "dall\u00b7e", "midjourney",
            "stable diffusion", "stablediffusion", "runway", "kling",
            "luma", "pika", "grok", "imagen", "flux", "openai",
            "generative ai", "ai-generated", "ai generated",
            "synthetic media")

# metadata keys that never carry AI info (do not show them as "leftovers")
IGNORE_TAGS = {"handler_name", "language", "major_brand", "compatible_brands",
               "minor_version", "vendor_id"}
# muxer-written encoder signature ("Lavc libx264" etc.) - technically normal,
# every ffmpeg-edited video has it, it is not AI related
MUXER_ENCODER = re.compile(r"^Lav[cf]?\b")


def find_tool(name: str):
    """Find ffmpeg/ffprobe: first next to this script (portable install),
    then in the system PATH."""
    exe = name + (".exe" if os.name == "nt" else "")
    for d in (APP_DIR, APP_DIR / "bin", APP_DIR / "ffmpeg", APP_DIR / "ffmpeg" / "bin"):
        p = d / exe
        if p.is_file():
            return str(p)
    return shutil.which(name)


FFMPEG = find_tool("ffmpeg")
FFPROBE = find_tool("ffprobe")

try:
    from PIL import Image, ImageOps, ImageSequence
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False


# ------------------------------------------------------------- small utils
def classify(ext: str):
    ext = (ext or "").lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in IMAGE_EXT:
        return "image"
    return None


def human(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# ---------------------------------------------------------------- scanning
def scan_markers(path, chunk=8 * 1024 * 1024, overlap=64):
    """Stream the file and count C2PA-related byte markers."""
    counts = {}
    tail = b""
    with open(path, "rb") as f:
        while True:
            buf = f.read(chunk)
            if not buf:
                break
            data = tail + buf
            for m in STRUCT_MARKERS + SOFT_MARKERS:
                c = data.count(m)
                if c:
                    counts[m] = counts.get(m, 0) + c
            tail = data[-overlap:]
    return counts


def verdict_from_counts(counts) -> str:
    if any(m in counts for m in STRUCT_MARKERS):
        return "DIRTY"
    soft = sum(counts.get(m, 0) for m in SOFT_MARKERS)
    if soft >= 2:
        return "DIRTY"
    if soft == 1:
        return "UNCONFIRMED"
    return "CLEAN"


def mp4_boxes(path, limit=64):
    """Walk the top-level ISO-BMFF boxes of an mp4/mov file (seek-based,
    works for any file size). C2PA data lives in 'uuid' boxes."""
    if Path(path).suffix.lower() not in MP4_FAMILY:
        return []
    boxes = []
    try:
        total = os.path.getsize(path)
        with open(path, "rb") as f:
            pos = 0
            while pos + 8 <= total and len(boxes) < limit:
                f.seek(pos)
                hdr = f.read(8)
                if len(hdr) < 8:
                    break
                size = struct.unpack(">I", hdr[:4])[0]
                try:
                    btype = hdr[4:8].decode("ascii")
                    if not all(32 <= ord(c) < 127 for c in btype):
                        btype = "????"
                except UnicodeDecodeError:
                    btype = "????"
                hdrsz = 8
                if size == 1:  # 64-bit extended size
                    ext = f.read(8)
                    if len(ext) < 8:
                        break
                    size = struct.unpack(">Q", ext)[0]
                    hdrsz = 16
                if size == 0:  # box extends to end of file
                    size = total - pos
                if size < hdrsz or pos + size > total:
                    break
                boxes.append(btype)
                pos += size
    except OSError:
        return []
    if boxes and boxes[0] in ("ftyp", "moov", "mdat", "free", "skip", "styp", "wide"):
        return boxes
    return []


def ffprobe_info(path):
    if not FFPROBE:
        return {"ok": False, "error": "ffprobe not found"}
    cmd = [FFPROBE, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if r.returncode != 0:
        return {"ok": False, "error": (r.stderr or "").strip()[:300]}
    try:
        info = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        return {"ok": False, "error": "cannot parse ffprobe output"}
    fmt = info.get("format", {})
    tags = {k: v for k, v in dict(fmt.get("tags") or {}).items()
            if k.lower() not in IGNORE_TAGS}
    for i, s in enumerate(info.get("streams", [])):
        for k, v in (s.get("tags") or {}).items():
            if k.lower() in IGNORE_TAGS:
                continue
            if k.lower() == "encoder" and MUXER_ENCODER.match(str(v)):
                continue
            tags[f"s{i}:{k}"] = v
    try:
        dur = float(fmt.get("duration") or 0)
    except (TypeError, ValueError):
        dur = 0.0
    return {"ok": True, "tags": tags, "duration": dur,
            "streams": len(info.get("streams", []))}


def image_info(path):
    """Metadata of an image as Pillow sees it (EXIF/XMP/chunk text)."""
    out = {}
    if not HAVE_PIL:
        return out
    try:
        with Image.open(path) as im:
            info = im.info or {}
            if info.get("exif"):
                out["EXIF"] = "%d bytes" % len(info["exif"])
            xmp = info.get("xmp") or info.get("XML:com.adobe.xmp")
            if xmp:
                out["XMP"] = "present"
            if info.get("icc_profile"):
                out["ICC profile"] = "kept (colors only, no AI data)"
            for k, v in info.items():
                if k in ("exif", "xmp", "icc_profile", "XML:com.adobe.xmp"):
                    continue
                if isinstance(v, str) and v:
                    out[str(k)] = (v[:60] + "...") if len(v) > 60 else v
    except Exception:
        pass
    return out


def tags_mention_ai(tags):
    hits = []
    for k, v in (tags or {}).items():
        text = f"{k}={v}".lower()
        for w in AI_WORDS:
            if w in text:
                hits.append(f"{k}={v}")
                break
    return hits


def analyze(path):
    """Full metadata report for one file."""
    path = Path(path)
    kind = classify(path.suffix.lower())
    rep = {"kind": kind, "size": path.stat().st_size,
           "markers": {}, "status": "CLEAN", "uuid_boxes": 0,
           "boxes": [], "tags": {}, "ai_tag_hits": [], "duration": 0.0,
           "playable": None}
    counts = scan_markers(path)
    rep["markers"] = {m.decode("ascii"): c for m, c in counts.items()}
    rep["status"] = verdict_from_counts(counts)
    boxes = mp4_boxes(path)
    rep["boxes"] = boxes
    rep["uuid_boxes"] = boxes.count("uuid")
    if kind in ("video", "audio"):
        fi = ffprobe_info(path)
        if fi.get("ok"):
            rep["tags"] = fi.get("tags", {})
            rep["duration"] = fi.get("duration", 0)
            rep["streams"] = fi.get("streams", 0)
            rep["playable"] = fi.get("streams", 0) > 0
        else:
            rep["probe_error"] = fi.get("error", "")
    elif kind == "image":
        rep["tags"] = image_info(path)
    rep["ai_tag_hits"] = tags_mention_ai(rep["tags"])
    if rep["ai_tag_hits"] and rep["status"] == "CLEAN":
        rep["status"] = "DIRTY"
    return rep


# --------------------------------------------------------------- cleaning
def run_ffmpeg(args):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y"] + args
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except Exception as e:
        return False, str(e)
    return r.returncode == 0, (r.stderr or "").strip()[-500:]


# SEI data units (Supplemental Enhancement Information) are optional
# in-band metadata: encoder fingerprints ("x264 - core 164 ..."), and
# occasionally provenance payloads. H.264 SEI = NAL type 6; HEVC = 39/40.
SEI_BSF = {"h264": "filter_units=remove_types=6",
           "hevc": "filter_units=remove_types=39,40"}


def video_stream_profile(path):
    """(codec_name, has_closed_captions) of the first video stream."""
    if not FFPROBE:
        return None, False
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json",
                            "-show_streams", str(path)],
                           capture_output=True, text=True, timeout=180)
        for st in json.loads(r.stdout or "{}").get("streams", []):
            if st.get("codec_type") == "video":
                cc = st.get("closed_captions") in (1, True, "1", "true")
                return st.get("codec_name"), cc
    except Exception:
        pass
    return None, False


def clean_video(src: Path, dst: Path, deep: bool):
    if not FFMPEG:
        return False, "FFmpeg not found - open README.txt, setup step 2"
    if deep:
        # v1.2 two-step deep clean:
        #   1. re-encode to a temp file (destroys data hidden in the
        #      stream; SEI units are stripped during the encode)
        #   2. remux the temp file -> the final output. A remux does not
        #      write the compressorname field ("Lavc libx264") that the
        #      muxer puts into stsd on every encode, so the final file
        #      carries no encoder fingerprint at all.
        tmp = dst.with_name("." + dst.stem + "_tmp.mp4")
        args = ["-i", str(src),
                "-map", "0:V", "-map", "0:a?", "-sn", "-dn",
                "-map_metadata", "-1", "-map_chapters", "-1",
                "-c:v", "libx264", "-preset", "medium", "-crf", "17",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-flags", "+bitexact",
                "-bsf:v", SEI_BSF["h264"],
                str(tmp)]
        ok, err = run_ffmpeg(args)
        if not ok:
            try:
                tmp.unlink()
            except OSError:
                pass
            return False, err
        final = ["-i", str(tmp), "-map", "0", "-c", "copy", "-sn", "-dn",
                 "-map_metadata", "-1", "-map_chapters", "-1",
                 "-fflags", "+bitexact"]
        if dst.suffix.lower() in MP4_FAMILY:
            final += ["-movflags", "+faststart"]
        final.append(str(dst))
        ok, err = run_ffmpeg(final)
        try:
            tmp.unlink()
        except OSError:
            pass
        return ok, err
    args = ["-i", str(src),
            "-map", "0:V", "-map", "0:a?", "-sn", "-dn",
            "-map_metadata", "-1", "-map_chapters", "-1",
            "-c", "copy"]
    # v1.2: strip SEI units during the remux (bit-identical video, minus
    # in-band fingerprints). Closed captions live in SEI, so they are
    # kept whenever the stream actually carries them.
    codec, has_cc = video_stream_profile(src)
    if not has_cc and codec in SEI_BSF:
        args += ["-bsf:v", SEI_BSF[codec]]
    args += ["-fflags", "+bitexact"]
    if dst.suffix.lower() in MP4_FAMILY:
        args += ["-movflags", "+faststart"]
    args.append(str(dst))
    return run_ffmpeg(args)


def clean_audio(src: Path, dst: Path, deep: bool):
    if not FFMPEG:
        return False, "FFmpeg not found - open README.txt, setup step 2"
    args = ["-i", str(src), "-map", "0:a?", "-sn", "-dn",
            "-map_metadata", "-1", "-map_chapters", "-1"]
    if deep:
        args += ["-c:a", "libmp3lame", "-q:a", "1", "-write_id3v1", "0"]
    else:
        args += ["-c", "copy"]
    args += ["-fflags", "+bitexact", str(dst)]
    return run_ffmpeg(args)


def clean_image(src: Path, dst: Path, deep: bool):
    # Both modes re-encode the image: that is the only way to guarantee that
    # EXIF / XMP / unknown chunks (where C2PA hides) are really gone.
    # Quality 95 is visually identical.
    if not HAVE_PIL:
        return False, "Pillow not installed - run:  python -m pip install pillow"
    try:
        with Image.open(src) as im:
            animated = getattr(im, "n_frames", 1) > 1
            icc = im.info.get("icc_profile")
            if animated:
                frames = [fr.copy() for fr in ImageSequence.Iterator(im)]
                base = frames[0]
                kwargs = dict(save_all=True, append_images=frames[1:],
                              duration=im.info.get("duration", 80),
                              loop=im.info.get("loop", 0))
            else:
                base = ImageOps.exif_transpose(im) or im
                kwargs = {}
            ext = dst.suffix.lower()
            if ext in (".jpg", ".jpeg"):
                if base.mode not in ("RGB", "L", "CMYK"):
                    base = base.convert("RGB")
                kwargs.update(quality=95)
            elif ext == ".png":
                kwargs.update(optimize=True)
            elif ext == ".webp":
                kwargs.update(quality=95, method=6)
            if icc and ext in (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"):
                kwargs["icc_profile"] = icc
            base.save(dst, **kwargs)
        return True, ""
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def cleaned_name(src: Path, kind: str, deep: bool) -> str:
    # v1.2: keep the ORIGINAL file name. Platforms ingest the upload file
    # name as text (YouTube even uses it as the default video title), so
    # the output must not carry a "processed" marker such as "_clean".
    # Collisions are handled by unique_path() -> "name (2).ext".
    ext = src.suffix.lower()
    if kind == "video" and deep:
        ext = ".mp4"      # deep always writes the most upload-friendly mp4
    if kind == "audio" and deep:
        ext = ".mp3"
    return src.stem + ext


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        q = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not q.exists():
            return q
        i += 1


def process_file(src, out_dir: Path, deep: bool):
    """Clean one file, then verify the result. Returns a report dict."""
    src = Path(src)
    kind = classify(src.suffix.lower())
    res = {"src": str(src), "name": src.name, "kind": kind,
           "mode": "deep" if deep else "fast"}
    if kind is None:
        res.update(ok=False, verdict="SKIPPED",
                   error=f"file type '{src.suffix or '(none)'}' is not supported")
        return res
    try:
        before = analyze(src)
    except Exception as e:
        res.update(ok=False, verdict="ERROR", error=f"cannot read file: {e}")
        return res
    res["before"] = before
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = unique_path(out_dir / cleaned_name(src, kind, deep))
    if kind == "video":
        ok, err = clean_video(src, dst, deep)
        note = "re-encoded H.264 (visually identical)" if deep else "remuxed, no quality loss"
    elif kind == "audio":
        ok, err = clean_audio(src, dst, deep)
        note = "re-encoded MP3" if deep else "remuxed, no quality loss"
    else:
        ok, err = clean_image(src, dst, deep)
        note = "re-encoded (quality 95)"
    if not ok:
        res.update(ok=False, verdict="ERROR", error=err)
        return res
    try:
        after = analyze(dst)
    except Exception as e:
        res.update(ok=False, verdict="ERROR", error=f"cannot verify output: {e}")
        return res
    verdict = after["status"]
    if verdict != "CLEAN" and not deep:
        verdict = "DIRTY"          # fast could not remove it -> recommend deep
    if after.get("playable") is False:
        res.update(ok=False, verdict="ERROR",
                   error="output file has no playable streams")
        return res
    res.update(ok=True, out=str(dst), out_name=dst.name, after=after,
               verdict=verdict, note=note,
               size_in=before["size"], size_out=after["size"])
    return res


# -------------------------------------------------------- console reports
def describe_state(rep) -> str:
    bits = []
    if rep.get("markers"):
        bits.append("markers: " + ", ".join(
            f"{k} x{v}" for k, v in rep["markers"].items()))
    if rep.get("uuid_boxes"):
        bits.append("uuid boxes (C2PA): %d" % rep["uuid_boxes"])
    tags = rep.get("tags") or {}
    if tags:
        shown = "; ".join(f"{k}={str(v)[:40]}" for k, v in list(tags.items())[:6])
        bits.append("tags: " + shown)
    if rep.get("ai_tag_hits"):
        bits.append("AI tool names in tags")
    if not bits:
        bits.append("nothing suspicious found")
    return " | ".join(bits)


def print_file_report(i, total, res):
    print("-" * 66)
    if not res.get("ok"):
        print(f"[{i}/{total}] {res['name']}")
        print(f"      !! {res.get('verdict')}: {res.get('error', '')}")
        return
    print(f"[{i}/{total}] {res['name']}  ({res['kind']}, {human(res['size_in'])})"
          f"  mode: {res['mode'].upper()}")
    print(f"      in : {describe_state(res['before'])}")
    print(f"      out: {describe_state(res['after'])}")
    v = res["verdict"]
    if v == "CLEAN":
        msg = "CLEAN - ready to upload"
    elif v == "UNCONFIRMED":
        msg = "PROBABLY CLEAN (1 weak match, likely random bytes)"
    else:
        msg = "NOT CLEAN - run DEEP clean on this file"
    print(f"      >> {msg}")
    print(f"      saved -> {res['out']}  ({human(res['size_out'])})")


def print_report_detail(rep):
    print()
    print(f" file type : {rep['kind']} ({human(rep['size'])})")
    meaning = {"CLEAN": "no AI metadata found",
                "UNCONFIRMED": "1 weak match (probably random bytes)",
                "DIRTY": "AI / C2PA metadata FOUND"}
    print(f" status    : {meaning.get(rep['status'], rep['status'])}")
    if rep.get("markers"):
        print(" markers   : " + ", ".join(
            f"{k} x{v}" for k, v in rep["markers"].items()))
    if rep.get("uuid_boxes"):
        print(f" uuid boxes: {rep['uuid_boxes']} (C2PA lives in these)")
    if rep.get("boxes"):
        print(" mp4 boxes : " + ", ".join(rep["boxes"][:20]))
    tags = rep.get("tags") or {}
    if tags:
        print(" metadata  :")
        for k, v in list(tags.items())[:15]:
            print(f"    {k} = {str(v)[:70]}")
    else:
        print(" metadata  : none")
    if rep.get("duration"):
        print(f" duration  : {rep['duration']:.1f} s")


def batch(files, out_dir: Path, deep: bool):
    total = len(files)
    cleaned = warned = failed = 0
    for i, f in enumerate(files, 1):
        res = process_file(f, out_dir, deep)
        print_file_report(i, total, res)
        if not res.get("ok"):
            failed += 1
        elif res["verdict"] == "CLEAN":
            cleaned += 1
        else:
            warned += 1
    print()
    print("-" * 66)
    print(f" {total} file(s) processed | {cleaned} fully clean | "
          f"{warned} still dirty | {failed} failed")
    print(f" Cleaned files are in:  {out_dir}")
    return cleaned, warned, failed


# ---------------------------------------------------------- interactive UI
def ask_mode() -> bool:
    while True:
        print()
        print(" Which cleaning mode?")
        print("   [1] FAST - seconds, zero quality loss (try this first)")
        print("   [2] DEEP - slower re-encode, removes EVERYTHING")
        try:
            a = input(" choice: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if a in ("1", "f", "fast"):
            return False
        if a in ("2", "d", "deep"):
            return True
        print(" Please type 1 or 2.")


def list_input_files(folder: Path):
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.iterdir())
            if p.is_file() and not p.name.startswith(".")]


def print_banner():
    print()
    print("=" * 66)
    print(f"  AI METADATA CLEANER v{VERSION}   (local, free, unlimited)")
    print("  removes C2PA / AI metadata that triggers the 'AI info' tag")
    print("=" * 66)
    if FFMPEG is None:
        print("  [!] FFmpeg was NOT found -> video cleaning will not work.")
        print("      See README.txt, setup step 2 (takes 2 minutes).")
    if not HAVE_PIL:
        print("  [!] Pillow not found -> image cleaning will not work.")
        print("      Fix:  python -m pip install pillow")
    print(f"  input  : {INPUT_DIR}")
    print(f"  output : {OUTPUT_DIR}")


def menu():
    INPUT_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    print_banner()
    while True:
        print()
        print("-" * 66)
        print(" [1] FAST clean    - clean everything in the input folder")
        print(" [2] DEEP clean    - slower, removes every hidden trace")
        print(" [3] Web page      - drag & drop interface in your browser")
        print(" [4] Watch mode    - auto-clean anything added to input folder")
        print(" [5] Check a file  - just show what is inside, no cleaning")
        print(" [Q] Quit")
        try:
            c = input(" choice: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if c in ("q", "quit", "exit"):
            return
        if c in ("1", "2"):
            files = [f for f in list_input_files(INPUT_DIR) if classify(f.suffix.lower())]
            if not files:
                print(f" The input folder is empty (or has no supported files).")
                print(f" Put your videos / images here first:  {INPUT_DIR}")
                continue
            if c == "2":
                print(" (DEEP re-encodes video - long videos can take a while)")
            batch(files, OUTPUT_DIR, deep=(c == "2"))
        elif c == "3":
            start_web()
            return
        elif c == "4":
            watch_loop(ask_mode())
            return
        elif c == "5":
            try:
                p = input(" path of file to inspect: ").strip().strip('"')
            except (EOFError, KeyboardInterrupt):
                return
            if not p:
                continue
            path = Path(p)
            if not path.is_file():
                print(" file not found")
                continue
            print_report_detail(analyze(path))
        else:
            print(" Choose 1-5 or Q.")


def watch_loop(deep: bool):
    INPUT_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    print()
    print(f" WATCH mode ({'DEEP' if deep else 'FAST'}) - watching: {INPUT_DIR}")
    print(" Drop files into the input folder; cleaned copies appear in output.")
    print(" Files already inside input are cleaned once, at startup.")
    print(" Press Ctrl+C to stop.")
    known = {}
    try:
        while True:
            for p in sorted(INPUT_DIR.iterdir()):
                if (not p.is_file() or p.name.startswith(".")
                        or p.suffix.lower() not in ALL_EXT):
                    continue
                try:
                    s1 = p.stat()
                except OSError:
                    continue
                key1 = (s1.st_mtime_ns, s1.st_size)
                if known.get(p.name) == key1:
                    continue
                time.sleep(1.2)  # wait until the copy is finished
                try:
                    s2 = p.stat()
                except OSError:
                    continue
                key2 = (s2.st_mtime_ns, s2.st_size)
                known[p.name] = key2
                if key2 != key1:
                    continue  # still being copied / just replaced, next round
                ts = time.strftime("%H:%M:%S")
                res = process_file(p, OUTPUT_DIR, deep)
                if not res.get("ok"):
                    print(f" [{ts}] {p.name} -> FAILED: "
                          f"{res.get('error', '')[:120]}")
                elif res["verdict"] == "CLEAN":
                    print(f" [{ts}] {p.name} -> {res['out_name']}  [CLEAN]")
                elif res["verdict"] == "UNCONFIRMED":
                    print(f" [{ts}] {p.name} -> {res['out_name']}  [probably clean]")
                else:
                    print(f" [{ts}] {p.name} -> {res['out_name']}  "
                          f"[NOT CLEAN - run DEEP on it]")
            time.sleep(2)
    except KeyboardInterrupt:
        print()
        print(" watch stopped.")


# ------------------------------------------------------------------ web UI
CLEAN_LOCK = threading.Lock()
WEB_FILES = {}   # id -> {"path": Path, "name": str}

CONTENT_TYPES = {
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav",
    ".zip": "application/zip",
}


def safe_filename(name: str) -> str:
    name = (name or "file").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name
                   if ch.isprintable() and ch not in '/\\:*?"<>|')
    return (name.strip() or "file")[:100]


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Metadata Cleaner</title>
<style>
  :root{--bg:#0d1117;--card:#151b24;--line:#252d3a;--txt:#e9edf3;--dim:#93a0b0;--acc:#4f8cff;--ok:#31c48d;--warn:#f5a623;--err:#ef4444}
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;background:var(--bg);color:var(--txt);line-height:1.5}
  .wrap{max-width:840px;margin:0 auto;padding:28px 16px 64px}
  h1{font-size:clamp(1.5rem,4.5vw,2.1rem);margin:0 0 4px}
  .sub{color:var(--dim);margin:0 0 20px;font-size:.95rem}
  .banner{background:#3b1d1d;border:1px solid #7f2b2b;color:#ffb4b4;padding:10px 14px;border-radius:10px;margin:0 0 16px;font-size:.9rem}
  .modes{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 16px}
  .mode{flex:1 1 240px;background:var(--card);border:2px solid var(--line);border-radius:12px;padding:12px 14px;cursor:pointer;display:block}
  .mode b{font-size:1rem}
  .mode span{display:block;color:var(--dim);font-size:.85rem;margin-top:2px}
  .mode.on{border-color:var(--acc)}
  .drop{border:2px dashed #3a465a;border-radius:14px;padding:42px 16px;text-align:center;color:var(--dim);font-size:1.05rem;background:var(--card);cursor:pointer;transition:.15s}
  .drop.over{border-color:var(--acc);color:var(--txt)}
  .queue{margin-top:18px;display:flex;flex-direction:column;gap:10px}
  .row{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
  .rowtop{display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap}
  .fname{font-weight:600;word-break:break-all}
  .badge{padding:3px 10px;border-radius:999px;font-size:.78rem;font-weight:700;white-space:nowrap}
  .badge.wait{background:#2a3342;color:var(--dim)}
  .badge.ok{background:#123527;color:var(--ok)}
  .badge.warn{background:#3a2c10;color:var(--warn)}
  .badge.err{background:#3b1d1d;color:var(--err)}
  .bar{height:6px;background:#20262f;border-radius:4px;margin:10px 0 8px;overflow:hidden}
  .fill{height:100%;width:0;background:linear-gradient(90deg,var(--acc),#7cc4ff);transition:width .15s}
  .det{font-size:.86rem;color:var(--dim);word-break:break-word}
  .dl{display:inline-block;margin-top:8px;background:var(--acc);color:#fff;text-decoration:none;padding:7px 14px;border-radius:9px;font-size:.88rem;font-weight:600}
  .dl:hover{filter:brightness(1.1)}
  .zipwrap{margin-top:18px;text-align:right}
  .zip{display:inline-block;background:#22c55e;color:#06220f;text-decoration:none;font-weight:700;padding:10px 18px;border-radius:10px}
  .hidden{display:none}
  .foot{margin-top:26px;color:var(--dim);font-size:.84rem}
  @media (max-width:560px){.drop{padding:30px 10px}.mode{flex:1 1 100%}}
</style>
</head>
<body>
<div class="wrap">
  <h1>AI Metadata Cleaner</h1>
  <p class="sub">Removes the hidden C2PA / AI metadata that makes Instagram, YouTube, Facebook &amp; Pinterest show the "AI" tag. Everything runs on your computer &mdash; nothing is uploaded anywhere.</p>
  <div id="health" class="banner hidden"></div>

  <div class="modes">
    <label class="mode" id="m-fast">
      <input type="radio" name="mode" value="fast">
      <b>FAST clean</b>
      <span>seconds &middot; no quality loss &middot; removes C2PA boxes, XMP, EXIF and all tags. Try this first.</span>
    </label>
    <label class="mode" id="m-deep">
      <input type="radio" name="mode" value="deep">
      <b>DEEP clean</b>
      <span>slower (re-encode) &middot; removes everything, including data hidden inside the video stream. Use if a platform still tags the file.</span>
    </label>
  </div>

  <div id="drop" class="drop">Drop videos / images / audio here<br><small>or click to choose files</small></div>
  <input id="file" type="file" multiple hidden>
  <div id="queue" class="queue"></div>
  <div class="zipwrap"><a id="zip" class="zip hidden" href="/api/zip">Download all cleaned files (ZIP)</a></div>
  <p class="foot" id="foot"></p>
</div>
<script>
  var mode = localStorage.getItem("amc_mode") || "fast";
  var drop = document.getElementById("drop");
  var fileInput = document.getElementById("file");
  var queue = document.getElementById("queue");

  function setMode(m){
    mode = m; localStorage.setItem("amc_mode", m);
    document.getElementById("m-fast").classList.toggle("on", m === "fast");
    document.getElementById("m-deep").classList.toggle("on", m === "deep");
  }
  document.getElementById("m-fast").addEventListener("click", function(){ setMode("fast"); });
  document.getElementById("m-deep").addEventListener("click", function(){ setMode("deep"); });
  setMode(mode);

  drop.addEventListener("click", function(){ fileInput.click(); });
  ["dragover", "dragenter"].forEach(function(ev){
    drop.addEventListener(ev, function(e){ e.preventDefault(); drop.classList.add("over"); });
  });
  ["dragleave", "drop"].forEach(function(ev){
    drop.addEventListener(ev, function(e){ e.preventDefault(); drop.classList.remove("over"); });
  });
  drop.addEventListener("drop", function(e){ handle(e.dataTransfer.files); });
  fileInput.addEventListener("change", function(){ handle(fileInput.files); fileInput.value = ""; });

  function handle(fileList){
    var files = Array.prototype.slice.call(fileList);
    var chain = Promise.resolve();
    files.forEach(function(f){
      chain = chain.then(function(){ return upload(f); });
    });
  }

  function upload(f){
    var row = document.createElement("div");
    row.className = "row";
    row.innerHTML = '<div class="rowtop"><span class="fname"></span>' +
      '<span class="badge wait">working&hellip;</span></div>' +
      '<div class="bar"><div class="fill"></div></div>' +
      '<div class="det">waiting&hellip;</div>';
    row.querySelector(".fname").textContent = f.name;
    queue.insertBefore(row, queue.firstChild);
    return new Promise(function(resolve){
      var xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/upload?mode=" + mode + "&name=" + encodeURIComponent(f.name));
      xhr.upload.onprogress = function(e){
        if (e.lengthComputable){
          var pc = Math.round(e.loaded / e.total * 100);
          row.querySelector(".fill").style.width = pc + "%";
          row.querySelector(".det").textContent = "uploading " + pc + "%";
        }
      };
      xhr.onload = function(){
        var r; try { r = JSON.parse(xhr.responseText); } catch (err) { r = {ok:false, error:"bad server reply"}; }
        render(row, r);
        resolve();
      };
      xhr.onerror = function(){
        render(row, {ok:false, error:"upload failed (is the tool still running?)"});
        resolve();
      };
      xhr.send(f);
    });
  }

  function render(row, r){
    var badge = row.querySelector(".badge");
    var det = row.querySelector(".det");
    row.querySelector(".fill").style.width = "100%";
    if (!r.ok){
      badge.textContent = "failed"; badge.className = "badge err";
      det.textContent = r.error || "unknown error";
      return;
    }
    if (r.verdict === "CLEAN"){
      badge.textContent = "CLEAN \u2713"; badge.className = "badge ok";
    } else if (r.verdict === "UNCONFIRMED"){
      badge.textContent = "clean \u2713"; badge.className = "badge ok";
    } else {
      badge.textContent = "NOT CLEAN"; badge.className = "badge warn";
    }
    var bits = [r.mode.toUpperCase(), fmt(r.size_in) + " \u2192 " + fmt(r.size_out)];
    if (r.before_markers && r.before_markers.length){
      bits.push("removed: " + r.before_markers.join(", "));
    }
    det.textContent = bits.join("  \u00b7  ");
    if (r.verdict === "DIRTY"){
      det.textContent += "  \u00b7  run this file again with DEEP clean";
    }
    var a = document.createElement("a");
    a.className = "dl"; a.href = r.download;
    a.setAttribute("download", r.name_out);
    a.textContent = "Download " + r.name_out;
    det.appendChild(document.createElement("br"));
    det.appendChild(a);
    document.getElementById("zip").classList.remove("hidden");
  }

  function fmt(b){
    if (b >= 1048576) return (b / 1048576).toFixed(1) + " MB";
    if (b >= 1024) return (b / 1024).toFixed(0) + " KB";
    return b + " B";
  }

  fetch("/api/health").then(function(r){ return r.json(); }).then(function(h){
    document.getElementById("foot").textContent =
      "v" + h.version + " \u00b7 100% local \u00b7 FAST = instant remux \u00b7 DEEP = re-encode";
    var msg = [];
    if (!h.ffmpeg) msg.push("FFmpeg is missing - video cleaning will not work (see README.txt, setup step 2).");
    if (!h.pillow) msg.push("Pillow is missing - image cleaning will not work (run: python -m pip install pillow).");
    if (msg.length){
      var el = document.getElementById("health");
      el.classList.remove("hidden");
      el.textContent = msg.join(" ");
    }
  }).catch(function(){});
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ---- response helpers (always send Content-Length for HTTP/1.1) ----
    def _json(self, obj, code=200):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_disk_file(self, path: Path, download_name=None):
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type",
                        CONTENT_TYPES.get(path.suffix.lower(),
                                          "application/octet-stream"))
        self.send_header("Content-Length", str(size))
        if download_name:
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + quote(download_name))
        self.end_headers()
        with path.open("rb") as f:
            while True:
                buf = f.read(1024 * 1024)
                if not buf:
                    break
                self.wfile.write(buf)

    # ------------------------------------------------------------- GET ----
    def do_GET(self):
        try:
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                data = PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif path == "/api/health":
                self._json({"ffmpeg": FFMPEG is not None, "pillow": HAVE_PIL,
                            "version": VERSION})
            elif path.startswith("/files/"):
                parts = [p for p in path.split("/") if p]
                if len(parts) < 3 or parts[1] not in WEB_FILES:
                    return self._json({"ok": False, "error": "not found"}, 404)
                rec = WEB_FILES[parts[1]]
                self._send_disk_file(Path(rec["path"]), rec["name"])
            elif path == "/api/zip":
                self._send_zip()
            else:
                self._json({"ok": False, "error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self._json({"ok": False, "error": str(e)}, 500)
            except Exception:
                pass

    def _send_zip(self):
        recs = list(WEB_FILES.values())
        if not recs:
            return self._json({"ok": False, "error": "nothing cleaned yet"}, 400)
        WEB_WORK.mkdir(exist_ok=True)
        zp = WEB_WORK / ("cleaned_%s.zip" % time.strftime("%Y%m%d_%H%M%S"))
        try:
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:
                used = set()
                for r in recs:
                    arc = r["name"]
                    i = 2
                    while arc in used:   # same file cleaned twice (fast+deep)
                        p = Path(r["name"])
                        arc = f"{p.stem} ({i}){p.suffix}"
                        i += 1
                    used.add(arc)
                    z.write(r["path"], arcname=arc)
            self._send_disk_file(zp, zp.name)
        finally:
            try:
                zp.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------ POST ----
    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/upload":
            return self._json({"ok": False, "error": "not found"}, 404)
        try:
            qs = parse_qs(parsed.query)
            mode = "deep" if qs.get("mode", ["fast"])[0] == "deep" else "fast"
            name = safe_filename(qs.get("name", ["file"])[0])
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                return self._json({"ok": False, "error": "empty upload"}, 400)

            updir = WEB_WORK / "uploads"
            updir.mkdir(parents=True, exist_ok=True)
            # unique subfolder per upload so the cleaned file keeps the
            # user's original file name
            sub = updir / ("%d_%s" % (int(time.time() * 1000),
                                      uuidlib.uuid4().hex[:6]))
            sub.mkdir()
            tmp = sub / name
            remaining = length
            with tmp.open("wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(512 * 1024, remaining))
                    if not chunk:
                        break
                    f.write(chunk)
                    remaining -= len(chunk)
            if remaining > 0:
                raise IOError("upload interrupted")

            with CLEAN_LOCK:
                res = process_file(tmp, WEB_WORK / "cleaned" / sub.name, mode == "deep")
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            return self._json({"ok": False, "error": f"upload failed: {e}"}, 500)
        finally:
            try:
                tmp.unlink()
            except (OSError, UnboundLocalError):
                pass

        if not res.get("ok"):
            return self._json({"ok": False, "error": res.get("error", "cleaning failed"),
                               "name": res.get("name", "")})
        fid = uuidlib.uuid4().hex[:12]
        WEB_FILES[fid] = {"path": Path(res["out"]), "name": res["out_name"]}
        self._json({
            "ok": True, "id": fid,
            "name_in": res["name"], "name_out": res["out_name"],
            "mode": res["mode"], "note": res.get("note", ""),
            "size_in": res["size_in"], "size_out": res["size_out"],
            "verdict": res["verdict"],
            "before_markers": list(res["before"].get("markers", {}).keys()),
            "after_markers": list(res["after"].get("markers", {}).keys()),
            "before_tags": len(res["before"].get("tags") or {}),
            "after_tags": len(res["after"].get("tags") or {}),
            "download": "/files/%s/%s" % (fid, quote(res["out_name"])),
        })


def start_web(port=8765, open_browser=True):
    if FFMPEG is None and not HAVE_PIL:
        print(" !! FFmpeg AND Pillow are both missing - nothing to clean with.")
        print("    See README.txt (setup steps 2 and 3).")
        return
    server = None
    last_err = None
    for p in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError as e:
            last_err = e
    if server is None:
        print(f" !! could not start local server: {last_err}")
        return
    url = f"http://127.0.0.1:{port}/"
    print()
    print("=" * 66)
    print("  WEB INTERFACE RUNNING")
    print(f"  open this address in your browser:  {url}")
    print("  works offline \u00b7 close this window or press Ctrl+C to stop")
    print("=" * 66)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print(" web interface stopped.")


# -------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="ai_metadata_cleaner.py",
        description="Remove C2PA / AI metadata from videos, images and audio. "
                    "Runs 100% locally.")
    ap.add_argument("--web", action="store_true",
                    help="start the local web interface")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--watch", action="store_true",
                    help="watch the input folder and auto-clean new files")
    ap.add_argument("--mode", choices=("fast", "deep"))
    ap.add_argument("--input", type=Path, help="input folder (batch mode)")
    ap.add_argument("--output", type=Path, help="output folder (batch mode)")
    ap.add_argument("--files", nargs="+", type=Path,
                    help="clean specific files (default output folder)")
    ap.add_argument("--check", type=Path,
                    help="inspect one file without cleaning it")
    a = ap.parse_args(argv)

    if a.check:
        if not a.check.is_file():
            print("file not found:", a.check)
            return 2
        print_report_detail(analyze(a.check))
        return 0

    if a.web:
        start_web(a.port, not a.no_browser)
        return 0

    if a.watch:
        deep = (a.mode == "deep") if a.mode else ask_mode()
        watch_loop(deep)
        return 0

    if a.files:
        deep = (a.mode == "deep") if a.mode else ask_mode()
        files = [f for f in a.files if classify(f.suffix.lower())]
        skipped = len(a.files) - len(files)
        if skipped:
            print(f" {skipped} file(s) skipped (unsupported type)")
        if files:
            out = a.output or OUTPUT_DIR
            out.mkdir(parents=True, exist_ok=True)
            batch(files, out, deep)
        return 0

    if a.input or a.output or a.mode:
        if not a.mode:
            print(" --mode fast|deep is required in batch mode")
            return 2
        in_dir = a.input or INPUT_DIR
        out_dir = a.output or OUTPUT_DIR
        if not in_dir.is_dir():
            print("input folder not found:", in_dir)
            return 2
        files = [f for f in sorted(in_dir.iterdir())
                 if f.is_file() and classify(f.suffix.lower())]
        if not files:
            print("no supported files in", in_dir)
            return 0
        batch(files, out_dir, a.mode == "deep")
        return 0

    menu()
    return 0


if __name__ == "__main__":
    sys.exit(main())
