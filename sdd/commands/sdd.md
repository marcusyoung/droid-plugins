---
description: Show where an SDD task stands and what to do next
argument-hint: [TASK-ID]
---
Report where this SDD task stands: $ARGUMENTS

Load the `sdd` skill and follow its "Where a task stands" section for the task. If no task ID was given and the current branch is `task/<ID>`, use that ID; otherwise ask which task. Report the outcome, the path and the next step in a few lines. Don't start the next step without the user's approval.
