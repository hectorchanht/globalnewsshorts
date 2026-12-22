# Global News Shorts

USA & world, in shorts.

## Links

https://globalnewsshorts.com

## Clip standard

Every generated clip uses slow-moving motion pictures and shows the real newspaper page with the
relevant passage highlighted. `make_short.py` takes both in its spec (`motion`, `newspaper`; see the
top of that file) and writes the evidence to `src/manifests/<slug>.json`. `clip_gate.py` fails a clip
that lacks either: before the voice is paid for, before the clip is registered, in `build.py`, and in
CI. No real page found means no clip: publish the text story only.

Tests: `python3 tests/test_clip_gate.py` (needs ffmpeg with drawtext; set `GNS_FONT` where DejaVu is
not in `/usr/share/fonts`).

## Contact

- hello@globalnewsshorts.com
- tips@globalnewsshorts.com

## Licence

This software is licensed under the PolyForm Noncommercial License 1.0.0 - see [LICENSE](LICENSE).

Commercial or business use of this software requires the prior written acknowledgement of Dawn Studio.
