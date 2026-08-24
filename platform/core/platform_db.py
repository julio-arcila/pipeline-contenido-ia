"""Control-plane SQLite: job queue (all tenants) + tenant registry.

One DB at runtime/platform.db. The scheduler (platform/scheduler.py) owns job
lifecycle: queued -> running -> done | failed (retry w/ backoff) -> dead (DLQ).
run.sh step() still records stage jobs here for observability.
"""
import sqlite3, json, time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY,
  tenant TEXT,                 -- owning tenant ('' = platform-level)
  stage TEXT,
  status TEXT,                 -- queued|running|done|failed|dead
  payload TEXT,                -- json: {"cmd": "..."} for scheduler, {"cmd": ...} for step records
  attempts INTEGER DEFAULT 0,
  max_attempts INTEGER DEFAULT 3,
  run_after REAL DEFAULT 0,    -- earliest next run (backoff)
  last_error TEXT,
  created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS tenants(
  id TEXT PRIMARY KEY,
  type TEXT,                   -- yt-shorts | web-pages | ...
  path TEXT,                   -- tenants/<kind>/<slug>.toml
  niche TEXT, lang TEXT, vertical TEXT,
  enabled INTEGER DEFAULT 1,
  config TEXT,                 -- json snapshot of the TOML
  created_at REAL, updated_at REAL);
"""

def conn():
    c = sqlite3.connect(paths.platform_db())
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c

# ── jobs ─────────────────────────────────────────────────────────────
def job(stage, payload, tenant="", max_attempts=3, run_after=0.0):
    with conn() as c:
        cur = c.execute(
            "INSERT INTO jobs(tenant,stage,status,payload,max_attempts,run_after,created_at,updated_at)"
            " VALUES(?,?,'queued',?,?,?,?,?)",
            (tenant, stage, json.dumps(payload), max_attempts, run_after, time.time(), time.time()))
        return cur.lastrowid

def set_job(job_id, status, error=None):
    with conn() as c:
        c.execute("UPDATE jobs SET status=?, attempts=attempts+1, last_error=?, updated_at=? WHERE id=?",
                  (status, error, time.time(), job_id))

def due_jobs(now=None):
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM jobs WHERE status='queued' AND run_after<=? ORDER BY id",
            (now or time.time(),))]

def claim(job_id):
    with conn() as c:
        cur = c.execute("UPDATE jobs SET status='running', updated_at=? "
                        "WHERE id=? AND status='queued'", (time.time(), job_id))
        return cur.rowcount == 1

def complete(job_id, ok, error=None, backoff_base=60):
    with conn() as c:
        r = c.execute("SELECT attempts, max_attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
        attempts = r["attempts"] + 1
        if ok:
            status, run_after = "done", 0.0
        elif attempts >= r["max_attempts"]:
            status, run_after = "dead", 0.0          # DLQ
        else:
            status = "queued"                        # retry with exponential backoff
            run_after = time.time() + backoff_base * (2 ** attempts)
        c.execute("UPDATE jobs SET status=?, attempts=?, run_after=?, last_error=?, updated_at=?"
                  " WHERE id=?", (status, attempts, run_after, error, time.time(), job_id))
        return status

def queue_stats():
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT status, COUNT(*) n FROM jobs GROUP BY status ORDER BY n DESC")]

# ── tenants registry ─────────────────────────────────────────────────
def upsert_tenant(t):
    now = time.time()
    with conn() as c:
        c.execute("""INSERT INTO tenants(id,type,path,niche,lang,vertical,enabled,config,created_at,updated_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET type=excluded.type, path=excluded.path,
                       niche=excluded.niche, lang=excluded.lang, vertical=excluded.vertical,
                       enabled=excluded.enabled, config=excluded.config, updated_at=excluded.updated_at""",
                  (t["id"], t.get("type", ""), t.get("path", ""), t.get("niche", ""),
                   t.get("lang", ""), t.get("vertical", ""), int(t.get("enabled", True)),
                   json.dumps(t), now, now))

def tenants(enabled_only=False):
    q = "SELECT * FROM tenants" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY id"
    with conn() as c:
        return [dict(r) for r in c.execute(q)]

if __name__ == "__main__":
    conn()
    print(f"platform DB ready: {paths.platform_db()}")
