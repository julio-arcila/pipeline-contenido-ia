"""G2: per-video cost tracking — tokens + seconds generated + API units, with USD totals."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import db

def report(video_id=None):
    with db.conn() as c:
        if video_id:
            rows = c.execute("SELECT video_id,stage,kind,units,usd,ts FROM costs WHERE video_id=? "
                             "ORDER BY ts", (video_id,)).fetchall()
        else:
            rows = c.execute("SELECT video_id, stage,kind,units,usd FROM costs "
                             "ORDER BY ts DESC LIMIT 200").fetchall()
    by = {}
    for r in rows:
        v = by.setdefault(r["video_id"] or "-", {"usd": 0.0, "llm_tokens": 0,
                                                 "video_sec": 0.0, "tts_chars": 0, "api_units": 0})
        v["usd"] = round(v["usd"] + r["usd"], 4)
        k = r["kind"]
        v[k] = round(v.get(k, 0) + r["units"], 2) if isinstance(v.get(k, 0), (int, float)) else r["units"]
    print(json.dumps(by, ensure_ascii=False, indent=2))
    return by

if __name__ == "__main__":
    report(sys.argv[1] if len(sys.argv) > 1 else None)
