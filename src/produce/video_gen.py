"""D1: video generation via fal.ai (pay-per-use, cheapest viable on this Intel Mac).
Hard budget guard (MAX_VIDEO_COST_USD). Without FAL_KEY -> dry-run placeholder clips
(color slates via ffmpeg) so the pipeline stays testable end-to-end at $0.

Model tiers (verified against fal catalog 2026-07):
  volume    ltxv-13b-098-distilled          text-to-video, ~$0.02/s equivalent
  narrative kling v2.5-turbo text-to-video  cinematic
  dialogue  veo3.1/fast                     native audio/lip-sync
Arg schemas differ per family -> per-family builders + minimal-args fallback retry.

Local open models (Wan2.1/LTX/Hunyuan) are NOT viable here: Intel i7, no GPU, 16GB RAM.
On an M-series 32GB+ machine, swap backend to ComfyUI for $0/clip.
"""
import os, sys, json, subprocess, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import db

ROOT = Path(__file__).resolve().parents[2]
# approx $/sec by family (check https://fal.ai/pricing before scaling; guard is the real control)
PRICE_SEC = {"ltx": 0.02, "seedance": 0.06, "wan": 0.05, "kling": 0.10, "veo": 0.40}

def family(model):
    m = model.lower()
    return next((k for k in PRICE_SEC if k in m), "kling")

def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def est_cost(model, sec):
    return PRICE_SEC[family(model)] * sec

def build_args(model, prompt, sec):
    """Per-family argument schema (9:16 vertical for Shorts)."""
    fam = family(model)
    if fam == "ltx":
        # ltxv-13b: num_frames must be 8k+1; frame_rate 24 -> ~5s at 121
        nf = max(9, int(sec * 24) // 8 * 8 + 1)
        return {"prompt": prompt, "negative_prompt": "low quality, worst quality, deformed, "
                "distorted, watermark, text", "num_frames": nf, "frames_per_second": 24,
                "resolution": "720p", "aspect_ratio": "9:16", "expand_prompt": True}
    if fam == "kling":
        return {"prompt": prompt, "negative_prompt": "low quality, deformed, watermark",
                "duration": "10" if sec > 5 else "5", "aspect_ratio": "9:16", "cfg_scale": 0.5}
    if fam == "veo":
        return {"prompt": prompt, "aspect_ratio": "9:16", "duration": "8s",
                "generate_audio": True, "enhance_prompt": True}
    return {"prompt": prompt, "aspect_ratio": "9:16", "duration": min(max(int(sec), 4), 10)}

def placeholder(prompt, sec, out):
    """$0 slate clip: colored bg + prompt text (for dry-runs/tests)."""
    label = (prompt[:60]).replace("'", "").replace(":", " ").replace(",", " ")
    font = "/System/Library/Fonts/Helvetica.ttc"
    subprocess.run([ffmpeg(), "-y", "-f", "lavfi", "-i",
                    f"color=c=0x203040:s=1080x1920:d={sec}:r=24",
                    "-vf", f"drawtext=fontfile={font}:text='{label}':fontcolor=white:"
                           "fontsize=42:x=(w-text_w)/2:y=(h-text_h)/2",
                    "-pix_fmt", "yuv420p", str(out)], capture_output=True, check=True)

def _submit(model, args):
    import fal_client
    def on_queue(update):
        for log in getattr(update, "logs", []) or []:
            print("  [fal]", log.get("message", ""))
    return fal_client.subscribe(model, arguments=args, with_logs=True, on_queue_update=on_queue)

def _video_url(res):
    """Normalize fal result shapes across models."""
    for path in [("video", "url"), ("video",), ("url",)]:
        cur = res
        for k in path:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, str) and cur.startswith("http"):
            return cur
    raise RuntimeError(f"no video url in fal result: {json.dumps(res)[:300]}")

def fal_clip(prompt, sec, out, model):
    args = build_args(model, prompt, sec)
    try:
        res = _submit(model, args)
    except Exception as ex:
        msg = str(ex)
        if "validation" in msg.lower() or "422" in msg or "unknown" in msg.lower():
            print(f"  [fal] full-args rejected, retrying minimal: {msg[:120]}")
            res = _submit(model, {"prompt": prompt})
        else:
            raise
    url = _video_url(res)
    urllib.request.urlretrieve(url, out)

def gen_beats(decision, beats, workdir=None):
    wd = Path(workdir or ROOT / "data" / decision["video_id"])
    (wd / "clips").mkdir(parents=True, exist_ok=True)
    model = decision["models"]["video"]
    cap = float(os.environ.get("MAX_VIDEO_COST_USD", "2.0"))
    key = os.environ.get("FAL_KEY", "")
    total_est = sum(est_cost(model, max(4, b["dur"])) for b in beats)
    if key and total_est > cap:
        raise RuntimeError(f"Budget guard: est ${total_est:.2f} > cap ${cap:.2f}. "
                           f"Shorten script or raise MAX_VIDEO_COST_USD.")
    clips = []
    for b in beats:
        out = wd / "clips" / f"beat{b['beat']:02d}.mp4"
        sec = max(4, round(b["dur"]))
        if key:
            t0 = time.time()
            for attempt in (1, 2):
                try:
                    fal_clip(b["visual_prompt_en"], sec, out, model)
                    break
                except Exception as ex:
                    if attempt == 2:
                        raise
                    print(f"  [fal] beat{b['beat']} attempt {attempt} failed: {str(ex)[:150]} — retrying")
                    time.sleep(5)
            usd = est_cost(model, sec)
            db.add_cost(decision["video_id"], "produce", "video_sec", sec, usd,
                        {"model": model, "wall": round(time.time() - t0, 1)})
            print(f"[video] beat{b['beat']}: {sec}s ${usd:.3f} via {model}")
        else:
            placeholder(b["visual_prompt_en"], sec, out)
            print(f"[video] beat{b['beat']}: {sec}s DRY-RUN placeholder (no FAL_KEY)")
        clips.append(str(out))
    (wd / "clips.json").write_text(json.dumps(clips, indent=2))
    return clips

if __name__ == "__main__":
    d = json.load(open(sys.argv[1]))
    wd = ROOT / "data" / d["video_id"]
    beats = json.load(open(wd / "vo.json"))
    gen_beats(d, beats)
