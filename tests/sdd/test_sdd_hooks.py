"""Tests for the sdd plugin's hooks. Run from the repository root: python -m unittest discover -s tests/sdd -v

The hook script runs as a child process, fed hook JSON on stdin, against throwaway boards and a
repository in a temporary folder (BACKLOG_CWD points at the temp board, and SDD_FACTORY_DIR at an empty
folder so no real mcp.json is read), so no real board is touched.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "sdd"
HOOKS = PLUGIN / "hooks" / "sdd_hooks.py"
sys.path.insert(0, str(HOOKS.parent))
import sdd_hooks  # noqa: E402


class DoneTargets(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sdd-targets-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.cwd = self.tmp / "repo"
        self.cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k != "BACKLOG_CWD"}
        env["SDD_FACTORY_DIR"] = str(self.tmp / "user-factory")
        patcher = unittest.mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ids(self, name, **tool_input):
        return [t[0] for t in sdd_hooks.done_targets({"tool_name": name, "tool_input": tool_input, "cwd": str(self.cwd)})]

    def cli(self, command):
        return sdd_hooks.done_targets({"tool_name": "Execute", "tool_input": {"command": command}, "cwd": str(self.cwd)})

    def test_mcp_edit(self):
        self.assertEqual(self.ids("mcp__backlog__task_edit", id="TASK-3", status="Done"), ["TASK-3"])
        self.assertEqual(self.ids("backlog___task_edit", id="TASK-3", status=" done "), ["TASK-3"])
        self.assertEqual(self.ids("mcp__backlog__task_edit", id="TASK-3", status="In Review"), [])
        self.assertEqual(self.ids("mcp__backlog__task_edit", id="TASK-3", notesAppend=["Done"]), [])

    def test_cli_edit(self):
        both = {
            "backlog task edit TASK-3 -s Done": ["TASK-3"],
            'backlog task edit 3 --status "Done" --notes x': ["3"],
            "backlog.cmd task edit TASK-3.1 --status=done": ["TASK-3.1"],
            "backlog task edit TASK-1 TASK-2 -s Done": ["TASK-1", "TASK-2"],          # bulk edit
            "backlog task edit -s Done TASK-3": ["TASK-3"],                            # option first
            "backlog task edit --plain -sDone TASK-3": ["TASK-3"],                     # attached value
            'backlog task edit TASK-3 --status " Done "': ["TASK-3"],                  # padded value
            "backlog task edit TASK-1 --notes x; backlog task edit TASK-2 -s Done": ["TASK-2"],
            "backlog task edit TASK-1 --notes x\nbacklog task edit TASK-2 -s Done": ["TASK-2"],
            'backlog task edit TASK-3 -s "In Review"': [],
            "backlog task edit TASK-3 --notes 'set -s Done later'": [],
            'echo "backlog task edit TASK-1 -s Done"': [],
            "echo task edit -s Done": [],
            'backlog task edit TASK-3 --notes ";" -s Done': ["TASK-3"],                # quoted separators
            "backlog task edit TASK-3 --append-notes '|' --status Done": ["TASK-3"],
            "backlog task edit TASK-3 -s Done > out.txt": ["TASK-3"],                  # redirections
            "backlog task edit TASK-3 --notes '5'> out.txt -s Done": ["TASK-3"],       # quoted number kept
            "backlog task edit TASK-3 --clear-assignees -s Done": ["TASK-3"],          # later --clear-* options
            "backlog task edit TASK-3 --clear-modified-files --clear-decisions --status Done": ["TASK-3"],
            "backlog task edit TASK-3 --notes x  # later: -s Done": [],                # comments
            "# don't forget\nbacklog task edit TASK-3 -s Done": ["TASK-3"],
            "backlog task edit TASK-3 --notes issue#3 -s Done": ["TASK-3"],
            'backlog task edit TASK-3 --notes "unclosed -s Done': ["TASK-3"],         # unclosed quote
        }
        bash = {
            "backlog task edit TASK-3 \\\n  -s Done": ["TASK-3"],                      # continuation
            "backlog task edit TASK-3 --notes it\\'s -s Done": ["TASK-3"],             # escapes
            "backlog task edit TASK-3 --notes a\\>b -s Done": ["TASK-3"],
            'backlog task edit TASK-3 --notes "say \\"hi\\"" -s Done': ["TASK-3"],
            "backlog task edit TASK-3 -s Done 2>&1": ["TASK-3"],
            "backlog task edit TASK-3 -s Done &> log.txt": ["TASK-3"],
            "backlog task edit 7&> log.txt -s Done": ["7"],                            # &> takes no stream
        }
        powershell = {
            "backlog task edit TASK-3 `\r\n  -s Done": ["TASK-3"],                     # continuation
            "Set-Location \\\nbacklog task edit TASK-3 -s Done": ["TASK-3"],           # \ is the drive root
            "cd C:\\work\\\nbacklog task edit TASK-3 -s Done": ["TASK-3"],
            r"& 'C:\npm\backlog.cmd' task edit TASK-3 -s Done": ["TASK-3"],
            "backlog task edit TASK-3 --notes 'it''s' -s Done": ["TASK-3"],
            'backlog task edit TASK-3 --notes "say `"hi`"" -s Done': ["TASK-3"],
            "backlog task edit TASK-3 -s Done 2> $null": ["TASK-3"],
            "backlog task edit TASK-3 -s Done *>&1 | Out-Null": ["TASK-3"],
        }
        for pwsh, extra in ((False, bash), (True, powershell)):
            with unittest.mock.patch.object(sdd_hooks, "POWERSHELL", pwsh):
                for command, want in {**both, **extra}.items():
                    with self.subTest(command, powershell=pwsh):
                        self.assertEqual([t[0] for t in self.cli(command)], want)

    def test_shell_override(self):
        for value, want in (("bash", False), ("PowerShell", True), ("pwsh", True), ("sh", False)):
            with self.subTest(value), unittest.mock.patch.dict(os.environ, {"SDD_SHELL": value}):
                self.assertEqual(sdd_hooks.uses_powershell(), want)
        for value in ("", "fish"):
            with self.subTest(value), unittest.mock.patch.dict(os.environ, {"SDD_SHELL": value}):
                self.assertEqual(sdd_hooks.uses_powershell(), os.name == "nt")

    def test_cli_board_follows_the_command(self):
        other = self.tmp / "other"
        _, board, repo = self.cli(f'cd "{other}" && backlog task edit TASK-1 -s Done')[0]
        self.assertEqual((Path(board), Path(repo)), (other.resolve(), other.resolve()))  # session isn't a checkout
        subprocess.run(["git", "init", "-q", str(self.cwd)], check=True)
        _, board, repo = self.cli(f'cd "{other}" && backlog task edit TASK-1 -s Done')[0]
        self.assertEqual((Path(board), Path(repo)), (other.resolve(), self.cwd.resolve()))  # board elsewhere
        _, board, _ = self.cli(f"BACKLOG_CWD={other} backlog task edit TASK-1 -s Done")[0]
        self.assertEqual(Path(board), other.resolve())
        _, board, _ = self.cli(f"$env:BACKLOG_CWD = '{other}'; backlog task edit TASK-1 -s Done")[0]
        self.assertEqual(Path(board), other.resolve())
        _, board, _ = self.cli("backlog task edit TASK-1 -s Done")[0]
        self.assertEqual(Path(board), self.cwd.resolve())

    def test_mcp_board_comes_from_its_config(self):
        pinned = self.tmp / "pinned"
        (self.cwd / ".factory").mkdir()
        (self.cwd / ".factory" / "mcp.json").write_text(json.dumps({"mcpServers": {
            "backlog": {"command": "backlog", "args": ["mcp", "start", "--cwd", str(pinned)]}}}), encoding="utf-8")
        got = sdd_hooks.done_targets({"tool_name": "mcp__backlog__task_edit", "cwd": str(self.cwd),
                                      "tool_input": {"id": "TASK-1", "status": "Done"}})
        self.assertEqual(Path(got[0][1]), pinned.resolve())


class GateBudget(unittest.TestCase):
    """The Done gate stops at the first denial and shares one time budget across a bulk edit's tasks."""

    def gate(self, outputs, clock):
        calls = []

        def where(tid, *a, **kw):
            calls.append((tid, kw.get("timeout")))
            return outputs[tid]
        targets = [("TASK-1", "b", "r"), ("TASK-2", "b", "r")]
        buf = io.StringIO()
        with unittest.mock.patch.object(sdd_hooks, "done_targets", return_value=targets), \
                unittest.mock.patch.object(sdd_hooks, "where", side_effect=where), \
                unittest.mock.patch.object(sdd_hooks, "monotonic", side_effect=clock), \
                contextlib.redirect_stdout(buf):
            sdd_hooks.done_gate({})
        return calls, json.loads(buf.getvalue())

    def test_first_denial_returns_at_once(self):
        calls, res = self.gate({"TASK-1": "Outcome: Phase 3", "TASK-2": "Outcome: Phase 5"}, [0, 0])
        self.assertEqual([c[0] for c in calls], ["TASK-1"])
        self.assertEqual(res["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_lookups_share_one_deadline(self):
        clock = [0, 10, sdd_hooks.GATE_BUDGET - 1]
        calls, res = self.gate({"TASK-1": "Outcome: Phase 5", "TASK-2": "Outcome: Phase 3"}, clock)
        self.assertEqual(calls, [("TASK-1", sdd_hooks.GATE_BUDGET - 10)])
        self.assertIn("ran out of time before checking TASK-2", res["systemMessage"])

@unittest.skipUnless(shutil.which("backlog") and shutil.which("git"), "needs the backlog CLI and git")
class Hooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sdd-hooks-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.repo = cls.tmp / "repo"
        cls.repo.mkdir()
        cls.git("init", "-q", "--bare", "-b", "main", str(cls.tmp / "origin.git"), cwd=cls.tmp)
        cls.git("init", "-q", "-b", "main")
        cls.git("remote", "add", "origin", str(cls.tmp / "origin.git"))
        cls.git("commit", "-q", "--allow-empty", "-m", "init")
        cls.git("push", "-q", "origin", "main")
        cls.init_board(cls.repo)
        cls.here = cls.tmp / "here"        # two fresh boards whose task IDs overlap
        cls.other = cls.tmp / "other"
        cls.bare = cls.tmp / "bare"        # a board without the SDD status and label
        for b in (cls.here, cls.other, cls.bare):
            b.mkdir()
            cls.git("init", "-q", "-b", "main", cwd=b)
        cls.init_board(cls.here)
        cls.init_board(cls.other)
        cls.init_board(cls.bare, sdd=False)

    @classmethod
    def init_board(cls, board, sdd=True, git=True):
        cls.bl("init", "hooks", "--defaults", "--integration-mode", "none", "--check-branches", "false",
               *([] if git else ["--no-git"]), board=board)
        cfg = board / "backlog" / "config.yml"
        assert cfg.exists(), "backlog init didn't write to the temp board"
        if sdd:
            text = cfg.read_text(encoding="utf-8")
            cfg.write_text(text.replace('statuses: ["To Do", "In Progress", "Done"]',
                                        'statuses: ["To Do", "In Progress", "In Review", "Done"]')
                           .replace("labels: []", 'labels: ["sdd"]'), encoding="utf-8")

    @classmethod
    def git(cls, *args, cwd=None):
        cwd = cwd or cls.repo
        subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)
        return subprocess.run(["git", "-C", str(cwd), "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()

    @classmethod
    def bl(cls, *args, board=None):
        board = board or cls.repo
        env = dict(os.environ, BACKLOG_CWD=str(board))
        p = subprocess.run([shutil.which("backlog"), *args], cwd=board, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise AssertionError(f"backlog {args}: {p.stderr or p.stdout}")
        return p.stdout

    def create(self, *args, board=None):
        out = self.bl("task", "create", *args, "--plain", board=board)
        return "TASK-" + re.search(r"task-(\d+(?:\.\d+)?) - ", out).group(1)

    def hook(self, name, board=None, **data):
        env = dict(os.environ, BACKLOG_CWD=str(board or self.repo), DROID_PLUGIN_ROOT=str(PLUGIN),
                   SDD_FACTORY_DIR=str(self.tmp / "user-factory"))
        if board is False:  # no BACKLOG_CWD: the backlog CLI uses its working folder
            del env["BACKLOG_CWD"]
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
                            tool_input={"command": via if " " in via else f"backlog task edit {tid} -s Done"}, **kw)
        return json.loads(out) if out else None

    def denied(self, res):
        return bool(res) and res.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def on_branch(self, tid):
        self.git("checkout", "-q", "-b", f"task/{tid}")
        self.addCleanup(self.git, "checkout", "-q", "main")

    def test_cd_to_an_external_board_keeps_the_code_repo(self):
        ext = self.tmp / "external"        # a board with no git metadata, outside the code repository
        ext.mkdir()
        self.init_board(ext, git=False)
        tid = self.create("External", "-l", "sdd", board=ext)
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task", board=ext)
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved", board=ext)
        self.addCleanup(self.git, "push", "-q", "origin", "--delete", f"task/{tid}")
        self.addCleanup(self.git, "branch", "-q", "-D", f"task/{tid}")
        self.on_branch(tid)
        self.git("commit", "-q", "--allow-empty", "-m", "work")
        self.git("push", "-q", "origin", f"task/{tid}")
        res = self.done(tid, via=f'cd "{ext}"; backlog task edit {tid} -s Done', board=False)
        self.assertTrue(self.denied(res), res)
        self.assertIn("Outcome: Phase 3", res["hookSpecificOutput"]["permissionDecisionReason"])

    def test_lifecycle(self):
        tid = self.create("Hooked", "-l", "sdd")
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task")
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved")
        self.assertEqual(self.hook("session-start"), "")
        self.assertEqual(self.hook("pre-compact"), "")

        self.on_branch(tid)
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
        self.assertTrue(self.denied(self.done(tid, via=f'backlog task edit {tid} --notes ";" -s Done')))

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

    def test_session_hooks_use_the_repos_own_board(self):
        tid = self.create("Own board", "-l", "sdd")
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task")
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved")
        self.on_branch(tid)
        elsewhere = self.tmp / "elsewhere"  # BACKLOG_CWD names a folder with no board
        ctx = self.hook("session-start", board=elsewhere)
        self.assertIn(f"branch `task/{tid}`", ctx)
        self.assertIn("Outcome:", ctx)
        self.assertIn(tid, self.hook("pre-compact", board=elsewhere))
        sub = self.repo / "sub"            # a session started below the repository root
        sub.mkdir(exist_ok=True)
        self.assertIn("Outcome:", self.hook("session-start", board=elsewhere, cwd=str(sub)))
        self.assertIn(tid, self.hook("pre-compact", board=elsewhere, cwd=str(sub)))

    def test_session_hooks_use_backlog_cwd_without_an_own_board(self):
        ext = self.tmp / "ext-board"       # the board lives outside a code repository that has none
        ext.mkdir()
        self.init_board(ext, git=False)
        tid = self.create("External task", "-l", "sdd", board=ext)
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task", board=ext)
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved", board=ext)
        code = self.tmp / "boardless"
        code.mkdir()
        self.git("init", "-q", "-b", f"task/{tid}", cwd=code)
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=code)
        ctx = self.hook("session-start", board=ext, cwd=str(code))
        self.assertIn(f"branch `task/{tid}`", ctx)
        self.assertIn("Outcome:", ctx)
        self.assertIn(tid, self.hook("pre-compact", board=ext, cwd=str(code)))

    def test_bulk_edit_checks_every_task(self):
        plain = self.create("Plain neighbour")
        sdd = self.create("SDD neighbour", "-l", "sdd")
        res = self.done(plain, via=f"backlog task edit {plain} {sdd} -s Done")
        self.assertTrue(self.denied(res), res)
        self.assertIn(sdd, res["hookSpecificOutput"]["permissionDecisionReason"])

    def test_edit_checked_on_the_board_it_changes(self):
        tid = self.create("Plain here", board=self.here)
        self.assertEqual(self.create("SDD elsewhere", "-l", "sdd", board=self.other), tid)
        kw = {"board": False, "cwd": str(self.here)}
        res = self.done(tid, via=f'cd "{self.other}"; backlog task edit {tid} -s Done', **kw)
        self.assertTrue(self.denied(res), res)
        self.assertIsNone(self.done(tid, via=f"backlog task edit {tid} -s Done", **kw))
        self.assertTrue(self.denied(self.done(tid, via=f"BACKLOG_CWD='{self.other}' backlog task edit {tid} -s Done", **kw)))

    def test_board_not_set_up_warns_for_sdd_tasks(self):
        sdd = self.create("Labelled", "-l", "sdd", board=self.bare)
        res = self.done(sdd, board=self.bare)
        self.assertIn("didn't check", res["systemMessage"])
        plain = self.create("Unlabelled", board=self.bare)
        self.assertIsNone(self.done(plain, board=self.bare))

    def test_not_sdd_and_no_board(self):
        tid = self.create("Plain task")
        self.assertIsNone(self.done(tid))
        self.on_branch(tid)
        self.assertEqual(self.hook("session-start"), "")
        self.assertEqual(self.hook("pre-compact"), "")
        self.bl("task", "edit", tid, "--status", "Done")
        self.assertEqual(self.hook("session-start"), "")  # a Done plain task stays silent too
        empty = self.tmp / "empty"
        empty.mkdir(exist_ok=True)
        res = self.done(tid, board=empty)
        self.assertIn("couldn't check", res["systemMessage"])

    def test_parent_branch_keeps_the_subtask(self):
        parent = self.create("Feature", "-l", "sdd")
        self.create("Part", "-l", "sdd", "-p", parent)
        self.on_branch(parent)
        self.assertIn("keep that subtask's ID", self.hook("pre-compact"))

    def test_other_edits_pass_silently(self):
        out = self.hook("done-gate", tool_name="mcp__backlog__task_edit",
                        tool_input={"id": "TASK-1", "status": "In Progress"})
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
