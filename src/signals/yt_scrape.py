"""A1/A3/A4: YouTube signal scraping with yt-dlp — replaces Apify/Firecrawl/VidIQ ($0).

Detects:
  - breakout videos in a niche (A1)
  - small-channel velocity: views/subs ratio on videos <72h old (A4)
  - EN->ES arbitrage candidates: high EN demand, low ES supply (A3, combined with trends.py)
Raw output is stored immutable under wiki/sources/ (B1) and registered in the sources table.
"""
import subprocess, json, hashlib, time, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import db

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "wiki" / "sources"

def ytdlp(args, timeout=120):
    # YouTube bot-check on full-page extraction: use local browser cookies if configured
    # (free fix — set YT_DLP_COOKIES_FROM_BROWSER=safari|chrome|firefox in .env)
    browser = os.environ.get("YT_DLP_COOKIES_FROM_BROWSER", "")
    extra = ["--cookies-from-browser", browser] if browser else []
    p = subprocess.run([".venv/bin/python", "-m", "yt_dlp", *args, *extra],
                       capture_output=True, text=True, timeout=timeout, cwd=ROOT)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:400])
    return p.stdout

def save_raw(kind, uri, obj):
    SRC.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(obj, ensure_ascii=False, indent=2)
    h = hashlib.sha256(raw.encode()).hexdigest()[:12]
    path = SRC / f"{time.strftime('%Y%m%d')}-{kind}-{h}.json"
    path.write_text(raw)
    with db.conn() as c:
        c.execute("INSERT INTO sources(kind,uri,hash,captured_at,path) VALUES(?,?,?,?,?)",
                  (kind, uri, h, time.time(), str(path.relative_to(ROOT))))
    return path

def search(query, n=10):
    """Flat search: fast, one request."""
    out = ytdlp([f"ytsearch{n}:{query}", "--flat-playlist", "--dump-json", "--no-warnings"])
    vids = []
    for line in out.strip().splitlines():
        e = json.loads(line)
        vids.append({"id": e.get("id"), "title": e.get("title"),
                     "channel": e.get("channel") or e.get("uploader"),
                     "views": e.get("view_count"), "duration": e.get("duration"),
                     "url": e.get("url") or f"https://youtu.be/{e.get('id')}"})
    return vids

def enrich(vid):
    """Full metadata for one video: subs count + upload date (for velocity)."""
    out = ytdlp([vid["url"], "--skip-download", "--dump-single-json", "--no-warnings"], timeout=90)
    e = json.loads(out)
    vid.update({"subs": e.get("channel_follower_count"),
                "likes": e.get("like_count"),
                "upload_date": e.get("upload_date"),          # YYYYMMDD
                "comments": e.get("comment_count")})
    if vid.get("views") and vid.get("subs"):
        vid["velocity"] = round(vid["views"] / max(vid["subs"], 1), 2)  # A4 ratio
    return vid

def is_fresh(vid, hours=72):
    ud = vid.get("upload_date")
    if not ud:
        return False
    age = time.time() - time.mktime(time.strptime(ud, "%Y%m%d"))
    return age <= hours * 3600

def scan_niche(query, n=10, enrich_top=5):
    print(f"[signals] searching: {query}")
    vids = search(query, n)
    breakouts, fresh = [], []
    for v in vids[:enrich_top]:
        try:
            enrich(v)
        except Exception as ex:
            print(f"  enrich failed {v['id']}: {ex}")
    for v in vids:
        if v.get("velocity", 0) >= 1.0:     # views >= subs on small channel = breakout
            breakouts.append(v)
        if is_fresh(v):
            fresh.append(v)
    result = {"query": query, "ts": time.time(), "videos": vids,
              "breakouts": breakouts, "fresh_72h": fresh}
    path = save_raw("yt-scan", f"ytsearch:{query}", result)
    print(f"[signals] {len(vids)} videos, {len(breakouts)} breakouts -> {path.name}")
    return result

if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "curiosidades historia"
    scan_niche(q, n=int(os.environ.get("SCAN_N", "6")), enrich_top=int(os.environ.get("SCAN_ENRICH", "3")))
