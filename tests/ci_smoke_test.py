#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end smoke test for ai_metadata_cleaner.py.

Builds a tiny sample video with FFmpeg (and a JPEG with Pillow if available),
injects fake C2PA provenance data into both, then checks that the cleaner:

  1. DETECTS the dirty files            (--check)
  2. CLEANS them in FAST mode            (--mode fast --input ...)
  3. leaves playable, same-duration,
     CLEAN outputs (re-verified)
  4. also works in DEEP re-encode mode   (--mode deep ...)

Exit code 0 = all good.  Run:  python tests/ci_smoke_test.py
No real AI files needed - the fake markers are the same bytes the real
C2PA standard uses (JUMBF boxes / urn:c2pa URNs).
"""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "ai_metadata_cleaner.py"
WORK = ROOT / "tests" / "work"


def run_tool(*args):
    r = subprocess.run([sys.executable, str(TOOL), *map(str, args)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"cleaner exited {r.returncode}\n"
                              f"{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def status_of(path):
    """Run --check and translate the printed report into a verdict."""
    out = run_tool("--check", path)
    if "AI / C2PA metadata FOUND" in out:
        return "DIRTY"
    if "no AI metadata found" in out:
        return "CLEAN"
    if "1 weak match" in out:
        return "UNCONFIRMED"
    raise AssertionError("unexpected --check output:\n" + out)


def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        *map(str, args)], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError("ffmpeg failed: " + r.stderr)


def ffprobe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def nal_census(path):
    """H.264 NAL unit type census of a video file (SEI = type 6)."""
    raw_path = WORK / "_nal.h264"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-map",
                    "0:v:0", "-c", "copy", "-bsf:v", "h264_mp4toannexb",
                    str(raw_path)], check=True, capture_output=True)
    raw = raw_path.read_bytes()
    census = {}
    i = 0
    while i < len(raw) - 3:
        j = raw.find(b"\x00\x00\x01", i)
        if j == -1:
            break
        k = raw.find(b"\x00\x00\x01", j + 3)
        if k == -1:
            k = len(raw)
        payload = raw[j + 3:k]
        if payload:
            t = payload[0] & 0x1F
            census[t] = census.get(t, 0) + 1
        i = k if k > j else j + 3
    return census


def make_dirty_video(path: Path):
    """1-second test video with a fake C2PA 'uuid' box appended - exactly
    the kind of box Sora/Veo-style tools write their manifest into."""
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=12:duration=1",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", path)
    payload = (b"urn:c2pa JUMBF c2pa fake-manifest-for-testing " * 8)
    box = struct.pack(">I", 8 + len(payload)) + b"uuid" + payload
    with open(path, "ab") as f:
        f.write(box)


def make_dirty_image(path: Path):
    """JPEG with a fake XMP provenance payload."""
    xmp = (b"<x:xmpmeta xmlns:x='adobe:ns/meta/'><rdf:RDF>"
           b"<rdf:Description dc:title='urn:c2pa JUMBF c2pa test'/>"
           b"</rdf:RDF></x:xmpmeta>")
    im = Image.new("RGB", (64, 64), (120, 140, 255))
    im.save(path, xmp=xmp)


def make_xmp_only_image(path: Path):
    """JPEG with an XMP packet that contains NO C2PA/AI words at all -
    v1.1 detects any XMP packet, not only provenance-tagged ones."""
    xmp = (b"<x:xmpmeta xmlns:x='adobe:ns/meta/'><rdf:RDF>"
           b"<rdf:Description xmp:CreatorTool='some-editor'/>"
           b"</rdf:RDF></x:xmpmeta>")
    im = Image.new("RGB", (64, 64), (140, 200, 120))
    im.save(path, xmp=xmp)


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    samples = WORK / "samples"
    out_fast = WORK / "out_fast"
    out_deep = WORK / "out_deep"
    samples.mkdir(parents=True)

    video = samples / "clip.mp4"
    make_dirty_video(video)
    assert status_of(video) == "DIRTY", "fake C2PA video was NOT detected"
    print("[ok] fake C2PA uuid box detected in sample video")

    if HAVE_PIL:
        photo = samples / "photo.jpg"
        make_dirty_image(photo)
        assert status_of(photo) == "DIRTY", "fake C2PA XMP was NOT detected"
        print("[ok] fake C2PA XMP detected in sample image")
        photo2 = samples / "photo2.jpg"
        make_xmp_only_image(photo2)
        assert status_of(photo2) == "DIRTY", "pure XMP packet was NOT detected"
        print("[ok] pure XMP packet (no C2PA strings) detected in sample image")
    else:
        print("[skip] Pillow not installed - image part of the test skipped")

    # ---- FAST mode -------------------------------------------------------
    out = run_tool("--mode", "fast", "--input", samples, "--output", out_fast)
    v_clean = out_fast / "clip.mp4"        # v1.2: outputs keep original names
    assert v_clean.is_file(), "FAST output video missing:\n" + out
    assert status_of(v_clean) == "CLEAN", "FAST output still dirty:\n" + out
    d0, d1 = ffprobe_duration(video), ffprobe_duration(v_clean)
    assert abs(d0 - d1) < 0.2, f"duration changed: {d0:.3f}s -> {d1:.3f}s"
    assert "fully clean" in out, "batch summary did not report clean files"
    print(f"[ok] FAST clean: video re-scans CLEAN, duration kept "
          f"({d0:.2f}s -> {d1:.2f}s)")
    if HAVE_PIL:
        p_clean = out_fast / "photo.jpg"
        assert p_clean.is_file(), "FAST output image missing:\n" + out
        assert status_of(p_clean) == "CLEAN", "FAST image still dirty"
        print("[ok] FAST clean: image re-scans CLEAN")
        p2_clean = out_fast / "photo2.jpg"
        assert p2_clean.is_file(), "FAST output image 2 missing:\n" + out
        assert status_of(p2_clean) == "CLEAN", "FAST image 2 still dirty"
        print("[ok] FAST clean: pure-XMP image re-scans CLEAN")

    # ---- DEEP mode (re-encode path) --------------------------------------
    run_tool("--mode", "deep", "--input", samples, "--output", out_deep)
    v_deep = out_deep / "clip.mp4"
    assert v_deep.is_file(), "DEEP output video missing"
    assert status_of(v_deep) == "CLEAN", "DEEP output still dirty"
    d2 = ffprobe_duration(v_deep)
    assert abs(d0 - d2) < 0.2, f"DEEP duration changed: {d0:.3f}s -> {d2:.3f}s"
    print(f"[ok] DEEP clean: video re-scans CLEAN ({d2:.2f}s)")

    # ---- v1.2: original names + no in-stream fingerprints --------------
    assert v_clean.name == "clip.mp4", f"output file was renamed: {v_clean.name}"
    nals = nal_census(v_clean)
    assert nals.get(6, 0) == 0, f"SEI units survived FAST remux: {nals}"
    nals_d = nal_census(v_deep)
    assert nals_d.get(6, 0) == 0, f"SEI units survived DEEP encode: {nals_d}"
    print("[ok] v1.2: outputs keep their original file name")
    print("[ok] v1.2: no SEI units in FAST or DEEP outputs")
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                        "-show_streams", str(v_deep)], capture_output=True,
                       text=True)
    for st in json.loads(r.stdout or "{}").get("streams", []):
        enc = (st.get("tags") or {}).get("encoder")
        assert not enc, f"encoder tag survived: {enc!r}"
    print("[ok] v1.2: no encoder tag in output streams")

    print("\nALL SMOKE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
