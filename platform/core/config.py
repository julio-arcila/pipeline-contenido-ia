"""Tenant config loader (TOML, stdlib tomllib) + env export for run.sh.

Tenant TOML schema (tenants/<kind>/<slug>.toml):
  id, type, query, lang, niche, vertical, enabled
  [budgets]  max_video_cost_usd, daily_llm_usd (0 = unlimited, fine on free tier)
  [models]   llm_cheap, llm_balanced, llm_strong, video_volume, video_narrative,
             video_dialogue, tts, thumb
  [schedule] daily_hour, signals_every_hours   (consumed by scheduler tick)

Precedence: environment variable > tenant TOML > built-in default.
`python config.py env <tenant>` prints `export KEY=VALUE` lines — run.sh evals them
so stage scripts keep reading plain env vars.
"""
import os, sys, shlex, tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths

# toml key -> (env var, default)
ENV_MAP = {
    "query":          ("NICHE_QUERY", "curiosidades historia"),
    "lang":           ("TENANT_LANG", "es"),
    "niche":          ("DEFAULT_NICHE", "curiosidades-historia"),
    "budgets.max_video_cost_usd": ("MAX_VIDEO_COST_USD", "2.0"),
    "budgets.daily_llm_usd":     ("DAILY_LLM_USD", "0"),
    "models.llm_cheap":     ("LLM_MODEL_CHEAP", "opencode-go/deepseek-v4-flash"),
    "models.llm_balanced":  ("LLM_MODEL_BALANCED", "opencode-go/kimi-k2.6"),
    "models.llm_strong":    ("LLM_MODEL_STRONG", "opencode-go/glm-5.2"),
    "models.video_volume":    ("FAL_MODEL_VOLUME", "fal-ai/ltxv-13b-098-distilled"),
    "models.video_narrative": ("FAL_MODEL_NARRATIVE", "fal-ai/kling-video/v2.5-turbo/pro/text-to-video"),
    "models.video_dialogue":  ("FAL_MODEL_DIALOGUE", "fal-ai/veo3.1/fast"),
}


def _dig(cfg, dotted, default=None):
    cur = cfg
    for k in dotted.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def file_for(tenant_id):
    hits = list(paths.tenants_dir().glob(f"*/{tenant_id}.toml"))
    if not hits:
        raise SystemExit(f"no tenant config for '{tenant_id}' under tenants/ — "
                         f"run: scripts/onboard-tenant --id {tenant_id} ...")
    return hits[0]


def load(tenant_id=None):
    tenant_id = tenant_id or paths.tenant()
    with open(file_for(tenant_id), "rb") as f:
        cfg = tomllib.load(f)
    cfg.setdefault("id", tenant_id)
    return cfg


def get(tenant_id, dotted, default=None):
    return _dig(load(tenant_id), dotted, default)


def env_lines(tenant_id):
    """export lines for run.sh. Existing env vars win over the TOML."""
    cfg = load(tenant_id)
    lines = [f"export PIPELINE_TENANT={shlex.quote(tenant_id)}"]
    for dotted, (env, default) in ENV_MAP.items():
        if env in os.environ:
            continue
        val = _dig(cfg, dotted, default)
        lines.append(f"export {env}={shlex.quote(str(val))}")
    return lines


if __name__ == "__main__":
    cmd, tid = sys.argv[1], sys.argv[2]
    if cmd == "env":
        print("\n".join(env_lines(tid)))
    elif cmd == "get":
        print(get(tid, sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else ""))
    else:
        raise SystemExit("usage: config.py env|get <tenant> [key] [default]")
