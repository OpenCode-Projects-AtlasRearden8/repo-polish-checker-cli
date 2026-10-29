# STATUS.md

## What was built

**repo-polish-checker-cli** — a single-file, stdlib-only Python CLI
(`polish_checker.py`, Python 3.10+) that audits project folders for
publish readiness and prints a friendly scorecard plus a numbered fix list
per folder. It is designed to complement every starter template: run it
right after scaffolding, and again before committing or sharing.

Checks performed per folder (100 points total):

| Area                  | Points | What it looks for |
|-----------------------|--------|-------------------|
| README                | 20     | present, non-empty, covers description, installation, usage, license sections; dead local links reported inline |
| LICENSE               | 15     | present, Copyright line with year and real holder text (placeholders fail), current year (2026), MIT-style text noted |
| TESTS                 | 20     | pytest-style test files present, and actually run (`pytest`, unit-test fallback); failures reported |
| Secret-shaped strings | 15     | `.env` files, `sk_live_...`, `AKIA...`, GitHub/Slack/Google tokens, private-key blocks, `API_KEY = "..."` lines; obviously fake/placeholder values ignored |
| TODO markers          | 10     | task markers (TODO/FIXME/XXX/HACK) in text files, counted per file |
| Dead local links      | 10     | relative Markdown links that resolve to nothing |
| Stray personal paths  | 5      | `/Users/...`, `C:\Users\...`, `/home/...` left in files |
| .gitignore            | 5      | suggested entries (Python/Node/OS) actually covered |

Grades: A (90+), B (80+), C (70+), D (60+), F below.

## How to run it

```bash
python3 polish_checker.py                    # audit current folder
python3 polish_checker.py path/              # audit one folder
python3 polish_checker.py a/ b/              # audit several, print summary
python3 polish_checker.py . --json           # JSON to stdout
python3 polish_checker.py . --json-output r.json
python3 polish_checker.py . --skip-tests     # detect tests, don't run them
python3 polish_checker.py . --exclude dir    # skip a folder name (repeatable)
python3 -m pytest -q                         # run the test suite
```

Exit codes: 0 on completed audit, 2 if a given path is not a folder.

## Verification results

- `python3 -m pytest -q` — **24 tests passed** (unit tests for copyright
  parsing, secret regexes, gitignore suggestions, dead-link extraction;
  integration tests on fixture projects; CLI subprocess tests including
  `--json`, `--json-output`, `--skip-tests`, `--exclude`, multi-folder
  summary, and error handling).
- Self-audit of this repo with the tool: **100/100, Grade A**
  (`python3 polish_checker.py . --exclude fixtures`).
- Fixture projects under `tests/fixtures/`:
  - `good_project` — **100/100, Grade A** with its own passing test.
  - `bad_project` — **17/100, Grade F**: fake secrets caught (including a
    fake key and a `.env` file), missing README sections, no real LICENSE
    copyright, no tests, dead link, task markers, a stray personal path,
    and no `.gitignore` — every check misbehaving in the expected way.
- `py_compile` passes for both source files.

## Files

- `polish_checker.py` — the CLI (single file, stdlib only)
- `tests/test_polish_checker.py` — pytest suite (24 tests)
- `tests/fixtures/good_project/`, `tests/fixtures/bad_project/` — fixture projects
- `README.md`, `LICENSE` (MIT, exact line "Copyright (c) 2026 Asdale Dynamics, LLC"), `.gitignore`

## Known gaps

- Secret detection is heuristic; it looks for common key shapes and
  key=value assignments and ignores obvious placeholder values. It is a
  helpful net, not a security scanner.
- "Current year" for the LICENSE check is hard-coded to 2026; update
  `CURRENT_COPYRIGHT_YEAR` in `polish_checker.py` when it goes stale.
- The test check relies on `pytest` being installed (falls back to
  `unittest discover` otherwise) and runs tests with a 15-minute timeout.
- The tool intentionally skips generic build/cache directories while
  scanning (`.git`, `node_modules`, `__pycache__`, `dist`, etc.).
- Its own test suite includes the fixture projects, so auditing the whole
  repo without `--exclude fixtures` reports the fixture problems on
  purpose; use `--exclude fixtures` (or `--skip-tests`) for a clean look
  at the tool itself.
- Markdown link checking covers simple `[text](target)` links only; bare
  URLs, autolinks, and HTML anchors are not followed, and links inside
  code spans or fenced code blocks are deliberately ignored.
- Copyright credit: Asdale Dynamics, LLC; MIT licensed; no secrets or
  personal data in any file (fixture secrets are synthetic and clearly fake).
