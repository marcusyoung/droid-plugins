# droid-plugins

Personal [Factory Droid](https://docs.factory.com/harness/plugins) plugin marketplace.

## Install

```
droid plugin marketplace add marcusyoung/droid-plugins
droid plugin install handoff@droid-plugins --scope user
droid plugin install connapse-memory@droid-plugins --scope user
droid plugin install sdd@droid-plugins --scope user
```

Restart Droid afterwards. Enable or disable plugins with `/plugins`.

## Plugins

### handoff

- `/handoff-save [topic-slug]` creates a session handoff document.
- `/handoff-resume [handoff-id]` resumes one.
- `session-continuity` skill: the handoff schema and workflows. Requires the `project-knowledge` MCP server (Connapse).
- Stop hook: when the provider-reported context of the last model call reaches 200k tokens, Droid asks "Context is ~Nk. Do you want to hand off now?" It asks once per session and re-arms after context drops below the threshold. Override the threshold with the `HANDOFF_PROMPT_TOKENS` environment variable.

The hook reads `lastCallTokenUsage` (`inputTokens + cacheReadTokens + cacheCreationTokens`) from the session's `.settings.json`. This is the same measure Droid's auto-compaction uses, and it reads higher than the context display, which leaves out the system prompt and tool definitions.

Requires Node.js on `PATH`.

### connapse-memory

Connapse agent memory for Droid. Requires the `project-knowledge` MCP server (Connapse) for the `memory_*` tools, and optionally the [`connapse` CLI](https://github.com/Destrayon/connapse-cli), signed in with `connapse auth login`, so the hooks can read facts and create spaces. The hooks need CLI v0.5.2 or later (the first release with the `memory` commands) and a Connapse server that the CLI supports (v0.4.1 or later).

- Spaces: each git repository uses its own `<repository>-memory` team space (worktrees use the main checkout's name). Outside a git repository, the hooks use `defaultSpace`. With `createSpaces`, SessionStart creates a missing repository space.
- SessionStart hook: injects the space, the save/recall rules and up to `injectFacts` current facts (newest first, at most 100). Values over 300 characters are truncated with a hint to recall the full fact. If the CLI is missing or signed out, it injects the rules only.
- UserPromptSubmit hook: on the first prompt of a session, searches the repository space and `personalSpace` for facts sharing words with the prompt and injects up to `promptRecall.limit` per space, skipping facts already injected. CLI calls stop after `promptRecall.budgetMs`, keeping the hook within its 20-second timeout. Silent when nothing matches.
- `connapse-memory` skill: moving, correcting and deleting facts (including the approval flow), searching another repository's space, naming conventions and CLI troubleshooting.
- Stop hook (off by default): after a turn with at least `minToolCalls` tool calls, at most once every `minIntervalMinutes` per session, asks the agent to save or correct durable facts or end the turn silently. Each nudge costs one extra model turn. It never fires on a turn the hook itself continued.

Configuration lives in `~/.factory/connapse-memory.json` (override with `CONNAPSE_MEMORY_CONFIG`); all keys are optional:

```json
{
  "spaceSuffix": "-memory",
  "createSpaces": true,
  "defaultSpace": "team-memory",
  "personalSpace": "my-memory",
  "injectFacts": 20,
  "promptRecall": { "enabled": true, "limit": 8, "maxKeywords": 12, "budgetMs": 15000 },
  "stopNudge": { "enabled": false, "minToolCalls": 3, "minIntervalMinutes": 15 }
}
```

### sdd

Spec-Driven Development (SDD) on a [Backlog.md](https://github.com/MrLesk/Backlog.md) board: plan, decompose, implement, validate and integrate, with user checkpoints recorded as task comments.

- Skills:
  - `sdd`: entry point, with the decision gate, routes, checkpoints and Phase 5 (integrate).
  - `sdd-plan`, `sdd-decompose`, `sdd-implement` and `sdd-validate`: one skill per phase.
  - `sdd-branching`: branches and PRs for each branching choice.
  - `backlog-task-authoring`: creating tasks, acceptance criteria and board documents.
- `/sdd [TASK-ID | description]` starts SDD for the work you describe, or reports where a task stands and its next step. Without arguments, it uses the `task/<ID>` branch you're on.
- Routing: `skills/sdd/scripts/sdd_status.py` works out where a task stands from the board and git. The skills tell the agent how to run it; when it can't route, the agent answers the same questions by hand.
- SessionStart hook: on a `task/<ID>` branch of a task with the `sdd` label, adds `sdd_status.py where` output (without `git fetch`) to the context at startup, on resume and after compaction. It is silent on other branches and for tasks without the label.
- PreCompact hook: on a `task/<ID>` branch of a task with the `sdd` label, tells the compaction summary to keep the task ID (the subtask's, on a branch shared under `one branch`), phase, unrecorded approvals, open questions, unfixed findings and uncommitted changes.
- Done gate (PreToolUse on the Backlog MCP `task_edit` and on `backlog task edit` commands): refuses to set an SDD task to `Done` until `sdd_status.py where` routes it to Phase 5. It checks every task an edit sets to `Done`, on the board the edit changes: for the MCP tool, the board the server is pinned to in `mcp.json` (`--cwd` or `BACKLOG_CWD`); for a command, its `BACKLOG_CWD` or folder. It reads commands as PowerShell on Windows, where Droid's Execute runs PowerShell, and as Bash elsewhere; if your commands run in the other shell, set `SDD_SHELL` to `bash` or `powershell`. Tasks without the `sdd` label pass. If you want a task closed anyway, set its status yourself.
- Every hook lets the action through when it can't decide, for example when the board or script fails, or the board lacks the SDD status and label. The Done gate then shows you a warning for tasks with the `sdd` label.

Requirements:

- Python 3 as `python` on `PATH` (the hooks run in Git Bash on Windows), with PyYAML
- The Backlog.md CLI 1.57.x (tested on 1.57.4) and the `backlog` MCP server. Backlog 2.x removed the MCP server, so the skills don't work with it.
- git, and `gh` for Phase 5 pull requests
- For `sdd-plan`: the `codebase-memory-mcp` server and the `codebase-memory-scout`, `codebase-memory` and `codebase-memory-auditor` droids
- On the board: the status `In Review` and the label `sdd` in `backlog/config.yml`. Restart Droid after changing it so the Backlog MCP server sees them.

`sdd_status.py` finds the board from `--board`, then the code repository's own board (`backlog/config.yml` in that folder or at its git root), then `BACKLOG_CWD`, then the code repository. For a task on another board, pass `--board`; `BACKLOG_CWD` is enough only when the code repository has no board of its own. The SessionStart and PreCompact hooks use the same order but take no `--board`, so in a repository with its own board they always read that board.

Personal skills in `~/.factory/skills` override user-plugin skills with the same name. Remove personal copies of these skills before installing, and any older skills that cover the same ground.

Maintaining: routing lives in `skills/sdd/references/decisions.yaml`. After editing it, run `python sdd/skills/sdd/scripts/sdd_decisions.py check`, then `generate` to rewrite the generated sections of the skills and `references/inputs.md`. `verify` fails if any generated section is out of date. Tests: see `tests/sdd/README.md`.

## Licence

MIT
