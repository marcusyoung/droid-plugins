"""Tests for sdd_status.py. Run from the repository root: python -m unittest discover -s tests/sdd -v

The end-to-end test needs the backlog CLI and git; it builds a throwaway board and repository in a
temporary folder and sets BACKLOG_CWD (or --board) for every call, so no real board is touched.
"""
from __future__ import annotations

import copy
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "sdd" / "skills" / "sdd" / "scripts"
sys.path.insert(0, str(HERE))
import sdd_status as st  # noqa: E402
import sdd_decisions as gen  # noqa: E402
from sdd_decisions import Model, load, norm  # noqa: E402

DATA = load()
MODEL = Model(DATA)
SCRIPTED = {k for k, d in MODEL.decisions.items() if d.get("script")}
REACHABLE = {x for k in SCRIPTED for x in MODEL.reach(k)}
SHA_A, SHA_B = "a" * 40, "b" * 40


class FakeCtx:
    def __init__(self, given):
        self.given = {k: norm(v) for k, v in given.items()}

    def resolve(self, name):
        if name in self.given:
            return self.given[name], "given"
        if MODEL.inputs[name]["source"] == "judgement":
            raise st.NeedAnswer(name)
        return MODEL.domain[name][0], "default"


class ScenarioRouting(unittest.TestCase):
    """Every scenario in decisions.yaml outside Loops and exits routes the same through the script."""

    def test_scenarios(self):
        names = {k: d["script"] for k, d in MODEL.decisions.items() if d.get("script")}
        cases = [s for s in DATA["scenarios"] if s["decision"] in names]
        self.assertEqual(len(cases), 31)
        for sc in cases:
            with self.subTest(sc["name"]):
                result, path, _ = st.route(DATA, names[sc["decision"]], FakeCtx(sc["given"]))
                self.assertEqual(result, sc["expect"])

    def test_every_looked_up_input_has_a_resolver(self):
        used = {i for k in SCRIPTED for i in MODEL.used_inputs(k)}
        for i in used:
            if MODEL.inputs[i]["source"] != "judgement":
                self.assertTrue(hasattr(st.Context, f"r_{i}"), i)

    def test_unneeded_inputs_are_not_looked_up(self):
        _, path, state = st.route(DATA, "where", FakeCtx({"status": "Done"}))
        self.assertEqual(list(state.values), ["status"])
        self.assertEqual(path, ["status is Done"])

    def test_judgement_input_needs_an_answer(self):
        with self.assertRaises(st.NeedAnswer) as cm:
            st.route(DATA, "before", FakeCtx({"sdd_label": "no", "status": "In Progress"}))
        self.assertEqual(cm.exception.name, "user_says_sdd")


class Generator(unittest.TestCase):
    def broken(self, edit):
        data = copy.deepcopy(DATA)
        edit(data)
        return gen.check(data)

    def test_check_rejects_data_generation_cannot_use(self):
        cases = {
            "outcome without text": lambda d: d["outcomes"]["done"].pop("text"),
            "empty input domain": lambda d: d["inputs"]["three_fails"].update(values=[]),
            "scenario value outside its input": lambda d: d["scenarios"][0]["given"].update(status="Closed"),
            "lookup row that isn't a mapping": lambda d: d["lookups"]["branching"]["rows"].update(bad="x"),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                self.assertTrue(self.broken(edit))
        self.assertEqual(gen.check(copy.deepcopy(DATA)), [])

    def test_rendered_text(self):
        self.assertIn('`python "${DROID_PLUGIN_ROOT}/skills/sdd/scripts/sdd_status.py" where TASK-XXX`',
                      gen.render_decision(DATA, "where_a_task_stands", "sdd"))
        data = copy.deepcopy(DATA)
        data["lookups"]["branching"]["rows"]["single task"]["push"] = "`a | b`"
        row = next(line for line in gen.render_lookup(data, "branching").splitlines() if line.startswith("| single task"))
        self.assertEqual(len(re.findall(r"(?<!\\)\|", row)), len(data["lookups"]["branching"]["columns"]) + 2)


def task(tid, **kw):
    t = {"id": tid, "status": "To Do", "labels": ["sdd"], "parentTaskId": None, "subtasks": [],
         "comments": [], "implementationPlan": "", "implementationNotes": "", "documentation": [],
         "dependencies": []}
    t.update(kw)
    return t


def comments(*bodies):
    return [{"index": i + 1, "body": b} for i, b in enumerate(bodies)]


def report(tid, n, end, overall):
    return (f"---\nid: doc\ntitle: 'Validation: {tid} round {n}'\n---\n\n# Validation: {tid} round {n}, x\n\n"
            f"**Mode:** task\n**Range:** {'c' * 40}..{end}\n**Overall:** {overall}\n")


class FakeBoard:
    def __init__(self, tasks, docs=None):
        self.tasks = {t["id"].upper(): t for t in tasks}
        self.docs = docs or {}

    def task(self, tid):
        return self.tasks[tid.upper()]

    def doc(self, ref):
        mo = re.search(r"doc-\d+", ref)
        return (mo.group(0), self.docs[mo.group(0)]) if mo and mo.group(0) in self.docs else None


class FakeRepo:
    def __init__(self, heads):
        self.heads, self.notes, self.asked = heads, [], []

    def branch_head(self, branch):
        self.asked.append(branch)
        return self.heads.get(branch)


def ctx(tasks, tid, heads=None, docs=None, answers=None):
    return st.Context(FakeBoard(tasks, docs), FakeRepo(heads or {}), tid, answers or {}, MODEL.inputs)


PLAN_OK = ("**Execution shape:** Subtasks\n\n## Task Manifest\n\n| # | Title | Files | Depends On | Labels | "
           "Acceptance Criterion | Proof |\n|---|---|---|---|---|---|---|\n| 1 | A | a.py | — | x | ok | `pytest` |\n")


class Resolvers(unittest.TestCase):
    def test_plan_lines(self):
        for line, want in [("**Execution shape:** Single task", "single"),
                           ("**Execution shape:** Single task with Todos", "todos"),
                           ("**Execution shape:** Subtasks", "subtasks"),
                           ("Execution shape: Subtasks", "unstated")]:
            c = ctx([task("TASK-1", implementationPlan=f"x\n{line}\n")], "TASK-1")
            self.assertEqual(c.r_shape()[0], want, line)
        c = ctx([task("TASK-1", implementationPlan="## Todos\n- [ ] one\n**Status:** Fix\n")], "TASK-1")
        self.assertEqual(c.r_todos_list()[0], "yes")
        self.assertEqual(c.r_fix_subtask()[0], "yes")
        c = ctx([task("TASK-1", implementationPlan="## Todos\nnothing yet\n")], "TASK-1")
        self.assertEqual(c.r_todos_list()[0], "no")

    def test_plan_complete_uses_parent_for_subtask(self):
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}], implementationPlan=PLAN_OK)
        sub = task("TASK-1.1", parentTaskId="TASK-1")
        self.assertEqual(ctx([parent, sub], "TASK-1.1").r_plan_complete()[0], "yes")
        missing_proof = PLAN_OK.replace("| `pytest` |", "|  |")
        self.assertEqual(ctx([task("TASK-2", implementationPlan=missing_proof)], "TASK-2").r_plan_complete()[0], "no")

    def test_checkpoint_comments(self):
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}],
                      comments=comments("Checkpoint #1 approved", "Checkpoint #2 approved; branching: one branch"))
        sub = task("TASK-1.1", parentTaskId="TASK-1", implementationNotes="Needs full plan")
        c = ctx([parent, sub], "TASK-1.1")
        self.assertEqual(c.r_plan_approved()[0], "no")       # #1 must be on the subtask itself
        self.assertEqual(c.r_subtasks_approved()[0], "yes")  # #2 is read from the parent
        self.assertEqual(c.r_needs_full_plan()[0], "yes")
        self.assertEqual(c.r_kind()[0], "subtask")
        self.assertEqual(ctx([parent, sub], "TASK-1").r_kind()[0], "parent")

    def test_head_follows_branching(self):
        for choice, tid, branch in [("child PRs", "TASK-1.1", "task/TASK-1.1"),
                                    ("one branch", "TASK-1.1", "task/TASK-1"),
                                    ("PRs to main", "TASK-1.1", "task/TASK-1.1"),
                                    ("child PRs", "TASK-1", "task/TASK-1")]:
            parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}],
                          comments=comments(f"Checkpoint #2 approved; branching: {choice}"))
            sub = task("TASK-1.1", parentTaskId="TASK-1")
            c = ctx([parent, sub], tid, heads={branch: SHA_A})
            self.assertEqual(c.head()[0], SHA_A, (choice, tid))
        single = ctx([task("TASK-5")], "TASK-5", heads={"task/TASK-5": SHA_A})
        self.assertEqual(single.head()[0], SHA_A)

    def test_parent_prs_to_main_uses_feature_range(self):
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}],
                      comments=comments("Checkpoint #2 approved; branching: PRs to main"))
        self.assertEqual(ctx([parent], "TASK-1").r_report()[0], "none")
        parent["comments"] += comments(f"Feature range: {'c' * 40}..{SHA_B}")[0:1]
        c = ctx([parent], "TASK-1")
        self.assertEqual(c.head()[0], SHA_B)

    def test_missing_branch_or_checkpoint_stops(self):
        sub = task("TASK-1.1", parentTaskId="TASK-1")
        with self.assertRaises(st.Stop):
            ctx([task("TASK-1", subtasks=[{"id": "TASK-1.1"}]), sub], "TASK-1.1").head()
        with self.assertRaises(st.Stop):
            ctx([task("TASK-5")], "TASK-5").head()

    def test_reports_and_approval(self):
        docs = {"doc-1": report("TASK-5", 1, SHA_A, "FAIL"), "doc-2": report("TASK-5", 2, SHA_B, "PASS"),
                "doc-3": report("TASK-9", 7, SHA_B, "FAIL"), "doc-4": "---\ntitle: Decision\n---\n"}
        t = task("TASK-5", documentation=["doc-1", "docs/validation/doc-2 - Validation-TASK-5-round-2.md",
                                          "doc-3", "doc-4"],
                 comments=comments(f"Checkpoint #3 approved at {SHA_A}"))
        at_b = ctx([t], "TASK-5", heads={"task/TASK-5": SHA_B}, docs=docs)
        self.assertEqual(at_b.r_report()[0], "PASS")
        self.assertEqual(at_b.r_latest_report()[0], "PASS")
        self.assertEqual(at_b.r_approval()[0], "no")          # approval was for an older HEAD
        at_a = ctx([t], "TASK-5", heads={"task/TASK-5": SHA_A[:12]}, docs=docs)
        self.assertEqual(at_a.r_report()[0], "FAIL")           # short SHA still matches
        self.assertEqual(at_a.r_approval()[0], "yes")
        elsewhere = ctx([t], "TASK-5", heads={"task/TASK-5": "d" * 40}, docs=docs)
        self.assertEqual(elsewhere.r_report()[0], "none")
        bad = dict(docs, **{"doc-1": "title: 'Validation: TASK-5 round 1'\n**Overall:** PASS\n"})
        with self.assertRaises(st.Stop):
            ctx([t], "TASK-5", heads={"task/TASK-5": SHA_B}, docs=bad).r_latest_report()

    def test_revision_resets_report_and_approval(self):
        docs = {"doc-1": report("TASK-5", 1, SHA_A, "PASS")}
        base = comments(f"Checkpoint #3 approved at {SHA_A}")
        t = task("TASK-5", documentation=["doc-1"], comments=base)
        c = ctx([t], "TASK-5", heads={"task/TASK-5": SHA_A}, docs=docs)
        self.assertEqual((c.r_report()[0], c.r_approval()[0]), ("PASS", "yes"))
        t["comments"] = base + [{"index": 9, "body": "Revision approved after round 1"}]
        c = ctx([t], "TASK-5", heads={"task/TASK-5": SHA_A}, docs=docs)
        self.assertEqual((c.r_report()[0], c.r_approval()[0]), ("none", "no"))  # HEAD unchanged, old contract
        self.assertEqual(c.r_latest_report()[0], "none")                          # retired rounds don't count
        docs["doc-2"] = report("TASK-5", 2, SHA_A, "PASS")
        t["documentation"].append("doc-2")
        t["comments"].append({"index": 10, "body": f"Checkpoint #3 approved at {SHA_A}"})
        c = ctx([t], "TASK-5", heads={"task/TASK-5": SHA_A}, docs=docs)
        self.assertEqual((c.r_report()[0], c.r_approval()[0]), ("PASS", "yes"))

    def test_parent_approval_is_checkpoint_4(self):
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}],
                      comments=comments("Checkpoint #2 approved; branching: child PRs",
                                        f"Checkpoint #3 approved at {SHA_A}"))
        c = ctx([parent], "TASK-1", heads={"task/TASK-1": SHA_A})
        self.assertEqual(c.r_approval()[0], "no")
        parent["comments"] += [{"index": 3, "body": f"Checkpoint #4 approved at {SHA_A}"}]
        self.assertEqual(ctx([parent], "TASK-1", heads={"task/TASK-1": SHA_A}).r_approval()[0], "yes")

    def test_subtasks_done_and_next(self):
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}, {"id": "TASK-1.2"}, {"id": "TASK-1.3"}])
        s1 = task("TASK-1.1", parentTaskId="TASK-1", status="Done")
        s2 = task("TASK-1.2", parentTaskId="TASK-1", dependencies=["TASK-1.3"])
        s3 = task("TASK-1.3", parentTaskId="TASK-1")
        c = ctx([parent, s1, s2, s3], "TASK-1")
        self.assertEqual(c.r_subtasks_done()[0], "no")
        self.assertEqual(c.next_subtasks(), ["TASK-1.3 (To Do, dependencies Done)"])
        s3["status"] = "In Review"
        self.assertEqual(ctx([parent, s1, s2, s3], "TASK-1").next_subtasks(), ["TASK-1.3 (In Review)"])

    def test_markers_must_be_whole_lines(self):
        pending = comments("Checkpoint #1 approved? Not yet",
                           "Checkpoint #2 approved; branching: one branch? Approval pending",
                           f"Checkpoint #3 approved at {SHA_A}? Not yet", "Revision approved after round 1? No",
                           f"Feature range: {'c' * 40}..{SHA_A} (proposed)")
        t = task("TASK-5", comments=pending, documentation=["doc-1"])
        c = ctx([t], "TASK-5", heads={"task/TASK-5": SHA_A}, docs={"doc-1": report("TASK-5", 1, SHA_A, "PASS")})
        self.assertEqual(c.r_plan_approved()[0], "no")
        self.assertEqual(c.r_approval()[0], "no")
        self.assertIsNone(c.revision())
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}], comments=pending)
        sub = task("TASK-1.1", parentTaskId="TASK-1")
        self.assertEqual(ctx([parent, sub], "TASK-1.1").r_subtasks_approved()[0], "no")
        self.assertIsNone(ctx([parent], "TASK-1").last_comment(parent, st.FEATURE_RANGE))
        done = task("TASK-6", comments=comments("Checkpoint #1 approved.", f"Checkpoint #3 approved at {SHA_A}"),
                    documentation=["doc-1"])
        c = ctx([done], "TASK-6", heads={"task/TASK-6": SHA_A}, docs={"doc-1": report("TASK-6", 1, SHA_A, "PASS")})
        self.assertEqual((c.r_plan_approved()[0], c.r_approval()[0]), ("yes", "yes"))

    def test_parent_with_archived_subtasks(self):
        parent = task("TASK-1", subtasks=[], implementationPlan=PLAN_OK, status="In Progress",
                      comments=comments("Checkpoint #1 approved", "Checkpoint #2 approved; branching: child PRs"))
        c = ctx([parent], "TASK-1")
        self.assertEqual(c.r_kind()[0], "parent")
        self.assertEqual(c.r_subtasks_done()[0], "yes")
        result, _, _ = st.route(DATA, "where", c)
        self.assertEqual(result, "phase4b")

    def test_report_identity_is_the_title(self):
        cites = "---\ntitle: Decision on parsing\n---\n\nSee Validation: TASK-5 round 1 for the failure.\n"
        t = task("TASK-5", documentation=["doc-1", "doc-2"])
        docs = {"doc-1": report("TASK-5", 1, SHA_A, "FAIL"), "doc-2": cites}
        self.assertEqual(ctx([t], "TASK-5", docs=docs).r_latest_report()[0], "FAIL")

    def test_plan_sections_are_bounded(self):
        risks = "\n## Risks\n- [ ] check the importer\n"
        c = ctx([task("TASK-1", implementationPlan="## Todos\nnothing yet\n" + risks)], "TASK-1")
        self.assertEqual(c.r_todos_list()[0], "no")
        cases = {
            "no Proof cell": PLAN_OK.replace("| `pytest` |", "||"),
            "empty manifest, later table": "**Execution shape:** Subtasks\n\n## Task Manifest\n\nTBD\n\n## Risks\n\n"
                                           "| Risk | Proof |\n|---|---|\n| a | b |\n",
            "unknown shape": PLAN_OK.replace("Subtasks", "Whatever"),
            "no Proof column": PLAN_OK.replace(" Proof |", " Notes |"),
        }
        for name, plan in cases.items():
            with self.subTest(name):
                self.assertEqual(ctx([task("TASK-2", implementationPlan=plan)], "TASK-2").r_plan_complete()[0], "no")
        self.assertEqual(ctx([task("TASK-2", implementationPlan=PLAN_OK)], "TASK-2").r_plan_complete()[0], "yes")

    def test_next_subtask_prefers_active_before_dependencies(self):
        parent = task("TASK-1", subtasks=[{"id": "TASK-1.1"}, {"id": "TASK-1.2"}])
        s1 = task("TASK-1.1", parentTaskId="TASK-1", dependencies=["TASK-99"])  # TASK-99 can't be read
        s2 = task("TASK-1.2", parentTaskId="TASK-1", status="In Progress")
        self.assertEqual(ctx([parent, s1, s2], "TASK-1").next_subtasks(), ["TASK-1.2 (In Progress)"])

    def test_rerun_arguments_are_quoted(self):
        self.assertEqual(st.shell_quote("TASK-1"), "TASK-1")
        quoted = st.shell_quote("C:/a&b/board")
        self.assertTrue(quoted.startswith("'") and quoted.endswith("'"), quoted)

    def test_answers_only_for_judgement(self):
        c = ctx([task("TASK-5")], "TASK-5", answers={"user_says_sdd": "yes"})
        self.assertEqual(c.resolve("user_says_sdd")[0], "yes")
        with self.assertRaises(st.NeedAnswer):
            ctx([task("TASK-5")], "TASK-5").resolve("user_says_sdd")

    def test_pr_changes_is_no_without_a_pr(self):
        self.assertEqual(ctx([task("TASK-5")], "TASK-5").resolve("pr_changes")[0], "no")
        with_pr = task("TASK-5", references=["https://github.com/o/r/pull/12", "src/a.py"])
        with self.assertRaises(st.NeedAnswer):
            ctx([with_pr], "TASK-5").resolve("pr_changes")
        self.assertEqual(ctx([with_pr], "TASK-5", answers={"pr_changes": "yes"}).resolve("pr_changes")[0], "yes")


@unittest.skipUnless(shutil.which("backlog") and shutil.which("git"), "needs the backlog CLI and git")
class EndToEnd(unittest.TestCase):
    """A real board and repository in a temp folder; unless a test says otherwise, BACKLOG_CWD in the
    environment points at a decoy and --board names the real board."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sdd-status-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.decoy = cls.tmp / "decoy"
        cls.repo = cls.tmp / "repo"
        cls.code = cls.tmp / "code"        # a code repository without a board of its own
        cls.decoy.mkdir()
        cls.repo.mkdir()
        cls.code.mkdir()
        cls.sub = cls.repo / "sub"         # a subfolder of the repository that has the board
        cls.sub.mkdir()
        cls.git("init", "-q", "-b", "main", cwd=cls.tmp / "origin.git", bare=True)
        cls.git("init", "-q", "-b", "main")
        cls.git("remote", "add", "origin", str(cls.tmp / "origin.git"))
        cls.git("commit", "-q", "--allow-empty", "-m", "init")
        cls.git("push", "-q", "origin", "main")
        cls.git("init", "-q", "-b", "main", cwd=cls.code)
        cls.git("remote", "add", "origin", str(cls.tmp / "origin.git"), cwd=cls.code)
        cls.git("commit", "-q", "--allow-empty", "-m", "init", cwd=cls.code)
        cls.bl("init", "e2e", "--defaults", "--integration-mode", "none", "--check-branches", "false")
        cfg = cls.repo / "backlog" / "config.yml"
        assert cfg.exists(), "backlog init didn't write to the temp board; stopping before anything else"
        text = cfg.read_text(encoding="utf-8")
        text = text.replace('statuses: ["To Do", "In Progress", "Done"]',
                            'statuses: ["To Do", "In Progress", "In Review", "Done"]').replace(
            "labels: []", 'labels: ["sdd"]')
        cfg.write_text(text, encoding="utf-8")
        assert not any(cls.decoy.iterdir()), "a backlog call wrote to the decoy folder"


    @classmethod
    def git(cls, *args, cwd=None, bare=False):
        cwd = cwd or cls.repo
        if bare:
            cwd.mkdir(parents=True, exist_ok=True)
            args = (*args[:1], "--bare", *args[1:])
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

    def run_status(self, *args, backlog_cwd="decoy", board="repo", repo="repo"):
        env = {k: v for k, v in os.environ.items() if k != "BACKLOG_CWD"}
        if backlog_cwd:
            env["BACKLOG_CWD"] = str(getattr(self, backlog_cwd))
        extra = ["--board", str(getattr(self, board, self.tmp / board))] if board else []
        p = subprocess.run([sys.executable, str(HERE / "sdd_status.py"), *args, "--repo", str(getattr(self, repo)), *extra],
                           env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertFalse(any(self.decoy.iterdir()))
        if p.returncode in (0, 1, 3, 4):
            labels = {0: "Outcome:", 1: "Can't route:", 3: "Needs an answer:", 4: "Not set up for SDD:"}
            self.assertTrue(p.stdout.startswith(labels[p.returncode]), p.stdout)
        return p.returncode, p.stdout + p.stderr

    def outcome(self, out):
        mo = re.search(r"^Outcome: (.*)$", out, re.M)
        return mo.group(1) if mo else out

    def test_board_comes_from_board_then_own_board_then_backlog_cwd_then_repo(self):
        tid = self.create("Board choice", "-l", "sdd")
        code, out = self.run_status("where", tid)
        self.assertEqual(code, 0, out)
        self.assertIn("(from --board)", out)
        code, out = self.run_status("where", tid, board=None)  # the repository's own board beats BACKLOG_CWD
        self.assertEqual(code, 0, out)
        self.assertIn("(from --repo, which has its own board)", out)
        code, out = self.run_status("where", tid, board=None, repo="sub")  # the board is at the git root
        self.assertEqual(code, 0, out)
        self.assertIn("(from --repo, which has its own board)", out)
        code, out = self.run_status("where", tid, backlog_cwd="repo", board=None, repo="code")
        self.assertEqual(code, 0, out)
        self.assertIn("(from BACKLOG_CWD)", out)
        code, out = self.run_status("where", tid, backlog_cwd=None, board=None, repo="code")
        self.assertEqual(code, 1, out)
        self.assertIn(str(self.code), out)
        code, out = self.run_status("where", tid, board=None, repo="code")  # BACKLOG_CWD names a folder with no board
        self.assertEqual(code, 1, out)
        self.assertIn(str(self.decoy), out)
        code, out = self.run_status("where", tid, board="missing")  # a board folder that doesn't exist
        self.assertEqual(code, 1, out)
        self.assertIn("doesn't exist", out)

    def test_fetches_origin_whatever_the_upstream(self):
        tid = self.create("Upstream", "-l", "sdd")
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task")
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved", "--status", "In Review")
        self.git("checkout", "-q", "-b", f"task/{tid}")
        self.addCleanup(self.git, "checkout", "-q", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "work")
        self.git("push", "-q", "origin", f"task/{tid}")
        upstream = self.tmp / "upstream.git"
        self.git("clone", "-q", "--bare", str(self.tmp / "origin.git"), str(upstream), cwd=self.tmp)
        self.git("remote", "add", "upstream", str(upstream))
        self.addCleanup(self.git, "remote", "remove", "upstream")
        self.git("fetch", "-q", "upstream")
        self.git("branch", "-q", "--set-upstream-to", f"upstream/task/{tid}")
        clone = self.tmp / f"clone-{tid}"
        self.git("clone", "-q", "-b", f"task/{tid}", str(self.tmp / "origin.git"), str(clone), cwd=self.tmp)
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "newer", cwd=clone)
        newer = self.git("push", "-q", "origin", f"task/{tid}", cwd=clone)
        code, out = self.run_status("where", tid)
        self.assertEqual(code, 0, out)
        self.assertIn(f"HEAD: {newer} (", out)

    def test_single_task_lifecycle(self):
        tid = self.create("Single", "-l", "sdd")
        # Values stay on one line: backlog.cmd on Windows drops everything after a newline in an argument.
        self.bl("task", "edit", tid, "--plan", "**Execution shape:** Single task")
        self.bl("task", "edit", tid, "--comment", "Checkpoint #1 approved")
        code, out = self.run_status("where", tid)
        self.assertEqual(code, 0, out)
        self.assertTrue(self.outcome(out).startswith("Phase 3"), out)

        self.git("checkout", "-q", "-b", f"task/{tid}")
        head = self.git("commit", "-q", "--allow-empty", "-m", "work")
        self.git("push", "-q", "origin", f"task/{tid}")
        self.bl("task", "edit", tid, "--status", "In Review")
        code, out = self.run_status("where", tid)
        self.assertTrue(self.outcome(out).startswith("Phase 4a"), out)

        created = self.bl("doc", "create", f"Validation: {tid} round 1", "-p", "validation", "--plain")
        did = re.search(r"doc-\d+", created).group(0)
        doc = next((self.repo / "backlog" / "docs" / "validation").glob(f"{did} *"))
        with doc.open("a", encoding="utf-8") as f:
            f.write(f"\n**Range:** {'0' * 40}..{head}\n**Overall:** PASS\n")
        self.bl("task", "edit", tid, "--add-doc", did)
        code, out = self.run_status("where", tid)
        self.assertTrue(self.outcome(out).startswith("Checkpoint #3"), out)
        self.assertIn(f"report: PASS ({did} round 1 ends at HEAD", out)
        self.assertIn(f"HEAD: {head} (", out)

        self.bl("task", "edit", tid, "--comment", f"Checkpoint #3 approved at {head}")
        code, out = self.run_status("where", tid)
        self.assertTrue(self.outcome(out).startswith("Phase 5"), out)

        self.git("commit", "-q", "--allow-empty", "-m", "late change")
        code, out = self.run_status("where", tid)
        self.assertTrue(self.outcome(out).startswith("Phase 4a"), out)
        self.assertIn("has commits origin doesn't have yet", out)
        self.git("checkout", "-q", "main")

    def test_before_you_start_asks_then_routes(self):
        tid = self.create("Old work", "-s", "In Progress")
        code, out = self.run_status("before", tid)
        self.assertEqual(code, 3, out)
        self.assertIn("Needs an answer: user_says_sdd", out)
        code, out = self.run_status("before", tid, "--answer", "user_says_sdd=yes")
        self.assertEqual(code, 0, out)
        self.assertIn("then run `sdd-plan`", self.outcome(out))

    def test_bad_answer_is_refused(self):
        code, out = self.run_status("before", "TASK-1", "--answer", "status=Done")
        self.assertEqual(code, 2, out)


if __name__ == "__main__":
    unittest.main()
