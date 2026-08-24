"""B4: periodic wiki lint — expires stale patterns, surfaces contradictions, prunes index.

Cheap-LLM pass only for contradiction judgment; expiry logic is pure Python ($0).
Lints the current tenant's brain (PIPELINE_TENANT) — brain/tenants/<id>/.
"""
import re, sys, time, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import llm, paths

WIKI = paths.brain_dir()
DAY = 86400

def parse_card(path):
    text = path.read_text()
    fm = re.match(r"---\n(.*?)\n---", text, re.S)
    meta = {}
    if fm:
        for line in fm.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    return meta, text

def lint(fix=False, use_llm=True):
    now = time.time()
    report = {"expired": [], "stale": [], "contradictions": [], "checked": 0}
    cards = list(WIKI.glob("patterns/*.md")) + list(WIKI.glob("niches/*.md")) + list(WIKI.glob("formats/*.md"))
    metas = {}
    for p in cards:
        meta, _ = parse_card(p)
        metas[p] = meta
        report["checked"] += 1
        lv = meta.get("last_validated", "1970-01-01")
        ttl = int(meta.get("ttl_days", "45"))
        try:
            age = now - time.mktime(time.strptime(lv, "%Y-%m-%d"))
        except ValueError:
            age = 10**9
        if age > ttl * DAY and meta.get("status") == "active":
            report["expired"].append(str(p.relative_to(WIKI)))
            if fix:
                p.write_text(re.sub(r"status: active", "status: expired", p.read_text(), count=1))
        elif age > ttl * DAY / 2:
            report["stale"].append(str(p.relative_to(WIKI)))
    # contradiction pairs that reference each other -> ask cheap LLM to resolve by evidence
    pairs = [(p, m.get("contradicts", "")) for p, m in metas.items() if m.get("contradicts", "") not in ("", "[]")]
    if pairs and use_llm:
        listing = "\n".join(f"- {p.relative_to(WIKI)}: {m}" for p, m in
                            [(pp, metas[pp]) for pp, _ in pairs])
        verdict = llm.run(
            "These wiki cards declare contradictions. For each pair say which to keep, demote, "
            "or merge, judging by evidence freshness. Be terse.\n" + listing,
            role="cheap", stage="wiki-lint")
        report["contradictions"] = verdict.splitlines()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # append to log
    with open(WIKI / "log.md", "a") as f:
        f.write(f"| {time.strftime('%Y-%m-%d')} | lint: {len(report['expired'])} expired, "
                f"{len(report['stale'])} stale | - | cheap | 0.00 | - |\n")
    return report

if __name__ == "__main__":
    lint(fix="--fix" in sys.argv, use_llm="--no-llm" not in sys.argv)
