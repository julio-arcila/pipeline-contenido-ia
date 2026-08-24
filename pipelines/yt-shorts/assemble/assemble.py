"""E1/E2: local FFmpeg assembly ($0 — replaces Shotstack/Remotion) + SEO metadata via cheap LLM.
Concat beat clips, align VO, duck music bed, burn per-beat captions, brand overlay,
loudnorm -14 LUFS, 9:16 vertical master. Then finalize SEO metadata JSON.
"""
import subprocess, sys, json, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import db, llm, paths
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "produce"))
from music import pick as pick_music

ROOT = paths.ROOT

def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg: " + p.stderr.strip()[-600:])
    return p

def srt_time(s):
    h, rem = divmod(int(s), 3600); m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d},{int((s%1)*1000):03d}"

def make_srt(beats, path):
    t = 0.0; lines = []
    for b in beats:
        lines += [f"{b['beat']+1}", f"{srt_time(t)} --> {srt_time(t+b['dur'])}",
                  b["vo_es"].strip(), ""]
        t += b["dur"]
    Path(path).write_text("\n".join(lines))
    return path

def assemble(decision, workdir=None):
    wd = Path(workdir or paths.data_dir() / decision["video_id"])
    vid = decision["video_id"]
    beats = json.load(open(wd / "vo.json"))
    clips = json.load(open(wd / "clips.json"))
    srt = make_srt(beats, wd / "captions.srt")

    # 1) per-beat A/V segments (clip + its VO, VO trimmed/padded to clip length)
    segs = []
    for b, clip in zip(beats, clips):
        seg = wd / f"seg{b['beat']:02d}.mp4"
        run([ffmpeg(), "-y", "-i", clip, "-i", b["file"],
             "-filter_complex",
             "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
             "crop=1080:1920,setsar=1[v]",
             "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "fast",
             "-c:a", "aac", "-shortest", str(seg)])
        segs.append(seg)
        print(f"[assemble] seg{b['beat']:02d}")

    # 2) concat
    lst = wd / "concat.txt"
    lst.write_text("".join(f"file '{s}'\n" for s in segs))
    joined = wd / "joined.mp4"
    run([ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", str(joined)])

    # 3) music bed + captions + branding + loudnorm
    total = sum(b["dur"] for b in beats)
    music = pick_music(int(total) + 1, wd / "music.aac")
    logo = paths.assets_dir() / "branding" / "logo.png"
    brand = f",movie='{logo}',scale=120:-1[lg];[v0][lg]overlay=W-w-24:24[v1]" if logo.exists() else "[v0]null[v1]"
    out_dir = paths.out_dir(); out_dir.mkdir(exist_ok=True)
    master = out_dir / f"{vid}.mp4"
    run([ffmpeg(), "-y", "-i", str(joined), "-i", music["file"],
         "-filter_complex",
         f"[0:v]subtitles='{srt}':force_style='FontSize=14,OutlineColour=&H80000000,"
         f"BorderStyle=1,Outline=2'[v0];{brand};"
         "[0:a][1:a]sidechaincompress=threshold=0.02:ratio=8:attack=40:release=400[am];"
         f"[am]loudnorm=I=-14:TP=-1.5:LRA=11[a]",
         "-map", "[v1]", "-map", "[a]", "-c:v", "libx264", "-preset", "fast",
         "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-t", str(total), str(master)])
    db.add_cost(vid, "assemble", "render_sec", total, 0.0, {"engine": "ffmpeg-local"})
    print(f"[assemble] master -> {master.name} ({total:.0f}s)")

    # E2: SEO metadata finalize (cheap LLM polish)
    meta = seo_metadata(decision)
    (out_dir / f"{vid}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    return {"master": str(master), "meta": meta, "credit": music.get("credit", "")}

def seo_metadata(decision):
    m = llm.run_json(
        "Polish YouTube SEO for this Spanish video. Return JSON "
        '{"title": <=70 chars with keyword first, "description": 2 short paragraphs + 3 hashtags, '
        '"tags": [<=12]}.\n'
        f"Title: {decision['title_es']}\nAngle: {decision.get('angle','')}\n"
        f"Description: {decision.get('description_es','')}",
        role="cheap", video_id=decision["video_id"], stage="seo")
    return m

if __name__ == "__main__":
    print(json.dumps(assemble(json.load(open(sys.argv[1])))["meta"], ensure_ascii=False, indent=2))
