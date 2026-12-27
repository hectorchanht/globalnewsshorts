#!/usr/bin/env python3
"""A news slot may add a story. It may not take the site's code back in time.

The slot writer publishes a clip and a news item from its own copy of this repo. When that copy is old, the
publish also puts back old versions of build.py, the icons or the service worker, and every page is built
from them (2026-12-23, 12-24 and 12-27). The guard finds that and puts the newer files back.

A shared file is stale when its last change came from a slot commit (one that also changes src/news.json or
src/clips.json) and that change returned it to a version it already had before, or deleted it. New code that
ships in a slot commit is a version nobody has seen yet, so it is left alone.

  python3 slot_guard.py          list stale files; exit 1 if there are any
  python3 slot_guard.py --fix    put them back, rebuild every page, leave the result in the working tree
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
STORY = ("src/news.json", "src/clips.json")
# What a slot writes: its stories and media, and the pages build.py makes from them.
SLOT_FILES = STORY + (
    "src/transcripts.json", "src/videos/", "src/manifests/", "src/newspapers/", "src/poster-", "clip-standard-legacy.json",
    "tags/", "news/", "clips/", "embed/", "about/", "captions/", "posters/", "videos/",
    "index.html", "404.html", "feed.xml", "llms.txt", "search-index.json", "sitemap.xml")
# A workflow's own token may not push workflow files: these are reported, never put back by the job.
REPORT_ONLY = ".github/workflows/"


def git(*args, root=ROOT):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, check=True,
                          capture_output=True, text=True).stdout.strip()


def blob(rev, path, root=ROOT):
    """The id of path's content at rev, '' when it is not there."""
    return git("ls-tree", "--format=%(objectname)", rev, "--", path, root=root)


def is_slot(commit, root=ROOT):
    return bool(git("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", commit, "--", *STORY, root=root))


def newer_version(path, root=ROOT):
    """The commit that holds the version a slot export took path back from, or None when path is fine."""
    at, found = "HEAD", None
    while True:
        last = git("log", "-1", "--no-merges", "--format=%H %P", at, "--", path, root=root).split()
        if len(last) != 2 or not is_slot(last[0], root):
            return found
        commit, parent = last
        now = blob(commit, path, root)
        if blob(at, path, root) != now:
            return found
        if now and not git("log", "-1", "--format=%H", f"--find-object={now}", parent, "--", path, root=root):
            return found
        at = found = parent


def stale(root=ROOT):
    """{path: commit to take it from} for every shared file that a slot export took back in time."""
    paths = set(git("ls-files", root=root).splitlines())
    paths |= set(git("log", "-60", "--no-merges", "--diff-filter=D", "--name-only", "--format=", root=root).splitlines())
    found = {p: newer_version(p, root) for p in sorted(paths) if p and not p.startswith(SLOT_FILES)}
    return {p: c for p, c in found.items() if c}


def rebuild():
    subprocess.run([sys.executable, "build.py"], cwd=ROOT, check=True)
    dist = os.path.join(ROOT, "dist")
    shutil.copytree(dist, ROOT, dirs_exist_ok=True)
    shutil.rmtree(dist)


def main(argv):
    found = stale()
    for path, commit in found.items():
        print(f"stale: {path} (a slot export put an old version back; newer one in {commit[:8]})")
    if "--fix" not in argv:
        print(f"slot guard: {len(found)} stale")
        return 1 if found else 0
    for path, commit in found.items():
        if not path.startswith(REPORT_ONLY):
            git("checkout", commit, "--", path)
    rebuild()
    left = [p for p in found if p.startswith(REPORT_ONLY)]
    if left:
        print("slot guard: put these back by hand:", ", ".join(left))
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
