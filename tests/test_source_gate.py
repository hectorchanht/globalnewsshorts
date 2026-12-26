#!/usr/bin/env python3
"""Seams of the source-diversity gate (conv-625). Run: python3 tests/test_source_gate.py"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build  # noqa: E402
import clip_gate  # noqa: E402
import source_gate as g  # noqa: E402


def item(i, *sources):
    return {"slug": f"s{i}", "published_at": "2026-12-01",
            "sources": [{"name": n, "url": u} for n, u in sources]}


def paper(i, k=0):
    return (f"Paper {i}-{k}", f"https://paper{i}-{k}.example/a")


def mixed(n, start=0):
    return [item(i, paper(i), paper(i, 1)) for i in range(start, start + n)]


FIGURE = ("Senator X", "https://www.instagram.com/senatorx/reel/abc/")


def errors(news, clips=()):
    return " / ".join(g.check(news, list(clips))[0])


class Rule(unittest.TestCase):
    def test_window_from_one_figure_fails(self):
        self.assertIn("@senatorx is the only source of 50/50", errors([item(i, FIGURE) for i in range(50)]))

    def test_a_figure_next_to_other_sources_still_fails(self):
        self.assertIn("@senatorx is a source of 50/50", errors([item(i, FIGURE, paper(i)) for i in range(50)]))

    def test_one_feed_under_many_names_is_one_origin(self):
        names = [("Senator X", "https://x.com/SenatorX/status/1"), ("via @senatorx on Instagram", ""),
                 ("Clip", "https://www.tiktok.com/@senatorx/video/9")]
        self.assertIn("@senatorx is the only source of 50/50",
                      errors([item(i, names[i % 3]) for i in range(50)]))

    def test_limit_is_more_than_half(self):
        half = [item(i, FIGURE) for i in range(25)]
        self.assertEqual(errors(half + mixed(25, 25)), "")
        self.assertIn("26/50", errors(half + [item(25, FIGURE)] + mixed(24, 26)))

    def test_a_wire_passes_beside_others_but_not_alone(self):
        self.assertEqual(errors([item(i, ("Reuters via WTBX", ""), paper(i)) for i in range(50)]), "")
        same = [item(i, ("Reuters via WTBX", ""), ("BusinessWorld (Reuters)", "")) for i in range(50)]
        self.assertIn("Reuters is the only source of 50/50", errors(same))

    def test_only_the_wires_are_excepted(self):
        self.assertIn("BBC is a source of 50/50",
                      errors([item(i, ("BBC News", ""), paper(i)) for i in range(50)]))

    def test_only_the_newest_fifty_count(self):
        old = [dict(item(i, FIGURE), published_at="2026-01-01") for i in range(100, 200)]
        self.assertEqual(errors(old + mixed(50)), "")

    def test_no_source_and_too_few_stories_fail(self):
        self.assertIn("s50: no source on record", errors(mixed(30) + [item(50)]))
        self.assertIn("too few to judge", errors(mixed(9)))
        self.assertIn("too few to judge", errors([]))

    def test_clips_count_too(self):
        clips = [{"slug": f"s{i}", "upload_date": "2026-12-01", "source": "via @senatorx on Instagram"}
                 for i in range(50)]
        self.assertIn("@senatorx is the only source of 50/50", errors([], clips))
        self.assertIn("@senatorx is a source of 50/50", errors(mixed(50), clips))      # same stories, not 100


class Origin(unittest.TestCase):
    def test_names_from_the_catalogue(self):
        for name, want in {
                "Reuters (via SRN News)": "Reuters", "Reuters \u2014 White House dinner report": "Reuters",
                "China Daily Asia (Xinhua)": "Xinhua", "Associated Press via CSI/Netscape News": "Associated Press",
                "France 24 (with AFP)": "france 24", "The New York Times (via ANI)": "the new york times",
                "News9 via YouTube": "news9", "Donald Trump on Truth Social": "donald trump"}.items():
            self.assertEqual(g.origin(name), want, name)

    def test_accounts(self):
        for url, want in {
                "https://truthsocial.com/@realDonaldTrump/posts/1": "@realdonaldtrump",
                "https://someone.substack.com/p/x": "@someone", "https://www.youtube.com/watch?v=1": "",
                "https://www.instagram.com/reel/DbY/": "", "https://www.netflix.com/title/1": "",
                "https://www.reuters.com/world/": ""}.items():
            self.assertEqual(g.account(url), want, url)

    def test_clip_source_line(self):
        self.assertEqual(g.clip_origins({"source": "Global News Shorts \u2014 based on Associated Press, "
                                         "The Guardian and AP reporting. Photo: AP"}),
                         {"Associated Press", "the guardian"})


class Seams(unittest.TestCase):
    def test_build_refuses_a_one_figure_catalogue(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        dist = os.path.join(tmp, "dist")
        with mock.patch.object(build, "NEWS", [item(i, FIGURE) for i in range(50)]), \
                mock.patch.object(build, "CLIPS", []), mock.patch.object(build, "DIST", dist), \
                mock.patch.object(clip_gate, "check_clips", lambda *a, **k: ({}, 0, 0)), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                build.build()
        self.assertIn("one source", str(e.exception))
        self.assertFalse(os.path.exists(dist))

    def test_live_catalogue_passes(self):
        self.assertEqual(g.check(build.NEWS, build.CLIPS)[0], [])



class OneButtonLook(unittest.TestCase):
    """conv-676: every page takes its buttons from /buttons.css, which the build writes."""

    def test_published_file_is_what_the_build_writes(self):
        with open(os.path.join(ROOT, "buttons.css")) as f:
            self.assertEqual(f.read(), build.BUTTONS_CSS)

    def test_pages_link_it_and_every_button_wears_it(self):
        self.assertIn('href="/buttons.css"', build.head("t", "d", "https://x.example/"))
        self.assertNotIn("button{", build.CSS)
        for top in ("index.html", "404.html", "about", "clips", "news", "tags"):
            path = os.path.join(ROOT, top)
            files = [path] if path.endswith(".html") else [
                os.path.join(d, n) for d, _, names in os.walk(path) for n in names if n.endswith(".html")]
            for name in files:
                with open(name) as f:
                    page = f.read()
                self.assertIn('href="/buttons.css"', page, name)
                self.assertEqual(page.count("<button"), page.count('<button class="btn'), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
