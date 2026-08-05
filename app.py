"""
YouTube downloader web app.

Downloads are done by pulling the best available video-only and audio-only
streams from YouTube and remuxing (stream-copying) them together with
ffmpeg. Stream copy means ffmpeg never re-encodes the media, so the
downloaded file has the exact same video/audio quality as the source
stream - no re-compression, no quality loss.
"""
import os
import re
import threading
import uuid

import yt_dlp
from flask import Flask, jsonify, request, send_file, render_template, abort

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

app = Flask(__name__)

# In-memory job registry: job_id -> job state dict.
# Fine for a single-user/local app; not meant for multi-process deployment.
jobs = {}
jobs_lock = threading.Lock()


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "_", name)
    return name.strip()[:150] or "video"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/info", methods=["POST"])
def api_info():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Please provide a YouTube URL."}), 400

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:  # noqa: BLE001 - surface yt-dlp errors to the UI
        return jsonify({"error": f"Could not read video info: {exc}"}), 400

    video_formats = {}
    audio_best = None
    for f in info.get("formats", []):
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        height = f.get("height")

        if vcodec and vcodec != "none" and height:
            # Keep the best (highest bitrate) format we've seen per resolution.
            existing = video_formats.get(height)
            tbr = f.get("tbr") or 0
            if existing is None or tbr > existing["_tbr"]:
                video_formats[height] = {
                    "format_id": f["format_id"],
                    "height": height,
                    "fps": f.get("fps"),
                    "ext": f.get("ext"),
                    "vcodec": vcodec,
                    "has_audio": bool(acodec and acodec != "none"),
                    "filesize": f.get("filesize") or f.get("filesize_approx"),
                    "note": f.get("format_note") or "",
                    "_tbr": tbr,
                }

        if vcodec == "none" and acodec and acodec != "none":
            abr = f.get("abr") or 0
            if audio_best is None or abr > audio_best.get("abr", 0):
                audio_best = {
                    "format_id": f["format_id"],
                    "ext": f.get("ext"),
                    "acodec": acodec,
                    "abr": abr,
                    "filesize": f.get("filesize") or f.get("filesize_approx"),
                }

    formats = sorted(video_formats.values(), key=lambda x: x["height"], reverse=True)
    for fmt in formats:
        fmt.pop("_tbr", None)

    return jsonify(
        {
            "id": info.get("id"),
            "title": info.get("title"),
            "thumbnail": info.get("thumbnail"),
            "duration": info.get("duration"),
            "uploader": info.get("uploader"),
            "formats": formats,
            "audio_best": audio_best,
        }
    )


@app.route("/api/download", methods=["POST"])
def api_download():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    format_id = (data.get("format_id") or "").strip()
    mode = data.get("mode", "video")  # "video" or "audio"

    if not url:
        return jsonify({"error": "Please provide a YouTube URL."}), 400

    job_id = uuid.uuid4().hex
    with jobs_lock:
        jobs[job_id] = {
            "status": "starting",
            "percent": 0.0,
            "filename": None,
            "error": None,
        }

    thread = threading.Thread(
        target=_run_download, args=(job_id, url, format_id, mode), daemon=True
    )
    thread.start()

    return jsonify({"job_id": job_id})


def _run_download(job_id, url, format_id, mode):
    def progress_hook(d):
        with jobs_lock:
            job = jobs[job_id]
            if d["status"] == "downloading":
                job["status"] = "downloading"
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                downloaded = d.get("downloaded_bytes") or 0
                if total:
                    job["percent"] = round(downloaded / total * 100, 1)
            elif d["status"] == "finished":
                job["status"] = "merging"
                job["percent"] = 100.0

    if mode == "audio":
        # Grab the best original audio track as-is (no re-encoding to mp3/etc).
        fmt = format_id or "bestaudio/best"
    else:
        # Best video quality + best audio, stream-copied together.
        # If a specific format_id was chosen, pair it with the best audio
        # track; yt-dlp falls back to a combined "best" stream if that fails.
        fmt = f"{format_id}+bestaudio/best" if format_id else "bestvideo+bestaudio/best"

    ydl_opts = {
        "format": fmt,
        "outtmpl": os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [progress_hook],
        "merge_output_format": None if mode == "audio" else "mkv",
        # merge_output_format=mkv: mkv container accepts any codec combo
        # (vp9/av1/opus/aac/...) without forcing a re-encode, so the merge
        # step is always a lossless stream copy.
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            final_path = ydl.prepare_filename(info)
            if mode != "audio":
                base, _ = os.path.splitext(final_path)
                candidate = base + ".mkv"
                if os.path.exists(candidate):
                    final_path = candidate

        title = sanitize_filename(info.get("title") or job_id)
        ext = os.path.splitext(final_path)[1]
        display_name = f"{title}{ext}"

        with jobs_lock:
            job = jobs[job_id]
            job["status"] = "done"
            job["percent"] = 100.0
            job["filename"] = os.path.basename(final_path)
            job["display_name"] = display_name
    except Exception as exc:  # noqa: BLE001 - surface yt-dlp errors to the UI
        with jobs_lock:
            job = jobs[job_id]
            job["status"] = "error"
            job["error"] = str(exc)


@app.route("/api/progress/<job_id>")
def api_progress(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "Unknown job id."}), 404
        return jsonify(job)


@app.route("/api/file/<job_id>")
def api_file(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job.get("status") != "done":
            abort(404)
        filename = job["filename"]
        display_name = job.get("display_name", filename)

    path = os.path.join(DOWNLOAD_DIR, filename)
    if not os.path.exists(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name=display_name)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
