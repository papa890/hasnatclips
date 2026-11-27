#!/usr/bin/env python3
"""
Hasnat Gujjar — Downloader version
====================================
A small web server that ACTUALLY downloads a YouTube video and gives
back finished 9:16 clip files to download. Not a cut pack — real .mp4s.

How it works
------------
1. You paste a YouTube link in the browser.
2. The server downloads the video with yt-dlp, using the
   android/ios player clients. This matters: the default web
   client is bot-blocked (HTTP 429 / "Sign in to confirm you're
   not a bot") from datacentre IPs, but the android/ios clients
   download fine. Tested 2026-11-26 in this VM.
3. It runs hasnat_gujjar_clipper.py on the downloaded video:
   audio RMS peak analysis, clips rated 0-100, exported 9:16.
4. The finished clips appear on the job page as <video> previews
   with a Download button for each .mp4, plus clips.json.

Run it
-------
    pip install -r requirements.txt      # yt-dlp (ffmpeg + node needed)
    python3 downloader.py                # opens http://localhost:8000
    # or:  python3 downloader.py --port 8080

Needs on the machine that runs it:
- Python 3.10+, ffmpeg + ffprobe on PATH
- yt-dlp (pip install yt-dlp)
- node (for yt-dlp's JS runtime; without it some formats are missing)

Honest limits
-------------
- YouTube may still block SOME videos: age-restricted, private,
  members-only, or videos YouTube flags for that IP will fail.
  When that happens the job page shows yt-dlp's exact error,
  and the server retries once at 360p (format 18).
- A long podcast takes a while: download + clip export is roughly
  real-time or a bit slower. A 10-minute video at 720p is ~25-30 MB
  to download and ~20 MB of clips.
- This server is for Sab's own private use on his own machine.
  It has no login. Do not expose it to the internet.
- Copyright: only clip videos you have the right to use.
"""

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent
CLIPPER = BASE_DIR / "hasnat_gujjar_clipper.py"
JOBS_DIR = BASE_DIR / "jobs"
LOCK = threading.Lock()  # one job at a time

FORMATS = [
    # Try best 720p first, then fall back to 360p progressive (format 18).
    "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
    "18/best[height<=360]",
]


def run(cmd, cwd, log):
    """Run a command, appending its output to the job log. Returns exit code."""
    log.write(f"\n$ {' '.join(cmd)}\n")
    log.flush()
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True,
    )
    for line in proc.stdout:
        log.write(line)
        log.flush()
    proc.wait()
    return proc.returncode


def download_video(url, job_dir, log):
    """Download with yt-dlp. Returns the downloaded file path or None."""
    for fmt in FORMATS:
        code = run([
            sys.executable, "-m", "yt_dlp",
            "--js-runtimes", "node",
            "--extractor-args", "youtube:player_client=android,ios",
            "-f", fmt,
            "--merge-output-format", "mp4",
            "-o", "source.%(ext)s",
            "--no-playlist",
            url,
        ], job_dir, log)
        files = sorted(job_dir.glob("source.*"))
        files = [f for f in files if f.suffix.lower() in (".mp4", ".webm", ".mkv")]
        if code == 0 and files:
            for f in files:
                if f.suffix.lower() == ".mp4":
                    return f
            return files[0]
        log.write(f"Download with format '{fmt}' failed (exit {code}); "
                  "trying the next format.\n")
    return None


def run_job(job_id, url, clip_length, num_clips, quality, language, transcribe):
    job_dir = JOBS_DIR / job_id
    status_path = job_dir / "status.json"
    log_path = job_dir / "log.txt"

    def set_status(state, **extra):
        data = {"job_id": job_id, "state": state, **extra}
        status_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    with LOCK:
        set_status("downloading", url=url)
        with open(log_path, "w", encoding="utf-8") as log:
            log.write(f"Hasnat Gujjar downloader — job {job_id}\nURL: {url}\n")
            video = download_video(url, job_dir, log)
            if video is None:
                set_status("failed",
                           error="YouTube download failed. See log.txt — "
                                 "usually a bot check, age restriction, or "
                                 "private/members-only video.")
                return
            set_status("clipping", video=str(video.name))
            cmd = [sys.executable, str(CLIPPER),
                   "--file", str(video),
                   "--language", language,
                   "--clip-length", str(clip_length),
                   "--num-clips", str(num_clips),
                   "--quality", quality,
                   "--out", str(job_dir / "output")]
            if transcribe:
                cmd.append("--transcribe")
            code = run(cmd, job_dir, log)
            report = job_dir / "output" / "clips.json"
            if code != 0 or not report.exists():
                set_status("failed",
                           error="Clipping failed. See log.txt for details.")
                return
            clips = json.loads(report.read_text(encoding="utf-8"))["clips"]
            set_status("done", clips=clips, report="output/clips.json")


INDEX_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hasnat Gujjar — Downloader</title>
<style>
body{font-family:system-ui,Arial,sans-serif;max-width:640px;margin:0 auto;padding:20px;background:#111;color:#eee}
h1{font-size:28px} input,select{width:100%;padding:12px;margin:6px 0;font-size:16px;border-radius:8px;border:1px solid #555;background:#222;color:#eee}
button{width:100%;padding:14px;font-size:18px;font-weight:bold;background:#1a73e8;color:#fff;border:0;border-radius:10px;margin-top:10px}
label{font-weight:bold} .row{display:flex;gap:10px} .row>div{flex:1}
small{color:#aaa}
</style></head><body>
<h1>Hasnat Gujjar</h1>
<p>Download a YouTube video and get finished 9:16 clips back.</p>
<form method="post" action="/clip">
<label>Video link</label>
<input name="url" placeholder="https://www.youtube.com/watch?v=..." required>
<div class="row">
<div><label>Language</label>
<select name="language"><option value="auto">Auto</option><option value="hi">Hindi</option><option value="ur">Urdu</option><option value="en">English</option></select></div>
<div><label>Clip length (sec)</label><input name="clip_length" value="45" type="number" min="10" max="90"></div>
</div>
<div class="row">
<div><label>How many clips</label><input name="num_clips" value="5" type="number" min="1" max="10"></div>
<div><label>Quality</label>
<select name="quality"><option value="1080">1080x1920</option><option value="720" selected>720x1280</option><option value="540">540x960</option></select></div>
</div>
<label><input type="checkbox" name="transcribe" style="width:auto"> Transcribe captions (needs Whisper, slow)</label>
<button type="submit">Download &amp; Make Clips</button>
</form>
<p><small>Private tool. Some YouTube videos may be blocked by YouTube
(age-restricted, private, or bot checks) — the job page will show the exact error.</small></p>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # keep the terminal quiet

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self._send(200, INDEX_HTML)
        parts = [unquote(p) for p in parsed.path.strip("/").split("/")]
        # /job/<id>  |  /job/<id>/status  |  /job/<id>/output/clips/<file>
        if len(parts) >= 2 and parts[0] == "job":
            job_dir = JOBS_DIR / parts[1]
            if not job_dir.is_dir():
                return self._send(404, "Job not found.")
            if len(parts) == 3 and parts[2] == "status":
                sp = job_dir / "status.json"
                return self._send(200, sp.read_text(encoding="utf-8")
                                  if sp.exists() else '{"state":"starting"}',
                                  "application/json")
            if len(parts) == 3 and parts[2] == "log":
                lp = job_dir / "log.txt"
                return self._send(200, lp.read_text(encoding="utf-8")
                                  if lp.exists() else "No log yet.",
                                  "text/plain; charset=utf-8")
            if len(parts) >= 4 and parts[2] == "output":
                rel = Path(*parts[3:])
                # stay inside the job folder
                target = (job_dir / "output" / rel).resolve()
                if not str(target).startswith(str((job_dir / "output").resolve())):
                    return self._send(403, "Forbidden.")
                if not target.is_file():
                    return self._send(404, "File not found.")
                data = target.read_bytes()
                ctype = "video/mp4" if target.suffix == ".mp4" else \
                    "application/json" if target.suffix == ".json" else \
                    "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{target.name}"')
                self.end_headers()
                self.wfile.write(data)
                return
            return self._send(200, self.job_page(parts[1]))
        return self._send(404, "Not found.")

    def job_page(self, job_id):
        return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hasnat Gujjar — Job {html.escape(job_id)}</title>
<style>body{{font-family:system-ui,Arial,sans-serif;max-width:640px;margin:0 auto;padding:20px;background:#111;color:#eee}}
video{{width:200px;border-radius:12px}} .clip{{background:#222;border-radius:12px;padding:12px;margin:12px 0}}
a.btn{{display:inline-block;background:#1a73e8;color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:bold}}
</style></head><body>
<h1>Hasnat Gujjar — your clips</h1>
<p id="status">Working… this can take a few minutes for a long video.</p>
<div id="clips"></div>
<p><a href="/job/{html.escape(job_id)}/log">View log</a> · <a href="/">New video</a></p>
<script>
const id = "{html.escape(job_id)}";
async function tick(){{
  const r = await fetch(`/job/${{id}}/status`); const s = await r.json();
  const el = document.getElementById('status');
  if (s.state === 'done') {{
    el.textContent = 'Done! ' + s.clips.length + ' clips — tap Download on each one.';
    document.getElementById('clips').innerHTML = s.clips.map(c => `
      <div class="clip"><b>#${{c.rank}} — ${{c.start}} to ${{c.end}}</b> · score ${{c.score}}/100<br>
      <video src="/job/${{id}}/output/clips/${{c.file.split('/').pop()}}" controls preload="metadata"></video><br>
      ${{c.caption ? '<p>' + c.caption + '</p>' : ''}}
      <p>${{c.hashtags || ''}}</p>
      <a class="btn" href="/job/${{id}}/output/clips/${{c.file.split('/').pop()}}" download>Download clip</a></div>`).join('');
  }} else if (s.state === 'failed') {{
    el.textContent = 'Failed: ' + (s.error || 'see log');
  }} else {{
    el.textContent = 'Status: ' + s.state + '…';
    setTimeout(tick, 3000);
  }}
}}
tick();
</script></body></html>"""

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/clip":
            return self._send(404, "Not found.")
        length = int(self.headers.get("Content-Length") or 0)
        fields = parse_qs(self.rfile.read(length).decode("utf-8"))
        url = fields.get("url", [""])[0].strip()
        if not url:
            return self._send(400, "No video link given.")
        try:
            clip_length = max(10, min(90, int(fields.get("clip_length", ["45"])[0])))
            num_clips = max(1, min(10, int(fields.get("num_clips", ["5"])[0])))
        except ValueError:
            return self._send(400, "Clip length / number of clips must be numbers.")
        quality = fields.get("quality", ["720"])[0]
        if quality not in ("1080", "720", "540"):
            quality = "720"
        language = fields.get("language", ["auto"])[0]
        if language not in ("auto", "hi", "ur", "en"):
            language = "auto"
        transcribe = "transcribe" in fields

        if not CLIPPER.exists():
            return self._send(500, "Clipper script not found next to downloader.py.")
        if shutil.which("ffmpeg") is None and shutil.which("yt-dlp") is None:
            pass  # yt-dlp is run as a Python module; ffmpeg is checked by the clipper

        job_id = uuid.uuid4().hex[:8]
        (JOBS_DIR / job_id).mkdir(parents=True, exist_ok=True)
        threading.Thread(
            target=run_job,
            args=(job_id, url, clip_length, num_clips, quality, language, transcribe),
            daemon=True).start()
        self.send_response(303)
        self.send_header("Location", f"/job/{job_id}")
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description="Hasnat Gujjar downloader server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    if shutil.which("ffmpeg") is None:
        print("WARNING: ffmpeg not found on PATH — downloads will fail at the clip step.")
    if shutil.which("node") is None:
        print("WARNING: node not found — yt-dlp may miss some formats.")
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Hasnat Gujjar downloader running at http://{args.host}:{args.port}")
    print("Paste a YouTube link there. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
