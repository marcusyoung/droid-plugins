---
name: sdd-branching
version: 2.0.0
description: >
  Branching for SDD work: the branch model (task branch, integration branch, and a child
  branch per subtask merged by a reviewed PR), recovery from a branch cut in the wrong
  place, and merge-surface sizing. Load in SDD Phase 3 before selecting or cutting a
  branch, or to work out a change range. Never authorises pushes, PRs, merges, or branch
  deletion.
created_at: "2026-10-15"
---

# SDD branching

Before any branch operation, check the current branch and working tree, including untracked files, and keep existing work. If the task's branch already exists (a later run or a resumed session), check it out instead of cutting a new one. If the intended branch is unclear, ask. Pushes, PRs, merges and branch deletion need authorisation (see Hard rules in `sdd`).

## Branching choices

<!-- BEGIN GENERATED: lookup branching (edit sdd/references/decisions.yaml, then run sdd/scripts/sdd_decisions.py generate) -->

The parent's checkpoint #2 comment names the branching; a single task (including Todos) uses the first row. A task's change range ends at its branch HEAD; run `git fetch` first.

| Branching | Task branch | Cut from (after `git fetch`) | PR in Phase 5 | Push | Task change range starts at | Feature (4b) range |
|---|---|---|---|---|---|---|
| single task | `task/TASK-XXX` | `origin/main` | `main` | With the PR | `git merge-base origin/main HEAD` | None |
| child PRs (default) | `task/TASK-XXX.NN`, under the integration branch `task/TASK-XXX` | `origin/task/TASK-XXX`; the first subtask cuts it from `origin/main` and pushes it | Subtask: the integration branch. Parent: `main`, after #4 | With each PR | `git merge-base origin/task/TASK-XXX HEAD` | `git merge-base origin/main HEAD` to the integration branch HEAD |
| one branch | `task/TASK-XXX`, shared by every subtask | `origin/main`, by the first subtask; later subtasks check it out and pull | Subtask: none. Parent: `main`, after #4 | After each checkpoint #3 | The previous subtask's `Checkpoint #3 approved at <sha>`, or `git merge-base origin/main HEAD` for the first | `git merge-base origin/main HEAD` to `task/TASK-XXX` HEAD |
| PRs to main | `task/TASK-XXX.NN`; no integration branch | `origin/main` | Subtask: `main`. Parent: none (after #4, Phase 5 step 4 only) | With each PR | `git merge-base origin/main HEAD` | Agreed with the user at 4b and recorded on the parent as `Feature range: <start>..<end>` |

<!-- END GENERATED -->

Under every choice:

- Fix subtasks are ordinary subtasks and branch the same way.
- Dependent subtasks start only after their dependencies are `Done`, so their branches include that work. Under one branch, subtasks run one at a time.

## Child PRs (default)

- If `origin/task/TASK-XXX` doesn't exist after `git fetch`, the first subtask's session cuts it from `origin/main` and pushes it, with authorisation, before cutting its child branch. Fetch again just before pushing; if another session has pushed it meanwhile, use that one.
- Merge each child PR into the integration branch after review. After the last one merges, Phase 4b validates the integration branch.
- Open a draft PR from the integration branch to `main` only if the user asks; it is for CI and visibility and changes nothing above.
- Ask before merging `main` into the integration branch, or the integration branch into a child branch.

```
main
 └─ task/TASK-037                          ← integration branch
     ├─ task/TASK-037.01  ──┐
     ├─ task/TASK-037.02  ──┤  PR + merge ──→ task/TASK-037
     ├─ task/TASK-037.03  ──┤
     └─ task/TASK-037.04  ──┘
                                          → PR to main (after checkpoint #4)
```

## Change range

Validation and the proof document cover a change range: from the start in the branching table to HEAD, both as full SHAs. Run `git fetch` first.

## If you cut the wrong branch

1. Stop. Inspect the branch, uncommitted and untracked files, and commits only that branch has. Change nothing yet.
2. Explain the state and propose a recovery that keeps both committed and uncommitted work. Get approval before any stash, transfer or branch deletion.
3. Do only the approved steps. Never force-delete a branch with unique commits as an automatic repair.
4. Check the work is intact on the right branch before going on. Keep the wrong branch unless its deletion was approved.

## Large merge surfaces

If the integration branch's PR to `main` becomes hard to review, or the review tool leaves out files, propose smaller PRs that can each ship alone, citing that evidence. Get approval before changing the PR structure.
