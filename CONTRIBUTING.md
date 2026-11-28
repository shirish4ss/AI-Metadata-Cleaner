# Contributing to AI Metadata Cleaner

Thanks for your interest in improving this tool.

## Ground rules

- **One readable file.** The whole tool is `ai_metadata_cleaner.py` — keep it that way. No frameworks, no build step.
- **Stdlib-only core.** The script must run with a plain Python install and no pip packages. Pillow stays an *optional* import (lazy, like `HAVE_PIL`); FFmpeg is an external program, not a pip dependency.
- **Zero network.** The tool never makes a network request. The web UI binds to `127.0.0.1` only. Do not add telemetry, analytics or "phone home" update checks.
- **Cross-platform.** Windows, macOS and Linux must all keep working (watch out for `os.name`, path handling via `pathlib`, and console encoding).

## Before you submit

1. Run the syntax check and the end-to-end smoke test:

   ```bash
   python -m py_compile ai_metadata_cleaner.py
   python tests/ci_smoke_test.py
   ```

   The smoke test builds a sample video with FFmpeg, injects a fake C2PA `uuid` box, checks that it is detected, FAST-cleans it and verifies the output re-scans `CLEAN` with identical duration.

2. If you changed detection logic, also test on a real file produced by an actual AI tool if you can — report what you found in your PR.

3. Keep the console output plain and readable (the interactive mode runs in `cmd.exe`).

## Good first issues

- AVIF / HEIC image support
- More AI tool names for tag detection (`AI_WORDS` in the source)
- Translations of the interactive menu
- Better DEEP-mode presets per platform

Open a GitHub issue first for larger changes so we can agree on the approach.
