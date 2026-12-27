#!/usr/bin/env python3
"""Rebuild the installable app icons from src/logo.png. Needs ffmpeg. Run: python3 make_icons.py

The logo is a navy disc on white corners. An app icon is cut to a circle or a rounded square by the
launcher, so its field runs navy to every edge (conv-686) and the globe keeps padding inside a circle
crop (conv-687). The maskable file holds a smaller globe, inside the W3C safe zone (40% radius).
logo.png itself stays a disc: the page shows it round.
"""
import math
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
NAVY = (0, 36, 91)  # the logo's own field
GLOBE = 0.33        # just outside the globe (radius 0.314 of the width): everything beyond is field
# name -> (size, globe diameter as a share of the icon)
ICONS = {
    "icon-512.png": (512, 0.66),
    "icon-192.png": (192, 0.66),
    "apple-touch-icon.png": (180, 0.66),
    "icon-maskable-512.png": (512, 0.58),
}
LOGO_GLOBE = 0.629  # globe diameter in logo.png


def ffmpeg(args, data=None):
    return subprocess.run(["ffmpeg", "-v", "error", *args], input=data, check=True, stdout=subprocess.PIPE).stdout


def field_to_the_edge():
    """logo.png as raw rgb24 with everything around the globe painted navy -> (bytes, width)."""
    raw = bytearray(ffmpeg(["-i", os.path.join(SRC, "logo.png"), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]))
    w = math.isqrt(len(raw) // 3)
    assert w * w * 3 == len(raw), "logo.png is not square"
    c = (w - 1) / 2
    for y in range(w):
        for x in range(w):
            if math.hypot(x - c, y - c) > GLOBE * w:
                raw[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(NAVY)
    return bytes(raw), w


def main():
    raw, w = field_to_the_edge()
    navy = "0x%02x%02x%02x" % NAVY
    for name, (size, globe) in ICONS.items():
        side = round(w * LOGO_GLOBE / globe)  # crop (or pad) the field so the globe gets its share
        fit = (f"crop={side}:{side}" if side <= w else f"pad={side}:{side}:-1:-1:{navy}")
        out = os.path.join(SRC, name)
        ffmpeg(["-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{w}", "-i", "-",
                "-vf", f"format=gbrp,{fit},scale={size}:{size}:flags=lanczos,format=rgb24",
                "-frames:v", "1", out], raw)
        shutil.copy(out, os.path.join(ROOT, name))
        print(name)


if __name__ == "__main__":
    main()
