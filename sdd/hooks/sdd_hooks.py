"""Hooks for the sdd plugin. Each reads the hook's JSON from stdin.

  session-start  on a task/<ID> branch of an SDD task, add where the task stands to the session's context
  pre-compact    on a task/<ID> branch of an SDD task, tell the compaction summary which SDD state to keep
  done-gate      deny setting an SDD task to Done before `sdd_status.py where` routes it to Phase 5

Every hook lets the action through when it can't decide, so a broken board or script never blocks work.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from time import monotonic

ROOT = Path(os.environ.get("DROID_PLUGIN_ROOT") or Path(__file__).resolve().parents[1])
STATUS = ROOT / "skills" / "sdd" / "scripts" / "sdd_status.py"
TASK_ID = r"[A-Za-z][A-Za-z0-9]*-\d+(?:\.\d+)*"
BRANCH = re.compile(rf"^task/({TASK_ID})$")
BACKLOG_EXE = re.compile(r"(?:^|[\\/])backlog(?:\.exe|\.cmd|\.ps1)?$", re.I)
MCP_EDIT = re.compile(r"^(?:mcp__)?(.+?)_{2,3}task_edit$")
SHELL_SEPARATORS = set(";&|\n")
CD_COMMANDS = {"cd", "chdir", "pushd", "set-location", "sl"}
# `backlog task edit` options that take no value, besides every --clear-* option (later releases add more of
# those); every other option takes one.
NO_VALUE = {"--plain", "-h", "--help"}
ENV_ASSIGN = re.compile(r"^(?:\$env:)?BACKLOG_CWD=(.*)$", re.I)
# Outcomes that never need the gate: the task isn't in SDD, or it is already Done.
LET_THROUGH = ("Phase 5", "Not in SDD yet", "Nothing to do")
GATE_BUDGET = 50  # seconds for all of a Done gate's lookups; hooks.json gives the hook 60


def uses_powershell():
    """Whether Execute commands are PowerShell: SDD_SHELL (bash or powershell) overrides the platform default."""
    shell = os.environ.get("SDD_SHELL", "").strip().lower()
    if shell in ("bash", "sh"):
        return False
    if shell in ("powershell", "pwsh"):
        return True
    return os.name == "nt"


POWERSHELL = uses_powershell()  # the shell Droid's Execute runs commands in


def read_input():
    try:
        return json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}


def run(args, cwd=None, env=None, timeout=20):
    """(returncode, stdout), or None if the command couldn't run."""
    try:
        p = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.returncode, p.stdout


def branch_task(cwd):
    got = run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
    branch = got[1].strip() if got and got[0] == 0 else ""
    mo = BRANCH.match(branch)
    return (branch, mo.group(1)) if mo else (None, None)


def default_board(cwd):
    """The board the backlog CLI uses when nothing else names one."""
    env = os.environ.get("BACKLOG_CWD", "").strip()
    return str(Path(cwd, env).resolve()) if env else str(Path(cwd).resolve())


def status_board(cwd):
    """The board sdd_status.py uses when nothing names one: the repository's own board, in the session folder
    or at its git root, if it has one."""
    here = Path(cwd).resolve()
    got = run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], timeout=10)
    top = Path(got[1].strip()).resolve() if got and got[0] == 0 and got[1].strip() else here
    own = next((d for d in (here, top) if (d / "backlog" / "config.yml").is_file()), None)
    return str(own) if own else default_board(cwd)


def task_record(tid, board, timeout=20):
    """The task's JSON from the board, or None if it can't be read."""
    exe = shutil.which("backlog")
    if not exe or not Path(board).is_dir():
        return None
    got = run([exe, "task", "view", tid, "--json"], cwd=board, env=dict(os.environ, BACKLOG_CWD=board),
              timeout=timeout)
    if not got or got[0]:
        return None
    try:
        return json.loads(got[1]).get("task")
    except ValueError:
        return None


def in_sdd(task):
    return task is not None and "sdd" in [str(x).lower() for x in task.get("labels") or []]


def where(tid, repo, board, fetch, timeout):
    """sdd_status.py where output, or None if it couldn't run."""
    args = [sys.executable, str(STATUS), "where", tid, "--repo", repo, "--board", board]
    got = run(args + ([] if fetch else ["--no-fetch"]), timeout=timeout)
    return (got[1].strip() or None) if got else None


def session_start(data):
    cwd = data.get("cwd") or os.getcwd()
    branch, tid = branch_task(cwd)
    if not tid:
        return 0
    board = status_board(cwd)
    if not in_sdd(task_record(tid, board)):
        return 0
    out = where(tid, cwd, board, fetch=False, timeout=25)
    if not out or out.startswith("Not set up for SDD:") or out.startswith("Outcome: Not in SDD yet"):
        return 0
    print(f"SDD: this session is on branch `{branch}`. `sdd_status.py where {tid}` says (without fetching):\n\n"
          f"{out}\n\nLoad the `sdd` skill before acting on this, and check with the user before starting the next step.")
    return 0


def pre_compact(data):
    cwd = data.get("cwd") or os.getcwd()
    branch, tid = branch_task(cwd)
    if not tid:
        return 0
    task = task_record(tid, status_board(cwd))
    if not in_sdd(task):
        return 0
    shared = (f" `{branch}` is the branch of the parent {tid}; if this session works on one of its subtasks "
              "(under `one branch` every subtask shares it), keep that subtask's ID, not just the parent's."
              if task.get("subtasks") else "")
    print(f"This session works on the SDD task {tid} (branch `{branch}`).{shared} In the summary, keep: the task "
          "ID; the phase and next step last reported by `sdd_status.py` or the `sdd` skill; any approval the user "
          "gave in the conversation that isn't recorded on the board yet; any question still waiting for the "
          "user's answer; validation findings not yet fixed; and uncommitted changes. The board holds the plan "
          "and criteria, so don't copy them into the summary.")
    return 0


# --- Done gate: what is being set to Done, and on which board

def is_done(value):
    return value.strip().strip("'\"").strip().lower() == "done"


def split_words(cmd):
    """Fallback for a command the scanner can't follow: words split on whitespace and separator runs."""
    ops, cur = [], []
    for w in re.split(r"[ \t\r]+|([;&|\n]+)", cmd):
        if w and set(w) <= SHELL_SEPARATORS:
            ops, cur = ops + ([cur] if cur else []), []
        elif w:
            cur.append(w)
    return ops + ([cur] if cur else [])


def shell_operations(cmd):
    """The command split into simple operations (lists of words) at ; & | and newlines outside quotes.

    Follows the shell that runs it (see uses_powershell): PowerShell escapes and continues lines with a
    backtick; Bash with a backslash. Quotes and escapes are removed from words, a `#`
    starting a word comments out the rest of its line, and redirections such as `2>&1` or `> file` are
    dropped along with their targets. A command with an unclosed quote is split on whitespace instead.
    """
    esc = "`" if POWERSHELL else "\\"
    ops, cur = [], []
    word, quoted, quote, skip = None, False, None, False  # word: list of chars, or None between words
    i, n = 0, len(cmd)

    def end_word():
        nonlocal word, quoted, skip
        if word is not None:
            if skip:
                skip = False
            else:
                cur.append("".join(word))
        word, quoted = None, False

    def end_op():
        nonlocal cur
        end_word()
        if cur:
            ops.append(cur)
        cur = []

    while i < n:
        c, nxt = cmd[i], cmd[i + 1:i + 2]
        if quote:
            if POWERSHELL and c == quote and nxt == quote:  # '' or "" inside a PowerShell string
                word.append(c)
                i += 1
            elif c == quote:
                quote = None
            elif quote == '"' and c == esc and nxt and (nxt in '"' + esc or (not POWERSHELL and nxt in "$`")):
                word.append(nxt)
                i += 1
            else:
                word.append(c)
        elif c == esc and nxt:
            if nxt in "\r\n":
                i = cmd.find("\n", i)  # line continuation
                if i < 0:
                    break
            else:
                word = [] if word is None else word
                word.append(nxt)
                i += 1
        elif c in "'\"":
            quote, quoted = c, True
            word = [] if word is None else word
        elif c == "#" and word is None:
            i = cmd.find("\n", i)  # a comment, up to the newline that ends the operation
            if i < 0:
                break
            continue
        elif c in " \t\r":
            end_word()
        elif c in "<>" or (c == "&" and nxt == ">"):
            # A bare number or * right before < or > picks the stream (2>&1, *>); &> takes none.
            if c != "&" and word is not None and not quoted and ("".join(word).isdigit() or word == ["*"]):
                word = None
            end_word()
            j = i
            while j < n and cmd[j] in "<>&":
                j += 1
            if cmd[j - 1] == "&" and j < n and (cmd[j].isdigit() or cmd[j] == "-"):
                while j < n and (cmd[j].isdigit() or cmd[j] == "-"):
                    j += 1
            else:
                skip = True
            i = j
            continue
        elif c in SHELL_SEPARATORS:
            end_op()
        else:
            word = [] if word is None else word
            word.append(c)
        i += 1
    if quote:
        return split_words(cmd)
    end_op()
    return ops

def edit_args(words):
    """(task IDs, sets Done) for the words after `backlog task edit`."""
    ids, done, i = [], False, 0
    while i < len(words):
        w = words[i]
        if w == "--":
            ids += words[i + 1:]
            break
        if w.startswith("--"):
            name, eq, value = w.partition("=")
            if name not in NO_VALUE and not name.startswith("--clear-") and not eq:
                value = words[i + 1] if i + 1 < len(words) else ""
                i += 1
            done = done or (name == "--status" and is_done(value))
        elif w.startswith("-") and len(w) > 1:
            name, value = w[:2], w[2:]
            if name not in NO_VALUE and not value:
                value = words[i + 1] if i + 1 < len(words) else ""
                i += 1
            done = done or (name == "-s" and is_done(value))
        else:
            ids.append(w)
        i += 1
    return ids, done


def cli_targets(cmd, cwd):
    """[(task ID, board, repo)] for each `backlog task edit` in the command that sets Done.

    A `cd` moves the board the edit changes. The code repository stays the session's folder when that is a
    Git checkout (the board may live elsewhere); otherwise it is the folder the command changed to.
    """
    here, env_board, found = Path(cwd), None, []
    got = run(["git", "-C", str(cwd), "rev-parse", "--is-inside-work-tree"], timeout=10)
    session_repo = str(Path(cwd).resolve()) if got and got[0] == 0 else None
    for op in shell_operations(cmd):
        op = list(op)
        if len(op) >= 3 and op[1] == "=" and ENV_ASSIGN.match(op[0] + "="):  # $env:BACKLOG_CWD = 'x'
            env_board = str((here / op[2]).resolve())
            continue
        inline = None
        while op and (op[0].lower() == "export" or ENV_ASSIGN.match(op[0]) or re.match(r"^\w+=", op[0])):
            mo = ENV_ASSIGN.match(op[0])
            if op[0].lower() != "export" and mo:
                inline = str((here / mo.group(1)).resolve())
            op = op[1:]
        if not op:
            env_board = inline or env_board  # `export BACKLOG_CWD=x` or `$env:BACKLOG_CWD='x'`
            continue
        if op[0].lower() in CD_COMMANDS:
            dest = next((w for w in op[1:] if not w.startswith("-")), None)
            if dest:
                here = (here / dest).resolve()
            continue
        at = next((i for i, w in enumerate(op) if BACKLOG_EXE.search(w)), None)
        if at is None or [w.lower() for w in op[at + 1:at + 3]] != ["task", "edit"]:
            continue
        ids, done = edit_args(op[at + 3:])
        if done:
            board = inline or env_board or default_board(here)
            found += [(tid, board, session_repo or str(here.resolve())) for tid in ids]
    return found


def mcp_board(server, cwd):
    """The board an MCP server named `server` is pinned to in Droid's mcp.json, or None if it isn't."""
    # Project configs sit in .factory folders above the session folder, below the home folder, whose
    # .factory holds the user config. SDD_FACTORY_DIR replaces that user folder (for tests).
    home = Path.home().resolve()
    user = Path(os.environ.get("SDD_FACTORY_DIR") or home / ".factory")
    here = Path(cwd).resolve()
    projects = []
    for p in (here, *here.parents):
        if p == home:
            break
        projects.append(p / ".factory" / "mcp.json")
    for f in [*projects, user / "mcp.json"]:
        try:
            spec = (json.loads(f.read_text(encoding="utf-8")).get("mcpServers") or {}).get(server)
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(spec, dict):
            continue
        args = [str(a) for a in spec.get("args") or []]
        for i, a in enumerate(args):
            if a == "--cwd" and i + 1 < len(args):
                return args[i + 1]
            if a.startswith("--cwd="):
                return a.split("=", 1)[1]
        env = spec.get("env") or {}
        return env.get("BACKLOG_CWD") or spec.get("cwd") or None
    return None


def done_targets(data):
    """[(task ID, board, repo)] for every task the tool call sets to Done."""
    name, args = data.get("tool_name") or "", data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    if name == "Execute":
        return cli_targets(args.get("command") or "", cwd)
    mo = MCP_EDIT.match(name)
    tid = str(args.get("id") or "").strip()
    if not (mo and tid and is_done(str(args.get("status") or ""))):
        return []
    pinned = mcp_board(mo.group(1), cwd)
    return [(tid, str(Path(cwd, pinned).resolve()) if pinned else default_board(cwd), str(Path(cwd).resolve()))]


def emit(obj):
    print(json.dumps(obj))


def done_gate(data):
    deadline = monotonic() + GATE_BUDGET
    denied, warnings = None, []
    for tid, board, repo in done_targets(data):
        left = deadline - monotonic()
        if left < 5:
            warnings.append(f"SDD Done gate ran out of time before checking {tid}, so it let the change through")
            continue
        out = where(tid, repo, board, fetch=True, timeout=left)
        first = (out or "").splitlines()[0] if out else ""
        if first.startswith("Not set up for SDD:"):
            task = task_record(tid, board, timeout=max(1, deadline - monotonic()))
            if task is None or in_sdd(task):
                warnings.append(f"SDD Done gate didn't check {tid}, so it let the change through: {first}")
        elif not first.startswith("Outcome:"):
            warnings.append(f"SDD Done gate couldn't check {tid}, so it let the change through: "
                            f"{first or 'sdd_status.py did not run'}")
        elif not first[len("Outcome:"):].strip().startswith(LET_THROUGH):
            denied = f"{tid} hasn't reached Phase 5 (board {board}). `sdd_status.py where {tid}` says:\n\n{out}"
            break  # one denial blocks the whole edit, so don't spend the hook's time on the rest
    if denied:
        emit({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "SDD Done gate: " + denied + "\n\nFollow that outcome instead. If the user wants "
                "the task closed anyway, ask them to set the status themselves."),
        }})
    elif warnings:
        emit({"systemMessage": "\n".join(warnings)})
    return 0


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    hooks = {"session-start": session_start, "pre-compact": pre_compact, "done-gate": done_gate}
    if len(sys.argv) != 2 or sys.argv[1] not in hooks:
        print(f"usage: sdd_hooks.py {{{'|'.join(hooks)}}}", file=sys.stderr)
        return 1
    try:
        return hooks[sys.argv[1]](read_input())
    except Exception as e:  # noqa: BLE001 - a hook must never block work because of its own bug
        print(f"sdd {sys.argv[1]} hook failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
