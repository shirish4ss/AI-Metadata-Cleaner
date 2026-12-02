==========================================================
 AI METADATA CLEANER  -  remove the "AI info" tag
 free - unlimited - runs 100% on YOUR computer
==========================================================


WHY DO PLATFORMS SHOW THE "AI" TAG?
-----------------------------------
AI tools (Sora, Veo, Firefly, Midjourney, DALL-E, Kling, Runway,
Stable Diffusion ...) write an invisible "certificate" inside the
file - a standard called C2PA / Content Credentials - plus extra
metadata (XMP, EXIF, tool names, creation time).

Instagram, Facebook, YouTube, Pinterest and TikTok read this hidden
data at upload time and attach the "AI info" / "Made with AI" label.

This tool re-writes your files without that hidden data. It does
exactly what the paid websites do - but locally, free, unlimited,
and with no size limits.


ONE-TIME SETUP (about 5 minutes)
--------------------------------
STEP 1 - PYTHON
   Download from:  https://www.python.org/downloads/
   IMPORTANT: on the very first install screen, TICK the box
   "Add python.exe to PATH".

STEP 2 - FFMPEG (needed for videos)
   Pick whichever is easier for you:

   Easy way:  press Start, type "cmd", press Enter, then run:
                  winget install --id Gyan.FFmpeg
              When it finishes, close and reopen this tool.

   Manual way (no admin needed):
              1. Go to  https://www.gyan.dev/ffmpeg/builds/
              2. Download "ffmpeg-release-essentials.zip"
              3. Open the zip, go inside the "bin" folder
              4. Copy ffmpeg.exe AND ffprobe.exe
              5. Paste them into THIS folder, next to
                 ai_metadata_cleaner.py (you can also put them
                 in a subfolder called "bin")
              Done - no PATH editing needed.

STEP 3 - PILLLOW (image library)
   Automatic. The first time you run START_WINDOWS.bat it installs
   itself (needs internet one time). Everything after that is
   fully offline.


HOW TO USE
----------
Double-click START_WINDOWS.BAT and choose:

 [1] FAST clean   Put your files into the "input" folder first.
                   Takes seconds. Video is NOT re-encoded, so the
                   quality is 100% identical (frames are bit-for-bit
                   the same). Removes C2PA boxes, uuid boxes, XMP,
                   EXIF, all tags, and the SEI data units (encoder
                   fingerprints) inside the video stream.

 [2] DEEP clean   Full re-encode (H.264 CRF 17 - visually
                   identical, a bit larger sometimes). Also removes
                   data hidden INSIDE the video stream. The final
                   file contains no encoder fingerprints at all (no
                   Lavc / x264 strings, no SEI). Use this when a
                   platform still tags the FAST output.
                   Output is always .mp4 (best format for uploads).

 [3] Web page     Opens a drag & drop page in your browser.
                   Same cleaning, nicer interface, live progress.

 [4] Watch mode   Leave the window open. Anything you copy into
                   the "input" folder is cleaned automatically.

 [5] Check a file  Shows exactly what is hidden inside a file,
                   without changing it.

Cleaned files appear in the "output" folder under their ORIGINAL
name ("myvideo.mp4" stays "myvideo.mp4"). Nothing about the file
looks processed - platforms read the upload file name as text
(YouTube even uses it as the default video title).

TIP: you can also drag files directly onto START_WINDOWS.BAT.

TIP: try FAST first. If a platform STILL tags the cleaned file,
run that same file through DEEP clean before giving up.


FAST or DEEP? (why paid sites only "sometimes work")
----------------------------------------------------
Two different things trigger the "AI" label:

  a) hidden data inside the file (C2PA, XMP, tags)
     -> this tool removes it. FAST covers the normal cases,
        DEEP covers everything.

  b) things OUTSIDE the file:
     - invisible watermarks burned into the pixels/audio itself,
       for example Google SynthID. Every Veo / Imagen / Flow /
       Dream Screen export carries it, YouTube reads it directly,
       and it is built to survive re-encoding.
     - the platform's OWN AI models. Meta runs classifiers on
       realistic-looking content (synthetic people, voices) and
       labels it even when the file contains zero metadata.

No metadata tool in the world can switch (b) off - that is why
even the paid cleaners only "sometimes work". If a cleaned file
scans CLEAN in option [5] but still gets tagged, the platform is
judging the CONTENT itself, not the file - there is nothing left
inside the file to remove.


STILL TAGGED AFTER CLEANING? (checklist, in this order)
-------------------------------------------------------
1. Your own disclosure answers. YouTube Studio asks "does this
   video contain altered/synthetic content?" - if that was ever
   answered YES, the label stays. Change it in YouTube Studio ->
   Content -> your video -> Altered content. Instagram also
   remembers an AI disclosure you accepted while posting.
2. The file NAME, title, description, tags and hashtags. YouTube
   uses the file name as the default title and scans your text.
   Do not upload "myvideo_clean.mp4". Do not write #ai #sora
   in the caption of a video you want unlabeled.
3. Invisible watermarks inside the pixels (SynthID) and the
   platform's own AI models - see "FAST or DEEP?" above. Nothing
   is left inside the file to remove at that point.
4. If the same video was posted before (by you or anyone), the
   platform can re-label it by content fingerprint matching.


GOOD TO KNOW
------------
* Nothing leaves your computer. No internet, no accounts, no
  uploads, no file size limits.
* Videos you ALREADY posted cannot be cleaned afterwards -
  clean first, then upload.
* Phone photos also lose their GPS location - a nice privacy bonus.
* Supported formats:
    video: mp4 mov m4v mkv webm avi 3gp
    image: jpg png webp gif bmp tiff
    audio: mp3 m4a wav aac flac ogg
* FAST keeps the original file untouched in "input" and writes a
  new cleaned copy to "output" - nothing is destroyed.
* Platforms can also re-check files at ANY time after upload, and
  if a platform's rules ask YOU to declare AI content yourself,
  that rule is yours to follow - this tool only handles the
  technical data inside the file.

PROBLEMS?
---------
 "Python was not found"  ->  reinstall Python and TICK "Add to
                             PATH" on the first screen, then reopen.
 "FFmpeg not found"      ->  see setup STEP 2 above, or put
                             ffmpeg.exe + ffprobe.exe next to this
                             script.
 DEEP is slow            ->  normal, it re-encodes. FAST is instant.
 Mac or Linux            ->  run in a terminal:
                             python3 ai_metadata_cleaner.py
