# SPDX-License-Identifier: GPL-3.0-or-later
"""python3 tools/test_adopt.py: archiving, with made-up FreeCAD releases and a local origin."""
import json
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Adopt(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        shutil.copy(ROOT / "myfreecad", self.repo)
        (self.repo / "FREECAD_VERSION").write_text("26.3.0\n")
        self.write_features(["26.3.0"])
        subprocess.run(["git", "init", "-q", "--bare", self.tmp / "origin.git"], check=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        self.commit("start")
        self.git("push", "-q", "origin", "main")

    def write_features(self, tested):
        feature = {"summary": "", "tested_with": tested, "retire_when": "", "replaces": [],
                   "core_tests": [], "gui_tests": [], "gui_shards": 1}
        (self.repo / "features.json").write_text(json.dumps({"One": feature}))

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run_tool(self, command, version):
        app = self.tmp / ("FreeCAD-%s.app" % version)
        (app / "Contents").mkdir(parents=True, exist_ok=True)
        with open(app / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump({"CFBundleShortVersionString": version}, f)
        done = subprocess.run([sys.executable, self.repo / "myfreecad", command, "--app", app],
                              capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def target(self):
        return (self.repo / "FREECAD_VERSION").read_text().strip()

    def archives(self):
        listing = self.git("ls-remote", "origin", "refs/heads/freecad-*").splitlines()
        return {line.split("refs/heads/")[1]: line.split("\t")[0] for line in listing}

    def assertRefused(self, version, message):
        before = self.target(), self.archives()
        code, text = self.run_tool("adopt", version)
        self.assertNotEqual(code, 0)
        self.assertIn(message, text)
        self.assertEqual((self.target(), self.archives()), before)

    def test_archives_each_version_in_turn(self):
        first = self.git("rev-parse", "HEAD")
        self.assertEqual(self.run_tool("adopt", "26.3.1")[0], 0)
        self.assertEqual(self.target(), "26.3.1")
        self.assertEqual(self.git("rev-parse", "freecad-26.3.0"), first)
        features = json.loads((self.repo / "features.json").read_text())
        self.assertEqual(features["One"]["tested_with"], [])
        second = self.commit("adapt to 26.3.1")
        self.assertEqual(self.run_tool("adopt", "27.1.0")[0], 0)
        self.assertEqual(self.archives(), {"freecad-26.3.0": first, "freecad-26.3.1": second})
        self.assertEqual(self.git("show", "freecad-26.3.1:FREECAD_VERSION"), "26.3.1")

    def test_works_from_a_fresh_branch(self):
        self.git("switch", "-q", "-c", "adapt")
        (self.repo / "users-notes.txt").write_text("not part of the repo")
        self.assertEqual(self.run_tool("adopt", "27.1.0")[0], 0)

    def test_refuses_when_the_archive_would_be_wrong(self):
        self.assertRefused("26.3.0", "already for")
        self.assertRefused("25.1.0", "freecad-25.1.0")
        loose = self.repo / "mods" / "New" / "new.py"
        loose.parent.mkdir(parents=True)
        loose.write_text("")
        self.assertRefused("27.1.0", "Uncommitted work")
        self.commit("the new feature")
        self.git("push", "-q", "origin", "main")
        with open(self.repo / "features.json", "a") as f:
            f.write("\n")
        self.assertRefused("27.1.0", "Uncommitted work")
        self.git("checkout", "features.json")
        self.git("switch", "-q", "-c", "early")
        self.commit("work for 27.1 done too early")
        self.assertRefused("27.1.0", "Start from main")

    def test_refuses_when_main_is_behind(self):
        old = self.git("rev-parse", "HEAD")
        self.commit("newer")
        self.git("push", "-q", "origin", "main")
        self.git("reset", "-q", "--hard", old)
        self.assertRefused("27.1.0", "behind")

    def test_never_changes_an_archive(self):
        self.git("push", "-q", "origin", "main:refs/heads/freecad-26.3.0")
        self.commit("more work")
        self.assertRefused("27.1.0", "archives never change")

    def test_failed_push_can_be_repeated(self):
        self.git("remote", "set-url", "--push", "origin", str(self.tmp / "nowhere"))
        self.assertRefused("27.1.0", "push")
        self.git("remote", "set-url", "--push", "origin", str(self.tmp / "origin.git"))
        self.assertEqual(self.run_tool("adopt", "27.1.0")[0], 0)

    def test_other_versions_are_refused_until_adopted(self):
        for command in ("test", "install"):
            code, text = self.run_tool(command, "27.1.0")
            self.assertNotEqual(code, 0)
            self.assertIn("Archive it first", text)
        self.run_tool("adopt", "27.1.0")
        self.assertIn("freecad-26.3.0", self.run_tool("test", "26.3.0")[1])


if __name__ == "__main__":
    unittest.main()
