"""Route an SDD task from the Backlog board and git, so the routing questions need no hand look-ups.

Usage:
  python sdd_status.py <command> TASK-ID [--repo DIR] [--board DIR] [--answer INPUT=VALUE ...] [--no-fetch]

Commands come from the `script:` names in references/decisions.yaml:
  where      Where a task stands (`sdd`)
  before     Before you start (`sdd-implement`)
  run-kind   Run kind (`sdd-implement`)
  approval   Required approval (`sdd-implement`)

--repo   the code repository (default: the current folder). Only `git fetch` is run in it.
--board  the folder that holds the board's backlog/ folder (default: the board of --repo, which is
         backlog/config.yml in that folder or at its git root; then BACKLOG_CWD if it is set; otherwise
         --repo). Every backlog call runs with BACKLOG_CWD set to the folder chosen.
--answer an answer to an input that needs judgement, such as user_says_sdd=yes.
--no-fetch  skip `git fetch` and use the branch heads already known locally (for quick status, such as
         the plugin's hooks; the result says so).

The first line of output names the result, so callers that can't see the exit code can act on it:
`Outcome:`, `Needs an answer:`, `Not set up for SDD:` or `Can't route:`.

Exit codes:
  0  routed: prints the outcome, the path and the evidence for each input
  1  can't route (missing tool, unclear data): prints why; route by hand with references/inputs.md
  3  needs an answer: prints the question and the command to rerun with --answer
  4  the board isn't set up for SDD: ask the user to add what it names and restart the session
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sdd_decisions import Model, load, norm, render_outcome  # noqa: E402

SHA = r"[0-9a-fA-F]{7,40}"
# A marker counts only as a whole line, so a question that quotes one ("Checkpoint #1 approved? Not yet") doesn't.
END = r"\.?[ \t\r]*$"
CP1 = re.compile(rf"^Checkpoint #1 approved{END}", re.M)
CP2 = re.compile(rf"^Checkpoint #2 approved; branching: (child PRs|one branch|PRs to main){END}", re.M)
FEATURE_RANGE = re.compile(rf"^Feature range: ({SHA})\.\.({SHA}){END}", re.M)
REVISION = re.compile(rf"^Revision approved after round (\d+){END}", re.M)
SHAPES = {"single task with todos": "todos", "single task": "single", "subtasks": "subtasks"}
SHAPE_LINE = re.compile(r"^\*\*Execution shape:\*\*[ \t]*(Single task with Todos|Single task|Subtasks)[ \t\r]*$", re.M | re.I)
HEADING = re.compile(r"^#{1,6}\s", re.M)


def approved_at(n):
    return re.compile(rf"^Checkpoint #{n} approved at ({SHA}){END}", re.M)


def section(text, name):
    """The text under the heading `name`, up to the next heading; None if there is no such heading."""
    mo = re.search(rf"^#{{1,6}}[ \t]*{re.escape(name)}[ \t\r]*$", text, re.M | re.I)
    if not mo:
        return None
    rest = text[mo.end():]
    nxt = HEADING.search(rest)
    return rest[:nxt.start()] if nxt else rest


def table_cells(line):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


def shell_quote(arg):
    if re.fullmatch(r"[\w@%+=:,./\\-]+", arg):
        return arg
    # Agents run commands in PowerShell on Windows and a POSIX shell elsewhere.
    return "'" + arg.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(arg)


class Stop(Exception):
    """Can't route; exit 1."""


class NotSetUp(Exception):
    """Board config lacks the SDD status or label; exit 4."""


class NeedAnswer(Exception):
    def __init__(self, name):
        super().__init__(name)
        self.name = name


def own_board(folder: Path):
    """The board in `folder` or at the root of its git repository, or None if neither has one."""
    try:
        p = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        top = Path(p.stdout.strip()).resolve() if p.returncode == 0 and p.stdout.strip() else folder
    except OSError:
        top = folder
    return next((d for d in (folder, top) if (d / "backlog" / "config.yml").is_file()), None)


def same_sha(a, b):
    a, b = (a or "").lower(), (b or "").lower()
    return len(a) >= 7 and len(b) >= 7 and (a.startswith(b) or b.startswith(a))


class Board:
    def __init__(self, root: Path):
        self.root = root
        self.exe = shutil.which("backlog")
        if not self.exe:
            raise Stop("the backlog CLI isn't on PATH")
        if not root.is_dir():
            raise Stop(f"the board folder {root} doesn't exist")
        self._tasks = {}
        self._docs = {}

    def run(self, *args):
        env = dict(os.environ, BACKLOG_CWD=str(self.root))
        try:
            p = subprocess.run([self.exe, *args], cwd=self.root, env=env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
        except OSError as e:
            raise Stop(f"`backlog {' '.join(args)}` couldn't start in {self.root}: {e}") from e
        if p.returncode:
            raise Stop(f"`backlog {' '.join(args)}` failed in {self.root}: {(p.stderr or p.stdout).strip()}")
        return p.stdout

    def task(self, tid):
        key = tid.upper()
        if key not in self._tasks:
            self._tasks[key] = json.loads(self.run("task", "view", tid, "--json"))["task"]
        return self._tasks[key]

    def config_list(self, key):
        return [x.strip() for x in self.run("config", "get", key).strip().split(",") if x.strip()]

    def doc(self, ref):
        mo = re.search(r"\bdoc-\d+", Path(ref).name, re.I)
        if not mo:
            return None
        did = mo.group(0).lower()
        if did not in self._docs:
            self._docs[did] = self.run("doc", "view", did, "--plain")
        return did, self._docs[did]


class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.notes = []
        self._fetched = False
        if not shutil.which("git"):
            raise Stop("git isn't on PATH")
        if not root.is_dir():
            raise Stop(f"the repository folder {root} doesn't exist")
        self.git("rev-parse", "--show-toplevel")

    def git(self, *args, ok=(0,)):
        try:
            p = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
        except OSError as e:
            raise Stop(f"`git {' '.join(args)}` couldn't start in {self.root}: {e}") from e
        if p.returncode not in ok:
            raise Stop(f"`git {' '.join(args)}` failed in {self.root}: {p.stderr.strip()}")
        return p

    def fetch(self):
        if self._fetched:
            return
        self._fetched = True
        if "origin" not in self.git("remote").stdout.split():
            self.notes.append("The repository has no `origin` remote, so local branches were used.")
            return
        # Fetch origin by name: the branch heads below are read from origin, whatever the upstream is.
        self.git("fetch", "--quiet", "origin")

    def rev(self, ref):
        p = self.git("rev-parse", "--verify", "--quiet", ref + "^{commit}", ok=(0, 1))
        return p.stdout.strip() or None

    def branch_head(self, branch):
        """The branch's head after `git fetch`, as the skills define it; None if the branch doesn't exist."""
        self.fetch()
        local, remote = self.rev(f"refs/heads/{branch}"), self.rev(f"refs/remotes/origin/{branch}")
        if local and remote and local != remote:
            if self.git("merge-base", "--is-ancestor", local, remote, ok=(0, 1)).returncode == 0:
                self.notes.append(f"Local `{branch}` is behind origin: fast-forward it before acting.")
                return remote
            if self.git("merge-base", "--is-ancestor", remote, local, ok=(0, 1)).returncode == 0:
                self.notes.append(f"Local `{branch}` has commits origin doesn't have yet.")
                return local
            raise Stop(f"local and origin `{branch}` have diverged; ask the user which holds the work")
        return local or remote


class Context:
    """Looks inputs up on the board and in git, recording the evidence for each."""

    def __init__(self, board, repo, tid, answers, inputs):
        self.board, self.repo, self.tid = board, repo, tid
        self.answers, self.inputs = answers, inputs
        self._head = None

    # --- task records
    @property
    def task(self):
        return self.board.task(self.tid)

    @property
    def id(self):
        return self.task["id"]

    def kind(self):
        # Archived subtasks drop off the parent's list; its checkpoint #2 comment still marks it a parent.
        if self.task.get("subtasks") or self.last_comment(self.task, CP2):
            return "parent"
        return "subtask" if self.task.get("parentTaskId") else "task"

    @property
    def parent(self):
        pid = self.task.get("parentTaskId")
        return self.board.task(pid) if pid else None

    def owner(self):
        """The task holding checkpoint #2: the parent for a subtask, else the task itself."""
        return self.parent if self.kind() == "subtask" else self.task

    @staticmethod
    def comments(t):
        return [(c.get("index"), c.get("body") or "") for c in (t.get("comments") or [])]

    def last_comment(self, t, pattern):
        hit = None
        for idx, body in self.comments(t):
            mo = pattern.search(body)
            if mo:
                hit = (idx, mo)
        return hit

    @staticmethod
    def plan(t):
        return (t or {}).get("implementationPlan") or ""

    # --- branch and HEAD
    def branching(self):
        if self.kind() == "task":
            return "single task", f"{self.id} has no parent or subtasks"
        hit = self.last_comment(self.owner(), CP2)
        if not hit:
            return None, f"no `Checkpoint #2 approved; branching: <choice>` comment on {self.owner()['id']}"
        return hit[1].group(1), f"comment {hit[0]} on {self.owner()['id']}"

    def head(self):
        """(sha or None, how it was found)."""
        if self._head:
            return self._head
        choice, why = self.branching()
        kind = self.kind()
        if choice is None:
            raise Stop(f"can't tell the branch: {why}")
        if kind == "parent" and choice == "PRs to main":
            hit = self.last_comment(self.task, FEATURE_RANGE)
            self._head = (hit[1].group(2), f"end of `Feature range:` comment {hit[0]}") if hit else (
                None, "no `Feature range:` comment on the parent yet")
            return self._head
        branch = f"task/{self.owner()['id']}" if (kind == "subtask" and choice == "one branch") else f"task/{self.id}"
        sha = self.repo.branch_head(branch)
        if not sha:
            raise Stop(f"branch `{branch}` doesn't exist locally or on origin")
        self._head = (sha, f"`{branch}`, {choice}")
        return self._head

    def revision(self):
        """(comment index, round) of the task's latest `Revision approved after round N`, or None."""
        hit = self.last_comment(self.task, REVISION)
        return (hit[0], int(hit[1].group(1))) if hit else None

    # --- validation reports
    def reports(self):
        out = []
        for ref in self.task.get("documentation") or []:
            got = self.board.doc(ref)
            if not got:
                continue
            did, text = got
            # The document's own title (front matter, else its first heading), not a mention in its body.
            head = re.search(r"^title:[ \t]*(.*)$", text, re.M) or re.search(r"^#[ \t]+(.*)$", text, re.M)
            mo = re.match(r"['\"]?Validation: (\S+) round (\d+)\b", head.group(1).strip()) if head else None
            if not mo or mo.group(1).upper() != self.id.upper():
                continue
            rng = re.search(rf"\*\*Range:\*\*\s*({SHA})\.\.({SHA})", text)
            res = re.search(r"\*\*Overall:\*\*\s*(PASS|FAIL)\b", text)
            if not (rng and res):
                raise Stop(f"{did} is a validation report for {self.id} without a `**Range:**` or `**Overall:**` line")
            out.append({"doc": did, "round": int(mo.group(2)), "end": rng.group(2), "overall": res.group(1)})
        return sorted(out, key=lambda r: r["round"])

    # --- resolvers: each returns (value, evidence)
    def r_status(self):
        return self.task["status"], f"{self.id} status"

    def r_sdd_label(self):
        has = "sdd" in [x.lower() for x in self.task.get("labels") or []]
        return ("yes" if has else "no"), f"labels on {self.id}: {', '.join(self.task.get('labels') or []) or 'none'}"

    def r_kind(self):
        k = self.kind()
        n = len(self.task.get("subtasks") or [])
        why = {"parent": f"{n} subtask(s)" if n else "a checkpoint #2 comment (its subtasks are archived)",
               "subtask": f"parent {self.task.get('parentTaskId')}", "task": "no parent or subtasks"}[k]
        return k, why

    def r_shape(self):
        mo = SHAPE_LINE.search(self.plan(self.task))
        if not mo:
            return "unstated", f"no `**Execution shape:**` line in {self.id}'s plan"
        return SHAPES[mo.group(1).lower()], f"`**Execution shape:** {mo.group(1)}` in {self.id}'s plan"

    def r_plan_approved(self):
        hit = self.last_comment(self.task, CP1)
        return ("yes", f"comment {hit[0]} on {self.id}") if hit else ("no", f"no `Checkpoint #1 approved` comment on {self.id}")

    def r_subtasks_approved(self):
        o = self.owner()
        hit = self.last_comment(o, CP2)
        return ("yes", f"comment {hit[0]} on {o['id']} (branching: {hit[1].group(1)})") if hit else (
            "no", f"no checkpoint #2 comment on {o['id']}")

    def r_todos_list(self):
        body = section(self.plan(self.task), "Todos")
        has = bool(body and re.search(r"^\s*- \[[ xX]\]", body, re.M))
        return ("yes" if has else "no"), f"{'a' if has else 'no'} `# Todos` checklist in {self.id}'s plan"

    def r_needs_full_plan(self):
        has = "Needs full plan" in (self.task.get("implementationNotes") or "")
        return ("yes" if has else "no"), f"{self.id}'s notes {'contain' if has else 'lack'} `Needs full plan`"

    def r_fix_subtask(self):
        has = bool(re.search(r"^\*\*Status:\*\*\s*Fix\b", self.plan(self.task), re.M))
        return ("yes" if has else "no"), f"{self.id}'s plan {'has' if has else 'has no'} `**Status:** Fix` line"

    def r_subtasks_done(self):
        p = self.task if self.kind() == "parent" else self.parent
        rows = [(s["id"], self.board.task(s["id"])["status"]) for s in p.get("subtasks") or []]
        open_ = [f"{i} {st}" for i, st in rows if st != "Done"]
        return ("no", "open: " + ", ".join(open_)) if open_ else ("yes", f"all {len(rows)} subtask(s) of {p['id']} Done")

    def r_has_plan(self):
        has = bool(self.plan(self.task).strip())
        return ("yes" if has else "no"), f"{self.id} {'has' if has else 'has no'} stored plan"

    def r_plan_complete(self):
        t = self.parent if self.kind() == "subtask" else self.task
        plan = self.plan(t)
        shape = SHAPE_LINE.search(plan)
        rows, proofs = self.manifest(plan)
        complete = bool(shape and rows and proofs == len(rows))
        why = (f"{t['id']}'s plan: shape line {'recognised' if shape else 'missing or not a known shape'}, "
               f"{len(rows)} manifest row(s), {proofs} with a Proof")
        return ("yes" if complete else "no"), why

    @staticmethod
    def manifest(plan):
        """(rows, rows with a Proof) of the first table under `Task Manifest`; a row needs every column."""
        body = section(plan, "Task Manifest") or ""
        block = []
        for line in body.splitlines():
            if line.strip().startswith("|"):
                block.append(line)
            elif block:
                break
        if len(block) < 2 or not set(block[1].strip()) <= set("|-: "):
            return [], 0
        header = [c.lower() for c in table_cells(block[0])]
        if "proof" not in header:
            return [], 0
        at = header.index("proof")
        rows = [table_cells(line) for line in block[2:]]
        return rows, sum(1 for r in rows if len(r) == len(header) and r[at])

    def r_report(self):
        sha, how = self.head()
        if sha is None:
            return "none", how
        rev = self.revision()
        at = [r for r in self.reports() if same_sha(r["end"], sha) and not (rev and r["round"] <= rev[1])]
        if not at:
            after = f" from round {rev[1] + 1} on (revision approved after round {rev[1]})" if rev else ""
            return "none", f"no report{after} ends at HEAD {sha[:12]} ({how})"
        r = at[-1]
        return r["overall"], f"{r['doc']} round {r['round']} ends at HEAD {sha[:12]} ({how})"

    def r_latest_report(self):
        rev = self.revision()
        reps = [r for r in self.reports() if not (rev and r["round"] <= rev[1])]
        if not reps:
            after = f" after round {rev[1]} (revision approved after round {rev[1]})" if rev else ""
            return "none", f"no validation report linked to {self.id}{after}"
        r = reps[-1]
        return r["overall"], f"{r['doc']} round {r['round']}"

    def r_approval(self):
        n = "4" if self.kind() == "parent" else "3"
        sha, how = self.head()
        if sha is None:
            return "no", how
        pat = approved_at(n)
        rev = self.revision()
        for idx, body in self.comments(self.task):
            if rev and (idx or 0) <= (rev[0] or 0):
                continue
            for mo in pat.finditer(body):
                if same_sha(mo.group(1), sha):
                    return "yes", f"comment {idx} on {self.id} matches HEAD {sha[:12]} ({how})"
        return "no", f"no `Checkpoint #{n} approved at <sha>` comment for HEAD {sha[:12]} ({how})"

    def r_pr_changes(self):
        """Settles pr_changes only when there is no PR to review; otherwise it stays a judgement call."""
        refs = " ".join(self.task.get("references") or [])
        if re.search(r"https?://\S+/pull/\d+", refs):
            return None
        return "no", f"no pull request in {self.id}'s references"

    def resolve(self, name):
        if self.inputs[name].get("source") == "judgement":
            if name in self.answers:
                return self.answers[name], "your --answer"
            fn = getattr(self, f"r_{name}", None)
            got = fn() if fn else None
            if got:
                return got
            raise NeedAnswer(name)
        fn = getattr(self, f"r_{name}", None)
        if not fn:
            raise Stop(f"no lookup for input `{name}`")
        return fn()

    def next_subtasks(self):
        subs = [self.board.task(s["id"]) for s in self.task.get("subtasks") or []]
        active = [f"{t['id']} ({t['status']})" for t in subs if t["status"] in ("In Progress", "In Review")]
        if active:
            return active
        for t in subs:
            if t["status"] == "To Do" and all(self.board.task(d)["status"] == "Done" for d in t.get("dependencies") or []):
                return [f"{t['id']} (To Do, dependencies Done)"]
        return []


class LazyState:
    """A state that looks each input up the first time a question needs it."""

    def __init__(self, ctx, domain):
        self.ctx, self.domain = ctx, domain
        self.values, self.evidence = {}, {}

    def __getitem__(self, k):
        if k not in self.values:
            v, why = self.ctx.resolve(k)
            v = norm(v)
            if v not in self.domain[k]:
                raise Stop(f"input `{k}` is `{v}`, which isn't one of {', '.join(self.domain[k])}")
            self.values[k], self.evidence[k] = v, why
        return self.values[k]

    def known(self, k):
        return k in self.values


def route(data, command, ctx):
    """Return (outcome id, path list, state). Raises Stop / NeedAnswer / NotSetUp."""
    m = Model(data)
    names = {d.get("script"): k for k, d in m.decisions.items() if d.get("script")}
    if command not in names:
        raise Stop(f"unknown command `{command}`; use one of {', '.join(names)}")
    state = LazyState(ctx, m.domain)
    result, path = m.evaluate(m.decisions[names[command]]["branches"], state)
    if result in ("OVERLAP", "GAP", "LOOP"):
        raise Stop(f"decisions.yaml gave {result} after {' → '.join(path) or 'start'}")
    return result, path, state


def check_board(board, command):
    statuses, labels = board.config_list("statuses"), board.config_list("labels")
    missing = ([] if "In Review" in statuses else ["the status `In Review`"]) + (
        [] if "sdd" in labels else ["the label `sdd`"])
    if missing and command != "before":
        raise NotSetUp(f"backlog/config.yml in {board.root} lacks {' and '.join(missing)}. "
                       f"Ask the user to add {'them' if len(missing) > 1 else 'it'} and restart the session")
    return missing


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    data = load()
    commands = [d["script"] for d in data["decisions"].values() if d.get("script")]
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=commands)
    ap.add_argument("task")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--board")
    ap.add_argument("--answer", action="append", default=[], metavar="INPUT=VALUE")
    ap.add_argument("--no-fetch", action="store_true")
    a = ap.parse_args(argv)

    m = Model(data)
    answers = {}
    for item in a.answer:
        k, _, v = item.partition("=")
        if k not in m.inputs or m.inputs[k].get("source") != "judgement":
            print(f"--answer only takes inputs that need judgement: "
                  f"{', '.join(k for k, i in m.inputs.items() if i.get('source') == 'judgement')}", file=sys.stderr)
            return 2
        if v not in m.domain[k]:
            print(f"--answer {k} takes {' / '.join(m.domain[k])}", file=sys.stderr)
            return 2
        answers[k] = v

    repo_dir = Path(a.repo).resolve()
    env_board = os.environ.get("BACKLOG_CWD", "").strip()
    if a.board:
        board_dir, board_from = Path(a.board).resolve(), "--board"
    elif own := own_board(repo_dir):
        board_dir, board_from = own, "--repo, which has its own board"
    elif env_board:
        board_dir, board_from = Path(env_board).resolve(), "BACKLOG_CWD"
    else:
        board_dir, board_from = repo_dir, "--repo"
    state = None
    try:
        board = Board(board_dir)
        missing = check_board(board, a.command)
        repo = Repo(repo_dir)
        if a.no_fetch:
            repo._fetched = True
            repo.notes.append("Not fetched: branch heads are as last fetched and may be behind origin.")
        ctx = Context(board, repo, a.task, answers, m.inputs)
        result, path, state = route(data, a.command, ctx)
        nxt = ctx.next_subtasks() if result == "next_subtask" else None
    except NeedAnswer as e:
        i = m.inputs[e.name]
        rerun = ["python", Path(sys.argv[0]).as_posix(), *(argv if argv is not None else sys.argv[1:]),
                 "--answer", f"{e.name}=<{'|'.join(m.domain[e.name])}>"]
        print(f"Needs an answer: {e.name} ({' / '.join(m.domain[e.name])})")
        print(f"How: {i['how']}")
        print("Rerun: " + " ".join(shell_quote(str(x)) for x in rerun))
        return 3
    except NotSetUp as e:
        print(f"Not set up for SDD: {e}.")
        return 4
    except Stop as e:
        print(f"Can't route: {e}. Route by hand with references/inputs.md in the `sdd` skill.")
        return 1

    end = re.split(r"[:;(]", m.outcomes[result]["text"])[0].strip()
    print("Outcome: " + render_outcome(m, result, None))
    print("Path: " + " → ".join(path + [end]).replace("`", ""))
    print(f"Task: {ctx.id}  Board: {board_dir} (from {board_from})  Repo: {repo_dir}")
    if ctx._head and ctx._head[0]:
        print(f"HEAD: {ctx._head[0]} ({ctx._head[1]})")
    if nxt is not None:
        print("Next subtask: " + (", ".join(nxt) if nxt else "none ready; ask the user"))
    print("Evidence:")
    for k in state.values:
        print(f"  {k}: {state.values[k]} ({state.evidence[k]})")
    notes = repo.notes + ([f"The board lacks {' and '.join(missing)}; SDD needs both."] if missing and result != "outside_sdd" else [])
    if notes:
        print("Notes:")
        for n in notes:
            print(f"  - {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
