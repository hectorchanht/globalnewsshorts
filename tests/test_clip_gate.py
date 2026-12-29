#!/usr/bin/env python3
"""Seams of the clip standard (conv-616, conv-620, conv-622, conv-635). Run: python3 tests/test_clip_gate.py
Needs ffmpeg with drawtext; every video and page here is made on the spot."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build  # noqa: E402
import clip_gate  # noqa: E402
import make_short  # noqa: E402

SCRIPT = ("The harbour reopened on Monday after three weeks. Officials said ships may enter by day. "
          "The local paper printed the order in full on its front page.")
CLIP = {"slug": "harbour-reopens", "src_file": "harbour_reopens_gns.mp4", "upload_date": "2026-12-23"}


def ff(*args):
    subprocess.run([clip_gate.FFMPEG, "-v", "error", "-y", *args], check=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = tempfile.mkdtemp()
        cls.footage = os.path.join(cls.src, "footage.mp4")
        cls.still = os.path.join(cls.src, "still.mp4")
        cls.page = os.path.join(cls.src, "page.png")
        cls.voice = os.path.join(cls.src, "voice.mp3")
        ff("-f", "lavfi", "-i", "testsrc2=s=720x1280:d=8:r=30,hue=s=0", "-pix_fmt", "yuv420p", cls.footage)
        ff("-f", "lavfi", "-i", "color=c=gray:s=720x1280:d=8:r=30", "-pix_fmt", "yuv420p", cls.still)
        ff("-f", "lavfi", "-i", "color=c=0xe8e8e8:s=1000x1400", "-vf",
           "drawgrid=w=1000:h=24:t=8:c=0x303030", "-frames:v", "1", cls.page)
        ff("-f", "lavfi", "-i", "sine=f=220:d=20", cls.voice)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.src)

    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "src"))
        json.dump([], open(os.path.join(self.root, "src", "clips.json"), "w"))
        json.dump({"slugs": []}, open(os.path.join(self.root, "clip-standard-legacy.json"), "w"))
        self.addCleanup(shutil.rmtree, self.root)

    def spec(self):
        return {"slug": CLIP["slug"], "title": "Harbour reopens", "hook": "h", "description": "d",
                "script": SCRIPT, "source": "Global News Shorts", "tags": [], "upload_date": "2026-12-23",
                "standard": clip_gate.STANDARDS[-1], "destinations": ["site", "instagram"],
                "motion": [{"src": self.footage, "kind": "footage", "source_url": "https://example.org/v",
                            "credit": "Port Authority"}],
                "newspaper": {"image": self.page, "publication": "The Example", "date": "2026-12-22",
                              "source_url": "https://example.org/front", "passage": "ships may enter by day",
                              "box": [80, 300, 700, 120]}}

    def make(self, spec):
        """make_short.main() for real, with only the paid voice and the VM-only captions stubbed."""
        path = os.path.join(self.root, "spec.json")
        json.dump(spec, open(path, "w"))
        self.tts = mock.Mock(side_effect=lambda text, out: shutil.copy(self.voice, out) and {})
        real = make_short.run
        src = os.path.join(self.root, "src")
        check = lambda m, c: clip_gate_check(m, c, self.root)
        clip_gate_check = clip_gate.check_manifest
        with mock.patch.multiple(make_short, SRC=src, WORK=os.path.join(self.root, "work"), tts=self.tts,
                                 run=lambda cmd, **k: None if "transcribe.py" in " ".join(cmd) else real(cmd, **k)), \
                mock.patch.object(clip_gate, "check_manifest", check), \
                mock.patch.object(sys, "argv", ["make_short.py", path]):
            make_short.main()

    def registered(self):
        return [c["slug"] for c in json.load(open(os.path.join(self.root, "src", "clips.json")))]


class Pipeline(Base):
    def test_full_clip_passes_and_each_missing_artefact_fails(self):
        self.make(self.spec())
        self.assertEqual(self.registered(), [CLIP["slug"]])
        clips = json.load(open(os.path.join(self.root, "src", "clips.json")))
        self.assertEqual(clip_gate.check_clips(clips, self.root, remeasure=1)[0], {})

        path = os.path.join(self.root, "src", "manifests", CLIP["slug"] + ".json")
        good = json.load(open(path))

        def errors(change):
            m = copy.deepcopy(good)
            change(m)
            json.dump(m, open(path, "w"))
            return " / ".join(clip_gate.check_clips(clips, self.root)[0].get(CLIP["slug"], []))

        self.assertIn("no newspaper highlight", errors(lambda m: m.pop("newspaper")))
        self.assertIn("no motion source", errors(lambda m: m.pop("motion")))
        self.assertIn("never measured", errors(lambda m: m.pop("measured")))
        self.assertIn("static picture", errors(lambda m: m["measured"].update(frozen_s=4)))
        self.assertIn("fast cut", errors(lambda m: m["measured"].update(shortest_shot_s=0.5)))
        self.assertIn("no highlight visible", errors(lambda m: m["measured"].update(highlight_share=0)))
        # conv-622: the run names the standard it followed
        self.assertIn("no standard reference", errors(lambda m: m.pop("standard")))
        self.assertIn("not a known revision", errors(lambda m: m.update(standard="my own idea")))
        # conv-620: Instagram is vertical 9:16
        wide = {"width": 1280, "height": 720}
        self.assertIn("1280x720 is not 9:16", errors(lambda m: m["measured"].update(wide)))
        self.assertIn("1080x1350 is not 9:16", errors(lambda m: m["measured"].update(width=1080, height=1350)))
        self.assertIn("frame size was never measured", errors(lambda m: m["measured"].pop("width")))
        self.assertIn("video changed", errors(lambda m: m["video"].update(sha256="0")))
        self.assertIn("page changed", errors(lambda m: m["newspaper"].update(sha256="0")))
        os.remove(path)
        self.assertIn("no manifest", " / ".join(clip_gate.check_clips(clips, self.root)[0][CLIP["slug"]]))

    def test_spec_without_an_artefact_stops_before_the_paid_voice(self):
        for key in ("newspaper", "motion", "standard"):
            spec = self.spec()
            del spec[key]
            with self.assertRaises(SystemExit) as e:
                self.make(spec)
            self.assertIn("CLIP GATE FAIL", str(e.exception))
            self.tts.assert_not_called()
            self.assertEqual(self.registered(), [])

    def test_only_a_clip_kept_off_instagram_may_be_wide(self):
        wide = {"frozen_s": 0, "shortest_shot_s": 9, "highlight_share": 1, "width": 1280, "height": 720}
        self.assertEqual(clip_gate.judge(wide, ["site"]), [])
        for dest in (["instagram"], ["site", "instagram"], None, []):    # undeclared = Instagram
            self.assertIn("not 9:16", " ".join(clip_gate.judge(wide, dest)), dest)
        spec = self.spec()
        for bad in (["instagarm"], "site", [], [["site"]]):
            spec["destinations"] = bad
            self.assertIn("destinations", " ".join(clip_gate.check_sources(spec)), bad)

    def test_a_wide_render_is_refused_before_it_is_registered(self):
        with mock.patch.multiple(make_short, W=1280, H=720), self.assertRaises(SystemExit) as e:
            self.make(self.spec())
        self.assertIn("1280x720 is not 9:16", str(e.exception))
        self.assertEqual(self.registered(), [])

    def test_newspaper_material_is_a_real_traceable_report(self):        # conv-635
        def errors(**change):
            spec = self.spec()
            spec["newspaper"].update(change)
            return " / ".join(clip_gate.check_sources(spec))
        self.assertEqual(errors(), "")
        self.assertEqual(errors(kind="scan", passage="War ends"), "")
        self.assertEqual(errors(passage="AI-generated images flood election"), "")     # news about AI is news
        self.assertEqual(errors(date="2026-12-24"), "")                                # already tomorrow in the east
        # a generated page fails without a source, and also with one
        self.assertIn("AI-generated", errors(kind="ai", publication="", date="", source_url=""))
        self.assertIn("source_url is missing", errors(kind="ai", publication="", date="", source_url=""))
        for bad in ({"kind": "ai"}, {"generated": True}, {"credit": "AI-generated front page"},
                    {"publication": "Midjourney"}, {"image": "stable_diffusion_page.png"}):
            self.assertIn("AI-generated", errors(**bad), bad)
        for bad in ("yesterday", "December 2026", "2026-13-40", "20261222"):
            self.assertIn("issue date", errors(date=bad), bad)
        self.assertIn("no such issue", errors(date="2026-12-25"))
        for bad in ("https://", "front page", "https://nowhere"):
            self.assertIn("must link", errors(source_url=bad), bad)
        self.assertIn("our own site", errors(source_url="https://www.globalnewsshorts.com/news/x/"))
        for stamp in ("BREAKING NEWS", "Exclusive!", "TOP SECRET", "***"):
            self.assertIn("is a stamp", errors(passage=stamp), stamp)

    def test_repeated_stamp_asset_fails(self):                            # conv-635
        stamp = {"image": "stamp.png", "sha256": "ab", "publication": "The Example", "date": "2026-12-22",
                 "source_url": "https://example.org/2", "passage": "Port order takes effect Monday"}
        spec = self.spec()
        spec["overlays"] = [stamp]
        self.assertEqual(clip_gate.check_sources(spec), [])
        for again in (stamp, {**stamp, "image": "copy.png", "passage": "Other words here"},
                      {**stamp, "image": "copy.png", "sha256": "cd"}):
            spec["overlays"] = [stamp, again]
            self.assertIn("overlays[1] repeats", " ".join(clip_gate.check_sources(spec)))
        spec["overlays"] = [{"image": "stamp.png"}]
        self.assertIn("overlays[0].source_url is missing", " ".join(clip_gate.check_sources(spec)))
        spec["overlays"] = [stamp]
        with self.assertRaises(SystemExit) as e:
            self.make(spec)
        self.assertIn("draws no overlays", str(e.exception))

    def test_generated_page_and_reused_passage_stop_before_the_paid_voice(self):      # conv-635
        fake = os.path.join(self.root, "fake.png")
        real = open(self.page, "rb").read()
        with open(fake, "wb") as f:
            f.write(real + b"http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia")
        spec = self.spec()
        spec["newspaper"]["image"] = fake
        with self.assertRaises(SystemExit) as e:
            self.make(spec)
        self.assertIn("its own metadata says so", str(e.exception))
        self.tts.assert_not_called()

        self.make(self.spec())
        with self.assertRaises(SystemExit) as e:
            self.make({**self.spec(), "slug": "second-story"})
        self.assertIn("already shown in harbour-reopens", str(e.exception))
        self.tts.assert_not_called()
        self.assertEqual(self.registered(), [CLIP["slug"]])

        # and the same faults in clips that went around make_short.py
        src = os.path.join(self.root, "src")
        first = json.load(open(os.path.join(src, "manifests", CLIP["slug"] + ".json")))
        json.dump({**first, "slug": "second-story"}, open(os.path.join(src, "manifests", "second-story.json"), "w"))
        clips = [{**CLIP, "slug": "second-story", "upload_date": "2026-12-24"}, CLIP]
        failed = clip_gate.check_clips(clips, self.root)[0]
        self.assertEqual(list(failed), ["second-story"])
        self.assertIn("already shown in harbour-reopens", " ".join(failed["second-story"]))
        shutil.copy(fake, os.path.join(src, "newspapers", first["newspaper"]["image"]))
        self.assertIn("its own metadata", " ".join(clip_gate.check_clips([CLIP], self.root)[0][CLIP["slug"]]))

    def test_the_page_keeps_the_link_it_was_fetched_from(self):           # conv-635
        url = "https://img.example.org/2026/12/22/the-example.png"
        real = make_short.fetch
        spec = self.spec()
        spec["newspaper"]["image"] = url
        with mock.patch.object(make_short, "fetch", lambda src, out: real(self.page if src == url else src, out)):
            self.make(spec)
        m = json.load(open(os.path.join(self.root, "src", "manifests", CLIP["slug"] + ".json")))
        self.assertEqual(m["newspaper"]["image_url"], url)

    def test_a_still_is_not_a_motion_source(self):
        spec = self.spec()
        spec["motion"][0]["src"] = self.still
        with self.assertRaises(SystemExit) as e:
            self.make(spec)
        self.assertIn("still", str(e.exception))
        self.tts.assert_not_called()

    def test_ai_footage_must_say_so(self):
        spec = self.spec()
        spec["motion"][0]["kind"] = "ai"
        self.assertIn("AI-generated", " ".join(clip_gate.check_sources(spec)))
        spec["motion"][0]["credit"] = "AI-generated illustration"
        self.assertEqual(clip_gate.check_sources(spec), [])

    def test_box_outside_the_page_is_refused(self):
        spec = self.spec()
        spec["newspaper"]["box"] = [600, 300, 700, 120]
        with self.assertRaises(SystemExit) as e:
            self.make(spec)
        self.assertIn("outside", str(e.exception))

    def test_build_refuses_a_clip_without_a_manifest(self):
        with mock.patch.object(build, "CLIPS", build.CLIPS + [CLIP]), \
                mock.patch.object(build, "DIST", os.path.join(self.root, "dist")):
            with self.assertRaises(SystemExit) as e:
                build.build()
        self.assertIn("build refused", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, "dist")))


class Picture(Base):
    def test_still_and_fast_cuts_are_read_from_the_picture(self):
        self.assertGreater(clip_gate.motion_of(self.still)[0], 7)
        frozen, shots, _ = clip_gate.motion_of(self.footage)
        self.assertLessEqual(frozen, clip_gate.MAX_FROZEN_S)
        self.assertEqual(shots, 1)
        cuts = os.path.join(self.src, "cuts.mp4")
        ff("-f", "lavfi", "-i", "color=white:s=360x640:d=4:r=30", "-f", "lavfi", "-i", "color=black:s=360x640:d=4:r=30",
           "-filter_complex", "[0][1]overlay=enable='lt(mod(t,1),0.5)'", "-pix_fmt", "yuv420p", cuts)
        self.assertLess(clip_gate.motion_of(cuts)[2], clip_gate.MIN_SHOT_S)
        self.assertLess(clip_gate.highlight_share(self.footage, 2), clip_gate.MIN_HIGHLIGHT)


    def test_shape_is_what_the_viewer_sees(self):
        self.assertEqual(clip_gate.shape_of(self.footage), (720, 1280))
        # 720x1280 stored, but the pixels are stretched to a 16:9 picture
        stretched = os.path.join(self.src, "stretched.mp4")
        ff("-i", self.footage, "-t", "1", "-vf", "setsar=256/81", stretched)
        w, h = clip_gate.shape_of(stretched)
        self.assertAlmostEqual(w / h, 16 / 9, places=2)
        # 1280x720 stored, turned upright by the player
        flat, upright = os.path.join(self.src, "flat.mp4"), os.path.join(self.src, "upright.mp4")
        ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:d=1:r=30", "-pix_fmt", "yuv420p", flat)
        self.assertEqual(clip_gate.shape_of(flat), (1280, 720))
        ff("-display_rotation", "90", "-i", flat, "-c", "copy", upright)
        self.assertEqual(clip_gate.shape_of(upright), (720, 1280))


class SafeZone(Base):
    """Our words stay clear of the app's own tabs, caption and buttons, and of the passage."""
    TITLE5 = "Ukraine Hits Kerch Bridge With More Than 200 Drones and Missiles as Russia Attacks"
    TITLE6 = ("Ukraine Hits Kerch Bridge With More Than 200 Drones and Missiles as Russian Attacks "
              "Kill Four in Zaporizhzhia")
    CAPTION3 = "The Revolutionary Guards announced further missile strikes Thursday"
    LONG = "Intergovernmental representatives characteristically misunderstood telecommunications infrastructure responsibilities"

    def rows(self, video, at, hit, w=make_short.W, h=make_short.H):
        """(first, last) row and (first, last) column holding a pixel for which hit(r, g, b)."""
        raw = subprocess.run([clip_gate.FFMPEG, "-v", "error", "-ss", str(at), "-i", video, "-frames:v", "1",
                              "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        self.assertEqual(len(raw), w * h * 3)
        px = [i // 3 for i in range(0, len(raw), 3) if hit(*raw[i:i + 3])]
        self.assertTrue(px, "nothing drawn")
        ys, xs = [i // w for i in px], [i % w for i in px]
        return (min(ys), max(ys)), (min(xs), max(xs))

    def ink(self, title, caption):
        """Where the text really lands: the overlay drawn on a black frame."""
        out = os.path.join(self.root, "ink.mp4")
        with mock.patch.object(make_short, "WORK", self.root):
            graph = make_short.overlay("ink", title, [(0, 1, caption)], [0, 1])
        ff("-f", "lavfi", "-i", f"color=black:s={make_short.W}x{make_short.H}:d=1:r=30",
           "-filter_complex", graph, "-map", "[vout]", "-pix_fmt", "yuv420p", out)
        return self.rows(out, 0.5, lambda r, g, b: max(r, g, b) > 70)

    def test_the_zone_is_the_showcase_standard(self):
        self.assertGreaterEqual(make_short.SAFE_TOP * 1920 / make_short.H, 200)
        self.assertGreaterEqual((make_short.H - make_short.SAFE_BOTTOM) * 1920 / make_short.H, 450)

    def test_longest_headline_and_caption_stay_inside(self):
        lines = lambda text, *a: len(make_short.fit(text, *a)[0])
        head = (make_short.HEAD_WRAP, make_short.HEAD_SIZE, 99)
        self.assertEqual((lines(self.TITLE5, *head), lines(self.TITLE6, *head)), (5, 6))
        self.assertEqual(lines(self.CAPTION3, make_short.CAP_WRAP, make_short.CAP_SIZE, 99), 3)
        for title, caption in ((self.TITLE5, self.CAPTION3), (self.TITLE6, self.LONG)):
            self.assertEqual(make_short.check_layout(title, [caption]), [])
            (top, bottom), (left, right) = self.ink(title, caption)
            self.assertGreaterEqual(top, make_short.SAFE_TOP)
            self.assertLessEqual(bottom, make_short.SAFE_BOTTOM)
            self.assertGreaterEqual(left, 20)
            self.assertLessEqual(right, make_short.W - 20)

    def test_every_headline_published_so_far_would_fit(self):
        for c in json.load(open(os.path.join(ROOT, "src", "clips.json"))):
            self.assertEqual(make_short.check_layout(c["title"], [self.LONG]), [], c["title"])

    def test_text_outside_the_zone_is_refused_before_the_paid_voice(self):
        # the positions used until 2026-12-23
        for name, old in (("KICKER_Y", 46), ("HEAD_Y", 104), ("CAP_Y", 946), ("DOMAIN_Y", 1242)):
            with mock.patch.object(make_short, name, old):
                with self.assertRaises(SystemExit) as e:
                    self.make({**self.spec(), "title": self.TITLE5})
                self.assertIn("outside the safe zone", str(e.exception), name)
                self.tts.assert_not_called()
                (top, bottom), _ = self.ink(self.TITLE5, self.CAPTION3)      # and the picture agrees
                self.assertTrue(top < make_short.SAFE_TOP or bottom > make_short.SAFE_BOTTOM, name)
        with mock.patch.object(make_short, "CAP_Y", 700):
            self.assertIn("covers the newspaper passage", " ".join(make_short.check_layout("t", ["c"])))

    def test_the_passage_sits_between_headline_and_captions(self):
        yellow = lambda r, g, b: r > 110 and g > 100 and b < 0.5 * min(r, g)
        for i, box in enumerate(([80, 300, 700, 120], [300, 500, 300, 600], [0, 0, 1000, 60], [700, 1300, 290, 90])):
            with mock.patch.object(make_short, "run", lambda cmd, **k: ff(*cmd[1:])):
                seg = make_short.paper_segment(self.page, box, 1, os.path.join(self.root, f"p{i}.mp4"))
            for at in (0, 0.9):                                                   # before and after the push
                (top, bottom), _ = self.rows(seg, at, yellow)
                self.assertGreaterEqual(top, make_short.PAGE_TOP, box)
                self.assertLessEqual(bottom, make_short.PAGE_BOTTOM, box)


class Voice(unittest.TestCase):
    """The paid voice call: an error answer must stop the clip, never leave a silent or empty narration."""

    def tts(self, answer):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        self.mp3 = os.path.join(tmp, "a.mp3")
        with mock.patch.object(make_short.subprocess, "run", return_value=mock.Mock(stdout=json.dumps(answer))):
            return make_short.tts("Hello.", self.mp3)

    def test_audio_is_written(self):
        info = self.tts({"base_resp": {"status_code": 0}, "data": {"audio": b"mp3!".hex()},
                         "extra_info": {"usage_characters": 6}})
        with open(self.mp3, "rb") as f:
            self.assertEqual(f.read(), b"mp3!")
        self.assertEqual(info["usage_characters"], 6)

    def test_an_error_or_an_empty_answer_stops_the_clip(self):
        for answer in ({"base_resp": {"status_code": 1008}, "data": {"audio": "00"}}, {},
                       {"base_resp": {"status_code": 0}}, {"base_resp": {"status_code": 0}, "data": {"audio": ""}}):
            with self.subTest(answer=answer), self.assertRaises(RuntimeError):
                self.tts(answer)
            self.assertFalse(os.path.exists(self.mp3))


class Record(unittest.TestCase):
    """The manifest against the files on disk, and the exit code CI reads. No video is rendered here."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        for d in ("videos", "newspapers", "manifests"):
            os.makedirs(os.path.join(self.root, "src", d))
        self.write("src/videos/" + CLIP["src_file"], "video")
        self.write("src/newspapers/page.png", "page")
        self.write("clip-standard-legacy.json", {"slugs": ["old-clip"]})
        self.write("src/clips.json", [CLIP])
        video, page = (clip_gate.sha256(os.path.join(self.root, "src", p))
                       for p in ("videos/" + CLIP["src_file"], "newspapers/page.png"))
        self.good = {
            "slug": CLIP["slug"], "standard": clip_gate.STANDARDS[-1], "destinations": ["site", "instagram"],
            "video": {"file": CLIP["src_file"], "sha256": video},
            "motion": [{"kind": "footage", "source_url": "https://example.org/v", "credit": "Port Authority"}],
            "newspaper": {"image": "page.png", "sha256": page, "publication": "The Example", "date": "2026-12-22",
                          "source_url": "https://example.org/front", "passage": "ships may enter by day",
                          "box": [80, 300, 700, 120], "shown": [5, 10]},
            "measured": {"video_sha256": video, "frozen_s": 0, "shots": 1, "shortest_shot_s": 9,
                         "highlight_share": 0.1, "width": 720, "height": 1280}}
        self.record(self.good)

    def write(self, path, content):
        with open(os.path.join(self.root, path), "w") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def record(self, manifest):
        self.write(f"src/manifests/{CLIP['slug']}.json", manifest)

    def errors(self, change=lambda m: None):
        m = copy.deepcopy(self.good)
        change(m)
        self.record(m)
        return " / ".join(clip_gate.check_clips([CLIP], self.root)[0].get(CLIP["slug"], []))

    def test_each_mismatch_with_the_files_is_named(self):
        self.assertEqual(self.errors(), "")
        for text, change in (
                ("slug does not match", lambda m: m.update(slug="another")),
                ("names another video file", lambda m: m["video"].update(file="another.mp4")),
                ("video changed", lambda m: m["video"].update(sha256="0")),
                ("belongs to another render", lambda m: m["measured"].update(video_sha256="0")),
                ("page missing: src/newspapers/gone.png", lambda m: m["newspaper"].update(image="gone.png")),
                ("page changed", lambda m: m["newspaper"].update(sha256="0")),
                ("at least 3s", lambda m: m["newspaper"].update(shown=[5, 7.9])),
                ("at least 3s", lambda m: m["newspaper"].pop("shown")),
                ("newspaper.box must be", lambda m: m["newspaper"].update(box=[80, 300, 0, 120])),
                ("motion[0].kind", lambda m: m["motion"][0].update(kind="still")),
                ("motion[0].credit is missing", lambda m: m["motion"][0].pop("credit")),
                ("motion[0].source_url is missing", lambda m: m["motion"][0].update(source_url=" ")),
                ("overlays must be a list", lambda m: m.update(overlays="stamp.png")),
                ("overlays[0] must be an object", lambda m: m.update(overlays=["stamp.png"]))):
            with self.subTest(text):
                self.assertIn(text, self.errors(change))

    def test_a_swapped_or_lost_video_is_caught_without_touching_the_manifest(self):
        self.write("src/videos/" + CLIP["src_file"], "another cut")
        self.assertIn("video changed", self.errors())
        self.assertIn("belongs to another render", self.errors())
        os.remove(os.path.join(self.root, "src", "videos", CLIP["src_file"]))
        self.assertIn("video missing", self.errors())

    def test_a_broken_manifest_fails_its_clip_and_not_the_run(self):
        for text, broken in (("manifest unreadable", "{"), ("not an object", "[]")):
            self.record(broken)
            failed, checked, legacy = clip_gate.check_clips([CLIP, {**CLIP, "slug": "old-clip"}], self.root)
            self.assertEqual((list(failed), checked, legacy), ([CLIP["slug"]], 1, 1))
            self.assertIn(text, failed[CLIP["slug"]][0])

    def test_exit_code(self):
        shutil.copy(clip_gate.__file__, self.root)
        run = lambda *a: subprocess.run([sys.executable, os.path.join(self.root, "clip_gate.py"), *a],
                                        capture_output=True, text=True)
        self.assertEqual(run().returncode, 0)
        self.errors(lambda m: m.pop("measured"))
        r = run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("CLIP GATE FAIL " + CLIP["slug"], r.stdout)
        self.record(self.good)                      # "video" is no video, so measuring it cannot run
        self.assertEqual(run("--measure", "1").returncode, 2)
        self.write("src/clips.json", "[")
        r = run()
        self.assertEqual(r.returncode, 2)
        self.assertIn("could not run", r.stderr)

    def test_the_page_stays_long_enough_or_the_clip_is_refused(self):
        for dur in (14, 20, 45, 60, 120):
            start, end = make_short.paper_window(dur)
            self.assertGreaterEqual(end - start, clip_gate.MIN_SHOWN_S)
            self.assertLessEqual(end, dur - 2.5)
        with self.assertRaises(RuntimeError):
            make_short.paper_window(8)


class Legacy(unittest.TestCase):
    def test_clips_without_a_standard_reference_are_frozen(self):
        slugs = json.load(open(os.path.join(ROOT, "clip-standard-legacy.json")))["no_standard_reference"]
        self.assertEqual((len(slugs), len(set(slugs))), (3, 3), "never add a clip to this list")

    def test_list_is_frozen(self):
        slugs = json.load(open(os.path.join(ROOT, "clip-standard-legacy.json")))["slugs"]
        self.assertEqual((len(slugs), len(set(slugs))), (108, 108), "never add a clip to the legacy list")


if __name__ == "__main__":
    unittest.main(verbosity=2)
