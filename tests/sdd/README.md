# sdd tests

Tests for the sdd plugin's routing script (`sdd_status.py`) and hooks (`sdd_hooks.py`). They use Python's built-in `unittest`.

## Requirements

- Python 3 with PyYAML
- The Backlog.md CLI and git on `PATH` for the end-to-end tests (they are skipped otherwise)

## Running

From the repository root:

```
python -m unittest discover -s tests/sdd -v
```

## What the tests do

- They build a throwaway board and git repository (with a bare `origin`) in the system temp folder and point `BACKLOG_CWD` or `--board` at it, so no real board is touched.
- The hook tests run `sdd/hooks/sdd_hooks.py` as a child process with hook JSON on stdin, as Droid does.
