#!/usr/bin/env bash
# H1: terminal orchestrator — replaces n8n/Temporal. Queues via SQLite jobs table,
# retries with backoff, logs to logs/, optional free alerts via ntfy.sh.
set -uo pipefail
cd "$(dirname "$0")"
PY=.venv/bin/python
[ -f .env ] && set -a && . ./.env && set +a
mkdir -p logs
LOG="logs/run-$(date +%Y%m%d-%H%M%S).log"

alert() {  # free push alerts (optional): NTFY_TOPIC=mytopic in .env
  [ -n "${NTFY_TOPIC:-}" ] && curl -fs -m 5 -d "$1" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null 2>&1 || true
}

step() {  # step <name> <retries> <cmd...>
  local name="$1" retries="$2"; shift 2
  local jid
  jid=$($PY -c "import sys; sys.path.insert(0,'src/common'); import db; print(db.job('$name', {'cmd':'$*'}))")
  for i in $(seq 1 "$retries"); do
    echo "── [$name] attempt $i $(date +%H:%M:%S)" | tee -a "$LOG"
    if "$@" 2>&1 | tee -a "$LOG"; then
      $PY -c "import sys; sys.path.insert(0,'src/common'); import db; db.set_job($jid,'done')"
      return 0
    fi
    sleep $((i * 10))
  done
  $PY -c "import sys; sys.path.insert(0,'src/common'); import db; db.set_job($jid,'failed', 'see $LOG')"
  alert "PIPELINE FAIL [$name] — see $LOG"
  echo "!! [$name] FAILED after $retries attempts" | tee -a "$LOG"
  return 1
}

usage() {
  cat <<EOF
Usage: ./run.sh <command>
  signals "<query>"   Stage 1: scrape + trends + reddit + (optional) transcribe URL
  decide              Stage 3: bandit + orchestrator -> data/decision-<id>.json
  produce <decision.json>   Stage 4: TTS + video clips + music + thumbnails
  assemble <decision.json>  Stage 5: ffmpeg master + SEO meta
  auth                YouTube OAuth setup wizard (one-time; opens browser)
  fal-auth [--test-clip]   fal.ai key wizard (D1; free validation, optional real clip)
  publish <video_id>  Stage 6: YouTube upload (private/scheduled by default)
  analytics           Stage 7: pull metrics, feed bandit, P&L report
  lint [--fix]        Wiki lint (B4)
  costs [video_id]    Cost report (G2)
  daily               Full loop: signals -> decide -> produce -> assemble (no publish)
  status              Jobs + bandit + P&L overview
EOF
}

cmd="${1:-help}"; shift || true
case "$cmd" in
  signals)
    q="${1:-curiosidades historia}"
    step yt-scan 2   $PY src/signals/yt_scrape.py "$q" || exit 1
    step trends  2   $PY src/signals/trends.py "$q" || true
    step reddit  2   $PY src/signals/reddit_mine.py || true
    [ -n "${TRANSCRIBE_URL:-}" ] && step transcribe 1 $PY src/signals/transcribe.py "$TRANSCRIBE_URL" || true
    ;;
  decide)
    step decide 2 $PY src/decide/decide.py || exit 1
    ls -t data/decision-*.json | head -1
    ;;
  produce)
    d="$1"; vid=$($PY -c "import json;print(json.load(open('$d'))['video_id'])")
    step tts       2 $PY src/produce/tts.py "$d" || exit 1
    step video-gen 2 $PY src/produce/video_gen.py "$d" || exit 1
    step thumbnail 1 $PY src/produce/thumbnail.py "$d" || true
    alert "produced $vid"
    ;;
  assemble)
    step assemble 2 $PY src/assemble/assemble.py "$1" || exit 1
    ;;
  auth)
    $PY src/publish/setup_youtube.py "$@"
    ;;
  fal-auth)
    $PY src/produce/setup_fal.py "$@"
    ;;
  publish)
    [ -f "${YT_TOKEN_FILE:-secrets/youtube_token.json}" ] || {
      echo "YouTube not authed yet — run: ./run.sh auth"; exit 1; }
    step publish 3 $PY src/publish/youtube_upload.py "$1" || exit 1
    alert "published $1"
    ;;
  analytics)
    step analytics 2 $PY src/analytics/analytics.py || true
    $PY src/analytics/analytics.py --report
    ;;
  lint)   $PY src/wiki/lint_wiki.py "$@" ;;
  costs)  $PY src/analytics/costs.py "$@" ;;
  status)
    $PY -c "
import sys; sys.path.insert(0,'src/common'); import db, json
with db.conn() as c:
    jobs=[dict(r) for r in c.execute('SELECT stage,status,attempts,datetime(updated_at,\"unixepoch\",\"localtime\") t FROM jobs ORDER BY updated_at DESC LIMIT 10')]
print('JOBS:', json.dumps(jobs, indent=1))
print('BANDIT:', json.dumps(db.bandit_stats(), indent=1))
print('PNL:', json.dumps(db.pnl(), indent=1))"
    ;;
  daily)
    q="${1:-$(cat data/current-niche.txt 2>/dev/null || echo 'curiosidades historia')}"
    ./run.sh signals "$q" || exit 1
    d=$(./run.sh decide | tail -1) || exit 1
    ./run.sh produce "$d" || exit 1
    ./run.sh assemble "$d" || exit 1
    echo "READY TO PUBLISH: $d (run: ./run.sh publish <video_id>)"
    alert "daily ready: $d"
    ;;
  *) usage ;;
esac
