"""Scheduler — worker loop over the platform job queue (replaces per-tenant cron at scale).

Usage:
  scheduler.py enqueue <tenant> <stage> <cmd...>   queue a job
  scheduler.py --once                              run all due jobs, exit
  scheduler.py --daemon [--interval 30]            loop forever
  scheduler.py tick                                enqueue due tenant work from TOML schedules
  scheduler.py status                              queue overview

Jobs run sequentially (one worker): at 200+ videos/day, add workers and/or move
heavy stages off-box — the queue contract doesn't change. Failed jobs retry with
exponential backoff, then land in the DLQ (status='dead') with an ntfy alert.
"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import paths, platform_db as pdb, config

INTERVAL = int(os.environ.get("SCHED_INTERVAL", "30"))


def alert(msg):
    topic = os.environ.get("NTFY_TOPIC", "")
    if topic:
        try:
            urllib.request.urlopen(f"https://ntfy.sh/{topic}", data=msg.encode(), timeout=5)
        except Exception:
            pass
    print(f"[scheduler] ALERT: {msg}")


def run_job(j):
    """Execute one queued job's shell command with the tenant env wired up."""
    if not pdb.claim(j["id"]):
        return
    cmd = json.loads(j["payload"])["cmd"]
    tenant = j["tenant"]
    env = os.environ.copy()
    env["PIPELINE_TENANT"] = tenant
    if tenant:
        for line in config.env_lines(tenant):
            kv = line[len("export "):]
            k, v = kv.split("=", 1)
            env.setdefault(k, v.strip("'").strip('"'))
    print(f"[scheduler] job {j['id']} [{tenant}/{j['stage']}]: {cmd}")
    t0 = time.time()
    p = subprocess.run(cmd, shell=True, cwd=paths.ROOT, env=env,
                       capture_output=True, text=True, timeout=3600)
    ok = p.returncode == 0
    status = pdb.complete(j["id"], ok, (p.stderr or p.stdout).strip()[-400:] or None)
    print(f"[scheduler] job {j['id']} -> {status} ({time.time()-t0:.0f}s)")
    if p.stdout.strip():
        print("  " + "\n  ".join(p.stdout.strip().splitlines()[-5:]))
    if status == "dead":
        alert(f"job {j['id']} [{tenant}/{j['stage']}] DEAD after {j['max_attempts']} attempts: {cmd}")


def once():
    due = pdb.due_jobs()
    if not due:
        print("[scheduler] no due jobs")
    for j in due:
        run_job(j)
    return len(due)


def tick():
    """Enqueue tenant work that is due per [schedule] in each tenant TOML.

    Skeleton policy: for each enabled tenant, if no successful 'daily' job exists
    in the last `daily_every_hours` (default 20h), enqueue one daily pipeline run.
    """
    now = time.time()
    for t in pdb.tenants(enabled_only=True):
        cfg = json.loads(t["config"])
        every = float((cfg.get("schedule") or {}).get("daily_every_hours", 20)) * 3600
        with pdb.conn() as c:
            last = c.execute(
                "SELECT MAX(updated_at) t FROM jobs WHERE tenant=? AND stage='daily' AND status='done'",
                (t["id"],)).fetchone()["t"] or 0
        if now - last >= every:
            jid = pdb.job("daily", {"cmd": f"./run.sh {t['id']} daily"}, tenant=t["id"], max_attempts=2)
            print(f"[tick] enqueued daily for {t['id']} (job {jid})")


def status():
    print("QUEUE:", json.dumps(pdb.queue_stats()))
    with pdb.conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id,tenant,stage,status,attempts,datetime(updated_at,'unixepoch','localtime') t"
            " FROM jobs ORDER BY updated_at DESC LIMIT 15")]
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    pdb.conn()
    args = sys.argv[1:]
    if not args or args[0] == "status":
        status()
    elif args[0] == "enqueue":
        tid, stage, cmd = args[1], args[2], " ".join(args[3:])
        print(f"job {pdb.job(stage, {'cmd': cmd}, tenant=tid)} enqueued")
    elif args[0] == "tick":
        tick()
    elif args[0] == "--once":
        once()
    elif args[0] == "--daemon":
        print(f"[scheduler] daemon up (interval {INTERVAL}s)")
        while True:
            try:
                tick()
                once()
            except Exception as ex:
                print(f"[scheduler] loop error: {ex}")
            time.sleep(INTERVAL)
    else:
        sys.exit(__doc__)
