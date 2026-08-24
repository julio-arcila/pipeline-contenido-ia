"""A6: transcriptions $0 — yt-dlp subtitles first; faster-whisper local fallback (optional).

Strategy:
  1. Try to download existing/auto subs via yt-dlp (no download of video).
  2. If none and faster-whisper installed: download audio, transcribe locally (CPU).
"""
import subprocess, sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import paths
from yt_scrape import save_raw

ROOT = paths.ROOT

def get_subs(url, lang="en"):
    import os
    outdir = paths.data_dir() / "subs"
    outdir.mkdir(parents=True, exist_ok=True)
    browser = os.environ.get("YT_DLP_COOKIES_FROM_BROWSER", "")
    extra = ["--cookies-from-browser", browser] if browser else []
    p = subprocess.run([".venv/bin/python", "-m", "yt_dlp", url, "--skip-download",
                        "--write-auto-subs", "--write-subs", "--sub-langs", f"{lang}.*,en.*,es.*",
                        "--sub-format", "vtt", "-o", str(outdir / "%(id)s.%(ext)s"),
                        "--no-warnings", *extra], capture_output=True, text=True, cwd=ROOT, timeout=120)
    subs = sorted(outdir.glob("*.vtt"), key=lambda f: -f.stat().st_mtime)
    if subs:
        text = subs[0].read_text(errors="ignore")
        # strip VTT markup to plain text
        lines = [l for l in text.splitlines()
                 if l and "-->" not in l and not l.startswith(("WEBVTT", "Kind:", "Language:"))]
        plain = " ".join(dict.fromkeys(l.strip() for l in lines))  # dedupe consecutive
        return plain, str(subs[0])
    return None, None

def whisper_fallback(url, model="base"):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    audio = paths.data_dir() / "subs" / "audio.m4a"
    subprocess.run([".venv/bin/python", "-m", "yt_dlp", url, "-x", "--audio-format", "m4a",
                    "-o", str(audio), "--no-warnings"], capture_output=True, cwd=ROOT, timeout=300)
    w = WhisperModel(model, device="cpu", compute_type="int8")
    segs, _ = w.transcribe(str(audio))
    return " ".join(s.text for s in segs)

def transcribe(url, lang="en"):
    vid_id = url.split("v=")[-1].split("/")[-1]
    text, src = get_subs(url, lang)
    method = "yt-subs"
    if not text:
        text = whisper_fallback(url)
        method = "whisper-local" if text else "failed"
    if text:
        save_raw("transcript", url, {"url": url, "method": method, "text": text[:50000], "ts": time.time()})
    print(f"[transcribe] {vid_id}: method={method} chars={len(text or '')}")
    return text

if __name__ == "__main__":
    t = transcribe(sys.argv[1], lang=sys.argv[2] if len(sys.argv) > 2 else "en")
    print((t or "")[:500])
