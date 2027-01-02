#!/usr/bin/env python3
"""The header leaves as you scroll down and is back on any scroll up (conv-763, lint T46).
Run: python3 tests/test_header_scroll.py

Serves the repo and scrolls one page of each kind at 320x640 in headless Chrome, once as served and once with the
CDN blocked. Needs Chrome (set CHROME where it is not found by itself) and the network for the nav package."""
import functools
import http.server
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import unittest

from test_reflow import CHROME, ROOT, first

NAMES = ["index.html", "news/index.html", first("clips"), first("news")]
DRIVER = """<!DOCTYPE html><meta charset="utf-8"><style>body{margin:0;display:flex}iframe{border:0;flex:none}</style>
%s<script>
const wait = ms => new Promise(r => setTimeout(r, ms));
async function drive(f) {
  const w = f.contentWindow, d = f.contentDocument, bar = d.querySelector('header.top');
  const look = () => { const r = bar.getBoundingClientRect();
    return { links: Math.round(Math.max(...[...bar.querySelectorAll('a')].map(a => a.getBoundingClientRect().right))), top: Math.round(r.top), bottom: Math.round(r.bottom), floating: bar.classList.contains('srn-floating'),
             page: d.documentElement.scrollHeight }; };
  const go = async (dy, n) => { for (let i = 0; i < n; i++) { w.scrollBy({ top: dy, behavior: 'instant' }); await wait(40); }
    await wait(200); return look(); };
  for (let i = 0; i < __TRIES__ && !d.querySelector('.srn-placeholder'); i++) await wait(100);
  return { bound: !!d.querySelector('.srn-placeholder'), start: look(), down: await go(40, 15), up: await go(-30, 1),
           again: await go(40, 6), home: await go(-5000, 1) };
}
addEventListener('load', async () => {
  const out = {};
  await Promise.all([...document.querySelectorAll('iframe')].map(async f => {
    out[f.title] = await drive(f).catch(e => ({ error: String(e) })); }));
  fetch('/__report', { method: 'POST', body: JSON.stringify(out) });
});
</script>"""


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass  # Chrome drops video requests half way


class Handler(http.server.SimpleHTTPRequestHandler):
    page, reports = "", None

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != "/__drive":
            return super().do_GET()
        body = self.page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.reports.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()


def scroll(blocked):
    frames = "".join(f'<iframe title="{n}" width="320" height="640" src="/{n}"></iframe>' for n in NAMES)
    page = DRIVER % frames
    handler = type("H", (Handler,), {"page": page.replace("__TRIES__", "5" if blocked else "100"), "reports": queue.Queue()})
    server = Server(("127.0.0.1", 0), functools.partial(handler, directory=ROOT))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hosts = ["static.cloudflareinsights.com"] + (["cdn.jsdelivr.net"] if blocked else [])
    tmp = tempfile.mkdtemp()
    chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--no-first-run", "--hide-scrollbars",
                               "--window-size=1400,800", f"--user-data-dir={tmp}", "--remote-debugging-port=0",
                               "--host-resolver-rules=" + ",".join(f"MAP {h} ~NOTFOUND" for h in hosts),
                               f"http://127.0.0.1:{server.server_port}/__drive"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return handler.reports.get(timeout=50)
    finally:
        chrome.terminate()
        chrome.wait(10)
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


class HeaderScroll(unittest.TestCase):
    def test_out_on_the_way_down_back_on_any_scroll_up(self):
        got = scroll(blocked=False)
        self.assertEqual(sorted(got), sorted(NAMES))
        for name, r in got.items():
            with self.subTest(name, got=r):
                self.assertNotIn("error", r)
                self.assertTrue(r["bound"], "scroll-reveal-nav is not bound to the header")
                self.assertEqual(r["start"]["top"], 0)
                self.assertLessEqual(r["down"]["bottom"], 0, "600px down the header is still on screen")
                self.assertEqual(r["up"]["top"], 0, "a small scroll up does not bring the header back")
                self.assertLessEqual(r["up"]["links"], 320, "a link of the pinned header is cut off")
                self.assertAlmostEqual(r["up"]["page"], r["down"]["page"], delta=1, msg="the page under the header moved")
                self.assertLessEqual(r["again"]["bottom"], 0, "down again: the header is still on screen")
                self.assertEqual((r["home"]["top"], r["home"]["floating"]), (0, False))

    def test_without_the_package_the_header_scrolls_with_the_page(self):
        for name, r in scroll(blocked=True).items():
            with self.subTest(name, got=r):
                self.assertNotIn("error", r)
                self.assertFalse(r["bound"])
                self.assertLessEqual(r["down"]["bottom"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
