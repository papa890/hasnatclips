#!/usr/bin/env python3
"""
Hasnat Gujjar — Private Podcast Clipper
=======================================
Turn a long podcast / talk video into short vertical clips for
TikTok and YouTube Shorts.

What it does
------------
1. Takes a video link (YouTube, etc.) OR a local video file.
2. Finds the peak moments from the audio — loud, energetic,
   speech-heavy parts, not silence.
3. Rates each clip 0-100 (energy + speech density + variation).
4. Cuts the best clips and exports them in 9:16 vertical
   (1080x1920 by default), keeping the original quality
   as much as possible.
5. Optionally transcribes each clip with Whisper, in Hindi,
   Urdu or English, and writes a caption + hashtags.

This is private software. Nothing is uploaded anywhere.
Everything runs on your own computer.

Requirements (see README.md)
-----------------------------
- Python 3.10+ only.
- NO separate ffmpeg install needed. Just run:
      pip install -r requirements.txt
  That installs yt-dlp and imageio-ffmpeg, which brings
  its own ffmpeg with it. The script uses that ffmpeg
  automatically if ffmpeg is not already on your computer.
- Optional, for transcription: openai-whisper
  (pip install openai-whisper) — heavy, first run downloads a model.

Run it
-------
    python hasnat_gujjar_clipper.py --url "https://www.youtube.com/watch?v=..."
    python hasnat_gujjar_clipper.py --file "my podcast.mp4" --language ur --clip-length 45 --num-clips 5
    python hasnat_gujjar_clipper.py --file video.mp4 --transcribe --language hi

Output goes to ./output/clips/ plus ./output/clips.json
"""

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def run_cmd(cmd, check=True):
    """Run a command and return its stdout as text."""
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(cmd)}\n{result.stderr.strip()}"
        )
    return result.stdout.strip()


def ffmpeg_bin():
    """Find ffmpeg: system install first, then the pip-bundled one."""
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg  # installed via requirements.txt
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def ffprobe_bin():
    """Find ffprobe, or return None (duration is then read via ffmpeg)."""
    return shutil.which("ffprobe")


def need_tool(name):
    if name == "ffmpeg":
        # ffmpeg is allowed to come from imageio-ffmpeg (pip)
        if shutil.which("ffmpeg"):
            return
        try:
            import imageio_ffmpeg  # noqa: F401
            return
        except ImportError:
            print("ERROR: ffmpeg was not found.")
            print("Run this exact command in the VS Code terminal:")
            print("    pip install -r requirements.txt")
            print("Then run the script again. No brew / winget / apt step needed.")
            sys.exit(1)
    if shutil.which(name) is None:
        print(f"ERROR: '{name}' is not installed or not on your PATH.")
        print("Install it first — see README.md.")
        sys.exit(1)


def fmt_time(seconds):
    """123.4 -> 02:03"""
    seconds = int(seconds)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


# ---------------------------------------------------------------------------
# Video input
# ---------------------------------------------------------------------------

def get_duration(video_path):
    probe = ffprobe_bin()
    if probe:
        out = run_cmd([
            probe, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ])
        return float(out)
    # No ffprobe (pip-bundled ffmpeg only): read Duration from ffmpeg -i
    import re
    result = subprocess.run(
        [ffmpeg_bin(), "-i", str(video_path)],
        capture_output=True, text=True,
    )
    text = result.stderr or ""
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    if not m:
        raise RuntimeError("Could not read video duration. Output was:\n" + text)
    h, mnt, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mnt * 60 + sec


def download_video(url, out_dir):
    """Download a video link with yt-dlp. Returns the local file path."""
    need_tool("yt-dlp")
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(out_dir / "source.%(ext)s")
    print(f"Downloading video from link...\n  {url}")
    run_cmd([
        "yt-dlp",
        "-f", "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        "--merge-output-format", "mp4",
        "-o", template,
        "--no-playlist",
        url,
    ])
    files = sorted(out_dir.glob("source.*"))
    if not files:
        raise RuntimeError("Download finished but no video file was found.")
    # Prefer mp4
    for f in files:
        if f.suffix.lower() == ".mp4":
            return f
    return files[0]


def extract_audio_wav(video_path, wav_path):
    """Extract mono 16kHz 16-bit WAV audio for analysis."""
    run_cmd([
        ffmpeg_bin(), "-y", "-v", "error",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(wav_path),
    ])
    return wav_path


# ---------------------------------------------------------------------------
# Peak analysis — no heavy libraries, just the WAV file
# ---------------------------------------------------------------------------

def audio_energy_per_second(wav_path):
    """Return a list of RMS energy values, one per second of audio."""
    with wave.open(str(wav_path), "rb") as w:
        n_channels = w.getnchannels()
        sample_width = w.getsampwidth()
        frame_rate = w.getframerate()
        n_frames = w.getnframes()
        raw = w.readframes(n_frames)

    if sample_width != 2:
        raise RuntimeError("Expected 16-bit WAV audio.")

    total = len(raw) // 2
    samples = struct.unpack(f"<{total}h", raw[: total * 2])

    # Mono-ise if needed
    if n_channels > 1:
        samples = [
            sum(samples[i: i + n_channels]) // n_channels
            for i in range(0, len(samples), n_channels)
        ]

    per_second = []
    per_frame = frame_rate  # 1 second of samples
    for start in range(0, len(samples), per_frame):
        chunk = samples[start: start + per_frame]
        if not chunk:
            break
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        per_second.append(rms)
    return per_second


def smooth(values, window=3):
    if window <= 1 or len(values) < 3:
        return list(values)
    out = []
    half = window // 2
    for i in range(len(values)):
        lo = max(0, i - half)
        hi = min(len(values), i + half + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out


def find_best_clips(energy, clip_length, num_clips, min_gap=5):
    """
    Find the best non-overlapping clips.
    Score 0-100 from: peak energy, average energy in the clip,
    speech density (fraction of seconds above the quiet threshold),
    and variation (a lively clip is better than flat noise).
    """
    if not energy:
        return []

    duration = len(energy)
    clip_length = int(min(clip_length, duration))
    if clip_length < 5:
        raise ValueError("Video is too short to clip.")

    # Quiet threshold: anything above 15% of the max is "speech"
    peak_energy = max(energy)
    quiet = peak_energy * 0.15
    smoothed = smooth(energy, window=5)

    candidates = []
    for start in range(0, duration - clip_length + 1):
        end = start + clip_length
        window = smoothed[start:end]
        avg = sum(window) / len(window)
        peak = max(window)
        speech = sum(1 for v in window if v > quiet) / len(window)
        # Variation: standard deviation, normalised
        mean = avg
        var = math.sqrt(sum((v - mean) ** 2 for v in window) / len(window))
        variation = min(var / (peak_energy or 1), 1.0)

        # Weighted score, 0-100
        score = (
            0.40 * (peak / peak_energy if peak_energy else 0)
            + 0.30 * (avg / peak_energy if peak_energy else 0)
            + 0.20 * speech
            + 0.10 * variation
        ) * 100

        candidates.append({
            "start": start,
            "end": end,
            "score": round(score, 1),
            "peak": round(peak, 1),
            "speech_density": round(speech, 2),
        })

    # Best first, then keep clips that do not overlap (with a gap)
    candidates.sort(key=lambda c: c["score"], reverse=True)
    chosen = []
    for cand in candidates:
        if len(chosen) >= num_clips:
            break
        overlaps = any(
            not (cand["end"] + min_gap <= other["start"]
                 or cand["start"] >= other["end"] + min_gap)
            for other in chosen
        )
        if not overlaps:
            chosen.append(cand)

    chosen.sort(key=lambda c: c["start"])
    # Rank by score, keep start order for the file names
    ranked = sorted(chosen, key=lambda c: c["score"], reverse=True)
    for i, clip in enumerate(ranked, start=1):
        clip["rank"] = i
    return ranked


# ---------------------------------------------------------------------------
# Transcription (optional — only if Whisper is installed)
# ---------------------------------------------------------------------------

def transcribe_clip(video_path, start, duration, language):
    """Transcribe one clip with Whisper. Returns text, or '' if unavailable."""
    try:
        import whisper  # type: ignore
    except ImportError:
        return ""

    tmp_wav = Path("output") / "_tmp_clip.wav"
    try:
        run_cmd([
            ffmpeg_bin(), "-y", "-v", "error",
            "-ss", str(start), "-t", str(duration),
            "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(tmp_wav),
        ])
        model = whisper.load_model("tiny")
        lang = None if language in ("auto", None) else language
        result = model.transcribe(str(tmp_wav), language=lang, fp16=False)
        return (result.get("text") or "").strip()
    except Exception as e:  # noqa: BLE001 — transcription is best-effort
        print(f"  (transcription failed for this clip: {e})")
        return ""
    finally:
        try:
            tmp_wav.unlink(missing_ok=True)
        except OSError:
            pass


def hashtags_for(language, text=""):
    base = {
        "hi": ["#HindiPodcast", "#Shorts", "#ViralShorts"],
        "ur": ["#UrduPodcast", "#Shorts", "#ViralShorts"],
        "en": ["#Podcast", "#Shorts", "#ViralShorts"],
    }
    tags = base.get(language, base["en"])
    return " ".join(tags)


# ---------------------------------------------------------------------------
# 9:16 export with ffmpeg — blurred background, centred video
# ---------------------------------------------------------------------------

QUALITY = {
    "1080": (1080, 1920),
    "720": (720, 1280),
    "540": (540, 960),
}


def export_clip_9x16(video_path, start, duration, out_path, quality="1080"):
    w, h = QUALITY.get(str(quality), (1080, 1920))
    # Blurred full-frame background + the video centred on top,
    # scaled to fit inside the 9:16 frame. Keeps quality, no black bars.
    filt = (
        f"[0:v]split[a][b];"
        f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},gblur=sigma=40[bg];"
        f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]"
    )
    run_cmd([
        ffmpeg_bin(), "-y", "-v", "error",
        "-ss", str(start), "-t", str(duration),
        "-i", str(video_path),
        "-filter_complex", filt,
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-crf", "20", "-preset", "medium",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_path),
    ])
    return out_path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Hasnat Gujjar — private podcast clipper (9:16 for TikTok / Shorts)"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--url", help="Video link, e.g. a YouTube link")
    group.add_argument("--file", help="Local video file, e.g. podcast.mp4")
    parser.add_argument("--language", default="auto",
                        choices=["auto", "hi", "ur", "en"],
                        help="Content language: hi=Hindi, ur=Urdu, en=English, auto=detect (default: auto)")
    parser.add_argument("--clip-length", type=int, default=45,
                        help="Clip length in seconds (default: 45)")
    parser.add_argument("--num-clips", type=int, default=5,
                        help="How many clips to make (default: 5)")
    parser.add_argument("--quality", default="1080",
                        choices=["1080", "720", "540"],
                        help="Vertical output quality: 1080, 720 or 540 (default: 1080)")
    parser.add_argument("--transcribe", action="store_true",
                        help="Transcribe each clip with Whisper (needs openai-whisper installed)")
    parser.add_argument("--out", default="output",
                        help="Output folder (default: output)")
    args = parser.parse_args()

    need_tool("ffmpeg")
    # ffprobe is optional now — get_duration() falls back to ffmpeg -i

    out_dir = Path(args.out)
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    # 1. Get the source video
    if args.url:
        video_path = download_video(args.url, out_dir / "source")
    else:
        video_path = Path(args.file)
        if not video_path.exists():
            print(f"ERROR: file not found: {video_path}")
            sys.exit(1)

    print(f"\nSource: {video_path}")
    duration = get_duration(video_path)
    print(f"Duration: {fmt_time(duration)} ({duration:.0f} seconds)")

    if duration < args.clip_length:
        print("Video is shorter than one clip — using the whole video.")
        args.clip_length = int(duration)

    # 2. Analyse the audio for peak moments
    print("\nAnalysing audio for peak moments...")
    wav_path = out_dir / "audio.wav"
    extract_audio_wav(video_path, wav_path)
    energy = audio_energy_per_second(wav_path)
    clips = find_best_clips(energy, args.clip_length, args.num_clips)

    if not clips:
        print("No clips found — the audio may be silent.")
        sys.exit(1)

    lang = args.language
    print(f"\nFound {len(clips)} best clips (language: {lang}):")
    for clip in clips:
        print(
            f"  #{clip['rank']}  {fmt_time(clip['start'])} - {fmt_time(clip['end'])}"
            f"   score {clip['score']}/100"
        )

    # 3. Export each clip in 9:16
    print("\nExporting 9:16 clips...")
    results = []
    for clip in clips:
        name = f"clip_{clip['rank']:02d}_{fmt_time(clip['start']).replace(':', '')}-{fmt_time(clip['end']).replace(':', '')}.mp4"
        out_path = clips_dir / name
        print(f"  #{clip['rank']} -> {out_path} ...", flush=True)

        text = ""
        if args.transcribe:
            print("     transcribing...", flush=True)
            text = transcribe_clip(
                video_path, clip["start"], args.clip_length, lang
            )

        export_clip_9x16(
            video_path, clip["start"], args.clip_length,
            out_path, quality=args.quality,
        )

        hook = text[:120] if text else f"Best moment at {fmt_time(clip['start'])}"
        results.append({
            "rank": clip["rank"],
            "start_seconds": clip["start"],
            "end_seconds": clip["end"],
            "start": fmt_time(clip["start"]),
            "end": fmt_time(clip["end"]),
            "score": clip["score"],
            "speech_density": clip["speech_density"],
            "file": str(out_path),
            "hook": hook,
            "caption": text,
            "hashtags": hashtags_for(lang, text),
            "format": "9:16",
            "quality": f"{QUALITY[str(args.quality)][0]}x{QUALITY[str(args.quality)][1]}",
        })

    # 4. Save the report
    report_path = out_dir / "clips.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump({
            "source": str(video_path),
            "duration_seconds": duration,
            "language": lang,
            "clip_length_seconds": args.clip_length,
            "clips": results,
        }, f, ensure_ascii=False, indent=2)

    print(f"\nDone! {len(results)} clips saved in: {clips_dir}")
    print(f"Full report with scores, captions and hashtags: {report_path}")
    print("\nRanked clips:")
    for r in results:
        print(f"  #{r['rank']}  {r['start']} - {r['end']}  score {r['score']}/100  {r['file']}")
        if r["caption"]:
            print(f"       \"{r['caption'][:120]}\"")
        print(f"       {r['hashtags']}")


if __name__ == "__main__":
    main()
