"""Hooks for the sdd plugin. Each reads the hook's JSON from stdin.

  session-start  on a task/<ID> branch, add where the task stands to the session's context
  pre-compact    on a task/<ID> branch, tell the compaction summary which SDD state to keep
  done-gate      deny setting an SDD task to Done before `sdd_status.py where` routes it to Phase 5

Every hook lets the action through when it can't decide, so a broken board or script never blocks work.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("DROID_PLUGIN_ROOT") or Path(__file__).resolve().parents[1])
STATUS = ROOT / "skills" / "sdd" / "scripts" / "sdd_status.py"
TASK_ID = r"[A-Za-z][A-Za-z0-9]*-\d+(?:\.\d+)*"
BRANCH = re.compile(rf"^task/({TASK_ID})$")
CLI_EDIT = re.compile(r"\bbacklog(?:\.exe|\.cmd|\.ps1)?['\"]?\s+task\s+edit\s+['\"]?([^\s'\"]+)")
# Outcomes that never need the gate: the task isn't in SDD, or it is already Done.
LET_THROUGH = ("Phase 5", "Not in SDD yet", "Nothing to do")


def read_input():
    try:
        return json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}


def branch_task(cwd):
    try:
        p = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None, None
    branch = p.stdout.strip() if p.returncode == 0 else ""
    mo = BRANCH.match(branch)
    return (branch, mo.group(1)) if mo else (None, None)


def where(tid, cwd, fetch, timeout):
    """sdd_status.py where output, or None if it couldn't run."""
    args = [sys.executable, str(STATUS), "where", tid, "--repo", cwd] + ([] if fetch else ["--no-fetch"])
    try:
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() or None


def session_start(data):
    cwd = data.get("cwd") or os.getcwd()
    branch, tid = branch_task(cwd)
    if not tid:
        return 0
    out = where(tid, cwd, fetch=False, timeout=25)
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
    print(f"This session works on the SDD task {tid} (branch `{branch}`). In the summary, keep: the task ID; "
          "the phase and next step last reported by `sdd_status.py` or the `sdd` skill; any approval the user "
          "gave in the conversation that isn't recorded on the board yet; any question still waiting for the "
          "user's answer; validation findings not yet fixed; and uncommitted changes. The board holds the plan "
          "and criteria, so don't copy them into the summary.")
    return 0


def cli_sets_done(rest):
    """Whether the arguments after `backlog task edit <id>` set the status to Done."""
    try:
        toks = shlex.split(rest)
    except ValueError:
        toks = rest.split()
    for i, t in enumerate(toks):
        value = toks[i + 1] if t in ("-s", "--status") and i + 1 < len(toks) else (
            t.split("=", 1)[1] if t.startswith("--status=") else None)
        if value is not None and value.strip("'\"").lower() == "done":
            return True
    return False


def done_target(data):
    """The task ID being set to Done, or None."""
    name, args = data.get("tool_name") or "", data.get("tool_input") or {}
    if name == "Execute":
        cmd = args.get("command") or ""
        mo = CLI_EDIT.search(cmd)
        return mo.group(1) if mo and cli_sets_done(cmd[mo.end():]) else None
    if str(args.get("status") or "").strip().lower() == "done":
        return str(args.get("id") or "").strip() or None
    return None


def emit(obj):
    print(json.dumps(obj))


def done_gate(data):
    tid = done_target(data)
    if not tid:
        return 0
    cwd = data.get("cwd") or os.getcwd()
    out = where(tid, cwd, fetch=True, timeout=50)
    first = (out or "").splitlines()[0] if out else ""
    if first.startswith("Not set up for SDD:"):
        return 0
    if not first.startswith("Outcome:"):
        emit({"systemMessage": f"SDD Done gate couldn't check {tid}, so it let the change through: "
                               f"{first or 'sdd_status.py did not run'}"})
        return 0
    if first[len("Outcome:"):].strip().startswith(LET_THROUGH):
        return 0
    emit({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"SDD Done gate: {tid} hasn't reached Phase 5, so it can't be set to Done yet. "
            f"`sdd_status.py where {tid}` says:\n\n{out}\n\nFollow that outcome instead. If the user wants the "
            "task closed anyway, ask them to set the status themselves."),
    }})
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
