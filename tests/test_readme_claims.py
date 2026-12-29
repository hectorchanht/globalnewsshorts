"""The READMEs say what the code does. Run: python3 tests/test_readme_claims.py

Both languages name the same files and commands, every one of them exists, the numbers in the text are
the numbers in the code, and no test file sits in tests/ without a workflow that runs it."""
import glob
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import clip_gate  # noqa: E402
import make_short  # noqa: E402
import source_gate  # noqa: E402


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


READMES = {name: read(name) for name in ("README.md", "README.en.md")}
# In the READMEs, but in another repo.
ELSEWHERE = {"showcase/README.md", "lib/dawn-toppicks/v1/"}


def code(text):
    return set(re.findall(r"`([^`\n]+)`", text))


def repo_paths(text):
    """Every file or folder of this repo that a code span names, alone or inside a command."""
    words = {w for span in code(text) for w in span.split()}
    return {w for w in words if re.fullmatch(r"[\w.-]+(/[\w.-]+)*(/|\.(py|mjs|json|md))", w)} - ELSEWHERE


class ReadmeClaims(unittest.TestCase):
    def test_both_languages_name_the_same_files_and_commands(self):
        self.assertEqual(code(READMES["README.md"]), code(READMES["README.en.md"]))

    def test_every_named_file_exists(self):
        for name, text in READMES.items():
            paths = repo_paths(text)
            self.assertGreater(len(paths), 8, name)
            self.assertEqual([p for p in sorted(paths) if not os.path.exists(os.path.join(ROOT, p))], [], name)

    def test_numbers_match_the_code(self):
        zone = f"y {make_short.SAFE_TOP}-{make_short.SAFE_BOTTOM}"
        frame = f"{make_short.W}x{make_short.H}"
        self.assertEqual(source_gate.MAX_SHARE, 0.5, "the READMEs say: more than half")
        self.assertEqual(clip_gate.IG_SHAPE, 9 / 16, "the READMEs say: 9:16")
        for name, text in READMES.items():
            for claim in (zone, frame, *source_gate.WIRES):
                self.assertIn(claim, text, name)
            self.assertRegex(text, rf"(newest|最新) {source_gate.WINDOW} ", name)

    def test_every_test_file_is_run_by_a_workflow(self):
        flows = "".join(read(".github", "workflows", n) for n in os.listdir(os.path.join(ROOT, ".github", "workflows")))
        tests = [os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "tests", "test_*"))]
        self.assertGreater(len(tests), 5)
        self.assertEqual([t for t in sorted(tests) if f"tests/{t}" not in flows], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
