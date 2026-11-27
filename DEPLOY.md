# Hasnat Gujjar — direct website link (no Muse app needed)

This folder is the REAL cutter, ready to deploy. It is the same server
already verified in the VM: paste a YouTube link, it downloads the video
with yt-dlp (android/ios player clients), finds peak moments from audio,
cuts real 9:16 MP4 clips with ffmpeg, and each clip has a Download button.

Verified 2026-11-28 in this VM, just now:
- "Me at the zoo" (jNQXAC9IVRw, 19s) → job done in under 20 seconds
- 1 clip, 00:00–00:10, score 73.2/100
- Downloaded back over HTTP: 1.3 MB, h264, 540x960, 10.0s, real MP4

## Files in this folder
- `downloader.py` — the web server (stdlib only, port 8000 by default)
- `hasnat_gujjar_clipper.py` — the real clipper
- `requirements.txt` — yt-dlp + imageio-ffmpeg (ffmpeg is pip-bundled)
- `Dockerfile` — python:3.12-slim + system ffmpeg + nodejs
- `render.yaml` — Render Blueprint, free web service, name `hasnatsclip`
- `Procfile` — for hosts that use a Procfile

## Option A — Render (recommended, free, best fit)
Render free web services run a long-lived Python server, no credit card
needed for the free plan. You need a Render account (free, email or GitHub)
— I do not have one and cannot create one in your name.

1. Put this folder in a GitHub repo (or use Render's "deploy from a
   public repo" / Blueprint flow with this folder at the repo root).
2. In Render: New > Web Service > pick the repo > Render detects the
   Dockerfile > plan: Free > Create.
3. Render gives you a direct link like:
   https://hasnatsclip.onrender.com
   (the exact name depends on what is free — if `hasnatsclip` is taken,
   Render will suggest another name).
4. Open that link in Chrome — no Muse app needed. Paste a link, wait,
   download the MP4 clips.
5. Free-plan notes: the service sleeps after ~15 minutes with no traffic,
   so the first visit after a pause takes about 30–60 seconds to wake up.
   YouTube bot-checks from datacentre IPs are intermittent — the server
   retries once at 360p and otherwise shows yt-dlp's exact error.

## Option B — Replit (via Muse, needs your sign-in)
Replit can run this long-lived Python server and publish it at a direct
URL like https://hasnat-gujjar.<yourname>.replit.app.
To connect Replit to Muse, open the Replit connect link and sign in with
your own Replit account (free). I cannot sign in for you.
Once connected, Muse can create the app from this folder and publish it.

## Why NOT Vercel / Netlify for this
- Vercel: serverless functions time out (60s on the free plan). A clip
  job takes minutes. Vercel is wrong for this server.
- Netlify: static hosting only. That is why https://hasnatclips.netlify.app
  can only give peak lists / artwork WebMs — it cannot run yt-dlp or ffmpeg.
- Fly.io: needs a credit card on file, even for the free tier.
- Railway: needs a GitHub account and its free trial credit runs out.

## Honest limits
- Some YouTube videos will still fail: age-restricted, private,
  members-only, or ones YouTube flags for that datacentre IP.
- Long podcasts take a while: download + cutting is roughly real-time.
- This server has no login. Do not expose it to the internet as-is if
  you do not want strangers using it — put it behind a password, or
  keep the link private, until you add auth.
- Only clip videos you have the right to use.
