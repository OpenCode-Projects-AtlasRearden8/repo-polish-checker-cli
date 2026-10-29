# repo-polish-checker-cli

A friendly, stdlib-only Python CLI that audits a project folder *before you hit
publish*. Think of it as a checklist run by a careful friend: it looks around,
tells you what's missing in plain English, and prints a scorecard plus a fix
list per folder.

It is designed to complement any starter template: run it right after you
scaffold a project and before you share, commit, or publish it.

## Description

`polish_checker.py` scans one or more folders and checks:

- **README** presence and section coverage (description, installation, usage,
  license) and dead local links inside it
- **LICENSE** presence, MIT-style text, Copyright year and holder text
  (flags placeholder holders like "Your Name" and stale years)
- **TESTS** present and actually passing (runs `pytest` for you)
- **TODO/FIXME/XXX/HACK** markers left behind
- **Secret-shaped strings**: `.env` files, `sk_live_...` keys, AWS `AKIA...`,
  GitHub/Slack/Google tokens, private key blocks, and `API_KEY = "..."` lines
  (obviously fake values are ignored)
- **Dead local links** in Markdown files (relative links that point nowhere)
- **Stray personal paths** such as `/Users/you/...`, `C:\Users\...`,
  `/home/you/...`
- **.gitignore** suggestions based on the files it sees (Python, Node, OS junk)

It prints a per-folder scorecard (points out of 100, letter grade) followed by
a numbered fix list of failures and warnings.

## Installation

No dependencies beyond Python 3.10+ itself. Copy this folder into your project
(or install nothing at all) and run the script directly.

```bash
python3 polish_checker.py           # audit the current folder
python3 polish_checker.py path/     # audit a specific folder
python3 polish_checker.py a/ b/     # audit and compare several folders
```

## Usage

```bash
# Full audit with scorecard
python3 polish_checker.py .

# Save machine-readable results (e.g. for CI)
python3 polish_checker.py . --json-output report.json

# Print JSON to the terminal instead of a scorecard
python3 polish_checker.py . --json

# Skip the test run (detects test files but does not execute them)
python3 polish_checker.py . --skip-tests

# Ignore a folder name while scanning (repeatable)
python3 polish_checker.py . --exclude scratch --exclude vendored
```

Each report ends with a fix list. Failures are numbered, warnings follow, and
when nothing needs fixing it says so plainly.

Run the built-in test suite:

```bash
python3 -m pytest -q
```

## License

MIT. See the LICENSE file in this folder.

Copyright (c) 2026 Asdale Dynamics, LLC. This tool is part of the
Asdale Dynamics library of beginner-friendly, local-first developer tools;
learn more about plain-English AI guides at the hub site.
