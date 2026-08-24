"""Tenant registry — syncs tenants/**/*.toml into the platform DB so tenants are queryable.

TOML files remain the human-editable source of truth; the registry table is the
machine-queryable projection (which tenants are enabled, which lose money, etc).

Usage:
  registry.py sync            scan tenants/**/*.toml -> platform.db tenants table
  registry.py list            table of registered tenants
  registry.py show <id>       full config of one tenant
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import paths, platform_db as pdb, config


def sync():
    n = 0
    for f in sorted(paths.tenants_dir().glob("*/*.toml")):
        cfg = config.load(f.stem)
        cfg["path"] = str(f.relative_to(paths.ROOT))
        pdb.upsert_tenant(cfg)
        n += 1
    print(f"[registry] synced {n} tenants -> {paths.platform_db()}")
    return n


def list_():
    rows = pdb.tenants()
    if not rows:
        print("(no tenants — run: scripts/onboard-tenant --id <name> --type yt-shorts ...)")
        return
    print(f"{'id':28} {'type':12} {'niche':24} {'lang':5} {'enabled':7} updated")
    for r in rows:
        import time
        print(f"{r['id']:28} {r['type']:12} {r['niche'][:24]:24} {r['lang']:5} "
              f"{'yes' if r['enabled'] else 'no':7} {time.strftime('%Y-%m-%d', time.localtime(r['updated_at']))}")


if __name__ == "__main__":
    pdb.conn()
    args = sys.argv[1:]
    if not args or args[0] == "list":
        list_()
    elif args[0] == "sync":
        sync()
    elif args[0] == "show":
        print(json.dumps(config.load(args[1]), indent=2))
    else:
        sys.exit(__doc__)
