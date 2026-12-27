"""A slot export from an old copy must not take shared code back in time (2026-12-27, commit 39f7050a)."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import slot_guard as g  # noqa: E402


class SlotGuard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.git("init", "-q")
        self.commit({"build.py": "v1", "sw.js": "v1", "src/news.json": "[]"})
        self.fix = self.commit({"build.py": "v2", "sw.js": "v2"})

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              cwd=self.root, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if text is None:
                os.remove(path)
            else:
                with open(path, "w") as f:
                    f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def test_an_old_export_is_found_with_the_version_to_put_back(self):
        self.commit({"build.py": "v1", "src/news.json": "[1]", "index.html": "x"})
        self.assertEqual(g.stale(self.root), {"build.py": self.fix})

    def test_it_is_still_found_after_later_commits_and_a_second_slot(self):
        self.commit({"build.py": "v1", "src/news.json": "[1]"})
        self.commit({"README.md": "x"})
        self.commit({"sw.js": "v1", "src/clips.json": "[1]"})
        found = g.stale(self.root)
        self.assertEqual({p: self.git("show", f"{c}:{p}") for p, c in found.items()}, {"build.py": "v2", "sw.js": "v2"})

    def test_a_shared_file_the_export_deleted_is_found(self):
        self.commit({"sw.js": None, "src/news.json": "[1]"})
        self.assertEqual(g.stale(self.root), {"sw.js": self.fix})

    def test_a_clean_slot_new_code_and_a_deliberate_revert_pass(self):
        self.commit({"src/news.json": "[1]", "news/a/index.html": "a"})
        self.commit({"build.py": "v3", "src/news.json": "[1,2]"})
        self.commit({"sw.js": "v1"})
        self.assertEqual(g.stale(self.root), {})

    def test_putting_it_back_clears_the_finding(self):
        self.commit({"build.py": "v1", "src/news.json": "[1]"})
        self.commit({"build.py": "v2"})
        self.assertEqual(g.stale(self.root), {})


if __name__ == "__main__":
    unittest.main()
