"""The published HTML of the site, for the tests that read every page (not a test itself)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def published(*tops):
    """(path from the repo root, text) of each page in tops: a file, or a folder read with its subfolders."""
    for top in tops:
        path = os.path.join(ROOT, top)
        files = [path] if path.endswith(".html") else [
            os.path.join(d, n) for d, _, names in os.walk(path) for n in names if n.endswith(".html")]
        for name in files:
            with open(name) as f:
                yield os.path.relpath(name, ROOT), f.read()
