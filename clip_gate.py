#!/usr/bin/env python3
"""Clip standard gate (Dawn conv-616, conv-620, conv-622, conv-635). Runs before a clip can be published.

Rule: every generated news clip uses slow-moving motion pictures (never a still,
never a fast cut) and shows the real newspaper page with the relevant passage
highlighted (conv-616). A clip that goes to Instagram is vertical 9:16 (conv-620).
Every run follows the existing RealUFO showcase clip standard and names the revision
it followed (conv-622). Newspaper material is a real report that can be traced: outlet,
issue date and link. An AI-generated page, a stamp that says nothing ("BREAKING"), or the
same asset shown again fails (conv-635).

Each clip needs src/manifests/<slug>.json, written by make_short.py:
  slug       the clip slug
  standard   one of STANDARDS below: the clip standard this run followed
  destinations  ["site", "instagram"], where the clip goes. Left out = judged as
             an Instagram clip, so forgetting it can never skip the 9:16 check
  video      {"file": "<name>.mp4", "sha256": ...}        the rendered clip
  motion     [{"kind": "footage"|"ai", "source_url", "credit", "sha256"}]
  newspaper  {"image": "<slug>.jpg" in src/newspapers/, "sha256",
              "publication", "date", "source_url", "passage",
              "box": [x, y, w, h] in page pixels, "shown": [start, end] seconds,
              "image_url": where the page image was fetched, when it was a link}
  overlays   optional, any further newspaper material on screen: a list of
             {"image", "sha256", "publication", "date", "source_url", "passage"},
             held to the same rule as `newspaper`
  measured   {"video_sha256", "frozen_s", "shots", "shortest_shot_s",
              "highlight_share", "width", "height"}       filled by measure()

Used by  make_short.py  (spec before the paid TTS call, clip before it is registered)
         build.py       (refuses to build)
         CI             (python3 clip_gate.py --measure 4)
Clips published before a rule are listed in clip-standard-legacy.json: `slugs` are not
judged at all, `no_standard_reference` are judged on everything but the reference.
Both lists are frozen: never add to them.

Exit 0 = every clip passes, 1 = a clip fails, 2 = the gate could not run.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")

KINDS = ("footage", "ai")
MIN_SHOWN_S = 3.0       # the page must stay long enough to read the passage
MAX_FROZEN_S = 1.0      # a picture that holds still longer than this is a still
MIN_SHOT_S = 2.0        # any shorter shot is a fast cut
SCENE = 0.3             # ffmpeg scene score that counts as a cut
MIN_HIGHLIGHT = 0.01    # share of the frame that is highlighter yellow
MIN_PAGE_W = 600        # px; below this the page cannot be read
DESTINATIONS = ("site", "instagram")
IG_SHAPE = 9 / 16       # width / height of an Instagram Reel
SHAPE_SLACK = 0.01      # encoders round the pixel shape a little

# The documented method behind the RealUFO showcase clips (showcase/README.md and lib.py), by
# revision. When that standard changes, read it, bring make_short.py in line, then add the new
# revision at the end. Keep the old ones: published manifests name them.
STANDARDS = ("hectorchanht/realufo/showcase/README.md@a8c2b6d8fb788ba5fc2bab3c0bc8d3c7e38c90ea",)

# conv-635. What an image generator calls itself in our own fields ...
GENERATED = re.compile(r"\bai[-_ ]?(generated|made)|\bgenerated (by|with)\b|midjourney|\bdall[-_ ]?e\b|"
                       r"stable[-_ ]?diffusion|text[-_ ]to[-_ ]image|\bsynthetic\b", re.I)
# ... and what it leaves in the file: the IPTC/C2PA source type, or its own name or prompt block.
GENERATED_BYTES = (b"rainedAlgorithmicMedia", b"Midjourney", b"Stable Diffusion", b"tEXtparameters\0",
                   b"iTXtparameters\0", b"tEXtprompt\0")
# A passage made only of these words is a stamp, not a report.
STAMP_WORDS = set("a alert big breaking bulletin classified confidential confirmed developing exclusive extra "
                  "flash headline in just latest leaked live new news newspaper now official paper press proof "
                  "real report secret special stamp story the today top true update urgent verified".split())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _text(d, key):
    v = d.get(key) if isinstance(d, dict) else None
    return v.strip() if isinstance(v, str) else ""


def _numbers(v, n):
    return (isinstance(v, (list, tuple)) and len(v) == n
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v))


def for_instagram(destinations):
    """Only a clip that is declared for elsewhere is not an Instagram clip."""
    return not destinations or "instagram" in destinations


def newspaper_items(d):
    """[(name, item)]: every piece of newspaper material the clip shows."""
    extra = d.get("overlays")
    return [("newspaper", d.get("newspaper"))] + [
        (f"overlays[{i}]", o) for i, o in enumerate(extra if isinstance(extra, list) else [])]


def _words(text):
    return re.findall(r"[^\W_]+", text.lower())


def check_report(name, item, published=None):
    """conv-635: one piece of newspaper material is a real, traceable report."""
    if not isinstance(item, dict):
        return [f"{name} must be an object with its source"]
    errs = [f"{name}.{k} is missing" for k in ("image", "publication", "date", "source_url", "passage")
            if not _text(item, k)]
    url, day = _text(item, "source_url"), _text(item, "date")
    if url and not re.match(r"https?://[^/\s]+\.[^/\s]+", url):
        errs.append(f"{name}.source_url must link the real page")
    elif re.match(r"https?://([^/]*\.)?globalnewsshorts\.com(/|$)", url, re.I):
        errs.append(f"{name}.source_url is our own site: link the outlet's page")
    if day:
        try:
            if not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
                raise ValueError(day)
            # papers in the east carry tomorrow's date already
            if date.fromisoformat(day) > date.fromisoformat(published or date.today().isoformat()) + timedelta(1):
                errs.append(f"{name}.date {day} is after the clip itself: no such issue exists yet")
        except ValueError:
            errs.append(f"{name}.date must be the issue date, YYYY-MM-DD")
    said = " ".join(_text(item, k) for k in ("image", "publication", "source_url", "credit"))
    if item.get("kind", "scan") != "scan" or item.get("generated") or GENERATED.search(said):
        errs.append(f"{name} is AI-generated: only a real newspaper page may be shown")
    words = _words(_text(item, "passage"))
    if _text(item, "passage") and set(words) <= STAMP_WORDS:
        errs.append(f"{name}.passage \"{_text(item, 'passage')}\" is a stamp, not a report: it tells the viewer nothing")
    return errs


def check_repeats(d):
    """The same asset, or the same words, twice in one clip."""
    errs, seen = [], {}
    for name, item in newspaper_items(d):
        if not isinstance(item, dict):
            continue
        for key in {("image", _text(item, "image")), ("image", _text(item, "sha256")),
                    ("passage", " ".join(_words(_text(item, "passage"))))}:
            if key[1] and seen.setdefault(key, name) != name:
                errs.append(f"{name} repeats the {key[0]} of {seen[key]}: show each report once")
    return sorted(set(errs))


def generated_file(path):
    """The page file itself says an image generator made it."""
    with open(path, "rb") as f:
        data = f.read()
    return any(mark in data for mark in GENERATED_BYTES)


def shown_before(m, others):
    """Slug of another clip that already shows the same words from the same page, else None."""
    def key(x):
        p = x.get("newspaper") if isinstance(x, dict) else None
        return (_text(p, "publication").lower(), _text(p, "date"), " ".join(_words(_text(p, "passage"))))
    return next((o["slug"] for o in others if o.get("slug") != m.get("slug") and key(o) == key(m)), None)


def published_manifests(root=ROOT):
    folder = os.path.join(root, "src", "manifests")
    out = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith(".json"):
            m = json.load(open(os.path.join(folder, name)))
            if isinstance(m, dict) and m.get("slug"):
                out.append(m)
    return out


def check_sources(d, need_standard=True, published=None):
    """What every clip must carry; same shape in the spec and the manifest."""
    errs = []
    if need_standard and not _text(d, "standard"):
        errs.append("no standard reference: read the RealUFO showcase clip standard, follow it, and "
                    f"name it in `standard`: \"{STANDARDS[-1]}\"")
    elif need_standard and d["standard"] not in STANDARDS:
        errs.append(f"`standard` is not a known revision of the clip standard; current: \"{STANDARDS[-1]}\"")
    dest = d.get("destinations")
    if dest is not None and (not isinstance(dest, list) or not dest or any(x not in DESTINATIONS for x in dest)):
        errs.append(f"destinations must be a list out of {'/'.join(DESTINATIONS)}")
    motion = d.get("motion")
    if not isinstance(motion, list) or not motion:
        errs.append("no motion source: give at least one real video in `motion` "
                    "(a still with a zoom does not count)")
    else:
        for i, m in enumerate(motion):
            if _text(m, "kind") not in KINDS:
                errs.append(f"motion[{i}].kind must be one of {'/'.join(KINDS)}")
            for k in ("source_url", "credit"):
                if not _text(m, k):
                    errs.append(f"motion[{i}].{k} is missing")
            if _text(m, "kind") == "ai" and "ai" not in re.findall(r"[a-z]+", _text(m, "credit").lower()):
                errs.append(f"motion[{i}] is AI-generated: its credit must say so (\"AI-generated ...\")")
    paper = d.get("newspaper")
    if not isinstance(paper, dict) or not paper:
        errs.append("no newspaper highlight: give the real page and the passage in `newspaper`")
        return errs
    if not isinstance(d.get("overlays", []), list):
        errs.append("overlays must be a list")
    for name, item in newspaper_items(d):
        errs += check_report(name, item, published or d.get("upload_date"))
    errs += check_repeats(d)
    box = paper.get("box")
    if not _numbers(box, 4) or min(box[2:]) <= 0 or min(box[:2]) < 0:
        errs.append("newspaper.box must be [x, y, w, h] in page pixels, around the passage")
    return errs


def image_size(path):
    err = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Video:.*?\b(\d{2,5})x(\d{2,5})\b", err)
    if not m:
        raise RuntimeError(f"cannot read image size of {path}")
    return int(m.group(1)), int(m.group(2))


def check_page(path, box):
    w, h = image_size(path)
    errs = ["newspaper page is AI-generated, its own metadata says so"] if generated_file(path) else []
    if w < MIN_PAGE_W:
        errs.append(f"newspaper page is {w}px wide, under {MIN_PAGE_W}: it cannot be read")
    if box[0] + box[2] > w or box[1] + box[3] > h:
        errs.append(f"newspaper.box {list(box)} falls outside the {w}x{h} page")
    return errs


def check_manifest(m, clip, root=ROOT, need_standard=True):
    """Manifest against the files on disk. No ffmpeg, so build.py can run it every time."""
    errs = check_sources(m, need_standard, clip.get("upload_date"))
    if m.get("slug") != clip["slug"]:
        errs.append("manifest slug does not match the clip")
    video = m.get("video") or {}
    path = os.path.join(root, "src", "videos", clip["src_file"])
    actual = None
    if video.get("file") != clip["src_file"]:
        errs.append("manifest names another video file")
    if not os.path.exists(path):
        errs.append(f"video missing: src/videos/{clip['src_file']}")
    else:
        actual = sha256(path)
        if video.get("sha256") != actual:
            errs.append("video changed after the manifest was written")
    for name, item in newspaper_items(m):
        if not isinstance(item, dict) or not _text(item, "image"):
            continue
        page = os.path.join(root, "src", "newspapers", os.path.basename(item["image"]))
        if not os.path.exists(page):
            errs.append(f"{name} page missing: src/newspapers/{os.path.basename(item['image'])}")
            continue
        if item.get("sha256") != sha256(page):
            errs.append(f"{name} page changed after the manifest was written")
        if generated_file(page):
            errs.append(f"{name} page is AI-generated, its own metadata says so")
    paper = m.get("newspaper")
    if isinstance(paper, dict):
        shown = paper.get("shown")
        if not _numbers(shown, 2) or shown[1] - shown[0] < MIN_SHOWN_S:
            errs.append(f"newspaper.shown must be [start, end] and last at least {MIN_SHOWN_S:g}s")
    measured = m.get("measured")
    if not isinstance(measured, dict):
        errs.append("clip was never measured")
    else:
        if measured.get("video_sha256") != actual:
            errs.append("the measurement belongs to another render")
        errs += judge(measured, m.get("destinations"))
    return errs


def judge(x, destinations=None):
    errs = []
    num = lambda k: x.get(k) if _numbers([x.get(k)], 1) else None
    frozen, shot, share = num("frozen_s"), num("shortest_shot_s"), num("highlight_share")
    if frozen is None or frozen > MAX_FROZEN_S:
        errs.append(f"static picture: longest frozen stretch {frozen}s (max {MAX_FROZEN_S:g}s)")
    if shot is None or shot < MIN_SHOT_S:
        errs.append(f"fast cut: shortest shot {shot}s (min {MIN_SHOT_S:g}s)")
    if share is None or share < MIN_HIGHLIGHT:
        errs.append(f"no highlight visible while the page is shown: {share} of the frame "
                    f"(min {MIN_HIGHLIGHT:g})")
    if for_instagram(destinations):
        w, h = num("width"), num("height")
        if not w or not h or min(w, h) <= 0:
            errs.append("frame size was never measured, and an Instagram clip must be 9:16")
        elif abs(w / h / IG_SHAPE - 1) > SHAPE_SLACK:
            errs.append(f"{w}x{h} is not 9:16: an Instagram clip must be vertical 9:16")
    return errs


def _duration(err):
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if not m:
        raise RuntimeError("cannot read the video duration")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def motion_of(video):
    """(longest frozen stretch, shot count, shortest shot) read from the picture itself."""
    p = subprocess.run([FFMPEG, "-hide_banner", "-i", video, "-an", "-vf",
                        f"scale=360:-2,freezedetect=n=-55dB:d=0.5,select='gt(scene,{SCENE})',showinfo",
                        "-f", "null", "-"], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"ffmpeg failed on {video}: {p.stderr[-400:]}")
    total = _duration(p.stderr)
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", p.stderr)]
    ends += [total] * (len(starts) - len(ends))      # still frozen at the last frame
    frozen = max([b - a for a, b in zip(starts, ends)], default=0.0)
    cuts = [0.0] + [float(x) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)] + [total]
    shots = [b - a for a, b in zip(cuts, cuts[1:])]
    return round(frozen, 2), len(shots), round(min(shots), 2)


def shape_of(video):
    """(width, height) as a viewer sees it: stored size x pixel shape, then the player's rotation."""
    err = subprocess.run([FFMPEG, "-hide_banner", "-i", video], capture_output=True, text=True).stderr
    m = re.search(r"Video:.*?\b(\d{2,5})x(\d{2,5})\b(?: \[SAR (\d+):(\d+))?", err)
    if not m:
        raise RuntimeError(f"cannot read the frame size of {video}")
    w, h = int(m.group(1)), int(m.group(2))
    if m.group(3) and int(m.group(3)) and int(m.group(4)):
        w = round(w * int(m.group(3)) / int(m.group(4)))
    turn = re.search(r"rotation of (-?[\d.]+) degrees", err)
    return (h, w) if turn and round(abs(float(turn.group(1)))) % 180 == 90 else (w, h)


def highlight_share(video, at):
    """Share of the frame at `at` seconds that is highlighter yellow (paper is grey, so blue drops)."""
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{at:.2f}", "-i", video, "-frames:v", "1",
                          "-vf", "scale=180:320", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    if len(raw) != 180 * 320 * 3:
        raise RuntimeError(f"no frame at {at:.2f}s")
    hits = sum(1 for i in range(0, len(raw), 3)
               if raw[i] > 110 and raw[i + 1] > 100 and abs(raw[i] - raw[i + 1]) < 70
               and raw[i + 2] < 0.65 * min(raw[i], raw[i + 1]))
    return round(hits / (180 * 320), 4)


def measure(video, shown):
    frozen, shots, shortest = motion_of(video)
    width, height = shape_of(video)
    return {"video_sha256": sha256(video), "frozen_s": frozen, "shots": shots,
            "shortest_shot_s": shortest, "width": width, "height": height,
            "highlight_share": highlight_share(video, (shown[0] + shown[1]) / 2)}


def check_clips(clips, root=ROOT, remeasure=0):
    """{slug: [errors]} for every clip that is not legacy. `remeasure` = newest N read again."""
    old = json.load(open(os.path.join(root, "clip-standard-legacy.json")))
    legacy, no_reference = set(old["slugs"]), set(old.get("no_standard_reference", []))
    todo = [c for c in clips if c["slug"] not in legacy]
    newest = {c["slug"] for c in sorted(todo, key=lambda c: c["upload_date"])[-remeasure:]} if remeasure else set()
    out, seen = {}, []
    for c in sorted(todo, key=lambda c: c["upload_date"]):      # of two clips alike, the later one repeats
        path = os.path.join(root, "src", "manifests", c["slug"] + ".json")
        if not os.path.exists(path):
            out[c["slug"]] = ["no manifest: no motion source and no newspaper highlight on record"]
            continue
        try:
            m = json.load(open(path))
            errs = (check_manifest(m, c, root, c["slug"] not in no_reference) if isinstance(m, dict)
                    else ["manifest is not an object"])
            if isinstance(m, dict):
                if shown_before(m, seen):
                    errs.append(f"newspaper passage already shown in {shown_before(m, seen)}: a repeated stamp")
                seen.append(m)
        except ValueError as e:
            errs = [f"manifest unreadable: {e}"]
        if not errs and c["slug"] in newest:
            errs = judge(measure(os.path.join(root, "src", "videos", c["src_file"]), m["newspaper"]["shown"]),
                         m.get("destinations"))
        if errs:
            out[c["slug"]] = errs
    return out, len(todo), len(legacy)


def report(result):
    failed, checked, legacy = result
    for slug, errs in failed.items():
        print(f"CLIP GATE FAIL {slug}")
        for e in errs:
            print(f"  - {e}")
    print(f"clip gate: {checked - len(failed)}/{checked} clips pass, {legacy} legacy clips not judged")
    return not failed


def main():
    remeasure = int(sys.argv[sys.argv.index("--measure") + 1]) if "--measure" in sys.argv else 0
    clips = json.load(open(os.path.join(ROOT, "src", "clips.json")))
    return 0 if report(check_clips(clips, remeasure=remeasure)) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as e:
        print(f"clip gate could not run: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(2)
