<div align="center">

<img src="assets/banner.svg" alt="AI Metadata Cleaner — remove C2PA, Content Credentials, XMP and EXIF metadata from AI-generated videos and images" width="100%">

[![CI](https://github.com/shirish4ss/AI-Metadata-Cleaner/actions/workflows/ci.yml/badge.svg)](https://github.com/shirish4ss/AI-Metadata-Cleaner/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)](#quick-start)
[![Privacy](https://img.shields.io/badge/privacy-100%25%20offline%20%C2%B7%20no%20uploads-success)](#is-my-data-uploaded-anywhere)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

**A free, open-source tool that removes the hidden C2PA / Content Credentials, XMP, EXIF and encoder metadata that make Instagram, Facebook, YouTube, Pinterest and TikTok attach the "AI info" / "Made with AI" label to your AI-generated videos and images — unlimited, and running 100% on your own computer.**

</div>

---

## The problem: why does YOUR content get the "AI" label?

AI tools such as **Sora, Veo, Kling, Runway, Midjourney, DALL·E, Firefly, Stable Diffusion and Flux** write an invisible **provenance certificate** into every file they export — an industry standard called **C2PA / Content Credentials** (it lives inside `JUMBF`/`uuid` boxes in MP4 files and XMP payloads in images) — plus extra metadata such as tool names, creation time and software tags.

**Instagram, Facebook, YouTube, Pinterest and TikTok read this hidden data at upload time and attach the "AI info" / "Made with AI" label to your post.**

Paid "metadata cleaner" websites charge a subscription, impose file-size limits, and — worse — **upload your unreleased content to their servers**. This tool does exactly the same job locally: free, unlimited, no file ever leaves your machine.

<div align="center">
<img src="assets/how-it-works.svg" alt="How AI Metadata Cleaner works: detect hidden C2PA data, remove it in FAST or DEEP mode, verify, then upload" width="100%">
</div>

## Features

- **FAST mode (remux)** — re-writes the container in seconds with zero quality loss (no re-encoding) and drops every metadata track: C2PA/`JUMBF`/`uuid` boxes, XMP, EXIF, chapters, tool names, creation time — plus every SEI data unit in the video stream (encoder fingerprints like `x264 - core …`, in-band provenance).
- **DEEP mode (re-encode)** — full re-encode (H.264 CRF 17, visually identical) that also destroys data hidden **inside the video stream itself**, with SEI units stripped and every encoder fingerprint removed. Use it when a platform still tags a FAST-cleaned file.
- **Automatic verification** — every output file is re-scanned before being marked done. You get a per-file verdict: `CLEAN`, `UNCONFIRMED` or `NOT CLEAN` (with a recommendation to run DEEP).
- **Local drag-and-drop web UI** — open `http://127.0.0.1:8765` in your browser, drop files, watch live progress, download files individually or as a ZIP. Mobile-friendly.
- **Watch mode** — leave it running; anything you copy into the `input/` folder is cleaned automatically.
- **Check mode** — inspect any file and see exactly what is hidden inside it, without changing anything.
- **100% offline** — no accounts, no API keys, no uploads, no file-size limits, no telemetry. Your disk is the only limit.
- **Privacy bonus** — phone photos also lose their GPS coordinates.
- **Cross-platform** — Windows (double-click `.bat` launcher), macOS and Linux (terminal).

## Supported formats

| Type | Formats |
|---|---|
| Video | `.mp4` `.mov` `.m4v` `.mkv` `.webm` `.avi` `.3gp` |
| Image | `.jpg` `.jpeg` `.png` `.webp` `.gif` `.bmp` `.tif` `.tiff` |
| Audio | `.mp3` `.m4a` `.wav` `.aac` `.flac` `.ogg` |

## Quick start (Windows — 3 steps)

1. **Install Python** from <https://www.python.org/downloads/> — on the first install screen, tick **"Add python.exe to PATH"**.
2. **Install FFmpeg** (needed for videos) — press Start, type `cmd`, run:
   ```
   winget install --id Gyan.FFmpeg
   ```
   *(No admin? Just download [ffmpeg-release-essentials.zip](https://www.gyan.dev/ffmpeg/builds/), and copy `ffmpeg.exe` + `ffprobe.exe` next to the script.)*
3. **Double-click `START_WINDOWS.bat`** and pick a mode. You can also drag files directly onto the `.bat`.

The first run auto-installs [Pillow](https://pillow.readthedocs.io/) (needed for images); everything after that is fully offline.

## Quick start (macOS / Linux)

```bash
# one-time setup
brew install ffmpeg          # macOS (Debian/Ubuntu: sudo apt install ffmpeg)
pip3 install pillow

# run the interactive menu
python3 ai_metadata_cleaner.py
```

## Usage

Double-click the launcher or run `python ai_metadata_cleaner.py` to get the interactive menu:

| Menu | What it does |
|---|---|
| `[1] FAST clean` | Cleans everything in the `input/` folder — seconds, zero quality loss. Try this first. |
| `[2] DEEP clean` | Full re-encode of everything in `input/` — removes data hidden inside the video stream too. |
| `[3] Web page` | Opens a local drag-and-drop page in your browser (127.0.0.1). |
| `[4] Watch mode` | Auto-cleans anything you drop into `input/` while it runs. |
| `[5] Check a file` | Read-only report of the hidden data inside a file. |

Everything is also scriptable from the command line:

```bash
python ai_metadata_cleaner.py                          # interactive menu
python ai_metadata_cleaner.py --web                    # local web UI (127.0.0.1:8765)
python ai_metadata_cleaner.py --watch                  # watch input/ and auto-clean
python ai_metadata_cleaner.py --mode fast --input input --output output
python ai_metadata_cleaner.py --files video.mp4 photo.jpg
python ai_metadata_cleaner.py --check video.mp4        # report only, no changes
```

Cleaned files are written to `output/` **under their original file name** — `yourfile.mp4` stays `yourfile.mp4` (v1.2; the original is never touched, and the output never looks "processed", because platforms read the upload file name as text — YouTube even uses it as the default video title). DEEP video output is always `.mp4` — the most upload-friendly container.

## How it works (for researchers and the curious)

- **Detection** streams the raw file bytes looking for C2PA structures (`JUMBF`/`jumbf` boxes per ISO 19566-5, `urn:c2pa` URNs, `Content Credentials` strings) and any XMP packet (`x:xmpmeta` / `adobe:ns:meta/` — the main carrier for Content Credentials and AI tool names in images), walks the top-level ISO-BMFF boxes of MP4/MOV files to count `uuid` boxes (where C2PA manifests live), reads container tags with `ffprobe` looking for AI tool names (Sora, Veo, Firefly, Runway, Kling, …), and reads image EXIF/XMP via Pillow. You can read the exact marker lists in [`ai_metadata_cleaner.py`](ai_metadata_cleaner.py) — everything is in one readable file.
- **FAST** uses `ffmpeg` stream-copy remuxing (`-c copy -map_metadata -1 -map_chapters -1 -sn -dn` plus `filter_units` SEI stripping): the video and audio bits are untouched (bit-identical, zero quality loss — verified frame-by-frame with CRC comparison) while every metadata track, unknown box, provenance payload and in-band SEI unit is dropped.
- **DEEP** re-encodes with `libx264 -crf 17` and bit-exact flags, then remuxes the result — the final file contains no `Lavc`/`Lavf`/`x264` strings, no encoder tag in `stsd`, and no SEI units at all. This also wipes any data steganographically hidden inside the pixel stream.
- **Verification** re-runs the full detection scan on every output file — a file only reports `CLEAN` when it re-scans clean.
- The repo includes an end-to-end [smoke test](tests/ci_smoke_test.py) that builds a sample video, injects a fake C2PA `uuid` box, confirms it is detected, FAST-cleans it, and asserts the output re-scans `CLEAN` with identical duration. It also injects a pure XMP packet (no C2PA strings at all) into a JPEG and proves it is detected and removed. It also asserts the v1.2 guarantees: outputs keep their original file names, and carry no SEI units and no encoder tags. It runs on Windows, macOS and Linux in [CI](.github/workflows/ci.yml).

Further reading: [C2PA specification](https://c2pa.org/specifications/) · [Content Credentials](https://contentcredentials.org/) · [JUMBF / ISO 19566-5](https://www.iso.org/standard/83037.html)

## FAST or DEEP?

| | FAST | DEEP |
|---|---|---|
| Speed | seconds | slower (re-encodes) |
| Quality | 100% identical (no re-encode) | visually identical (H.264 CRF 17) |
| Removes | C2PA boxes, uuid boxes, XMP, EXIF, all tags | everything FAST removes **+ data hidden inside the video stream** |
| Use when | default choice — covers normal cases | a platform still tags the FAST output |

**Honest limitation:** three different things can trigger an AI label, and only the first one lives inside the file:

| Trigger | Where it lives | This tool? |
|---|---|---|
| (a) C2PA / Content Credentials, XMP, EXIF, tool tags | file metadata | ✅ removed completely and re-verified |
| (b) an invisible watermark embedded in the pixels/audio — e.g. Google **SynthID**, present in every Veo / Imagen / Flow / Dream Screen export | the content data itself | ❌ not metadata: no metadata tool can touch it, and it is engineered to survive re-encoding |
| (c) the platform's own AI classifiers — Meta and others label realistic-looking content even with zero metadata in the file | on the platform's servers | ❌ nothing in your file to strip |

If a file scans `CLEAN` with `--check` but still gets labeled, it is (b) or (c) — the platform is judging the content itself, not the file. That is exactly why paid cleaners only "sometimes work", and this project will not pretend otherwise: it is a metadata cleaner, and it deliberately does not attempt to defeat in-pixel provenance watermarks or platform classifiers.

## Field report: a DEEP-cleaned file that was still labeled

We forensic-scanned a real DEEP-cleaned upload that still got the AI label on both Instagram and YouTube. The file was provably empty: zero C2PA/`JUMBF`/`uuid`/XMP markers in the whole file, zero metadata tags, no trailing data — but it still carried two encoder fingerprints (an `x264` options SEI and the `Lavc libx264` compressor name), which v1.1 left behind and v1.2 now removes. Even with those gone, the label can persist — because it was never coming from the file at all. When that happens to you, check these, in this order:

1. **Your own disclosure answers.** YouTube Studio asks *"Does this video contain altered or synthetic content?"* — if that was ever answered **yes** for this upload, the label stays until you change it (**YouTube Studio → Content → your video → Altered content**). Instagram similarly remembers an "AI" disclosure accepted while posting.
2. **File name, title, description, tags, hashtags.** YouTube uses the upload file name as the default title, and the text you write is scanned for disclosure-relevant words. Don't upload `clip_clean.mp4`; don't put `#ai #sora #midjourney` in the caption of a video you don't want labeled. (This is why v1.2 keeps output file names original.)
3. **In-pixel watermarks (SynthID-class) and platform classifiers** — triggers (b) and (c) in the table above. You can confirm a SynthID watermark by scanning the file with Google's [SynthID Detector](https://deepmind.google/models/synthid/); if it is present, it survives every re-encode by design.
4. **Content memory.** If the same or near-identical video was uploaded before — by you or by anyone — the platform can re-apply the label by perceptual fingerprint matching, regardless of what is inside the file.

## FAQ

**Does it work with Sora / Veo / Kling / Runway / Midjourney / Firefly / DALL·E / Flux files?**
Yes — all of these embed C2PA / Content Credentials or XMP metadata, and that is exactly what this tool detects and removes, regardless of which tool made the file.

**Will this 100% remove the "AI info" label?**
It removes 100% of the embedded metadata, and that covers the normal case. Two things no file-level tool can control: Google **SynthID** watermarks burned into the pixels/audio of Veo / Imagen / Flow exports, and the platforms' own AI classifiers that judge the visible content. If your cleaned file scans `CLEAN` and is still labeled, one of those two is the reason — see the honest limitation above and the field report below it. No tool can honestly promise more.

**Is my data uploaded anywhere?**
No. The tool never makes a network request. The web UI is served from `127.0.0.1` (your own machine only). Compare that with paid cleaners, where your unreleased creative work passes through their servers.

**Is it really free and unlimited?**
Yes — MIT-licensed, open source, no accounts, no watermarks, no file count or size limits.

**Does FAST mode hurt quality?**
No. FAST is a remux: the video and audio streams are copied bit-for-bit. Only the container is rebuilt. DEEP re-encodes at CRF 17, which is visually identical.

**Can it clean videos I already posted?**
No — labels are applied at upload time on the platform's side. Clean the file first, then upload.

**Which Python version?**
3.8 or newer. The only optional dependency is Pillow (images); FFmpeg is required for video/audio and is found automatically next to the script or on your PATH.

## Who is this for?

- Creators posting AI-generated videos and images who want to manage the metadata inside their own files before uploading.
- Privacy-conscious photographers stripping EXIF/GPS data.
- Researchers studying C2PA / Content Credentials provenance — a readable single-file implementation of both a detector and a remover, plus an automated test that proves detection works.
- Anyone who needs bulk metadata stripping without paying per file or trusting a third-party upload site.

## Responsible use

This tool edits metadata in files **you own or have the right to edit**, before you upload them. It is a standard metadata utility — like `exiftool -all=` — applied to the C2PA era. Platform policies and local laws may require *you* to disclose AI-generated content yourself; those rules are yours to follow and no tool can follow them for you. Check the terms of each platform you upload to.

## Roadmap

- [ ] AVIF / HEIC image support
- [ ] One-click packaged `.exe` (PyInstaller) for non-technical users
- [ ] More granular DEEP presets (per-platform)
- [ ] Batch CLI glob patterns (`--files input/*.mp4` on Windows)

Ideas and pull requests welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing

Bug reports, format support and translations are welcome. The whole tool is one readable file; keep it dependency-light (stdlib + optional Pillow). Run the smoke test before submitting:

```bash
python tests/ci_smoke_test.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=shirish4ss/AI-Metadata-Cleaner&type=Date)](https://star-history.com/#shirish4ss/AI-Metadata-Cleaner&Date)

## License

[MIT](LICENSE) — free for personal and commercial use. Built on the shoulders of [FFmpeg](https://ffmpeg.org/) and [Pillow](https://python-pillow.org/).

Made by [@shirish4ss](https://github.com/shirish4ss)
