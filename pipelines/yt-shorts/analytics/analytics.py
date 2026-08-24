"""G1/G3: YouTube Analytics API -> metrics table -> bandit reward + wiki feedback ($0).
Net score = revenue - cost (G3). Reward feeds bandit (C2) and closes the loop into the wiki (B1).

Metric notes (validated against the live API, 2026-08):
  - `impressions` / `impressionClickThroughRate` are NOT valid Analytics API metrics
    (thumbnail CTR lives only in Studio) -> use averageViewPercentage as the quality proxy.
  - Revenue metrics need scope yt-analytics-monetary.readonly; queried separately so a
    missing scope degrades to revenue=0 with a re-auth hint instead of failing the pull.
"""
import os, sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import db, paths
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "publish"))
from youtube_upload import service

ROOT = paths.ROOT

METRICS_CORE = "views,averageViewDuration,averageViewPercentage,estimatedMinutesWatched," \
               "likes,comments,shares,subscribersGained"
METRICS_MONETARY = "estimatedRevenue,estimatedAdRevenue"

def analytics_service():
    from googleapiclient.discovery import build
    yt_creds = service()._http.credentials
    return build("youtubeAnalytics", "v2", credentials=yt_creds)

def _query(yta, metrics, yt_id, start, end):
    r = yta.reports().query(
        ids="channel==MINE", startDate=start, endDate=end,
        metrics=metrics, dimensions="video", filters=f"video=={yt_id}").execute()
    return r.get("rows", [])

def pull(days=28):
    yta = analytics_service()
    with db.conn() as c:
        vids = [dict(r) for r in c.execute(
            "SELECT id, yt_id, arm FROM videos WHERE yt_id IS NOT NULL")]
    end = time.strftime("%Y-%m-%d")
    start = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    updated = 0
    monetary_ok = True
    for v in vids:
        try:
            rows = _query(yta, METRICS_CORE, v["yt_id"], start, end)
        except Exception as ex:
            print(f"[analytics] {v['id']}: {ex}")
            continue
        rev, adrev = 0.0, 0.0
        if monetary_ok:
            try:
                mrows = _query(yta, METRICS_MONETARY, v["yt_id"], start, end)
                if mrows:
                    _, rev, adrev = mrows[0]
            except Exception:
                monetary_ok = False
                print("[analytics] revenue metrics unavailable — re-run `./run.sh <tenant> auth` "
                      "to add the monetary scope (revenue=0 until then)")
        for row in rows:
            _, views, avd, avp, minutes, likes, comments, shares, subs = row
            with db.conn() as c:
                c.execute("INSERT INTO metrics(video_id,ts,impressions,ctr,avg_view_sec,views,"
                          "rpm,revenue,retention) VALUES(?,?,?,?,?,?,?,?,?)",
                          (v["id"], time.time(), 0, 0.0, avd, views,
                           (rev / views * 1000) if views else 0, rev,
                           json.dumps({"avg_pct": avp, "minutes": minutes, "likes": likes,
                                       "comments": comments, "shares": shares, "subs": subs})))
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
    with open(paths.brain_dir() / "log.md", "a") as f:
        for r in rows[:5]:
            f.write(f"| {time.strftime('%Y-%m-%d')} | P&L {r['niche']}/{r['format']}: "
                    f"net ${r['net']} ({r['videos']} vids) | - | - | - | analytics |\n")
    return rows

if __name__ == "__main__":
    if "--report" in sys.argv:
        report()
    else:
        pull()
