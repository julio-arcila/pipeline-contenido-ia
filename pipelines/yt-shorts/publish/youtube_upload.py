"""F1/F2/F3: YouTube Data API upload ($0 quota 10k units/day; upload = 1600 units).
- Resumable upload with retries
- Scheduled publish (publishAt)
- F2 compliance: containsSyntheticMedia disclosure (required for realistic AI content)
- F3: multi-language audio tracks are uploaded via YouTube Studio (no public API yet);
  dubbed files are produced by tts.py dub() and listed in the meta JSON for manual attach.
"""
import os, sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import db, paths

ROOT = paths.ROOT
SCOPES = ["https://www.googleapis.com/auth/youtube",             # upload + delete + manage
          "https://www.googleapis.com/auth/yt-analytics.readonly",          # G1: views/retention
          "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"] # G3: revenue (re-auth to enable)

def service(secrets=None, token=None):
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    secrets = secrets or os.environ.get("YT_CLIENT_SECRETS") or paths.secrets_dir() / "youtube_client.json"
    token = token or os.environ.get("YT_TOKEN_FILE") or paths.secrets_dir() / "youtube_token.json"
    secrets, token = str(secrets), str(token)
    creds = None
    if Path(token).exists():
        # Load with the token's GRANTED scopes, not SCOPES: refreshing with scopes the
        # grant never included fails with invalid_scope. Run `auth` to upgrade scopes.
        granted = json.load(open(token)).get("scopes") or SCOPES
        creds = Credentials.from_authorized_user_file(token, granted)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            from google.auth.transport.requests import Request
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(secrets, SCOPES)
            creds = flow.run_local_server(port=0)
        Path(token).parent.mkdir(exist_ok=True)
        Path(token).write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds)

def upload(video_id, master, meta, thumb=None, publish_at=None, privacy="private"):
    """publish_at: ISO8601 UTC for scheduling (privacy must stay private until then).
    Idempotent: if this video already has a yt_id, skip re-upload."""
    from googleapiclient.http import MediaFileUpload
    with db.conn() as c:
        row = c.execute("SELECT yt_id FROM videos WHERE id=?", (video_id,)).fetchone()
    if row and row["yt_id"]:
        print(f"[publish] {video_id} already uploaded: https://youtu.be/{row['yt_id']} — skipping")
        return row["yt_id"]
    yt = service()
    body = {
        "snippet": {"title": meta["title"][:100], "description": meta["description"],
                    "tags": meta.get("tags", [])[:15], "defaultLanguage": "es",
                    "categoryId": "27"},  # Education; adjust per niche
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False,
                   # F2: AI-generated content disclosure (YouTube policy 2024+)
                   "containsSyntheticMedia": True},
    }
    if publish_at:
        body["status"]["publishAt"] = publish_at
    media = MediaFileUpload(master, mimetype="video/mp4", resumable=True, chunksize=8 << 20)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    attempt = 0
    while resp is None:  # resumable with exponential backoff
        try:
            _, resp = req.next_chunk()
        except Exception as ex:
            attempt += 1
            if attempt > 5:
                raise
            time.sleep(2 ** attempt)
    yt_id = resp["id"]
    # record immediately — a later non-fatal failure must never trigger a duplicate upload
    with db.conn() as c:
        c.execute("UPDATE videos SET yt_id=?, status=?, published_at=? WHERE id=?",
                  (yt_id, "published" if privacy == "public" else "scheduled",
                   time.time(), video_id))
    if thumb:
        try:
            yt.thumbnails().set(videoId=yt_id, media_body=MediaFileUpload(thumb)).execute()
            print(f"[publish] thumbnail set")
        except Exception as ex:
            print(f"[publish] ⚠ thumbnail skipped: {str(ex)[:120]}")
            print("[publish]   → custom thumbnails need phone verification: https://youtube.com/verify")
    db.add_cost(video_id, "publish", "api_units", 1600, 0.0, {"yt_id": yt_id})
    print(f"[publish] {video_id} -> https://youtu.be/{yt_id} ({privacy})")
    print("[publish] F3: attach dub tracks in Studio > Subtitles/Audio if produced.")
    return yt_id

def delete(yt_ids):
    yt = service()
    for vid in yt_ids:
        yt.videos().delete(id=vid).execute()
        print(f"[publish] deleted {vid}")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "delete":
        delete(sys.argv[2:])
        sys.exit(0)
    vid = sys.argv[1]
    out = paths.out_dir()
    meta = json.load(open(out / f"{vid}.meta.json"))
    thumbs = sorted((out / "thumbs").glob(f"thumb-{vid}-*.jpg"))
    upload(vid, str(out / f"{vid}.mp4"), meta,
           thumb=str(thumbs[0]) if thumbs else None,
           publish_at=os.environ.get("PUBLISH_AT"))
