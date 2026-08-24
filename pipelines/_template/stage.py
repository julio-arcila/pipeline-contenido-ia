"""Stage contract for a new pipeline type — copy this folder as pipelines/<type>/.

A pipeline TYPE is six stages; a pipeline INSTANCE is a tenant TOML pointing at it.
Stages communicate only through the tenant runtime dir + DB — never shared memory.

Rules:
  1. Bootstrap platform access with the two lines below (paths, db, llm, config).
  2. All tenant state goes through paths.* (never hardcode data/ out/ wiki/).
  3. Log every spend via db.add_cost(video_id, stage, kind, units, usd).
  4. Raw external data is immutable: write once under brain/sources, hash-addressed
     (see yt-shorts/signals/yt_scrape.py save_raw for the pattern).
  5. Fail loudly: raise on unrecoverable errors — the scheduler handles retries/DLQ.
  6. Keep the stage runnable standalone: `python <stage>.py <args>` for debugging.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "platform" / "core"))
import paths, db, llm, config  # noqa: F401  (the standard stage toolkit)


def run(**kw):
    """Stage entry point. Called by run.sh / scheduler with tenant env already set."""
    raise NotImplementedError


if __name__ == "__main__":
    run()
