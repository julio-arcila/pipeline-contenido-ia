"""Tenant SQLite persistence: videos, costs, metrics, bandit, sources.

Data plane — one DB per tenant at runtime/tenants/<id>/data/pipeline.db.
Control plane (job queue, tenant registry) lives in platform_db.py.
"""
import sqlite3, json, time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos(
  id TEXT PRIMARY KEY,           -- our slug
  yt_id TEXT, niche TEXT, format TEXT, arm TEXT,    -- bandit arm
  title TEXT, lang TEXT DEFAULT 'es', status TEXT,
  published_at REAL, created_at REAL);
CREATE TABLE IF NOT EXISTS costs(
  id INTEGER PRIMARY KEY, video_id TEXT, stage TEXT, kind TEXT,  -- llm_tokens|video_sec|tts_chars|api
  units REAL, usd REAL, meta TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS metrics(
  id INTEGER PRIMARY KEY, video_id TEXT, ts REAL,
  impressions INTEGER, ctr REAL, avg_view_sec REAL, views INTEGER,
  rpm REAL, revenue REAL, retention TEXT);   -- retention: json curve
CREATE TABLE IF NOT EXISTS bandit_arms(
  arm TEXT PRIMARY KEY,            -- e.g. "niche:format"
  pulls INTEGER DEFAULT 0, reward REAL DEFAULT 0.0);  -- reward = avg net score
CREATE TABLE IF NOT EXISTS sources(
  id INTEGER PRIMARY KEY, kind TEXT, uri TEXT, hash TEXT,
  captured_at REAL, path TEXT);    -- B1: raw immutable sources
"""

def conn():
    db = paths.tenant_db()
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c

def add_cost(video_id, stage, kind, units, usd, meta=None):
    with conn() as c:
        c.execute("INSERT INTO costs(video_id,stage,kind,units,usd,meta,ts) VALUES(?,?,?,?,?,?,?)",
                  (video_id, stage, kind, units, usd, json.dumps(meta or {}), time.time()))

def video_cost(video_id):
    with conn() as c:
        r = c.execute("SELECT COALESCE(SUM(usd),0) t FROM costs WHERE video_id=?", (video_id,)).fetchone()
        return r["t"]

def spend_today():
    """USD spent since local midnight — feeds the llm gateway budget guard."""
    day_start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    with conn() as c:
        r = c.execute("SELECT COALESCE(SUM(usd),0) t FROM costs WHERE ts>=?", (day_start,)).fetchone()
        return r["t"]

def pnl():
    """Net profitability per niche/format (G3)."""
    with conn() as c:
        return [dict(r) for r in c.execute("""
          SELECT v.niche, v.format,
                 COUNT(v.id) videos,
                 ROUND(COALESCE(SUM(m.revenue),0),2) revenue,
                 ROUND((SELECT COALESCE(SUM(usd),0) FROM costs k WHERE k.video_id IN
                        (SELECT id FROM videos v2 WHERE v2.niche=v.niche AND v2.format=v.format)),2) cost,
                 ROUND(COALESCE(SUM(m.revenue),0) -
                       (SELECT COALESCE(SUM(usd),0) FROM costs k WHERE k.video_id IN
                        (SELECT id FROM videos v2 WHERE v2.niche=v.niche AND v2.format=v.format)),2) net
          FROM videos v LEFT JOIN metrics m ON m.video_id=v.id
          GROUP BY v.niche, v.format ORDER BY net DESC""")]

def upsert_arm(arm):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO bandit_arms(arm) VALUES(?)", (arm,))

def bandit_stats():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM bandit_arms ORDER BY reward/MAX(pulls,1) DESC")]

if __name__ == "__main__":
    conn()
    print(f"tenant DB ready: {paths.tenant_db()}")
    print(json.dumps(pnl(), indent=2))
