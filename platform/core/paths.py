"""Tenant-aware path resolution — the single place that knows the factory layout.

Layout:
  platform/           control plane (scheduler, registry, core libs)
  pipelines/<type>/   stage code (no state)
  tenants/<kind>/<slug>.toml   tenant configs
  brain/tenants/<id>/ per-tenant wiki   brain/global|verticals/ shared learning
  runtime/tenants/<id>/{data,out,logs}  tenant state (gitignored)
  runtime/platform.db                   control-plane DB (jobs, tenants)
  secrets/<id>/                         tenant credentials (gitignored)
  assets/                               shared fonts/music/branding

Tenant id comes from PIPELINE_TENANT (exported by run.sh). If unset and exactly
one tenant exists, it is used as default — friendly for single-tenant phase.
"""
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def tenants_dir():
    return ROOT / "tenants"


def tenant_ids():
    return sorted(p.stem for p in tenants_dir().glob("*/*.toml"))


def tenant():
    t = os.environ.get("PIPELINE_TENANT", "")
    if t:
        return t
    ids = tenant_ids()
    if len(ids) == 1:
        return ids[0]
    sys.exit("PIPELINE_TENANT not set and tenants found: "
             + (", ".join(ids) or "(none — run scripts/onboard-tenant)")
             + ". Use: ./run.sh <tenant> <command>")


def brain_dir(t=None):
    d = ROOT / "brain" / "tenants" / (t or tenant())
    d.mkdir(parents=True, exist_ok=True)
    return d


def runtime_dir(t=None):
    d = ROOT / "runtime" / "tenants" / (t or tenant())
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir(t=None):
    d = runtime_dir(t) / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def out_dir(t=None):
    d = runtime_dir(t) / "out"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir(t=None):
    d = runtime_dir(t) / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def secrets_dir(t=None):
    d = ROOT / "secrets" / (t or tenant())
    d.mkdir(parents=True, exist_ok=True)
    return d


def tenant_db(t=None):
    return data_dir(t) / "pipeline.db"


def platform_db():
    d = ROOT / "runtime"
    d.mkdir(exist_ok=True)
    return d / "platform.db"


def pipeline_dir(type_):
    return ROOT / "pipelines" / type_


def assets_dir():
    return ROOT / "assets"
