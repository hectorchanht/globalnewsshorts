#!/usr/bin/env python3
"""No page scrolls sideways at 320px (conv-684, WCAG 1.4.10). Run: python3 tests/test_reflow.py

Renders one published page of each kind in headless Chrome, as served and again with a very long
headline in every title. Needs Chrome: set CHROME where it is not found by itself."""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build  # noqa: E402

CHROME = (os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
          or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
WIDTH = 320
LONG = "Internationalization Counterrevolutionaries " + "Unbreakable" * 8

MEASURE = """
const out = {};
for (const f of document.querySelectorAll('iframe')) {
  const d = f.contentDocument, W = %d;
  const wide = () => { const nav = d.querySelector('nav.links');
    return [d.documentElement.scrollWidth, nav ? Math.round(nav.getBoundingClientRect().right) : 0,
            Math.max(0, ...[...d.querySelectorAll('.card,.newscard,.prevnext a')].map(e => Math.round(e.getBoundingClientRect().right)))]; };
  const served = wide();
  d.querySelectorAll('h1,h2,.prevnext .t').forEach(e => { e.textContent = %s; });
  out[f.title] = { served, long: wide() };
}
const p = document.createElement('pre'); p.id = 'out'; p.textContent = JSON.stringify(out); document.body.append(p);
""" % (WIDTH, json.dumps(LONG))


def first(top):
    return next(os.path.join(top, n, "index.html") for n in sorted(os.listdir(os.path.join(ROOT, top)))
                if os.path.exists(os.path.join(ROOT, top, n, "index.html")))


def render(pages):
    frames = ""
    for name in pages:
        with open(os.path.join(ROOT, name)) as f:
            page = f.read()
        page = re.sub(r"<script\b.*?</script>|<link\b[^>]*>", "", page, flags=re.S)
        page = page.replace("</head>", f"<style>{build.BUTTONS_CSS}</style></head>")
        frames += (f'<iframe title="{name}" width="{WIDTH}" height="640" style="border:0" '
                   f'srcdoc="{html.escape(page)}"></iframe>')
    tmp = tempfile.mkdtemp()
    try:
        path = os.path.join(tmp, "t.html")
        with open(path, "w") as f:
            f.write(f'<!DOCTYPE html><meta charset="utf-8"><body>{frames}'
                    f"<script>addEventListener('load', () => {{{MEASURE}}})</script>")
        dom = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--hide-scrollbars", "--no-first-run",
                              f"--user-data-dir={tmp}/profile", "--dump-dom", "file://" + path],
                             capture_output=True, text=True, timeout=60).stdout
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return json.loads(html.unescape(re.search(r'<pre id="out">(.*?)</pre>', dom, re.S).group(1)))


class Reflow(unittest.TestCase):
    def test_no_page_kind_scrolls_sideways_at_320(self):
        pages = ["index.html", "404.html", "about/index.html", "news/index.html", "tags/index.html",
                 first("clips"), first("news"), first("tags")]
        got = render(pages)
        self.assertEqual(sorted(got), sorted(pages))
        bad = {n: r for n, r in got.items() if max(r["served"] + r["long"]) > WIDTH}
        self.assertEqual(bad, {}, "[page scrollWidth, nav right edge, widest card right edge]")

    def test_every_published_page_carries_the_css_of_the_build(self):
        stale = []
        for top in ("index.html", "404.html", "about", "clips", "embed", "news", "tags"):
            path = os.path.join(ROOT, top)
            files = [path] if path.endswith(".html") else [
                os.path.join(d, n) for d, _, names in os.walk(path) for n in names if n.endswith(".html")]
            for name in files:
                with open(name) as f:
                    if build.CSS not in f.read():
                        stale.append(os.path.relpath(name, ROOT))
        self.assertEqual(stale, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
