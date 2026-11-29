import math
import os
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse

from flask import Flask, after_this_request, jsonify, request, send_file, send_from_directory

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB
MAX_LEN = 600
ALLOWED = {
    "youtube.com", "youtu.be", "instagram.com", "tiktok.com", "x.com",
    "twitter.com", "facebook.com", "fb.watch", "reddit.com", "twitch.tv",
    "vimeo.com", "dailymotion.com",
}


def secs(value):
    parts = str(value).strip().split(":")
    if not parts or len(parts) > 3 or any(not p.strip() for p in parts):
        raise ValueError("Use seconds, MM:SS, or HH:MM:SS")
    try:
        nums = [float(p) for p in parts]
    except (TypeError, ValueError):
        raise ValueError("Times must contain numbers, e.g. 1:23 or 83")
    if any(not math.isfinite(n) or n < 0 for n in nums):
        raise ValueError("Times must be finite, non-negative numbers")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def get_times():
    data = request.form if request.form else (request.get_json(silent=True) or {})
    s, e = secs(data.get("start", 0)), secs(data.get("end", 0))
    if e <= s:
        raise ValueError("End must be after start")
    if e - s > MAX_LEN:
        raise ValueError("Clip can be at most 10 minutes")
    return s, e, data


def valid_video_url(value):
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        return (
            parsed.scheme in ("http", "https")
            and not parsed.username and not parsed.password
            and any(host == domain or host.endswith("." + domain) for domain in ALLOWED)
        )
    except ValueError:
        return False


def send_and_clean(path, tmp, name):
    response = send_file(path, mimetype="video/mp4", as_attachment=True, download_name=name)
    response.call_on_close(lambda: shutil.rmtree(tmp, ignore_errors=True))
    return response


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="File is too large. Maximum upload size is 500 MB."), 413


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.post("/api/clip")
def clip_link():
    try:
        s, e, data = get_times()
    except (ValueError, TypeError) as err:
        return jsonify(error=str(err)), 400

    url = str(data.get("url", "")).strip()
    if not valid_video_url(url):
        return jsonify(error="Unsupported or invalid link. Use a supported public video URL."), 400

    quality = str(data.get("quality", "1080")).strip()
    if quality not in {"720", "1080", "best"}:
        return jsonify(error="Choose 720p, 1080p, or best available."), 400

    height = "" if quality == "best" else f"[height<={quality}]"
    fmt = f"bv*{height}+ba/b{height}/b"
    tmp = tempfile.mkdtemp(prefix="freeclip-")
    cmd = [
        "yt-dlp", "--no-playlist", "--no-warnings", "-f", fmt,
        "--download-sections", f"*{s}-{e}", "--force-keyframes-at-cuts",
        "--merge-output-format", "mp4", "-o", os.path.join(tmp, "clip.%(ext)s"),
        "--", url,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error="Timed out. Try a shorter clip or lower quality."), 504
    except FileNotFoundError:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error="Server setup error: yt-dlp or ffmpeg is missing."), 500

    output = os.path.join(tmp, "clip.mp4")
    if result.returncode != 0 or not os.path.isfile(output) or os.path.getsize(output) == 0:
        shutil.rmtree(tmp, ignore_errors=True)
        log = (result.stderr or result.stdout or "Download failed").strip()
        if "Sign in to confirm you're not a bot" in log or "LOGIN_REQUIRED" in log:
            return jsonify(
                error=(
                    "YouTube refused this request from the hosting server. "
                    "This is a YouTube-side access restriction, not a FreeClip form error. "
                    "Try again later, or use Upload file to clip a video you own or are "
                    "authorized to edit. FreeClip cannot guarantee YouTube link downloads."
                )
            ), 503
        lines = log.splitlines()
        message = lines[-1][:240] if lines else "Download failed"
        return jsonify(error=message), 502
    return send_and_clean(output, tmp, "clip.mp4")


@app.post("/api/clip-file")
def clip_file():
    try:
        s, e, _ = get_times()
    except (ValueError, TypeError) as err:
        return jsonify(error=str(err)), 400

    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify(error="Choose a video file first."), 400

    tmp = tempfile.mkdtemp(prefix="freeclip-")
    source = os.path.join(tmp, "input")
    output = os.path.join(tmp, "clip.mp4")
    uploaded.save(source)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", str(s), "-i", source, "-t", str(e - s),
        "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264",
        "-preset", "veryfast", "-crf", "18", "-c:a", "aac",
        "-movflags", "+faststart", output,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error="Timed out while processing the file."), 504
    except FileNotFoundError:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error="Server setup error: ffmpeg is missing."), 500

    if result.returncode != 0 or not os.path.isfile(output) or os.path.getsize(output) == 0:
        shutil.rmtree(tmp, ignore_errors=True)
        message = (result.stderr or "Could not cut this file").strip().splitlines()
        return jsonify(error=message[-1][:240]), 422
    return send_and_clean(output, tmp, "clip.mp4")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 7860)))
