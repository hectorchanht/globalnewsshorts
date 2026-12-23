#!/usr/bin/env python3
"""Source-diversity gate (Dawn conv-625): global, not personal.

Rule: the published items draw on global news sources; no single person or
figure is the source of the site. Judged over the newest 50 published stories
(a news item and its clip share a slug and count once).

A source is traced back to its origin before counting: "Reuters via WTBX",
"BusinessWorld (Reuters)" and "Reuters" are one origin, and a social account is
one origin whatever the item calls it. The gate fails when, in the window,
  - one origin is cited by more than half of the stories. The three global wire
    agencies (WIRES) are the only exception, and only next to an independent
    source: newsrooms everywhere republish them, they are nobody's personal feed;
  - one origin, wires included, is the ONLY source of more than half of them;
  - a story has no source on record;
  - there are fewer than 10 stories: too few to judge is not a pass.

Used by  build.py (refuses to build)  and  CI (.github/workflows/source-gate.yml).

Exit 0 = pass, 1 = fail, 2 = the gate could not run.
"""
import re
import sys
from collections import Counter
from urllib.parse import urlsplit

WINDOW = 50
MIN_ITEMS = 10
MAX_SHARE = 0.5
WIRES = ("Reuters", "Associated Press", "AFP")

ALIASES = {
    "reuters": "Reuters",
    "ap": "Associated Press", "ap news": "Associated Press", "associated press": "Associated Press",
    "afp": "AFP", "agence france-presse": "AFP",
    "xinhua": "Xinhua", "xinhua news agency": "Xinhua",
    "bbc": "BBC", "bbc news": "BBC", "bbc news russian": "BBC",
    "al jazeera": "Al Jazeera", "al jazeera english": "Al Jazeera", "al jazeera news": "Al Jazeera",
    "bloomberg": "Bloomberg", "bloomberg news": "Bloomberg",
    "chosun biz": "ChosunBiz", "chosunbiz": "ChosunBiz",
}
SOCIAL = ("x.com", "twitter.com", "instagram.com", "facebook.com", "threads.net", "threads.com",
          "tiktok.com", "youtube.com", "truthsocial.com", "t.me", "bsky.app", "substack.com")
# first path parts on those sites that are not an account name
NOT_ACCOUNTS = {"", "reel", "reels", "p", "tv", "watch", "shorts", "live", "embed", "share", "status",
                "i", "s", "video", "videos", "photo", "posts", "stories", "explore", "home", "search",
                "hashtag", "groups", "events", "story.php", "permalink.php"}
ON_PLATFORM = re.compile(r"\s+on\s+(x|twitter|instagram|facebook|threads|tiktok|youtube|truth social|"
                         r"telegram|bluesky|substack)$", re.I)


def handle_in(text):
    m = re.search(r"(?<![\w.])@(\w[\w.]*)", text)
    return "@" + m.group(1).rstrip(".").lower() if m else ""


def account(url):
    """The account a social-media link belongs to, or ""."""
    parts = urlsplit(url if "://" in url else "https://" + url)
    host = (parts.hostname or "").lower()
    site = next((s for s in SOCIAL if host == s or host.endswith("." + s)), "")
    if not site:
        return ""
    if site == "substack.com" and host not in (site, "www." + site):
        return "@" + host.split(".")[0]
    path = [p for p in parts.path.split("/") if p] + ["", ""]
    first = path[1] if path[0].lower() in ("c", "user", "channel", "profile") else path[0]
    return "" if first.lower() in NOT_ACCOUNTS else "@" + first.lstrip("@").lower()


def known(name):
    return ALIASES.get(re.sub(r"\s+", " ", name).strip().lower())


def origin(name, url=""):
    """Who the reporting comes from: '@account', a canonical newsroom, or the name as written."""
    who = account(url) or handle_in(name)
    if who:
        return who
    name = re.sub(r"\s+", " ", name).strip()
    inner = re.search(r"\(([^)]*)\)", name)
    if inner and known(inner.group(1)):              # "BusinessWorld (Reuters)"
        return known(inner.group(1))
    name = re.sub(r"^via\s+", "", name, flags=re.I)
    name = re.split(r"\s*\(|\s+via\s+|\s+[\u2013\u2014]\s+", name, maxsplit=1, flags=re.I)[0]
    name = ON_PLATFORM.sub("", name).strip()
    return known(name) or name.casefold()


def clip_origins(clip):
    """Origins of a clip with no news item: its source line is free text."""
    line = clip.get("source", "")
    m = re.search(r"based on (.+?) reporting", line)
    if m:
        names = re.split(r",\s*(?:and\s+)?|\s+and\s+", m.group(1))
        return {origin(n) for n in names if n.strip()}
    return {o for o in [origin(line, clip.get("ig_url", ""))] if o}


def stories(news, clips):
    """[(date, slug, {origins})], newest first. A clip only adds its accounts to its news item."""
    out = {}
    for n in news:
        found = {origin(s.get("name", ""), s.get("url", "")) for s in n["sources"]}
        out[n["slug"]] = [n["published_at"], n["slug"], found - {""}]
    for c in clips:
        if c["slug"] in out:
            who = account(c.get("ig_url", "")) or handle_in(c.get("source", ""))
            out[c["slug"]][2] |= {who} - {""}
        else:
            out[c["slug"]] = [c["upload_date"], c["slug"], clip_origins(c)]
    return sorted(map(tuple, out.values()), key=lambda s: s[0], reverse=True)


def check(news, clips):
    """(errors, window, stories citing each origin, stories resting on that origin alone)"""
    window = stories(news, clips)[:WINDOW]
    cited = Counter(o for _, _, found in window for o in found)
    alone = Counter(o for _, _, found in window if len(found) == 1 for o in found)
    n = len(window)
    errs = []
    if n < MIN_ITEMS:
        errs.append(f"only {n} published stories: too few to judge (min {MIN_ITEMS})")
    errs += [f"{slug}: no source on record" for _, slug, found in window if not found]
    for who, k in cited.most_common():
        if alone[who] > MAX_SHARE * n:
            errs.append(f"{who} is the only source of {alone[who]}/{n} stories (max {MAX_SHARE:.0%})")
        elif k > MAX_SHARE * n and who not in WIRES:
            errs.append(f"{who} is a source of {k}/{n} stories (max {MAX_SHARE:.0%})")
    return errs, window, cited, alone


def report(result, top=8):
    errs, window, cited, alone = result
    for e in errs:
        print(f"SOURCE GATE conv-625 FAIL {e}")
    n = len(window)
    if n:
        print(f"source gate: {n} newest stories, {window[-1][0]} to {window[0][0]}, {len(cited)} origins, "
              f"{sum(alone.values())} on a single origin")
        for who, k in cited.most_common(top):
            print(f"  {k:3d}  {k / n:4.0%}  {who}" + (f"  (alone: {alone[who]})" if alone[who] else ""))
    return not errs


def main():
    import build
    return 0 if report(check(build.NEWS, build.CLIPS), top=None if "--all" in sys.argv else 8) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:                      # a gate that cannot run must not look like a pass or a finding
        print(f"source gate could not run: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(2)
