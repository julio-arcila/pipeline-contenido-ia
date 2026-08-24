# Pipeline Validation & Upgrades (free/cheapest-first)

Validated against the original `pipeline-contenido-ia.mermaid.txt`. Verdict: the architecture
is sound (signals → wiki brain → bandit decision → production → assembly → publish → feedback).
The original stack overspends at almost every stage. This build keeps the design and swaps
components for free/cheap ones, terminal-first (no n8n), orchestrated by OpenCode.

## Upgrade table

| Node | Original | Cost/mo | **Upgraded to** | Cost |
|---|---|---|---|---|
| A1/A4 | Apify · Firecrawl | $49–299 | **yt-dlp** search + full-metadata enrich (views/subs velocity 48–72h computed ourselves) | $0 |
| A2 | VidIQ | $10–50 | **pytrends** (YouTube search index, geo-split US vs ES) | $0 |
| A3 | manual arbitrage | – | trends.py slope compare ES vs EN + yt-dlp ES-supply count | $0 |
| A5 | "LLM a escala" (paid API) | $20+ | Reddit anonymous JSON + **opencode-go/deepseek-v4-flash** (bulk) | $0* |
| A6 | Whisper API · YT Transcript API | $10+ | **yt-dlp subs first → faster-whisper local fallback** | $0 |
| B1–B3 | (design) | – | Kept: immutable `wiki/sources/` (hash-addressed) + markdown cards + CLAUDE.md schema + index + log | $0 |
| B4 | (design) | – | lint_wiki.py: TTL expiry in pure Python; contradictions via cheap LLM | $0 |
| C1 | Claude orchestrador | $30–100+ | **OpenCode CLI + opencode-go/kimi-k2.6** (balanced) | $0* |
| C2 | bandit | – | epsilon-greedy on SQLite (ε=0.20), reward = net USD from G3 | $0 |
| C3 | model per piece | – | router: LTX (volume) → Kling (narrative/dialogue); budget guard `MAX_VIDEO_COST_USD` | guarded |
| D1 | Veo 3.1 / Kling 3.0 default | $$$ | **Default LTX-Video (~$0.02/s)**; escalate only by format. Dry-run placeholder clips without `FAL_KEY`. Local ComfyUI = $0 but **not viable on this Intel i7/16GB** — swap on M-series 32GB+ | ~$0.1–0.5/video |
| D2 | ElevenLabs | $5–330 | **edge-tts** (neural ES voices, free) — upgrade to EL only when revenue justifies | $0 |
| D3 | Suno · Epidemic | $10–24 | **YT Audio Library / incompetech (CC-BY)** + ffmpeg pad fallback → zero Content ID risk | $0 |
| D4 | ThumbnailTest (A/B) | $20+ | **Pillow templates + YouTube native "Test & Compare"** (built-in A/B) | $0 |
| E1 | Shotstack · Remotion | $20+ | **local FFmpeg** (imageio-ffmpeg static binary in venv): concat, captions, ducking, loudnorm | $0 |
| E2 | (LLM) | – | cheap-role LLM polish of title/description/tags | $0 |
| F1 | YT Data API | $0 | kept (upload = 1600 of 10k free daily units) | $0 |
| F2 | disclosure | – | kept: `containsSyntheticMedia=True` on upload (required 2024+ policy) | $0 |
| F3 | ElevenLabs Dubbing | $$$ | **cheap-LLM translate + edge-tts per lang**; attach tracks in Studio (no public API yet) | $0 |
| G1 | YT Analytics API | $0 | kept → metrics table → bandit reward + wiki log (closes loop) | $0 |
| G2 | cost tracking | – | costs table: llm_tokens, video_sec, tts_chars, api_units per video | $0 |
| G3 | rentabilidad neta | – | `db.pnl()`: revenue − cost per niche/format; feeds wiki + bandit | $0 |
| H1 | n8n / Temporal | $5–50 | **run.sh + cron**: SQLite job queue, retries w/ backoff, logs, ntfy.sh alerts | $0 |
| H2 | Git | $0 | kept: wiki versioned in this repo | $0 |

\* opencode-go free tier; if you move to a billed plan, `COST_PER_1K` in `src/common/llm.py` is where prices plug in — units are already logged.

## Honest constraints (validated against this machine)
- **No local video-gen here**: Intel i7-9750H, 16GB, no GPU → fal.ai LTX is the cheapest *viable* D1. ComfyUI/Wan2.1 only makes sense on Apple-silicon 32GB+.
- **Disk**: 22GB free — fine for venv + masters; set a retention policy on `data/` if volume grows.
- **YouTube multi-audio**: no public API → Studio manual step (documented in publish output).
- **Reddit/Trends rate limits**: built-in sleeps; if blocked, set official Reddit API creds later.

## Expected cost per video (typical Short, 6 beats)
| piece | cost |
|---|---|
| LLM (decide+seo+dub) | $0 (opencode-go free tier) |
| TTS | $0 (edge-tts) |
| Video 6×~6s LTX @ ~$0.02/s | ~$0.72 |
| Music / thumbs / ffmpeg / YT API | $0 |
| **Total** | **< $1** (vs ~$8–15 with the original stack) |

## Runbook
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # optional: FAL_KEY, NTFY_TOPIC
./run.sh yt-curiosidades-es auth                 # one-time YouTube OAuth (per tenant)
./run.sh yt-curiosidades-es fal-auth --test-clip # fal.ai key: free validation + one real 4s clip (~$0.08)
./run.sh yt-curiosidades-es signals              # query comes from the tenant TOML
./run.sh yt-curiosidades-es decide               # -> runtime/tenants/<id>/data/decision-<id>.json
./run.sh yt-curiosidades-es produce  <id>
./run.sh yt-curiosidades-es assemble <id>
./run.sh yt-curiosidades-es publish  <id>        # uploads private/scheduled w/ synthetic-content flag
./run.sh yt-curiosidades-es analytics && ./run.sh yt-curiosidades-es status
crontab crontab.example       # automation (replaces n8n)
```

## Factory layout (multi-tenant)
- `platform/` — control plane: `scheduler.py` (job queue + workers + DLQ), `registry.py`
  (tenant registry), `lint_wiki.py`, `core/` (paths, config, tenant DB, LLM gateway w/ budget caps)
- `pipelines/<type>/` — stage code per pipeline type (yt-shorts today; web-pages next)
- `tenants/**/*.toml` — one file per channel/site: niche, lang, budgets, models, schedule
- `brain/` — shared schema (`CLAUDE.md`), `global|verticals/` shared learning, `tenants/<id>/` per-channel wiki
- `runtime/` — gitignored state: `platform.db` (jobs+registry) + `tenants/<id>/{data,out,logs}`
- `secrets/<id>/` — per-tenant credentials (gitignored)
- New channel: `./run.sh onboard --id yt-<slug> --type yt-shorts --niche <n> --query "<q>" --lang es`
