#!/usr/bin/env python3
"""Seam tests for the dawn-gate secret-file name rule.

Both sides matter: a real secret file must fail the gate, and news slugs with
the word "secretary" must not (a gate that is always red hides a real leak).
Each case runs the real check.py on a temporary tree and reads its exit code.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(REPO, ".github", "dawn-gate", "check.py")

MUST_FAIL = [
    "secret", "secrets.json", "client-secret.json", "client_secret.json",
    "clientSecret.txt", "mysecrets.yml", "secret-ary.json", "credentials.json",
    "secretary-secret.json", "secretarykey.json", "secretariat_client-secret.json",
    ".env", ".env.production", "server.pem", "server.key",
]
MUST_PASS = [
    "un-security-council-recommends-catherine-pollard-caretaker-secretary-general.mp4",
    "secretary.jpg", "Secretary-General.html", "us-undersecretary-visits.jpg",
    "defence-secretaries-meet.mp4", "un-secretariat-budget.vtt",
    "secretarial-pool.html", ".env.example",
]


def gate(name):
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "videos"))
        open(os.path.join(root, "videos", name), "w").close()
        r = subprocess.run([sys.executable, CHECK, root], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class SecretNameRule(unittest.TestCase):
    def test_secret_files_fail(self):
        for name in MUST_FAIL:
            with self.subTest(name=name):
                code, out = gate(name)
                self.assertEqual(code, 1, out)
                self.assertIn("secret-pattern file: videos/" + name, out)

    def test_secretary_words_pass(self):
        for name in MUST_PASS:
            with self.subTest(name=name):
                code, out = gate(name)
                self.assertEqual(code, 0, out)


class OtherRules(unittest.TestCase):
    """Folders and markdown. dawn-gate is the only required check, so nothing else stops these."""

    def gate(self, *paths):
        with tempfile.TemporaryDirectory() as root:
            for path in paths:
                os.makedirs(os.path.join(root, os.path.dirname(path)), exist_ok=True)
                open(os.path.join(root, path), "w").close()
            r = subprocess.run([sys.executable, CHECK, root], capture_output=True, text=True)
            return r.returncode, r.stdout + r.stderr

    def test_internal_paths_fail_by_name(self):
        for path, said in ((".planning/STATE.txt", "banned directory: .planning/"),
                           ("docs/plans/a.txt", "banned directory: docs/plans/"),
                           (".claude/settings.json", "dotfile directory: .claude/"),
                           ("src/.cache/a", "dotfile directory: src/.cache/"),
                           ("CLAUDE.md", "internal markdown: CLAUDE.md"),
                           ("docs/NOTES.MD", "internal markdown: docs/NOTES.MD"),
                           ("READMEold.md", "internal markdown: READMEold.md"),
                           ("indexnow.key", "secret-pattern file: indexnow.key")):
            with self.subTest(path):
                code, out = self.gate("index.html", path)
                self.assertEqual(code, 1, out)
                self.assertIn(said, out)

    def test_public_paths_pass(self):
        code, out = self.gate("README.md", "README.en.md", "docs/README.md", "LICENSE.md", ".github/workflows/a.yml",
                              ".githooks/pre-push", ".well-known/security.txt", "src/indexnow.key", ".gitignore")
        self.assertEqual(code, 0, out)

    def test_every_leak_is_listed_at_once(self):
        code, out = self.gate(".planning/a", "CLAUDE.md", "server.pem")
        self.assertEqual((code, out.count("\n  - ")), (1, 3), out)


if __name__ == "__main__":
    unittest.main()
