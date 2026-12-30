"""Tests for the sdd plugin's hooks. Run from the repository root: python -m unittest discover -s tests/sdd -v

The hook script runs as a child process, fed hook JSON on stdin, against a throwaway board and
repository in a temporary folder (BACKLOG_CWD points at the temp board), so no real board is touched.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "sdd"
HOOKS = PLUGIN / "hooks" / "sdd_hooks.py"
sys.path.insert(0, str(HOOKS.parent))
import sdd_hooks  # noqa: E402


class DoneTarget(unittest.TestCase):
    def target(self, name, **tool_input):
        return sdd_hooks.done_target({"tool_name": name, "tool_input": tool_input})

    def test_mcp_edit(self):
        self.assertEqual(self.target("backlog___task_edit", id="TASK-3", status="Done"), "TASK-3")
        self.assertEqual(self.target("backlog___task_edit", id="TASK-3", status="done"), "TASK-3")
        self.assertIsNone(self.target("backlog___task_edit", id="TASK-3", status="In Review"))
        self.assertIsNone(self.target("backlog___task_edit", id="TASK-3", notesAppend=["Done"]))

    def test_cli_edit(self):
        self.assertEqual(self.target("Execute", command="backlog task edit TASK-3 -s Done"), "TASK-3")
        self.assertEqual(self.target("Execute", command='backlog task edit 3 --status "Done" --notes x'), "3")
        self.assertEqual(self.target("Execute", command="backlog.cmd task edit TASK-3.1 --status=done"), "TASK-3.1")
        self.assertIsNone(self.target("Execute", command='backlog task edit TASK-3 -s "In Review"'))
        self.assertIsNone(self.target("Execute", command="backlog task edit TASK-3 --notes 'set -s Done later'"))
        self.assertIsNone(self.target("Execute", command="echo task edit -s Done"))


@unittest.skipUnless(shutil.which("backlog") and shutil.which("git"), "needs the backlog CLI and git")
class Hooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sdd-hooks-"))
        cls.repo = cls.tmp / "repo"
        cls.repo.mkdir()
        cls.git("init", "-q", "--bare", "-b", "main", str(cls.tmp / "origin.git"), cwd=cls.tmp)
        cls.git("init", "-q", "-b", "main")
        cls.git("remote", "add", "origin", str(cls.tmp / "origin.git"))
        cls.git("commit", "-q", "--allow-empty", "-m", "init")
        cls.git("push", "-q", "origin", "main")
        cls.bl("init", "hooks", "--defaults", "--integration-mode", "none", "--check-branches", "false")
        cfg = cls.repo / "backlog" / "config.yml"
        assert cfg.exists(), "backlog init didn't write to the temp board"
        text = cfg.read_text(encoding="utf-8")
        cfg.write_text(text.replace('statuses: ["To Do", "In Progress", "Done"]',
                                    'statuses: ["To Do", "In Progress", "In Review", "Done"]')
                       .replace("labels: []", 'labels: ["sdd"]'), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def git(cls, *args, cwd=None):
        cwd = cwd or cls.repo
        subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)
        return subprocess.run(["git", "-C", str(cwd), "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()

    @classmethod
    def bl(cls, *args):
        env = dict(os.environ, BACKLOG_CWD=str(cls.repo))
        p = subprocess.run([shutil.which("backlog"), *args], cwd=cls.repo, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise AssertionError(f"backlog {args}: {p.stderr or p.stdout}")
        return p.stdout

    def create(self, *args):
        out = self.bl("task", "create", *args, "--plain")
        return "TASK-" + re.search(r"task-(\d+(?:\.\d+)?) - ", out).group(1)

    def hook(self, name, board=None, **data):
        env = dict(os.environ, BACKLOG_CWD=str(board or self.repo), DROID_PLUGIN_ROOT=str(PLUGIN))
        data.setdefault("cwd", str(self.repo))
        p = subprocess.run([sys.executable, str(HOOKS), name], input=json.dumps(data), env=env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def done(self, tid, via="mcp", **kw):
        if via == "mcp":
            out = self.hook("done-gate", tool_name="mcp__backlog__task_edit",
                            tool_input={"id": tid, "status": "Done"}, **kw)
        else:
            out = self.hook("done-gate", tool_name="Execute",
                            tool_input={"command": f"backlog task edit {tid} -s Done"}, **kw)
        return json.loads(out) if out else None

    def denied(self, res):
        return bool(res) and res.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def test_lifecycle(self):
        tid = self.create("Hooked", "-l", "sdd")
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task")
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved")
        self.assertEqual(self.hook("session-start"), "")
        self.assertEqual(self.hook("pre-compact"), "")

        self.git("checkout", "-q", "-b", f"task/{tid}")
        try:
            head = self.git("commit", "-q", "--allow-empty", "-m", "work")
            self.git("push", "-q", "origin", f"task/{tid}")
            ctx = self.hook("session-start", source="startup")
            self.assertIn(f"branch `task/{tid}`", ctx)
            self.assertIn("Outcome: Phase 3", ctx)
            self.assertIn("Not fetched", ctx)
            self.assertIn(tid, self.hook("pre-compact"))

            res = self.done(tid)
            self.assertTrue(self.denied(res), res)
            self.assertIn("Outcome: Phase 3", res["hookSpecificOutput"]["permissionDecisionReason"])
            self.assertTrue(self.denied(self.done(tid, via="cli")))

            self.bl("task", "edit", tid, "--status", "In Review")
            created = self.bl("doc", "create", f"Validation: {tid} round 1", "-p", "validation", "--plain")
            did = re.search(r"doc-\d+", created).group(0)
            doc = next((self.repo / "backlog" / "docs" / "validation").glob(f"{did} *"))
            with doc.open("a", encoding="utf-8") as f:
                f.write(f"\n**Range:** {'0' * 40}..{head}\n**Overall:** PASS\n")
            self.bl("task", "edit", tid, "--add-doc", did)
            self.assertTrue(self.denied(self.done(tid)))  # PASS but no checkpoint #3 yet

            self.bl("task", "edit", tid, "--comment", f"Checkpoint #3 approved at {head}")
            self.assertIsNone(self.done(tid))
            self.assertIsNone(self.done(tid, via="cli"))
            self.assertIn("Outcome: Phase 5", self.hook("session-start", source="compact"))
        finally:
            self.git("checkout", "-q", "main")

    def test_not_sdd_and_no_board(self):
        tid = self.create("Plain task")
        self.assertIsNone(self.done(tid))
        self.git("checkout", "-q", "-b", f"task/{tid}")
        try:
            self.assertEqual(self.hook("session-start"), "")
        finally:
            self.git("checkout", "-q", "main")
        empty = self.tmp / "empty"
        empty.mkdir(exist_ok=True)
        res = self.done(tid, board=empty)
        self.assertIn("couldn't check", res["systemMessage"])

    def test_other_edits_pass_silently(self):
        out = self.hook("done-gate", tool_name="mcp__backlog__task_edit",
                        tool_input={"id": "TASK-1", "status": "In Progress"})
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
