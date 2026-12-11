#!/usr/bin/env python3
"""Generate the Framed app icons (PWA + Apple touch icon)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

GREEN_TOP = (10, 43, 33)
GREEN_BOTTOM = (19, 75, 56)
GOLD = (201, 162, 39)
CREAM = (246, 241, 227)
PLATE = (201, 162, 39, 46)


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_mark(size: int, scale: float = 1.0) -> Image.Image:
    image = Image.new("RGB", (size, size), GREEN_TOP)
    draw = ImageDraw.Draw(image)

    # Vertical brand gradient.
    for y in range(size):
        draw.line([(0, y), (size, y)], fill=lerp(GREEN_TOP, GREEN_BOTTOM, y / max(1, size - 1)))

    # Work on an RGBA overlay so the gold plate can be translucent.
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    u = size / 512.0 * scale
    cx = size / 2

    outer = 44 * u
    outer_w = 424 * u
    od.rounded_rectangle(
        [cx - outer_w / 2, cx - outer_w / 2, cx + outer_w / 2, cx + outer_w / 2],
        radius=18 * u,
        outline=(*GOLD, 255),
        width=max(2, round(7 * u)),
    )
    inner = 84 * u
    inner_w = 344 * u
    od.rounded_rectangle(
        [cx - inner_w / 2, cx - inner_w / 2, cx + inner_w / 2, cx + inner_w / 2],
        radius=10 * u,
        outline=(233, 226, 207, 175),
        width=max(1, round(3 * u)),
    )
    plate = 150 * u
    plate_w = 212 * u
    od.rounded_rectangle(
        [cx - plate_w / 2, cx - plate_w / 2, cx + plate_w / 2, cx + plate_w / 2],
        radius=8 * u,
        fill=PLATE,
    )

    image = Image.alpha_composite(image.convert("RGBA"), overlay)

    # Serif F, optically centred.
    font = ImageFont.truetype(FONT, round(232 * u))
    fd = ImageDraw.Draw(image)
    box = fd.textbbox((0, 0), "F", font=font)
    fw = box[2] - box[0]
    fh = box[3] - box[1]
    x = (size - fw) / 2 - box[0]
    y = (size - fh) / 2 - box[1] - round(6 * u)
    fd.text((x, y), "F", font=font, fill=(*CREAM, 255))

    return image.convert("RGB")


def save(image: Image.Image, path: Path, size: int) -> None:
    image.resize((size, size), Image.Resampling.LANCZOS).save(path, "PNG", optimize=True)
    print(f"Wrote {path} ({size}x{size})")


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = draw_mark(512)
    save(icon, ASSETS / "icon-512.png", 512)
    save(icon, ASSETS / "icon-192.png", 192)
    save(icon, ASSETS / "apple-touch-icon.png", 180)

    # Maskable: keep everything inside the central 80% safe zone.
    maskable = draw_mark(512, scale=0.72)
    save(maskable, ASSETS / "icon-maskable-512.png", 512)

    # SVG favicon: the same geometry, no raster needed by the browser.
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Framed">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#0a2b21"/>
      <stop offset="1" stop-color="#134b38"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="96" fill="url(#g)"/>
  <rect x="44" y="44" width="424" height="424" rx="18" fill="none" stroke="#c9a227" stroke-width="7"/>
  <rect x="84" y="84" width="344" height="344" rx="10" fill="none" stroke="#e9e2cf" stroke-width="3" opacity=".7"/>
  <rect x="150" y="150" width="212" height="212" rx="8" fill="#c9a227" opacity=".2"/>
  <text x="256" y="352" text-anchor="middle" font-family="Georgia, 'Times New Roman', serif" font-size="232" font-weight="700" fill="#f6f1e3">F</text>
</svg>
"""
    (ASSETS / "icon.svg").write_text(svg)
    print(f"Wrote {ASSETS / 'icon.svg'}")


if __name__ == "__main__":
    main()
