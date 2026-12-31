---
id: TASK-2
title: >-
  sdd plugin: detect when routing and the Backlog MCP server use different
  boards
status: To Do
assignee: []
created_date: '2026-12-31T14:36:19Z'
labels: []
dependencies: []
references:
  - https://github.com/marcusyoung/droid-plugins/pull/5
priority: medium
type: bug
ordinal: 1000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
sdd_status.py picks its board from --board, the repository's own board, BACKLOG_CWD or the repository, while agents read and edit tasks through the Backlog MCP server, which is pinned in project or user mcp.json. When the two differ and both boards hold the same task ID, routing and approval checks can describe one task while task_view and task_edit act on another (PR #5 review findings f-sdd-implementation-board-identity and f-sdd-manual-fallback-board-identity). The mismatch predates PR #5; that PR only changes which setup mismatches.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 sdd_status.py reports the board the Backlog MCP server is pinned to (project .factory/mcp.json, then ~/.factory/mcp.json) alongside the board it routed on
- [ ] #2 When the two boards differ, the output says so on a line agents act on, and the sdd skills stop and ask before task_view or task_edit
- [ ] #3 The manual-routing fallback in the sdd skill uses the same board check before reading inputs through MCP
- [ ] #4 Tests cover matching boards, differing boards with an overlapping task ID, and no backlog server configured
<!-- AC:END -->
