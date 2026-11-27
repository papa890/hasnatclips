# Hasnat Gujjar — Downloader version

This one **actually downloads the YouTube video and gives you a finished
clip file to download** — a real .mp4 in 9:16, not just timestamps and
an ffmpeg command.

## How it works

1. You paste a YouTube link in the browser.
2. The server downloads the video with yt-dlp, using the **android/ios
   player clients**. This is the key fix: the default web client gets
   blocked by YouTube with HTTP 429 / "Sign in to confirm you're not
   a bot" from datacentre IPs, but the android/ios clients download
   fine (tested 2026-11-26 — see TEST_EVIDENCE.md).
3. It runs `hasnat_gujjar_clipper.py` on the downloaded video:
   audio RMS peak analysis, clips rated 0–100, exported 9:16.
4. The job page shows each finished clip with a video preview and
   a **Download clip** button, plus `clips.json`.

## Run it on a PC (easiest)

```bash
pip install -r requirements.txt
python3 downloader.py
```

Then open http://localhost:8000 in your browser, paste a YouTube link,
choose clip length / number / quality / language, and click
**Download & Make Clips**.

You also need: `ffmpeg` + `ffprobe` on PATH, and `node`
(for yt-dlp's JS runtime).

Or run the clipper directly, without the server:

```bash
python3 hasnat_gujjar_clipper.py --url "https://www.youtube.com/watch?v=..." --language ur --clip-length 45 --num-clips 5
```

Note: the clipper script itself does not yet pass the android/ios
client flags to yt-dlp — if a download fails with a bot check, use
the downloader server (which does), or add
`--extractor-args youtube:player_client=android,ios` to your yt-dlp
command. That fix should be copied into the clipper script too.

## Run it on Android (Termux — the way that actually works on a phone)

A phone cannot run the Python clipper inside a WebView APK, and the
ARM yt-dlp binary is glibc-linked so it cannot run on Android either.
Termux gives the phone a real Linux + Python, and it works because
the phone's IP is not a datacentre IP:

```bash
# In Termux (from F-Droid, not the Play Store version):
pkg update && pkg install -y python ffmpeg nodejs
pip install yt-dlp
# Copy the hasnat-gujjar-downloader folder to the phone, then:
cd hasnat-gujjar-downloader
python downloader.py --port 8000
# Open http://localhost:8000 in Chrome on the same phone
```

Or, in Termux, one video straight to clips with no server:

```bash
python -m yt_dlp --js-runtimes node \
  --extractor-args "youtube:player_client=android,ios" \
  -f "bestvideo[height<=720]+bestaudio/best[height<=720]/best" \
  --merge-output-format mp4 -o "video.%(ext)s" "YOUTUBE_LINK"
python hasnat_gujjar_clipper.py --file video.mp4 --language ur --clip-length 45 --num-clips 5
```

## Files in this folder

- `downloader.py` — the web server (Python stdlib only, no Flask)
- `hasnat_gujjar_clipper.py` — exact copy of the real clipper
  (SHA-256 `166a64a26f6f7b737ca39fd4a56f78c75425081c9c287442e2850d4c6cf4d4b2`,
  byte-identical to the original)
- `requirements.txt` — yt-dlp
- `sample_clip_720x1280_30s.mp4` — a finished 9:16 clip made by the
  pipeline from a real YouTube download (Big Buck Bunny, 04:15–04:45)
- `sample_clips.json` — its report
- `jobs/64281244/` — the verified HTTP test job (see TEST_EVIDENCE.md)
- `TEST_EVIDENCE.md` — exact test results

## Honest limits

- YouTube may still block SOME videos: age-restricted, private,
  members-only, or videos YouTube flags for that IP. When that
  happens the job page shows yt-dlp's exact error, and the server
  retries once at 360p (format 18).
- A long podcast takes a while: download + clip export is roughly
  real-time or a bit slower.
- This server is for Sab's own private use on his own machine.
  It has no login — do not expose it to the internet.
- Only clip videos you have the right to use.
- The old web app and the WebView APK cannot do this: a browser /
  WebView cannot download YouTube videos (YouTube blocks it), so
  they can only give cut times. A download has to happen on a
  server or in Termux/Python, which is what this version does.
