#!/usr/bin/env python3
"""Make the ChatGPT plugin's four icons from assets/scrapeguys-icon-512.png.

    python3 scripts/make_chatgpt_plugin_icons.py

Writes chatgpt-plugin/assets/:

* logo.png, icon.png: the ScrapeGuys icon as it is (ion #4CC9FF tile, ink #03131C mark).
  logo.png is 512 px; icon.png, the small composer icon, is 256 px.
* logo-dark.png, icon-dark.png: the same with the two brand colours swapped (ink tile, ion
  mark), for ChatGPT's dark theme.

The swap is exact for an icon drawn in two colours with antialiased edges: every pixel lies on
the line between the two colours, and new = ion + ink - old maps each point of that line to its
mirror image. Needs Pillow (pip install pillow).
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "assets" / "scrapeguys-icon-512.png"
OUT = ROOT / "chatgpt-plugin" / "assets"
ION = (0x4C, 0xC9, 0xFF)
INK = (0x03, 0x13, 0x1C)


def swapped(image: Image.Image) -> Image.Image:
    bands = []
    for band, a, b in zip(image.convert("RGB").split(), ION, INK):
        bands.append(band.point(lambda v, s=a + b: max(0, min(255, s - v))))
    return Image.merge("RGB", bands)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    light = Image.open(SOURCE).convert("RGB")
    if light.size[0] != light.size[1]:
        raise SystemExit(f"{SOURCE} is not square: {light.size}")
    dark = swapped(light)
    for name, image, size in (("logo.png", light, 512), ("logo-dark.png", dark, 512),
                              ("icon.png", light, 256), ("icon-dark.png", dark, 256)):
        if image.size != (size, size):
            image = image.resize((size, size), Image.Resampling.LANCZOS)
        image.save(OUT / name, optimize=True)
        print(f"wrote {(OUT / name).relative_to(ROOT)} ({size}x{size})")


if __name__ == "__main__":
    main()
