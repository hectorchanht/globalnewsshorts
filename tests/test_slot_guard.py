"""A slot export from an old copy must not take shared code back in time (2026-12-27, commit 39f7050a)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import slot_guard as g  # noqa: E402


class Repo(unittest.TestCase):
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


class SlotGuard(Repo):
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


BUILD = """import os
os.makedirs("dist/news/a")
for page in ("dist/index.html", "dist/news/a/index.html"):
    with open(page, "w") as f:
        f.write("%s " + open("src/news.json").read())
"""


class Repair(Repo):
    """slot_guard.py run as the job runs it, in a small repo of its own."""

    def setUp(self):
        super().setUp()
        shutil.copy(os.path.join(ROOT, "slot_guard.py"), self.root)
        self.commit({"build.py": BUILD % "old", ".github/workflows/w.yml": "old"})
        self.commit({"build.py": BUILD % "new", ".github/workflows/w.yml": "new"})

    def guard(self, *args):
        r = subprocess.run([sys.executable, "slot_guard.py", *args], cwd=self.root, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def read(self, name):
        with open(os.path.join(self.root, name)) as f:
            return f.read()

    def test_fix_puts_the_code_back_rebuilds_every_page_and_keeps_the_story(self):
        self.commit({"build.py": BUILD % "old", "src/news.json": "[1]", "index.html": "old [1]"})
        code, out = self.guard()
        self.assertEqual(code, 1, out)
        self.assertIn("stale: build.py", out)
        self.assertEqual(self.read("index.html"), "old [1]", "without --fix nothing is written")

        code, out = self.guard("--fix")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("build.py"), BUILD % "new")
        self.assertEqual([self.read("index.html"), self.read("news/a/index.html")], ["new [1]"] * 2)
        self.assertEqual(self.read("src/news.json"), "[1]")
        self.assertFalse(os.path.exists(os.path.join(self.root, "dist")))

        self.git("add", "-A")
        self.git("commit", "-q", "-m", "repair")
        self.assertEqual(self.guard()[0], 0)

    def test_a_stale_workflow_is_reported_not_put_back(self):
        self.commit({".github/workflows/w.yml": "old", "src/news.json": "[1]"})
        code, out = self.guard("--fix")
        self.assertEqual(code, 1, out)
        self.assertIn("put these back by hand: .github/workflows/w.yml", out)
        self.assertEqual(self.read(".github/workflows/w.yml"), "old")


if __name__ == "__main__":
    unittest.main()
