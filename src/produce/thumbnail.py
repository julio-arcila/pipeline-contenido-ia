"""D4: thumbnails $0 via Pillow templates + 2 A/B variants.
A/B testing itself uses YouTube's free native "Test & Compare" (replaces paid ThumbnailTest).
Optional: swap bg for a fal.ai image model (~$0.003/img) by setting FAL_KEY + THUMB_BG=fal.
"""
import sys, json, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import db
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
W, H = 1280, 720
PALETTES = [((18, 24, 38), (255, 214, 64)), ((120, 18, 18), (255, 255, 255))]  # A, B

def font(size):
    for cand in ["assets/fonts/ArchivoBlack.ttf",
                 "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                 "/System/Library/Fonts/Helvetica.ttc"]:
        if (ROOT / cand).exists() or Path(cand).exists():
            p = str(ROOT / cand) if (ROOT / cand).exists() else cand
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()

def wrap(draw, text, f, maxw):
    words, lines, cur = text.upper().split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if draw.textlength(t, font=f) <= maxw:
            cur = t
        else:
            lines.append(cur); cur = w_
    lines.append(cur)
    return lines

def make(title, workdir, video_id):
    wd = Path(workdir); wd.mkdir(parents=True, exist_ok=True)
    outs = []
    for i, (bg, fg) in enumerate(PALETTES):
        img = Image.new("RGB", (W, H), bg)
        d = ImageDraw.Draw(img)
        # diagonal accent stripe (pattern: high-contrast, big text, no faces needed)
        d.polygon([(W*0.62, 0), (W, 0), (W, H), (W*0.78, H)], fill=tuple(min(255, c+28) for c in bg))
        f = font(96)
        y = H // 2 - 60 * len(wrap(d, title, f, W * 0.58))
        for line in wrap(d, title, f, W * 0.58):
            d.text((60, y), line, font=f, fill=fg, stroke_width=4, stroke_fill=(0, 0, 0))
            y += 120
        out = wd / f"thumb-{video_id}-{chr(65+i)}.jpg"
        img.save(out, quality=92)
        outs.append(str(out))
        print(f"[thumb] variant {chr(65+i)}: {out.name}")
    db.add_cost(video_id, "produce", "thumb", 2, 0.0, {"engine": "pillow", "ab": "yt-test-compare"})
    return outs

if __name__ == "__main__":
    d = json.load(open(sys.argv[1]))
    make(d["title_es"], ROOT / "out" / "thumbs", d["video_id"])
