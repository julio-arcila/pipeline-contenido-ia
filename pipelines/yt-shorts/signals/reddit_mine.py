"""A5: Reddit/comment mining at scale — anonymous JSON API ($0) + cheap LLM for synthesis."""
import sys, time, json, urllib.request, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import llm
from yt_scrape import save_raw

UA = os.environ.get("REDDIT_USER_AGENT",
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) content-pipeline/0.1")

def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def fetch(sub, sort="top", t="week", limit=25):
    """Try reddit.com JSON; on block fall back to PullPush (free Reddit API mirror)."""
    try:
        data = _get(f"https://www.reddit.com/r/{sub}/{sort}.json?t={t}&limit={limit}")
        return [{"title": p["data"]["title"], "score": p["data"]["score"],
                 "comments": p["data"]["num_comments"], "selftext": p["data"].get("selftext", "")[:600],
                 "url": "https://reddit.com" + p["data"]["permalink"]}
                for p in data["data"]["children"]]
    except Exception:
        data = _get(f"https://api.pullpush.io/reddit/search/submission/"
                    f"?subreddit={sub}&size={limit}&sort=desc&sort_type=score")
        return [{"title": p.get("title", ""), "score": p.get("score", 0),
                 "comments": p.get("num_comments", 0), "selftext": (p.get("selftext") or "")[:600],
                 "url": p.get("full_link", "")}
                for p in data.get("data", [])]

def mine(subs, use_llm=True):
    all_posts = []
    for s in subs:
        try:
            posts = fetch(s)
            all_posts += [{"sub": s, **p} for p in posts]
            print(f"[reddit] r/{s}: {len(posts)} posts")
            time.sleep(2)  # rate-limit politeness
        except Exception as ex:
            print(f"[reddit] r/{s} failed: {ex}")
    raw = {"subs": subs, "ts": time.time(), "posts": all_posts}
    save_raw("reddit", "reddit:" + ",".join(subs), raw)
    if not use_llm or not all_posts:
        return raw
    digest = "\n".join(f"- [{p['sub']}] ({p['score']}↑) {p['title']}" for p in all_posts[:60])
    ideas = llm.run_json(
        "Mine these Reddit posts for faceless YouTube video ideas in Spanish. "
        "Return JSON array of 5 objects: {idea, niche, pain_point, why_now, source_titles[]}.\n"
        + digest, role="cheap", stage="signals")
    save_raw("reddit-ideas", "llm:reddit-mine", ideas)
    print(f"[reddit] mined {len(ideas)} ideas")
    return ideas

if __name__ == "__main__":
    subs = sys.argv[1:] or ["AskHistorians", "todayilearned", "explainlikeimfive"]
    print(json.dumps(mine(subs), ensure_ascii=False, indent=2)[:1200])
