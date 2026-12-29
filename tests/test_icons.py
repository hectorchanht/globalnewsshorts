#!/usr/bin/env python3
"""App icons: one dark field to every edge, globe inside a circle crop (conv-686/687).
Needs ffmpeg. Run: python3 tests/test_icons.py"""
import contextlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import make_icons  # noqa: E402

ICONS = ["icon-192.png", "icon-512.png", "apple-touch-icon.png", "icon-maskable-512.png"]


def pixels(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                         check=True, stdout=subprocess.PIPE).stdout
    w = math.isqrt(len(raw) // 4)
    return raw, w


def read(name):
    with open(os.path.join(ROOT, name), "rb") as f:
        return f.read()


class Icons(unittest.TestCase):
    def test_one_field_and_the_globe_survives_a_circle_crop(self):
        for name in ICONS:
            with self.subTest(name):
                raw, w = pixels(os.path.join(ROOT, "src", name))
                c, field, reach = (w - 1) / 2, raw[:4], 0
                self.assertEqual(field[3], 255, "transparent corner")
                self.assertLess(max(field[:3]), 110, "the field is not dark")
                for i in range(w * w):
                    p = raw[i * 4:i * 4 + 4]
                    if max(abs(a - b) for a, b in zip(p, field)) > 24:
                        reach = max(reach, math.hypot(i % w - c, i // w - c) / w)
                self.assertGreater(reach, 0.25, "no globe")
                self.assertLess(reach, 0.40 if "maskable" in name else 0.46, "artwork outside the circle crop")

    def test_make_icons_writes_both_copies_of_every_icon(self):
        with tempfile.TemporaryDirectory() as root:
            src = os.path.join(root, "src")
            os.makedirs(src)
            shutil.copy(os.path.join(ROOT, "src", "logo.png"), src)
            with mock.patch.multiple(make_icons, ROOT=root, SRC=src), contextlib.redirect_stdout(io.StringIO()):
                make_icons.main()
            self.assertEqual(sorted(make_icons.ICONS), sorted(ICONS))
            for name, (size, globe) in make_icons.ICONS.items():
                with self.subTest(name):
                    raw, w = pixels(os.path.join(src, name))
                    self.assertEqual(w, size)
                    with open(os.path.join(src, name), "rb") as a, open(os.path.join(root, name), "rb") as b:
                        self.assertEqual(a.read(), b.read())
                    c, reach = (w - 1) / 2, 0
                    for i in range(w * w):
                        if max(abs(a - b) for a, b in zip(raw[i * 4:i * 4 + 3], make_icons.NAVY)) > 24:
                            reach = max(reach, math.hypot(i % w - c, i // w - c) / w)
                    self.assertAlmostEqual(reach, globe / 2, delta=0.02)      # navy to the edge, globe at its size
                    self.assertLess(reach, 0.32 if "maskable" in name else 0.36, "globe too large for its crop")

    def test_served_copy_is_the_source_copy(self):
        for name in ICONS + ["site.webmanifest"]:
            self.assertEqual(read(name), read("src/" + name), name)

    def test_every_manifest_icon_is_published_and_built(self):
        icons = json.loads(read("src/site.webmanifest"))["icons"]
        self.assertTrue([i for i in icons if i.get("purpose") == "maskable"], "no maskable icon")
        allow, build = json.loads(read("_routes.json"))["exclude"], read("build.py").decode()
        for i in icons:
            self.assertIn(i["src"], allow)  # not on the allowlist = 404 on the live site
            self.assertIn(f'"{i["src"][1:]}"', build)


if __name__ == "__main__":
    unittest.main()
