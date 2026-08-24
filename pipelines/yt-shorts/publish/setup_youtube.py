"""YouTube OAuth setup wizard (F1/G1). Automates everything except the two Google-only steps.

Usage:  ./run.sh <tenant> auth        (per-tenant credentials under secrets/<tenant>/)

Flow:
  1. Locate/validate secrets/<tenant>/youtube_client.json (Desktop-type OAuth client)
  2. Run browser OAuth -> secrets/<tenant>/youtube_token.json (all scopes incl. analytics)
  3. Verify: channel identity + analytics scope, print quota + channel summary
"""
import json, os, sys, time, webbrowser
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import paths

ROOT = paths.ROOT
SECRETS = Path(os.environ.get("YT_CLIENT_SECRETS") or paths.secrets_dir() / "youtube_client.json")
TOKEN = Path(os.environ.get("YT_TOKEN_FILE") or paths.secrets_dir() / "youtube_token.json")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from youtube_upload import SCOPES, service

CONSOLE_STEPS = f"""
╔══ MANUAL STEP (Google only — 3 min, one time) ══════════════════════════════╗
  1. Open  https://console.cloud.google.com/projectcreate
     → name it e.g. "content-pipeline" → Create
  2. Enable APIs (open both links, click ENABLE on each):
       https://console.cloud.google.com/apis/library/youtube.googleapis.com
       https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com
  3. OAuth consent screen:
       https://console.cloud.google.com/apis/credentials/consent
     → User type: External → fill app name + your email → Save
     → "Test users": ADD YOUR OWN GMAIL (required while app is unverified)
  4. Credentials:
       https://console.cloud.google.com/apis/credentials
     → + CREATE CREDENTIALS → OAuth client ID → Application type: DESKTOP APP
     → Download JSON → save as:
       {SECRETS}
  Then re-run this wizard. (I can open these pages for you — answer 'y' below.)
╚═════════════════════════════════════════════════════════════════════════════╝
"""

def fail(msg, code=1):
    print(f"✗ {msg}")
    sys.exit(code)

def try_import_from_downloads():
    """Google downloads the client as client_secret_*.json — auto-import it."""
    dl = Path.home() / "Downloads"
    cands = sorted(dl.glob("client_secret_*.apps.googleusercontent.com.json"),
                   key=lambda p: -p.stat().st_mtime)
    if not cands:
        return False
    src = cands[0]
    try:
        j = json.load(open(src))
        if not ("installed" in j or "web" in j):
            return False
    except json.JSONDecodeError:
        return False
    SECRETS.parent.mkdir(exist_ok=True)
    SECRETS.write_text(json.dumps(j, indent=2))
    os.chmod(SECRETS, 0o600)
    print(f"✓ imported {src.name} -> {SECRETS}")
    return True

def step1_client_json():
    if not SECRETS.exists():
        try_import_from_downloads()
    if not SECRETS.exists():
        print(CONSOLE_STEPS)
        ans = input("Open the 4 console pages in your browser now? [y/N] ").strip().lower()
        if ans == "y":
            for u in ["https://console.cloud.google.com/projectcreate",
                      "https://console.cloud.google.com/apis/library/youtube.googleapis.com",
                      "https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com",
                      "https://console.cloud.google.com/apis/credentials/consent",
                      "https://console.cloud.google.com/apis/credentials"]:
                webbrowser.open(u); time.sleep(0.8)
        fail(f"missing {SECRETS} — complete the steps above, then re-run: ./run.sh <tenant> auth")
    try:
        j = json.load(open(SECRETS))
    except json.JSONDecodeError as ex:
        fail(f"{SECRETS} is not valid JSON: {ex}")
    key = "installed" if "installed" in j else ("web" if "web" in j else None)
    if not key or not j[key].get("client_id"):
        fail("JSON doesn't look like an OAuth client. In Credentials, create "
             "'OAuth client ID' → type DESKTOP APP, and download that file.")
    if key == "web":
        print("⚠ This is a 'Web application' client; Desktop type is simpler. Trying anyway.")
    print(f"✓ client JSON ok (project: {j[key].get('project_id', '?')})")

def step2_oauth():
    # stale token without new scopes -> force re-auth
    if TOKEN.exists():
        try:
            t = json.load(open(TOKEN))
            if set(SCOPES) - set(t.get("scopes", [])):
                print("⚠ existing token lacks required scopes (analytics added) — re-authing")
                TOKEN.unlink()
        except json.JSONDecodeError:
            TOKEN.unlink()
    print("Opening browser for Google consent… (log in with the channel's account)")
    yt = service(str(SECRETS), str(TOKEN))   # runs InstalledAppFlow if needed
    print(f"✓ token saved: {TOKEN}")
    return yt

def step3_verify(yt):
    r = yt.channels().list(part="snippet,statistics,status", mine=True).execute()
    items = r.get("items", [])
    if not items:
        fail("OAuth worked but this Google account has NO YouTube channel. "
             "Re-run and pick the account that owns the channel.")
    ch = items[0]
    s, st = ch["snippet"], ch["statistics"]
    print(f"✓ channel: {s['title']} | subs {st.get('subscriberCount','?')} "
          f"| videos {st.get('videoCount','?')}")
    # analytics scope check (cheap query on channel dimension)
    try:
        from googleapiclient.discovery import build
        yta = build("youtubeAnalytics", "v2", credentials=yt._http.credentials)
        yta.reports().query(ids="channel==MINE",
                            startDate=time.strftime("%Y-%m-%d", time.localtime(time.time()-7*86400)),
                            endDate=time.strftime("%Y-%m-%d"), metrics="views").execute()
        print("✓ analytics scope ok (retention/CTR/RPM pulls will work)")
    except Exception as ex:
        print(f"⚠ analytics check failed: {str(ex)[:200]}")
        print("  → make sure YouTube Analytics API is ENABLED (step 2) and re-run auth")
    print("\nQuota: 10,000 units/day free. Upload = 1,600 → ~6 uploads/day. "
          "Analytics queries = 1 unit.")
    print("DONE — you can now: ./run.sh <tenant> publish <video_id>  and  ./run.sh <tenant> analytics")

if __name__ == "__main__":
    if "--verify-only" in sys.argv:
        step3_verify(service(str(SECRETS), str(TOKEN)))
    else:
        step1_client_json()
        step3_verify(step2_oauth())
