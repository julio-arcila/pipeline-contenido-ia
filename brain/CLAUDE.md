# Wiki Schema (B3) — how the LLM brain is organized

This file lives at `brain/CLAUDE.md` (shared). Each tenant's brain is at
`brain/tenants/<tenant-id>/`; cross-tenant learning promotes to `brain/verticals/<niche>/`
and `brain/global/`. The orchestrator (OpenCode CLI) reads this schema first, then the
tenant's `index.md`, then only the pattern/niche/format files relevant to the current
decision. `sources/` is immutable raw data (B1) — never edit; reference it by hash.

## File types

### patterns/*.md — proven patterns (hooks, pacing, retention tricks)
```yaml
---
id: pat-<slug>
status: active | probation | expired
confidence: 0.0-1.0            # from our own analytics (G1), not vibes
evidence: [sources/<file>#<id>, yt:<videoId>]
first_seen: YYYY-MM-DD
last_validated: YYYY-MM-DD     # lint flags if > 45 days old
ttl_days: 45
contradicts: [pat-...]         # lint flags unresolved contradictions
---
## Pattern
<what it is, when to use>
## Rules
- <actionable rule>
```

### niches/*.md — niche cards
`demand` (trends slope), `supply` (competing channels), `rpm_est`, `arbitrage` (EN→ES gap),
`status: testing|scaling|dead`, linked evidence.

### formats/*.md — repeatable video formats
`length_sec`, `structure` (beat sheet), `cost_est_usd`, `production: <produce recipe>`.

### index.md — the map
Table of all active patterns/niches/formats with confidence + last_validated. The
orchestrator loads ONLY this + the top-k relevant cards (token budget).

### log.md — append-only decision log
`YYYY-MM-DD | decision | arm (bandit) | model | cost | outcome (filled by analytics)`
Never rewrite history; corrections are new entries.

## Write rules for the LLM
1. A claim without `evidence:` is demoted to `probation`.
2. Pattern with zero validating uploads in `ttl_days` → `expired` (by lint).
3. Contradictions must reference each other in `contradicts:` until resolved by data.
4. Every number in the wiki traces to `sources/` or the metrics table.
