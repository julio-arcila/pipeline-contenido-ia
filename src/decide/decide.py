"""C1/C3: orchestrator decision — OpenCode CLI reads wiki+signals, bandit picks the arm,
model router picks per-piece generation models (cost vs quality). Output: data/decision.json
"""
import sys, json, time, os, glob, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import llm, db, bandit

ROOT = Path(__file__).resolve().parents[2]

# C3: model selection per piece, cheapest first. Escalate only if the format demands it.
def pick_video_model(fmt_meta, budget_cap):
    length = int(str(fmt_meta.get("length_sec", "45")).split("-")[-1])
    structure = str(fmt_meta.get("structure", "")).lower()
    if "dialogo" in structure or "dialogue" in structure or "personaje" in structure:
        return os.environ.get("FAL_MODEL_DIALOGUE", "fal-ai/veo3.1/fast")      # lip-sync/audio
    if length > 60 or "cinemat" in structure:
        return os.environ.get("FAL_MODEL_NARRATIVE",
                              "fal-ai/kling-video/v2.5-turbo/pro/text-to-video")
    return os.environ.get("FAL_MODEL_VOLUME", "fal-ai/ltxv-13b-098-distilled")  # cheapest

def latest_sources(limit=3):
    files = sorted(glob.glob(str(ROOT / "wiki" / "sources" / "*.json")),
                   key=os.path.getmtime)[-limit:]
    out = []
    for f in files:
        j = json.load(open(f))
        out.append({"file": Path(f).name, "summary": json.dumps(j, ensure_ascii=False)[:1500]})
    return out

def decide(video_id=None):
    video_id = video_id or time.strftime("v%Y%m%d-%H%M")
    arm, mode = bandit.choose()
    niche, fmt = arm.split(":", 1)
    index = (ROOT / "wiki" / "index.md").read_text()
    fmt_file = ROOT / "wiki" / "formats" / f"{fmt}.md"
    fmt_text = fmt_file.read_text() if fmt_file.exists() else "length_sec: 45\nstructure: hook→3 beats→loop"
    fmt_meta = dict(re.findall(r"^(\w+):\s*(.+)$", fmt_text.split("---")[0], re.M)) or {"length_sec": "45"}

    prompt = f"""You are the orchestrator of a faceless Spanish YouTube channel pipeline.
WIKI INDEX:
{index[:2500]}

RECENT SIGNALS (raw sources):
{json.dumps(latest_sources(), ensure_ascii=False)[:4000]}

Chosen arm by bandit ({mode}): niche={niche} format={fmt}
Format spec: {fmt_text[:800]}

Decide ONE video. Return JSON:
{{"title_es": str, "hook_es": str, "angle": str, "script": [{{"beat": str, "vo_es": str, "visual_prompt_en": str, "sec": int}}],
 "lang": "es", "target_length_sec": int, "tags": [str], "description_es": str}}
Rules: hook in first 3s; visual_prompt_en describes each shot for a text-to-video model;
total sec of beats ~= target_length_sec; no copyrighted names; synthetic-voice friendly VO."""
    d = llm.run_json(prompt, role="balanced", video_id=video_id, stage="decide")

    video_model = pick_video_model(fmt_meta, float(os.environ.get("MAX_VIDEO_COST_USD", "2.0")))
    decision = {"video_id": video_id, "arm": arm, "bandit_mode": mode, "ts": time.time(),
                "models": {"llm": llm.MODELS["balanced"], "video": video_model,
                           "tts": "edge-tts", "thumb": "pillow"},
                **d}
    out = ROOT / "data" / f"decision-{video_id}.json"
    out.write_text(json.dumps(decision, ensure_ascii=False, indent=2))
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO videos(id,niche,format,arm,title,lang,status,created_at)"
                  " VALUES(?,?,?,?,?,?,?,?)",
                  (video_id, niche, fmt, arm, d.get("title_es", ""), "es", "decided", time.time()))
    with open(ROOT / "wiki" / "log.md", "a") as f:
        f.write(f"| {time.strftime('%Y-%m-%d')} | {d.get('title_es','')[:60]} | {arm} ({mode}) | "
                f"{llm.MODELS['balanced']} | 0.00 | pending |\n")
    print(f"[decide] {video_id}: {d.get('title_es','')[:70]} (video model: {video_model})")
    return decision

if __name__ == "__main__":
    print(json.dumps(decide(*sys.argv[1:]), ensure_ascii=False, indent=2)[:1500])
