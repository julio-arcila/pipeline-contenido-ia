"""G1/G3: YouTube Analytics API -> metrics table -> bandit reward + wiki feedback ($0).
Net score = revenue - cost (G3). Reward feeds bandit (C2) and closes the loop into the wiki (B1).
"""
import os, sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import db
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "publish"))
from youtube_upload import service

ROOT = Path(__file__).resolve().parents[2]

def analytics_service():
    from googleapiclient.discovery import build
    yt_creds = service()._http.credentials
    return build("youtubeAnalytics", "v2", credentials=yt_creds)

def pull(days=28):
    yta = analytics_service()
    with db.conn() as c:
        vids = [dict(r) for r in c.execute(
            "SELECT id, yt_id, arm FROM videos WHERE yt_id IS NOT NULL")]
    end = time.strftime("%Y-%m-%d")
    start = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    updated = 0
    for v in vids:
        try:
            r = yta.reports().query(
                ids="channel==MINE", startDate=start, endDate=end,
                metrics="views,impressions,impressionClickThroughRate,"
                        "averageViewDuration,estimatedRevenue,estimatedAdRevenue",
                dimensions="video", filters=f"video=={v['yt_id']}").execute()
        except Exception as ex:
            print(f"[analytics] {v['id']}: {ex}")
            continue
        for row in r.get("rows", []):
            _, views, imps, ctr, avd, rev, adrev = row
            with db.conn() as c:
                c.execute("INSERT INTO metrics(video_id,ts,impressions,ctr,avg_view_sec,views,"
                          "rpm,revenue) VALUES(?,?,?,?,?,?,?,?)",
                          (v["id"], time.time(), imps, ctr, avd, views,
                           (rev / views * 1000) if views else 0, rev))
            # G3 -> bandit reward: net USD (revenue - our tracked cost)
            net = rev - db.video_cost(v["id"])
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "decide"))
            import bandit
            bandit.reward(v["arm"], net)
            updated += 1
    print(f"[analytics] updated {updated} video rows ({start}..{end})")
    return updated

def report():
    rows = db.pnl()
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    # close the loop into the wiki (G3 -> B1)
    with open(ROOT / "wiki" / "log.md", "a") as f:
        for r in rows[:5]:
            f.write(f"| {time.strftime('%Y-%m-%d')} | P&L {r['niche']}/{r['format']}: "
                    f"net ${r['net']} ({r['videos']} vids) | - | - | - | analytics |\n")
    return rows

if __name__ == "__main__":
    if "--report" in sys.argv:
        report()
    else:
        pull()
