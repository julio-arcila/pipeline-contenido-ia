#!/usr/bin/env bash
# Factory dispatcher: ./run.sh <tenant> <command> [args]
# Tenant config (tenants/**/*.toml) is exported as env vars, then the pipeline
# type's stage scripts run under pipelines/<type>/. Platform ops have no tenant:
#   ./run.sh scheduler|registry|onboard ...
set -uo pipefail
cd "$(dirname "$0")"
PY=.venv/bin/python
CORE=platform/core
[ -f .env ] && set -a && . ./.env && set +a

alert() {  # free push alerts (optional): NTFY_TOPIC=mytopic in .env
  [ -n "${NTFY_TOPIC:-}" ] && curl -fs -m 5 -d "$1" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null 2>&1 || true
}

usage() {
  cat <<EOF
Usage: ./run.sh <tenant> <command> [args]
  signals [query]     Stage 1: scrape + trends + reddit + (optional) TRANSCRIBE_URL
  decide              Stage 3: bandit + orchestrator -> data/decision-<id>.json
  produce <id|json>   Stage 4: TTS + video clips + music + thumbnails
  assemble <id|json>  Stage 5: ffmpeg master + SEO meta
  auth                YouTube OAuth setup wizard for this tenant (one-time)
  fal-auth [--test-clip]   fal.ai key wizard (D1)
  publish <video_id>  Stage 6: YouTube upload (private/scheduled by default)
  analytics           Stage 7: pull metrics, feed bandit, P&L report
  lint [--fix]        Wiki lint (B4) for this tenant's brain
  costs [video_id]    Cost report (G2)
  daily               Full loop: signals -> decide -> produce -> assemble (no publish)
  status              Jobs + bandit + P&L overview

Platform (no tenant):
  scheduler status|tick|--once|--daemon   Job queue worker (platform/scheduler.py)
  registry list|sync|show <id>            Tenant registry
  onboard --id <name> --type <t> ...      New tenant in 5 min (scripts/onboard-tenant)

Example: ./run.sh yt-curiosidades-es daily
EOF
}

# ── platform commands (no tenant) ────────────────────────────────────────────
case "${1:-}" in
  scheduler) shift; exec $PY platform/scheduler.py "$@" ;;
  registry)  shift; exec $PY platform/registry.py "$@" ;;
  onboard)   shift; exec scripts/onboard-tenant "$@" ;;
  help|--help|-h|"") usage; exit 0 ;;
esac

# ── tenant commands ──────────────────────────────────────────────────────────
TENANT="$1"; shift || true
cmd="${1:-help}"; shift || true

# export tenant config as env (PIPELINE_TENANT, NICHE_QUERY, MAX_VIDEO_COST_USD, models...)
CFG=$($PY $CORE/config.py env "$TENANT") || exit 1
eval "$CFG"
TYPE=$($PY $CORE/config.py get "$TENANT" type yt-shorts)
PIPE="pipelines/$TYPE"
[ -d "$PIPE" ] || { echo "unknown pipeline type '$TYPE' for tenant $TENANT"; exit 1; }

mkdir -p "runtime/tenants/$TENANT/logs"
LOG="runtime/tenants/$TENANT/logs/run-$(date +%Y%m%d-%H%M%S).log"
TDATA="runtime/tenants/$TENANT/data"

step() {  # step <name> <retries> <cmd...> — records into the platform job queue
  local name="$1" retries="$2"; shift 2
  local jid
  jid=$($PY -c "import sys; sys.path.insert(0,'$CORE'); import platform_db as p; print(p.job('$name', {'cmd':'$*'}, tenant='$TENANT'))")
  for i in $(seq 1 "$retries"); do
    echo "── [$name] attempt $i $(date +%H:%M:%S)" | tee -a "$LOG"
    if "$@" 2>&1 | tee -a "$LOG"; then
      $PY -c "import sys; sys.path.insert(0,'$CORE'); import platform_db as p; p.set_job($jid,'done')"
      return 0
    fi
    sleep $((i * 10))
  done
  $PY -c "import sys; sys.path.insert(0,'$CORE'); import platform_db as p; p.complete($jid, False, 'see $LOG')"
  alert "FAIL [$TENANT/$name] — see $LOG"
  echo "!! [$name] FAILED after $retries attempts" | tee -a "$LOG"
  return 1
}

# resolve a bare video id or filename to the tenant's decision JSON
decision_json() {
  local d="$1"
  [ -f "$d" ] && { echo "$d"; return; }
  [ -f "$TDATA/$d" ] && { echo "$TDATA/$d"; return; }
  [ -f "$TDATA/decision-$d.json" ] && { echo "$TDATA/decision-$d.json"; return; }
  echo "decision JSON not found for '$d' under $TDATA" >&2; return 1
}

case "$cmd" in
  signals)
    q="${1:-$NICHE_QUERY}"
    step yt-scan 2   $PY $PIPE/signals/yt_scrape.py "$q" || exit 1
    step trends  2   $PY $PIPE/signals/trends.py "$q" || true
    step reddit  2   $PY $PIPE/signals/reddit_mine.py || true
    [ -n "${TRANSCRIBE_URL:-}" ] && step transcribe 1 $PY $PIPE/signals/transcribe.py "$TRANSCRIBE_URL" || true
    ;;
  decide)
    step decide 2 $PY $PIPE/decide/decide.py || exit 1
    ls -t "$TDATA"/decision-*.json | head -1
    ;;
  produce)
    d=$(decision_json "$1") || exit 1
    vid=$($PY -c "import json;print(json.load(open('$d'))['video_id'])")
    step tts       2 $PY $PIPE/produce/tts.py "$d" || exit 1
    step video-gen 2 $PY $PIPE/produce/video_gen.py "$d" || exit 1
    step thumbnail 1 $PY $PIPE/produce/thumbnail.py "$d" || true
    alert "produced $TENANT/$vid"
    ;;
  assemble)
    d=$(decision_json "$1") || exit 1
    step assemble 2 $PY $PIPE/assemble/assemble.py "$d" || exit 1
    ;;
  auth)     $PY $PIPE/publish/setup_youtube.py "$@" ;;
  fal-auth) $PY $PIPE/produce/setup_fal.py "$@" ;;
  publish)
    [ -f "${YT_TOKEN_FILE:-secrets/$TENANT/youtube_token.json}" ] || {
      echo "YouTube not authed yet — run: ./run.sh $TENANT auth"; exit 1; }
    step publish 3 $PY $PIPE/publish/youtube_upload.py "$1" || exit 1
    alert "published $TENANT/$1"
    ;;
  analytics)
    step analytics 2 $PY $PIPE/analytics/analytics.py || true
    $PY $PIPE/analytics/analytics.py --report
    ;;
  lint)   $PY platform/lint_wiki.py "$@" ;;
  costs)  $PY $PIPE/analytics/costs.py "$@" ;;
  status)
    $PY -c "
import sys; sys.path.insert(0,'$CORE')
import db, platform_db as pdb, json
print('JOBS:', json.dumps(pdb.queue_stats()))
print('BANDIT:', json.dumps(db.bandit_stats(), indent=1))
print('PNL:', json.dumps(db.pnl(), indent=1))"
    ;;
  daily)
    ./run.sh "$TENANT" signals "${1:-}" || exit 1
    d=$(./run.sh "$TENANT" decide | tail -1) || exit 1
    ./run.sh "$TENANT" produce "$d" || exit 1
    ./run.sh "$TENANT" assemble "$d" || exit 1
    echo "READY TO PUBLISH: $d (run: ./run.sh $TENANT publish <video_id>)"
    alert "daily ready: $TENANT/$d"
    ;;
  *) usage ;;
esac
