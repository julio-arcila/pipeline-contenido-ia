"""D3: music/SFX $0 — replaces Suno/Epidemic, avoids Content ID problems entirely.

Sources (drop files into assets/music/):
  - YouTube Audio Library (free, Content-ID-safe by definition)
  - incompetech.net (Kevin MacLeod, CC-BY 4.0 — credit in description)
Fallback if library empty: ffmpeg-generated ambient pad (safe, original).
"""
import sys, subprocess, random
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
import paths

ROOT = paths.ROOT
LIB = paths.assets_dir() / "music"

def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def pick(duration_sec, out):
    tracks = list(LIB.glob("*.mp3")) + list(LIB.glob("*.m4a"))
    out = Path(out)
    if tracks:
        src = random.choice(tracks)
        # loop/trim to duration, fade out last 2s, duck to -22 LUFS-ish level
        subprocess.run([ffmpeg(), "-y", "-stream_loop", "-1", "-i", str(src),
                        "-t", str(duration_sec), "-af",
                        f"volume=0.18,afade=t=out:st={max(0, duration_sec-2)}:d=2",
                        "-c:a", "aac", str(out)], capture_output=True, check=True)
        print(f"[music] library: {src.name} ({duration_sec}s)")
        return {"file": str(out), "credit": f"Music: {src.stem} (see assets/music/CREDITS)"}
    # fallback: soft ambient pad from detuned sines (original, Content-ID-safe)
    subprocess.run([ffmpeg(), "-y",
                    "-f", "lavfi", "-i", f"sine=frequency=110:duration={duration_sec}",
                    "-f", "lavfi", "-i", f"sine=frequency=164.81:duration={duration_sec}",
                    "-f", "lavfi", "-i", f"sine=frequency=220:duration={duration_sec}",
                    "-filter_complex",
                    "[0][1][2]amix=inputs=3,volume=0.06,tremolo=f=0.15:d=0.4,"
                    f"afade=t=out:st={max(0, duration_sec-2)}:d=2",
                    "-c:a", "aac", str(out)], capture_output=True, check=True)
    print(f"[music] fallback pad generated ({duration_sec}s)")
    return {"file": str(out), "credit": ""}

if __name__ == "__main__":
    print(pick(int(sys.argv[1]) if len(sys.argv) > 1 else 45, paths.data_dir() / "music-test.aac"))
