"""LLM gateway — all model calls pass through here (terminal-first via OpenCode CLI).

Roles route to opencode-go models by cost/quality balance:
  cheap    -> bulk tasks (comment mining, SEO metadata, wiki lint)
  balanced -> orchestration + scripts (default)
  strong   -> optional quality bump for final scripts

Gateway controls:
  - per-tenant daily budget guard (DAILY_LLM_USD from tenant TOML; 0 = unlimited,
    which is fine while COST_PER_1K is 0 on the free tier)
  - cost logged to the tenant costs table per call (G2)
  - single place to add fallbacks / provider routing when outgrowing opencode-go
"""
import subprocess, os, re, time, json, sys
sys.path.insert(0, os.path.dirname(__file__))
import db

MODELS = {
    "cheap":    os.environ.get("LLM_MODEL_CHEAP",    "opencode-go/deepseek-v4-flash"),
    "balanced": os.environ.get("LLM_MODEL_BALANCED", "opencode-go/kimi-k2.6"),
    "strong":   os.environ.get("LLM_MODEL_STRONG",   "opencode-go/glm-5.2"),
}
# opencode-go per-token prices unknown/free-tier -> track units; usd=0 unless billed plan
COST_PER_1K = {"cheap": 0.0, "balanced": 0.0, "strong": 0.0}

def budget_ok():
    """Per-tenant daily LLM spend cap. 0/unset = unlimited (free tier)."""
    cap = float(os.environ.get("DAILY_LLM_USD", "0") or 0)
    return cap <= 0 or db.spend_today() < cap

def run(prompt, role="balanced", video_id=None, stage=None, timeout=600, files=None):
    """Run a prompt through `opencode run`. Returns text output."""
    if not budget_ok():
        raise RuntimeError(f"LLM daily budget cap reached for tenant "
                           f"({os.environ.get('DAILY_LLM_USD')} USD). Raise budgets.daily_llm_usd "
                           f"in the tenant TOML or wait until tomorrow.")
    model = MODELS[role]
    cmd = ["opencode", "run", prompt, "--model", model]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = (p.stdout or "").strip()
    if p.returncode != 0:
        raise RuntimeError(f"opencode failed ({model}): {p.stderr.strip()[:500]}")
    # log usage: count ~tokens (chars/4) as units; usd per table (0 on free tier)
    units = max(1, (len(prompt) + len(out)) // 4)
    usd = units / 1000 * COST_PER_1K[role]
    db.add_cost(video_id, stage or "llm", "llm_tokens", units, usd,
                {"model": model, "role": role, "sec": round(time.time() - t0, 1)})
    return out

def run_json(prompt, role="balanced", **kw):
    """Ask for strict JSON and parse it (strips code fences if present)."""
    out = run(prompt + "\n\nRespond with ONLY valid JSON, no markdown fences.", role=role, **kw)
    m = re.search(r"(\{.*\}|\[.*\])", out, re.S)
    return json.loads(m.group(1))

if __name__ == "__main__":
    print(run("Reply with the single word: ok", role="cheap"))
