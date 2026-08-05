"""C2: epsilon-greedy bandit over arms "niche:format" — 80% exploit proven, 20% explore new."""
import random, sys, json, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import db

EPS = float(os.environ.get("BANDIT_EPSILON", "0.20"))

def candidates_from_wiki():
    """Available arms from niche/format cards on disk."""
    wiki = Path(__file__).resolve().parents[2] / "wiki"
    niches = [p.stem for p in (wiki / "niches").glob("*.md")] or ["curiosidades-historia"]
    formats = [p.stem for p in (wiki / "formats").glob("*.md")] or ["fmt-shorts-hook3"]
    return [f"{n}:{f}" for n in niches for f in formats]

def choose():
    arms = {a["arm"]: a for a in db.bandit_stats()}
    for arm in candidates_from_wiki():
        db.upsert_arm(arm)
        arms.setdefault(arm, {"arm": arm, "pulls": 0, "reward": 0.0})
    untried = [a for a, s in arms.items() if s["pulls"] == 0]
    if untried or random.random() < EPS:
        arm = random.choice(untried or list(arms))
        mode = "explore"
    else:
        arm = max(arms, key=lambda a: arms[a]["reward"] / max(arms[a]["pulls"], 1))
        mode = "exploit"
    db.upsert_arm(arm)
    print(f"[bandit] {mode} -> {arm}")
    return arm, mode

def reward(arm, value):
    """Called by analytics with net score for a published video (G3 feedback)."""
    with db.conn() as c:
        c.execute("UPDATE bandit_arms SET pulls=pulls+1, reward=reward+? WHERE arm=?", (value, arm))
    print(f"[bandit] reward {value:+.3f} -> {arm}")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "reward":
        reward(sys.argv[2], float(sys.argv[3]))
    elif len(sys.argv) > 1 and sys.argv[1] == "stats":
        print(json.dumps(db.bandit_stats(), indent=2))
    else:
        print(choose()[0])
