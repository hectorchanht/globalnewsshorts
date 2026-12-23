#!/usr/bin/env python3
"""Seams of the clip standard (conv-616, conv-620, conv-622). Run: python3 tests/test_clip_gate.py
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


class Legacy(unittest.TestCase):
    def test_clips_without_a_standard_reference_are_frozen(self):
        slugs = json.load(open(os.path.join(ROOT, "clip-standard-legacy.json")))["no_standard_reference"]
        self.assertEqual((len(slugs), len(set(slugs))), (3, 3), "never add a clip to this list")

    def test_list_is_frozen(self):
        slugs = json.load(open(os.path.join(ROOT, "clip-standard-legacy.json")))["slugs"]
        self.assertEqual((len(slugs), len(set(slugs))), (108, 108), "never add a clip to the legacy list")


if __name__ == "__main__":
    unittest.main(verbosity=2)
