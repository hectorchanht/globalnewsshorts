#!/usr/bin/env python3
"""Seams of the source-diversity gate (conv-625). Run: python3 tests/test_source_gate.py"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build  # noqa: E402
import clip_gate  # noqa: E402
import source_gate as g  # noqa: E402
from site_pages import published  # noqa: E402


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


class BuildOutput(unittest.TestCase):
    """What build.py writes for a small catalogue whose text needs escaping everywhere."""
    TITLE = 'Oil & gas: "5 < 7" talks'

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        src, cls.dist = os.path.join(cls.tmp, "src"), os.path.join(cls.tmp, "dist")
        os.makedirs(os.path.join(src, "videos"))
        for name in ("logo.png", "favicon.svg", "sw.js", "site.webmanifest"):
            shutil.copy(os.path.join(ROOT, "src", name), src)
        with open(os.path.join(src, "indexnow.key"), "w") as f:
            f.write("abc123\n")
        clips = []
        for n, slug in enumerate(("with-words", "no-words")):
            clips.append({"slug": slug, "title": cls.TITLE, "hook": "a & b", "description": "c < d",
                          "src_file": f"{slug}.mp4", "duration_s": 65, "duration_iso": "PT1M5S", "aspect": "9:16",
                          "upload_date": f"2026-12-0{n + 1}", "source": "Desk", "tags": ["Oil", "South Asia"]})
            with open(os.path.join(src, "videos", f"{slug}.mp4"), "wb") as f:
                f.write(b"v" * (10 + n))
            with open(os.path.join(src, f"poster-{slug}.jpg"), "wb") as f:
                f.write(b"p")
        with open(os.path.join(src, "transcripts.json"), "w") as f:
            json.dump({"with-words": [{"start": 0, "end": 1.5, "text": "R&D --> <b>"},
                                      {"start": 3661.25, "end": 3662, "text": "later"}]}, f)
        news = [{"slug": "story", "title": cls.TITLE, "summary": "s & t", "why": "w < x", "categories": ["World"],
                 "published_at": "2026-12-03", "sources": [{"name": "A & B", "url": "https://a.example/?x=1&y=2"}]}]
        with mock.patch.multiple(build, SRC=src, DIST=cls.dist, CLIPS=clips, NEWS=news, _CAPTION_SLUGS=set()), \
                mock.patch.object(clip_gate, "check_clips", lambda *a, **k: ({}, 0, 0)), \
                mock.patch.object(g, "check", lambda *a: ([], [], {}, {})), \
                contextlib.redirect_stdout(io.StringIO()):
            build.build()

    def read(self, *path):
        with open(os.path.join(self.dist, *path), encoding="utf-8") as f:
            return f.read()

    def test_the_sitemap_is_valid_and_lists_exactly_the_pages_written(self):
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        locs = [e.text for e in ET.fromstring(self.read("sitemap.xml")).iter(ns + "loc")]
        pages = set()
        for d, _, names in os.walk(self.dist):
            rel = os.path.relpath(d, self.dist).replace(os.sep, "/")
            if "index.html" in names and not rel.startswith("embed"):       # embeds are noindex
                pages.add(build.SITE + ("/" if rel == "." else f"/{rel}/"))
        self.assertEqual(sorted(locs), sorted(pages))

    def test_the_feed_is_valid_and_each_clip_carries_its_video(self):
        items = {i.findtext("link").split("/")[-2]: i for i in ET.fromstring(self.read("feed.xml")).iter("item")}
        self.assertEqual(set(items), {"story", "with-words", "no-words"})
        self.assertEqual({i.findtext("title") for i in items.values()}, {self.TITLE})
        self.assertEqual(items["story"].findtext("pubDate"), "Thu, 03 Dec 2026 12:00:00 +0000")
        self.assertIsNone(items["story"].find("enclosure"))
        for slug, size in (("with-words", "10"), ("no-words", "11")):
            self.assertEqual(items[slug].find("enclosure").attrib, {
                "url": f"{build.SITE}/videos/{slug}.mp4", "length": size, "type": "video/mp4"})
            self.assertEqual(os.path.getsize(os.path.join(self.dist, "videos", slug + ".mp4")), int(size))
            self.assertTrue(os.path.exists(os.path.join(self.dist, "posters", slug + ".jpg")))

    def test_pages_escape_their_text_and_carry_their_structured_data(self):
        for path, kind, name in (("clips/with-words", "VideoObject", "name"), ("news/story", "NewsArticle", "headline")):
            page = self.read(path, "index.html")
            self.assertIn("<h1>Oil &amp; gas: &quot;5 &lt; 7&quot; talks</h1>", page)
            self.assertIn(f'<link rel="canonical" href="{build.SITE}/{path}/">', page)
            data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))
            self.assertEqual((data["@type"], data[name]), (kind, self.TITLE))
        self.assertIn('href="https://a.example/?x=1&amp;y=2"', self.read("news", "story", "index.html"))

    def test_captions_exist_only_where_there_is_a_transcript(self):
        self.assertEqual(self.read("captions", "with-words.vtt"),
                         "WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nR&amp;D -> &lt;b>\n\n"
                         "01:01:01.250 --> 01:01:02.000\nlater\n\n")
        self.assertEqual(os.listdir(os.path.join(self.dist, "captions")), ["with-words.vtt"])
        for top in ("clips", "embed"):
            self.assertIn('src="/captions/with-words.vtt"', self.read(top, "with-words", "index.html"))
            self.assertNotIn("<track", self.read(top, "no-words", "index.html"))

    def test_search_index_llms_and_indexnow_key(self):
        index = json.loads(self.read("search-index.json"))
        self.assertEqual([e["url"] for e in index], ["/clips/with-words/", "/clips/no-words/", "/news/story/"])
        self.assertIn("later", index[0]["text"])
        for e in index:
            self.assertIn(f"({build.SITE}{e['url']})", self.read("llms.txt"))
        self.assertEqual(self.read("abc123.txt"), "abc123")


class NewsFile(unittest.TestCase):
    def load(self, text):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        with open(os.path.join(tmp, "news.json"), "w") as f:
            f.write(text)
        out = io.StringIO()
        with mock.patch.object(build, "SRC", tmp), contextlib.redirect_stdout(out):
            return build.load_news(), out.getvalue()

    def test_newest_first_and_an_incomplete_story_is_left_out_loudly(self):
        story = {"slug": "a", "title": "t", "summary": "s", "published_at": "2026-12-01"}
        news, said = self.load(json.dumps([story, {**story, "slug": "b", "published_at": "2026-12-02"},
                                           {**story, "slug": "half", "summary": ""}]))
        self.assertEqual([n["slug"] for n in news], ["b", "a"])
        self.assertIn("'half'", said)

    def test_an_unreadable_file_warns(self):
        for text in ("[{", "{}"):
            news, said = self.load(text)
            self.assertEqual(news, [])
            self.assertIn("WARNING", said)


class ClipsFile(unittest.TestCase):
    """src/clips.json is read when build.py is imported, so each case loads a copy of it in its own folder."""

    def load(self, text):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        os.makedirs(os.path.join(tmp, "src"))
        shutil.copy(build.__file__, tmp)
        shutil.copy(os.path.join(build.SRC, "theme-init.js"), os.path.join(tmp, "src"))
        with open(os.path.join(tmp, "src", "clips.json"), "w") as f:
            f.write(text)
        spec = importlib.util.spec_from_file_location("build_copy", os.path.join(tmp, "build.py"))
        module, out = importlib.util.module_from_spec(spec), io.StringIO()
        with contextlib.redirect_stdout(out):
            spec.loader.exec_module(module)
        return [c["slug"] for c in module.CLIPS], out.getvalue()

    def test_clips_follow_the_built_in_ones_and_never_replace_them(self):
        built_in = self.load("[]")[0]
        self.assertIn("fauci-pleads-the-fifth", built_in)
        slugs, said = self.load(json.dumps([{"slug": "b"}, {"slug": built_in[0]}, {"title": "no slug"}, {"slug": "a"}]))
        self.assertEqual(slugs, built_in + ["b", "a"])
        self.assertEqual(said, "")

    def test_an_unreadable_file_is_named(self):
        self.assertIn("WARNING: clips.json unreadable", self.load("[{")[1])

    # BUG: only that warning is printed, so the build goes on with the few built-in clips, exits 0, and the
    # site loses every other clip. Drop the decorator with the fix.
    @unittest.expectedFailure
    def test_an_unreadable_file_stops_the_build(self):
        with self.assertRaises((SystemExit, ValueError)):
            self.load("[{")


class OneButtonLook(unittest.TestCase):
    """conv-676: every page takes its buttons from /buttons.css, which the build writes."""

    def test_published_file_is_what_the_build_writes(self):
        with open(os.path.join(ROOT, "buttons.css")) as f:
            self.assertEqual(f.read(), build.BUTTONS_CSS)

    def test_pages_link_it_and_every_button_wears_it(self):
        self.assertIn('href="/buttons.css"', build.head("t", "d", "https://x.example/"))
        self.assertNotIn("button{", build.CSS)
        for name, page in published("index.html", "404.html", "about", "clips", "news", "tags"):
            self.assertIn('href="/buttons.css"', page, name)
            self.assertEqual(page.count("<button"), page.count('<button class="btn'), name)


if __name__ == "__main__":
    unittest.main(verbosity=2, warnings="ignore")     # build.py leaves closing its files to Python
