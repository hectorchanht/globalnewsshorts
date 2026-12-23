#!/usr/bin/env python3
"""Make a narrated vertical video short for Global News Shorts.

Usage: python3 make_short.py <spec.json>

spec.json fields:
  slug        clip slug (may match the companion news.json slug)
  title       headline shown on the video and the clip page
  hook        one-line hook for the clip page / card
  description clip-page description (name the sources in it)
  script      narration text, ~120-150 words for a 45-60s short
  motion      list of real videos, played in slow motion behind the text:
              {"src": path or direct video URL, "kind": "footage" or "ai",
               "source_url": page it comes from, "credit": credit line}
              one per 15 s of narration is enough; a still image is refused
  standard    the clip standard this job follows. Read it first (hectorchanht/realufo
              showcase/README.md), then name the revision, exactly as in
              clip_gate.STANDARDS[-1]
  destinations  where the clip goes, default ["site", "instagram"]; an Instagram
              clip must come out vertical 9:16
  newspaper   the real newspaper page that carries the story:
              {"image": path or direct image URL of the page,
               "publication", "date", "source_url",
               "passage": the words to highlight, exactly as printed,
               "box": [x, y, w, h] of that passage in page pixels}
  source      source line for the clip page, e.g.
              "Global News Shorts — based on Reuters and AP reporting"
  tags        list of tag strings
  upload_date "YYYY-MM-DD" (default: today, America/Edmonton)

Pipeline: spec check -> MiniMax TTS (English narrator) -> ffmpeg 720x1280
vertical video (slow-motion footage, the newspaper page with its passage
highlighted, headline block, burned-in caption chunks, brand kicker + domain
mark) -> clip gate -> poster frame -> faster-whisper captions appended to
src/transcripts.json -> clip registered in src/clips.json.
Then run build.py + push as usual.

Clip standard (Dawn conv-616/620/622, clip_gate.py): a clip without real motion,
without the highlighted newspaper page, without the standard reference, or bound
for Instagram in any shape but 9:16 never reaches src/clips.json. Never
invent a page or a passage: no real page found = no clip, text news only.

Exits non-zero on any failure so callers can fall back loudly, never silently.
"""
import json
import os
import shutil
import subprocess
import sys
import textwrap
import urllib.request
from datetime import date

import clip_gate

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
WORK = os.path.join(ROOT, "work")
MMX = os.path.expanduser("~/workspace/custom-connectors/custom.minimax/bin/mmx-api")
FONT = os.environ.get("GNS_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
FONT_REG = os.environ.get("GNS_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
W, H = 720, 1280
FPS = 30
SLOW = 1.5            # footage plays at 1/1.5 speed
HIGHLIGHT = "0xffe600"


def run(cmd, **kw):
    print("+", " ".join(cmd)[:220], flush=True)
    subprocess.run(cmd, check=True, **kw)


def ffprobe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def tts(text, out_mp3):
    body = {
        "model": "speech-02-hd",
        "text": text,
        "stream": False,
        "voice_setting": {"voice_id": "English_expressive_narrator",
                          "speed": 1.0, "vol": 1.0, "pitch": 0},
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000,
                          "format": "mp3", "channel": 1},
        "language_boost": "English",
    }
    body_path = out_mp3 + ".body.json"
    with open(body_path, "w") as f:
        json.dump(body, f)
    raw = subprocess.run([MMX, "POST", "/v1/t2a_v2", body_path],
                         capture_output=True, text=True, check=True).stdout
    resp = json.loads(raw)
    if (resp.get("base_resp") or {}).get("status_code") != 0:
        raise RuntimeError(f"TTS failed: {resp.get('base_resp')}")
    audio_hex = (resp.get("data") or {}).get("audio")
    if not audio_hex:
        raise RuntimeError("TTS returned no audio")
    with open(out_mp3, "wb") as f:
        f.write(bytes.fromhex(audio_hex))
    return resp.get("extra_info") or {}


def caption_chunks(script, duration):
    """Split the script into <=7-word chunks, timed proportionally by chars."""
    words = script.replace("\n", " ").split()
    chunks, cur = [], ""
    for w in words:
        if len((cur + " " + w).split()) <= 7:
            cur = (cur + " " + w).strip()
        else:
            chunks.append(cur)
            cur = w
    if cur:
        chunks.append(cur)
    total = sum(len(c) for c in chunks) or 1
    out, t = [], 0.0
    for c in chunks:
        d = duration * len(c) / total
        out.append((t, t + d, c))
        t += d
    return out


def fetch(src, out):
    """Copy a local path or download a URL to `out`."""
    if not src.startswith(("http://", "https://")):
        shutil.copy(os.path.expanduser(src), out)
        return out
    req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(out, "wb") as f:
        shutil.copyfileobj(r, f)
    return out


def refuse(slug, errs):
    raise SystemExit(f"CLIP GATE FAIL {slug}\n" + "\n".join(f"  - {e}" for e in errs))


def paper_window(dur):
    """The page is on screen from 30% of the clip, for a quarter of it (5-12 s)."""
    length = min(max(dur * 0.25, 5.0), 12.0)
    start = max(dur * 0.3, 2.5)
    if start + length > dur - 2.5:
        raise RuntimeError(f"narration of {dur:.1f}s is too short to show the page")
    return round(start, 2), round(start + length, 2)


def segment(out, inputs, vf, secs):
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-an", "-vf", vf, "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
         "-frames:v", str(round(secs * FPS)), out])
    return out


def push(frames, still, cx="iw/2", cy="ih/2", zoom=0.10):
    """Slow push-in. `still` = one input image makes every frame; else one frame in, one out."""
    return (f"zoompan=z='1+{zoom}*on/{frames}':d={frames if still else 1}:"
            f"x='{cx}-(iw/zoom/2)':y='{cy}-(ih/zoom/2)':s={W}x{H}:fps={FPS}")


def footage_segment(src, secs, out):
    n = round(secs * FPS)
    return segment(out, ["-stream_loop", "-1", "-i", src],
                   f"setpts={SLOW}*PTS,fps={FPS},scale=1080:1920:force_original_aspect_ratio=increase,"
                   f"crop=1080:1920,{push(n, False)},eq=brightness=-0.06,setsar=1", secs)


def paper_segment(page, box, secs, out):
    """The page with the passage marked, framed so the passage sits between headline and captions."""
    pw, ph = clip_gate.image_size(page)
    x, y, w, h = [int(round(v)) for v in box]
    # the free band is 720x402 around y=671; keep the passage inside it after the push
    view_w = max(w / 0.82, h * W / 330, pw * 0.45)
    view_h = view_w * H / W
    left, top = x + w / 2 - view_w / 2, y + h / 2 - view_h * 671 / H
    pad = int(max(view_w, view_h)) + 8          # room to frame a passage at the edge of the page
    n = round(secs * FPS)
    vf = (f"format=rgb24,drawbox=x={x}:y={y}:w={w}:h={h}:color={HIGHLIGHT}@0.45:t=fill,"
          f"drawbox=x={x}:y={y}:w={w}:h={h}:color={HIGHLIGHT}:t={max(2, pw // 300)},"
          f"pad={pw + 2 * pad}:{ph + 2 * pad}:{pad}:{pad}:color=0x1c1a17,"
          f"crop={int(view_w)}:{int(view_h)}:{int(left + pad)}:{int(top + pad)},"
          f"scale=1440:2560:flags=lanczos,{push(n, True, cy=f'ih*{671 / H:.4f}')},setsar=1")
    return segment(out, ["-i", page], vf, secs)


def background(slug, footage, page, box, dur):
    """Slow footage with the highlighted page in the middle -> (video, [start, end] of the page)."""
    a, b = paper_window(dur)
    parts = []
    for name, secs in (("before", a), ("page", b - a), ("after", dur - b + 0.5)):
        if name == "page":
            parts.append(paper_segment(page, box, secs, os.path.join(WORK, f"{slug}-page.mp4")))
            continue
        # split a long stretch over the sources, never under 5 s a shot
        srcs = footage[:1] if name == "before" else (footage[1:] or footage)
        k = max(1, min(len(srcs), int(secs // 5)))
        for i in range(k):
            parts.append(footage_segment(srcs[i], secs / k, os.path.join(WORK, f"{slug}-{name}{i}.mp4")))
    listing = os.path.join(WORK, slug + "-parts.txt")
    with open(listing, "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    out = os.path.join(WORK, slug + "-bg.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", out])
    return out, [a, b]


def main():
    spec = json.load(open(sys.argv[1]))
    slug = spec["slug"]
    errs = clip_gate.check_sources(spec)
    if errs:
        refuse(slug, errs)
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(os.path.join(SRC, "videos"), exist_ok=True)
    base = slug.replace("-", "_") + "_gns"
    src_file = base + ".mp4"

    # 0) the two artefacts, fetched and read before any paid call
    footage = []
    for i, m in enumerate(spec["motion"]):
        path = fetch(m["src"], os.path.join(WORK, f"{slug}-motion{i}"))
        frozen, _, _ = clip_gate.motion_of(path)
        if frozen > clip_gate.MAX_FROZEN_S:
            refuse(slug, [f"motion[{i}] holds still for {frozen}s: it is a still, not a motion picture"])
        footage.append(path)
    paper = spec["newspaper"]
    page_name = slug + (os.path.splitext(paper["image"].split("?")[0])[1].lower() or ".jpg")
    page = fetch(paper["image"], os.path.join(WORK, page_name))
    errs = clip_gate.check_page(page, paper["box"])
    if errs:
        refuse(slug, errs)

    # 1) narration
    mp3 = os.path.join(WORK, slug + ".mp3")
    info = tts(spec["script"], mp3)
    dur = ffprobe_duration(mp3)
    print(f"narration: {dur:.1f}s ({info.get('usage_characters')} chars)")

    # 2) moving background with the newspaper page
    bg, shown = background(slug, footage, page, paper["box"], dur)

    # 3) ffmpeg assembly
    filters = []
    cur = "[0:v]"
    # headline zone + caption zone shading
    filters.append(f"{cur}drawbox=x=0:y=0:w={W}:h=470:color=black@0.52:t=fill[b1]")
    cur = "[b1]"
    filters.append(f"{cur}drawbox=x=0:y=872:w={W}:h=360:color=black@0.55:t=fill[b2]")
    cur = "[b2]"

    def drawtext(textfile=None, text=None, size=40, color="white", x="36",
                 y="100", bold=True, extra=""):
        src = f"textfile='{textfile}'" if textfile else f"text='{text}'"
        font = FONT if bold else FONT_REG
        return (f"drawtext=fontfile={font}:{src}:fontsize={size}:"
                f"fontcolor={color}:x={x}:y={y}{extra}")

    # kicker
    filters.append(f"{cur}{drawtext(text='GLOBAL NEWS SHORTS', size=30, color='#e63946', y='46')}[k]")
    cur = "[k]"
    # headline (pre-wrapped)
    head_path = os.path.join(WORK, slug + "-headline.txt")
    with open(head_path, "w") as f:
        f.write("\n".join(textwrap.wrap(spec["title"], width=19)))
    filters.append(f"{cur}{drawtext(textfile=head_path, size=47, y='104', extra=':line_spacing=14')}[t]")
    cur = "[t]"
    # caption chunks (burned in)
    chunks = caption_chunks(spec["script"], dur)
    for i, (a, b, text) in enumerate(chunks):
        cf = os.path.join(WORK, f"{slug}-cap{i}.txt")
        with open(cf, "w") as f:
            f.write("\n".join(textwrap.wrap(text, width=24)))
        nxt = f"[c{i}]"
        filters.append(
            f"{cur}{drawtext(textfile=cf, size=39, x='(w-text_w)/2', y='946', extra=f':box=1:boxcolor=black@0.45:boxborderw=12:enable=between(t\\,{a:.2f}\\,{b:.2f})')}{nxt}")
        cur = nxt
    # domain mark
    filters.append(f"{cur}{drawtext(text='globalnewsshorts.com', size=23, color='white@0.9', x='w-text_w-24', y='h-38', bold=False)}[vout]")

    out_mp4 = os.path.join(SRC, "videos", src_file)
    run(["ffmpeg", "-y", "-i", bg, "-i", mp3,
         "-filter_complex", ";".join(filters),
         "-map", "[vout]", "-map", "1:a",
         "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "128k", "-t", f"{dur:.2f}",
         "-movflags", "+faststart", out_mp4])
    total_dur = ffprobe_duration(out_mp4)

    # 3b) clip gate: measured on the finished clip, before anything is registered
    for d in ("newspapers", "manifests"):
        os.makedirs(os.path.join(SRC, d), exist_ok=True)
    shutil.copy(page, os.path.join(SRC, "newspapers", page_name))
    manifest = {
        "slug": slug,
        "standard": spec["standard"],
        "destinations": spec.get("destinations") or list(clip_gate.DESTINATIONS),
        "video": {"file": src_file, "sha256": clip_gate.sha256(out_mp4)},
        "motion": [{**{k: m[k] for k in ("kind", "source_url", "credit")}, "sha256": clip_gate.sha256(p)}
                   for m, p in zip(spec["motion"], footage)],
        "newspaper": {**{k: paper[k] for k in ("publication", "date", "source_url", "passage", "box")},
                      "image": page_name, "sha256": clip_gate.sha256(page), "shown": shown},
        "measured": clip_gate.measure(out_mp4, shown),
    }
    errs = clip_gate.check_manifest(manifest, {"slug": slug, "src_file": src_file})
    if errs:
        os.remove(out_mp4)
        os.remove(os.path.join(SRC, "newspapers", page_name))
        refuse(slug, errs)
    with open(os.path.join(SRC, "manifests", slug + ".json"), "w") as f:
        json.dump(manifest, f, indent=1, ensure_ascii=False)

    # 4) poster from the assembled frame
    poster = os.path.join(SRC, f"poster-{base}.jpg")
    run(["ffmpeg", "-y", "-ss", "1.2", "-i", out_mp4, "-frames:v", "1",
         "-q:v", "3", poster])

    # 5) captions for the site player (faster-whisper, existing tool;
    #    faster_whisper lives in the fw venv on this machine)
    fw_python = os.path.expanduser("~/workspace/venvs/fw/bin/python3")
    py = fw_python if os.path.exists(fw_python) else sys.executable
    run([py, os.path.join(ROOT, "transcribe.py"), out_mp4, slug])

    # 6) register the clip
    dur_s = int(round(total_dur))
    if dur_s >= 60:
        iso = f"PT{dur_s // 60}M{dur_s % 60}S"
    else:
        iso = f"PT{dur_s}S"
    entry = {
        "slug": slug,
        "title": spec["title"],
        "hook": spec["hook"],
        "description": spec["description"],
        "src_file": src_file,
        "duration_s": dur_s,
        "duration_iso": iso,
        "aspect": "9:16",
        "upload_date": spec.get("upload_date") or date.today().isoformat(),
        "source": " · ".join([spec["source"], *dict.fromkeys(m["credit"] for m in spec["motion"]),
                              f"Page: {paper['publication']}, {paper['date']}"]),
        "tags": spec["tags"],
    }
    clips_path = os.path.join(SRC, "clips.json")
    clips = []
    if os.path.exists(clips_path):
        clips = json.load(open(clips_path))
    clips = [c for c in clips if c.get("slug") != slug] + [entry]
    with open(clips_path, "w") as f:
        json.dump(clips, f, indent=2, ensure_ascii=False)
    print(json.dumps({"ok": True, "slug": slug, "duration_s": dur_s,
                      "video": out_mp4, "poster": poster,
                      "clip_page": f"https://globalnewsshorts.com/clips/{slug}/"},
                     indent=2))


if __name__ == "__main__":
    main()
