"""fal.ai key wiring wizard (D1). Free key validation + optional $0.08 live test clip.

Usage:  .venv/bin/python pipelines/yt-shorts/produce/setup_fal.py [--test-clip]

Key lives in .env (gitignored) as FAL_KEY=... — never hardcode it.
Get one at https://fal.ai/dashboard/keys (pay-per-use, no subscription).
"""
import json, os, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import paths

ROOT = paths.ROOT
ENV = ROOT / ".env"

def load_key():
    key = os.environ.get("FAL_KEY", "")
    if not key and ENV.exists():
        for line in ENV.read_text().splitlines():
            if line.startswith("FAL_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key

def save_key(key):
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    out, done = [], False
    for line in lines:
        if line.startswith("FAL_KEY="):
            out.append(f"FAL_KEY={key}"); done = True
        else:
            out.append(line)
    if not done:
        out.append(f"FAL_KEY={key}")
    ENV.write_text("\n".join(out) + "\n")
    os.chmod(ENV, 0o600)
    print(f"✓ saved to {ENV} (chmod 600, gitignored)")

def validate(key):
    """$0 check: models endpoint returns 200 with a valid key, 401 without."""
    req = urllib.request.Request("https://api.fal.ai/v1/models?limit=1",
                                 headers={"Authorization": f"Key {key}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200
    except urllib.error.HTTPError as ex:
        return ex.code != 401

def test_clip(key):
    """Real 4s LTX clip — the true end-to-end test (~$0.08)."""
    sys.path.insert(0, str(ROOT / "pipelines" / "yt-shorts" / "produce"))
    os.environ["FAL_KEY"] = key
    import video_gen
    out = paths.data_dir() / "fal-test.mp4"
    est = video_gen.est_cost(os.environ.get("FAL_MODEL_VOLUME",
                                            "fal-ai/ltxv-13b-098-distilled"), 4)
    ans = input(f"Generate ONE real 4s clip (~${est:.2f} charge to your fal balance)? [y/N] ")
    if ans.strip().lower() != "y":
        print("skipped — run with --test-clip when ready")
        return
    t0 = time.time()
    video_gen.fal_clip("Cinematic aerial shot slowly pushing through misty mountains at "
                       "golden hour, volumetric light, photorealistic", 4, out,
                       os.environ.get("FAL_MODEL_VOLUME", "fal-ai/ltxv-13b-098-distilled"))
    size = out.stat().st_size
    print(f"✓ REAL CLIP: {out} ({size//1024} KB, {time.time()-t0:.0f}s wall) — inspect it, "
          f"then run: ./run.sh <tenant> produce <decision.json>")

if __name__ == "__main__":
    key = load_key()
    if not key:
        print("No FAL_KEY found.")
        print("1. Create account + add balance (~$5 is plenty) at https://fal.ai")
        print("2. Create key at https://fal.ai/dashboard/keys")
        key = input("3. Paste key here (or just Enter to abort): ").strip()
        if not key:
            sys.exit(1)
        save_key(key)
    if validate(key):
        print("✓ FAL_KEY valid (auth check passed, $0 spent)")
    else:
        print("✗ key rejected (401). Regenerate at https://fal.ai/dashboard/keys")
        sys.exit(1)
    print(f"Models: volume={os.environ.get('FAL_MODEL_VOLUME','fal-ai/ltxv-13b-098-distilled')}")
    print(f"Budget guard: MAX_VIDEO_COST_USD={os.environ.get('MAX_VIDEO_COST_USD','2.0')}/video")
    if "--test-clip" in sys.argv:
        test_clip(key)
