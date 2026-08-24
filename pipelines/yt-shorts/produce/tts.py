"""D2/F3: TTS $0 via edge-tts (neural ES voices) — replaces ElevenLabs by default.
Multi-language dubbing: same script translated by LLM -> edge-tts per lang (F3, replaces EL Dubbing).
"""
import asyncio, sys, json, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import db, paths

ROOT = paths.ROOT
VOICES = {"es": "es-ES-ElviraNeural", "es-mx": "es-MX-DaliaNeural", "en": "en-US-ChristopherNeural"}
FFMPEG = None  # resolved lazily

def ffmpeg():
    global FFMPEG
    if not FFMPEG:
        import imageio_ffmpeg
        FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
    return FFMPEG

async def synth(text, out, voice):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate="+5%").save(str(out))

def duration(path):
    p = subprocess.run([ffmpeg(), "-i", str(path)], capture_output=True, text=True)
    for line in p.stderr.splitlines():
        if "Duration" in line:
            h, m, s = line.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0

def tts_beats(decision, workdir=None, lang="es"):
    workdir = Path(workdir or paths.data_dir() / decision["video_id"])
    (workdir / "vo").mkdir(parents=True, exist_ok=True)
    voice = VOICES.get(lang, VOICES["es"])
    beats = []
    for i, beat in enumerate(decision["script"]):
        out = workdir / "vo" / f"beat{i:02d}.mp3"
        asyncio.run(synth(beat["vo_es"], out, voice))
        d = duration(out)
        beats.append({"beat": i, "file": str(out), "dur": d, "vo_es": beat["vo_es"],
                      "visual_prompt_en": beat["visual_prompt_en"]})
        print(f"[tts] beat{i}: {d:.1f}s")
    db.add_cost(decision["video_id"], "produce", "tts_chars",
                sum(len(b["vo_es"]) for b in decision["script"]), 0.0, {"engine": "edge-tts"})
    (workdir / "vo.json").write_text(json.dumps(beats, ensure_ascii=False, indent=2))
    return beats

def dub(decision, langs=("en",), workdir=None):
    """F3: translate + synth extra audio tracks (multi-audio on YT)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
    import llm
    tracks = {}
    full = " ".join(b["vo_es"] for b in decision["script"])
    for lang in langs:
        tr = llm.run(f"Translate to {lang}, keep timing-friendly phrasing, return only the text:\n{full}",
                     role="cheap", video_id=decision["video_id"], stage="dub")
        wd = Path(workdir or paths.data_dir() / decision["video_id"])
        out = wd / "vo" / f"dub-{lang}.mp3"
        asyncio.run(synth(tr, out, VOICES.get(lang, "en-US-ChristopherNeural")))
        tracks[lang] = str(out)
        print(f"[dub] {lang}: {out.name}")
    return tracks

if __name__ == "__main__":
    d = json.load(open(sys.argv[1]))
    tts_beats(d)
