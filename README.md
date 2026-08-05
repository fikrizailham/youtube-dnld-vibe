# YouTube Downloader (Lossless)

A small local web app for downloading YouTube videos at their original
quality. It fetches the highest-bitrate video and audio streams YouTube
serves and combines them with **ffmpeg stream copy** (`-c copy`), which
never re-encodes the media — the output has exactly the same video/audio
data as the source, just packaged into one file. No quality is lost in
the process.

## How it avoids quality loss

- YouTube serves high resolutions (1080p and above) as separate
  video-only and audio-only streams. This app downloads both at their
  best available bitrate.
- The two streams are merged into a single `.mkv` file using ffmpeg's
  stream copy mode, which repackages the streams without decoding or
  re-encoding them. MKV is used as the container because it can hold
  any codec YouTube provides (VP9, AV1, Opus, AAC, ...) without forcing
  a lossy conversion, unlike MP4 which can require re-encoding for some
  codec combinations.
- "Audio Only" downloads grab the original audio track as-is (e.g.
  Opus/M4A) with no conversion to MP3 or any other lossy format.

## Requirements

- Python 3.9+
- [ffmpeg](https://ffmpeg.org/download.html) installed and available on
  your `PATH` (used by yt-dlp to merge video/audio streams)

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python app.py
```

Then open http://localhost:5000 in your browser, paste a YouTube video
URL, pick a quality, and download.

## Notes

- This app is for personal use with content you have the right to
  download. Respect YouTube's Terms of Service and applicable
  copyright law.
- Downloaded files are temporarily stored in `downloads/` and served to
  your browser; clean that folder out periodically if disk space
  matters.
