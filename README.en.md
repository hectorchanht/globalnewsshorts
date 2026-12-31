# Global News Shorts

**[繁體中文](README.md) | [English](README.en.md)**

USA & world, in shorts.

## Links

https://globalnewsshorts.com

## Clip standard

Every generated clip uses slow-moving motion pictures and shows the real newspaper page with the
relevant passage highlighted. `make_short.py` takes both in its spec (`motion`, `newspaper`; see the
top of that file) and writes the evidence to `src/manifests/<slug>.json`. `clip_gate.py` fails a clip
that lacks either: before the voice is paid for, before the clip is registered, in `build.py`, and in
CI. No real page found means no clip: publish the text story only.

Three more rules sit in the same gate:

- **Instagram is vertical 9:16.** `destinations` in the spec says where the clip goes (default: site and
  Instagram). The shape is measured on the finished clip as a viewer sees it. A clip with no
  `destinations` is judged as an Instagram clip.
- **Existing standard first.** `standard` in the spec names the revision of the RealUFO showcase clip
  standard (hectorchanht/realufo `showcase/README.md`) the job followed. Known revisions:
  `STANDARDS` in `clip_gate.py`.

- **Real reports only.** Newspaper material names its outlet, issue date and link. The gate refuses a page
  that is declared AI-generated or whose metadata says so, a passage that is only a stamp ("BREAKING"), the
  same asset twice in a clip, and a passage an earlier clip already showed. It cannot spot a generated page
  that carries false source details and no metadata: open the link and compare before you name it.

Text layout: kicker, domain, headline and captions stay inside y 134-980 of the 720x1280 frame, clear of
the app's own tabs, caption and buttons, and the highlighted passage sits in the free band between
headline and captions. The positions are the constants at the top of `make_short.py`; a long headline or
caption gets a smaller font, and a text outside the zone stops the run before the voice is paid for.

Tests: `python3 tests/test_clip_gate.py` (needs ffmpeg with drawtext; set `GNS_FONT` where DejaVu is
not in `/usr/share/fonts`).

## Source diversity

Global, not personal: `source_gate.py` reads the newest 50 stories and fails when one person or outlet
is a source of more than half of them. Reuters, Associated Press and AFP may be cited more often, but
only next to an independent source. `build.py` refuses to build and CI fails on a breach.

See the spread: `python3 source_gate.py --all`. Tests: `python3 tests/test_source_gate.py`.

## Space news

`/news/` opens with a small block of space headlines from the Spaceflight News API, and Pixabay photos once a
key is set. The page asks `/api/top-picks/space-news` and `/api/top-picks/images?q=rocket%20launch`
(`functions/api/top-picks/`) after it has loaded. Both always answer 200; without data the block hides.

- Turn the photos on: add the secret `PIXABAY_KEY` to the Cloudflare Pages project, then redeploy.
- `functions/_lib/dawn-toppicks/` is a synced copy of `lib/dawn-toppicks/v1/` in hectorchanht/dawn-studio.
  Change it there, then copy the files; CI fails when they differ.
- `/api/` is never kept by the service worker: Pixabay results may live 24 hours at most.

Tests: `node --test tests/test_top_picks.mjs` (Node 24+).

## Light and dark

Dark on the first open, then the reader's saved choice; the button in the header switches. Colours are the tokens
at the top of `CSS` in `build.py`: every new colour gets a dark and a light value. The switch is `@dawn-studio/theme`,
kept as `src/dawn-theme.js`; `src/theme-init.js` is the script it makes for the page head.

Tests: `node --test tests/test_theme.mjs` (Node 24+).

## Slot guard

A news slot may add a story, never put old site code back. On every push to `main`, `slot_guard.py --fix`
finds shared files that a slot commit returned to an earlier version, puts the newer ones back, rebuilds every
page and pushes the result. Check by hand: `python3 slot_guard.py`. Tests: `python3 tests/test_slot_guard.py`.

## Contact

- hello@globalnewsshorts.com
- tips@globalnewsshorts.com

## Licence

This software is licensed under the PolyForm Noncommercial License 1.0.0 - see [LICENSE](LICENSE).

Commercial or business use of this software requires the prior written acknowledgement of Dawn Studio.
