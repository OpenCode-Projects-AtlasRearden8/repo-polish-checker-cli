#!/usr/bin/env python3
"""polish_checker: a stdlib-only CLI that audits project folders before you publish.

Checks README section coverage, LICENSE year/holder, tests present and passing,
TODO markers, secret-shaped strings, dead local links, stray personal paths,
and suggests .gitignore entries. Prints a scorecard and fix list per folder.

Copyright (c) 2026 Asdale Dynamics, LLC. MIT licensed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

PASS = "pass"
WARN = "warn"
FAIL = "fail"
INFO = "info"

DEFAULT_EXCLUDES = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build",
    ".idea", ".vscode", ".eggs",
}

CURRENT_COPYRIGHT_YEAR = 2026

TODO_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
DOC_LINE_RE = re.compile(r"(?i)(TODO/FIXME|TODO markers|TODO_RE|TODO\|FIXME|XXX\|HACK)")

SECRET_PATTERNS = [
    ("API key shape", re.compile(r"sk_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("AWS access key ID", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{20,}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Key-value secret", re.compile(
        r"(?i)\b(api[_-]?key|apikey|secret|token|password|passwd|auth)\b[\"']?\s*[:=]\s*[\"']?"
        r"([A-Za-z0-9_/+=-]{16,})")),
]

SECRET_ALLOWLIST_SUBSTRINGS = (
    "example", "placeholder", "your_api", "your-api", "dummy", "sample_token",
    "put_your", "insert_your", "xxxxx", "changeme", "change_me", "<",
    "todo", "token,", "readme", "fixture", "testvalue",
)

MAX_SCAN_FILE_BYTES = 2_000_000
BINARY_PROBE_BYTES = 8192

MARKERS = {PASS: "[PASS]", WARN: "[WARN]", FAIL: "[FAIL]", INFO: "[INFO]"}

MD_LINK_RE = re.compile(r"\[([^\]\n]{0,200})\]\(([^()\s]+)(?:\s+\"[^\"]*\")?\)")


def mask_code(text: str) -> str:
    text = re.sub(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*(```|~~~)",
                  lambda m: " " * len(m.group(0)), text)
    text = re.sub(r"`[^`\n]*`",
                  lambda m: " " * len(m.group(0)), text)
    return text


def local_dead_links(md_text: str, base: Path) -> list[str]:
    dead = []
    for match in MD_LINK_RE.finditer(mask_code(md_text)):
        target = match.group(2).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path_part = unquote(target).split("#", 1)[0].split("?", 1)[0]
        if not path_part:
            continue
        resolved = (base / path_part).resolve()
        if not (resolved.is_file() or resolved.is_dir()):
            dead.append(target)
    return dead


def looks_like_secret_value(value: str) -> bool:
    lowered = value.lower()
    return not any(s in lowered for s in SECRET_ALLOWLIST_SUBSTRINGS)


def should_skip_dir(name: str, excludes: set[str]) -> bool:
    return name in excludes or name.endswith(".egg-info")


def readable_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_SCAN_FILE_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_SCAN_FILE_BYTES or b"\x00" in data[:BINARY_PROBE_BYTES]:
        return None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return data.decode("utf-8", errors="replace")


def iter_files(root: Path, excludes: set[str]) -> list[Path]:
    files: list[Path] = []
    stack = [root]
    while stack and len(files) < 5000:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink() or should_skip_dir(entry.name, excludes):
                continue
            if entry.is_dir():
                stack.append(entry)
            else:
                files.append(entry)
    return files


def merge_excludes(args_excludes: list[str]) -> set[str]:
    return set(DEFAULT_EXCLUDES) | {e.strip().strip("/") for e in args_excludes if e.strip()}


@dataclass
class Finding:
    severity: str
    message: str


@dataclass
class AreaResult:
    name: str
    max_points: float
    earned: float
    findings: list[Finding] = field(default_factory=list)

    def add(self, severity: str, message: str) -> None:
        self.findings.append(Finding(severity, message))


Report = dict[str, AreaResult]


# ---------------------------------------------------------------- README


def find_readme(root: Path) -> Path | None:
    if not root.is_dir():
        return None
    candidates = [p for p in sorted(root.iterdir())
                  if p.is_file() and p.name.lower().startswith("readme")
                  and p.suffix.lower() in (".md", ".rst", ".txt", "")]
    return candidates[0] if candidates else None


def extract_local_dead_links(md_file: Path) -> list[str]:
    text = readable_text(md_file)
    if text is None:
        return []
    return local_dead_links(text, md_file.parent)


def check_readme(root: Path) -> AreaResult:
    area = AreaResult("README", max_points=20, earned=0)
    readme = find_readme(root)
    if readme is None:
        area.add(FAIL, "No README file found in the folder.")
        return area
    content = readable_text(readme) or ""
    if not content.strip():
        area.add(FAIL, f"README ({readme.name}) is empty.")
        return area
    area.earned += 4
    area.add(PASS, f"README found: {readme.name}")
    headings = re.findall(r"(?m)^\s{0,3}#{1,6}\s+(.+?)\s*$", content)
    heading_text = " \n ".join(h.lower() for h in headings)
    content_lower = content.lower()
    sections = [
        ("description / purpose", ("description", "purpose", "about this", "overview", "introduction", "what is")),
        ("installation / setup", ("install", "setup", "getting started", "requirement")),
        ("usage", ("usage", "how to use", "quick start", "running", "commands", "example")),
        ("license", ("licen",)),
    ]
    for label, keywords in sections:
        hit = any(k in heading_text for k in keywords) or \
              (label == "license" and "licen" in content_lower and len(content_lower) >= 200)
        if hit:
            area.earned += 4
            area.add(PASS, f"README covers a {label} section.")
        else:
            area.add(WARN, f"README has no {label} heading.")
    if headings:
        area.add(INFO, f"Title: {headings[0].strip()[:80]}")
    dead = extract_local_dead_links(readme)
    if dead:
        for target in dead[:15]:
            area.add(WARN, f"Dead local link in {readme.name}: ({target})")
    return area


# ---------------------------------------------------------------- LICENSE


def find_license(root: Path) -> Path | None:
    if not root.is_dir():
        return None
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "LICENCE.md", "LICENCE.txt"):
        candidate = root / name
        if candidate.is_file():
            return candidate
    for p in sorted(root.iterdir()):
        if p.is_file() and p.name.upper().startswith("LICEN"):
            return p
    return None


def analyze_copyright(text: str) -> tuple[str | None, set[int], str]:
    """Return (copyright line, years found, holder text or '')."""
    for line in text.splitlines():
        if re.search(r"(?i)\bcopyright\b", line):
            line = line.strip()
            years: set[int] = set()
            for m in re.finditer(r"(?<!\d)((?:19|20)\d{2})(?!\d)", line):
                years.add(int(m.group(1)))
            for m in re.finditer(r"((?:19|20)\d{2})\s*[-\u2013]\s*((?:19|20)\d{2})", line):
                start, end = int(m.group(1)), int(m.group(2))
                if 1900 <= start <= end <= 2200 and end - start < 200:
                    years.update(range(start, end + 1))
            holder = re.sub(r"(?i)copyright\s*(?:\(c\)|\(C\)|\u00a9|\n)?\s*", "", line, count=1)
            for y in sorted(years, reverse=True):
                holder = holder.replace(str(y), "", 1)
            holder = holder.lstrip(" ,.-:").rstrip()
            return line, years, holder
    return None, set(), ""


PLACEHOLDER_HOLDERS = ("your name", "<", "[", "{", "placeholder", "todo", "name here", "copyright holder")


def check_license(root: Path) -> AreaResult:
    area = AreaResult("LICENSE", max_points=15, earned=0)
    license_file = find_license(root)
    if license_file is None:
        area.add(FAIL, "No LICENSE file found. Add an MIT LICENSE with a Copyright line.")
        return area
    text = readable_text(license_file) or ""
    area.earned += 3
    area.add(PASS, f"LICENSE file found: {license_file.name}")
    line, years, holder = analyze_copyright(text)
    if line is None:
        area.add(WARN, "LICENSE has no Copyright line.")
    else:
        area.earned += 4
        area.add(PASS, f"Copyright line: {line[:100]}")
        if not years:
            area.add(WARN, "Copyright line does not include a year.")
        else:
            years_span = f"{min(years)}-{max(years)}" if len(years) > 1 else str(max(years))
            if not holder:
                area.add(WARN, f"Copyright line has year {years_span} but no holder text.")
            elif any(g in holder.lower() for g in PLACEHOLDER_HOLDERS):
                area.add(FAIL, f"Copyright holder looks like a placeholder: '{holder[:60]}'")
            else:
                area.earned += 4
                area.add(PASS, f"Copyright holder: {holder[:60]}")
            if CURRENT_COPYRIGHT_YEAR in years:
                area.earned += 4
                area.add(PASS, f"Copyright year includes the current year ({CURRENT_COPYRIGHT_YEAR}).")
            else:
                area.add(WARN, f"Copyright line is missing the current year {CURRENT_COPYRIGHT_YEAR} "
                               f"(covers {years_span}).")
    if "permission is hereby granted, free of charge" in text.lower():
        area.add(INFO, "License text looks like the MIT license.")
    else:
        area.add(INFO, "License text does not look like MIT; verify that is intended.")
    return area


# ---------------------------------------------------------------- tests


def collect_test_files(files: list[Path]) -> list[Path]:
    return [f for f in files if f.is_file() and f.suffix == ".py" and
            (f.name.startswith("test_") or f.name.endswith("_test.py") or f.name == "conftest.py")]


def run_tests(root: Path) -> tuple[bool | None, str]:
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "--tb=line", "-q", "-p", "no:cacheprovider"],
            cwd=str(root), capture_output=True, text=True, timeout=900)
    except FileNotFoundError:
        try:
            completed = subprocess.run(
                [sys.executable, "-m", "unittest", "discover"],
                cwd=str(root), capture_output=True, text=True, timeout=900)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None, "no test runner available"
        tail = (completed.stderr or "").strip().splitlines()
        return completed.returncode == 0, (tail[-1] if tail else "unittest run finished")
    except subprocess.TimeoutExpired:
        return None, "test run timed out"
    lines = (completed.stdout or "").strip().splitlines()
    tail = lines[-1] if lines else (completed.stderr or "").strip()[-200:]
    return completed.returncode == 0, tail


def check_tests(root: Path, files: list[Path]) -> AreaResult:
    area = AreaResult("TESTS", max_points=20, earned=0)
    test_files = collect_test_files(files)
    has_tests_dir = root.is_dir() and any((root / name).is_dir() for name in ("tests", "test"))
    if not test_files and not has_tests_dir:
        area.add(FAIL, "No tests found (test_*.py / *_test.py / tests/ folder).")
        return area
    area.earned += 4
    shown = ", ".join(str(p.relative_to(root)) for p in test_files[:6]) or "tests/ folder"
    area.add(PASS, f"Test files present: {shown}" + (" ..." if len(test_files) > 6 else ""))
    if not test_files:
        area.add(WARN, "A tests/ folder exists but contains no pytest-style test files.")
        return area
    area.earned += 4
    ok, tail = run_tests(root)
    if ok is True:
        area.earned += 12
        area.add(PASS, f"Test run passes ({tail[:120]})")
    elif ok is False:
        area.add(FAIL, f"Test run is failing: {tail[:160]}")
    else:
        area.earned += 6
        area.add(WARN, f"Could not run tests: {tail[:120]}")
    return area


# ---------------------------------------------------------------- TODO markers


def check_todos(files: list[Path], root: Path) -> AreaResult:
    area = AreaResult("TODO markers", max_points=10, earned=0)
    hits = []
    scanned = 0
    for path in files:
        if path.suffix.lower() not in (".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml",
                                       ".cfg", ".ini", ".sh", ".html", ".css", ".js", ".ts",
                                       ".rst", ".csv", ""):
            continue
        text = readable_text(path)
        if text is None:
            continue
        scanned += 1
        for i, line in enumerate(text.splitlines(), start=1):
            is_pattern_definition = bool(DOC_LINE_RE.search(line))
            if TODO_RE.search(line) and not is_pattern_definition:
                hits.append((path, i, line.strip()[:120]))
    if not hits:
        area.earned = 10
        area.add(PASS, f"No TODO/FIXME/XXX/HACK markers in {scanned} text file(s).")
        return area
    by_file: dict[str, int] = {}
    for path, _i, _line in hits:
        key = str(path.relative_to(root))
        by_file[key] = by_file.get(key, 0) + 1
    area.add(WARN, f"Found {len(hits)} TODO/FIXME/XXX/HACK marker(s) in {len(by_file)} file(s).")
    for fname, count in sorted(by_file.items())[:15]:
        area.add(WARN, f"  {fname}: {count}")
    for path, i, line in hits[:5]:
        area.add(INFO, f"Example: {path.relative_to(root)}:{i}: {line}")
    area.earned = max(0, 10 - 2 * len(by_file))
    return area


# ---------------------------------------------------------------- secrets


def check_secrets(files: list[Path], root: Path) -> AreaResult:
    area = AreaResult("Secret-shaped strings", max_points=15, earned=0)
    findings = []
    env_files = []
    for path in files:
        text = readable_text(path)
        if text is None:
            continue
        rel = str(path.relative_to(root))
        if path.name == ".env" or path.name.endswith(".env"):
            env_files.append(rel)
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for label, pattern in SECRET_PATTERNS:
                match = pattern.search(line)
                if not match:
                    continue
                value = match.group(match.lastindex) if match.lastindex else ""
                if label != "Private key block" and not looks_like_secret_value(value):
                    continue
                shown = f"{value[:4]}...{value[-3:]}" if value else "<key block>"
                findings.append((rel, lineno, label, shown))
                break
    if findings:
        for rel, lineno, label, shown in findings[:15]:
            area.add(FAIL, f"{label} in {rel}:{lineno}: {shown}")
        if len(findings) > 15:
            area.add(WARN, f"...and {len(findings) - 15} more secret-shaped hit(s).")
        area.earned = 0
    else:
        area.earned = 15
        area.add(PASS, "No secret-shaped strings found.")
    if env_files:
        area.add(WARN, f".env file(s) present ({', '.join(env_files)}). Keep them out of version control.")
        area.earned = max(0, area.earned - 5)
    return area


# ---------------------------------------------------------------- dead local links


def check_dead_links(files: list[Path], root: Path) -> AreaResult:
    area = AreaResult("Dead local links", max_points=10, earned=0)
    md_files = [f for f in files if f.suffix.lower() == ".md"]
    dead = []
    total_links = 0
    for md in md_files:
        text = readable_text(md)
        if text is None:
            continue
        masked = mask_code(text)
        local_targets = [m.group(2).strip() for m in MD_LINK_RE.finditer(masked)
                         if not m.group(2).strip().startswith(("http://", "https://", "mailto:", "#"))]
        total_links += len(local_targets)
        dead.extend((str(md.relative_to(root)), t) for t in local_dead_links(text, md.parent))
    if dead:
        for rel, target in dead[:20]:
            area.add(FAIL, f"Broken local link in {rel}: ({target})")
        if len(dead) > 20:
            area.add(WARN, f"...and {len(dead) - 20} more broken link(s).")
    else:
        area.earned = 10
        message = f"All {total_links} local markdown link(s) resolve." if total_links \
            else "No local markdown links to verify."
        area.add(PASS, message)
    return area


# ---------------------------------------------------------------- stray personal paths


PERSONAL_PATH_RE = re.compile(
    r"/Users/[A-Za-z_][A-Za-z0-9_.-]{0,39}(?=/|[\"'\s)\]]|)"
    r"|[cC]:\\Users\\[A-Za-z_][A-Za-z0-9_.-]{0,39}"
    r"|/home/[A-Za-z_][A-Za-z0-9_.-]{1,39}")


def check_personal_paths(files: list[Path], root: Path) -> AreaResult:
    area = AreaResult("Stray personal paths", max_points=5, earned=0)
    hits = []
    for path in files:
        text = readable_text(path)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if "/..." in line or "\\..." in line:
                continue
            match = PERSONAL_PATH_RE.search(line)
            if match:
                hits.append((str(path.relative_to(root)), lineno, match.group(0)))
    if hits:
        for rel, lineno, shown in hits[:10]:
            area.add(WARN, f"Personal path in {rel}:{lineno}: {shown}")
        if len(hits) > 10:
            area.add(WARN, f"...and {len(hits) - 10} more personal-path hit(s).")
    else:
        area.earned = 5
        area.add(PASS, "No stray personal paths (/Users/..., C:\\Users\\..., /home/...).")
    return area


# ---------------------------------------------------------------- .gitignore


ALWAYS_IGNORE = [".env", ".DS_Store"]
PYTHON_IGNORE = ["__pycache__/", "*.pyc", ".pytest_cache/", ".venv/", "venv/", "dist/", "build/"]
NODE_IGNORE = ["node_modules/"]


def suggested_gitignore_entries(root: Path) -> list[str]:
    files: set[str] = set()
    dirs: set[str] = set()
    if root.is_dir():
        for p in root.iterdir():
            (files if p.is_file() else dirs).add(p.name) if p.exists() else None
    is_python = any(n.endswith(".py") or n in ("pyproject.toml", "setup.py", "setup.cfg",
                                               "requirements.txt") for n in files) \
        or bool(files & {"pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"})
    suggestions = list(ALWAYS_IGNORE)
    if is_python:
        suggestions.extend(PYTHON_IGNORE)
    if "package.json" in files or "node_modules" in dirs:
        suggestions.extend(NODE_IGNORE)
    seen: list[str] = []
    for entry in suggestions:
        if entry not in seen:
            seen.append(entry)
    return seen


def covered_by_gitignore(existing: str, entry: str) -> bool:
    norm = entry.strip("/").lower()
    for line in existing.splitlines():
        line = line.strip().lstrip("!").strip("/").lower()
        if not line or line.startswith("#"):
            continue
        if line == norm or line == f"**/{norm}":
            return True
        if norm == "__pycache__" and line in ("__pycache__", "*/__pycache__/*", "__pycache__/*"):
            return True
        if norm == "*.pyc" and line in ("*.py[cod]", "*.pyc", "*.pyo"):
            return True
        if norm == ".env" and line in (".env*", "*.env", ".env"):
            return True
    return False


def check_gitignore(root: Path) -> AreaResult:
    area = AreaResult(".gitignore", max_points=5, earned=0)
    gi = root / ".gitignore"
    existing = ""
    if gi.is_file():
        existing = readable_text(gi) or ""
        area.earned += 2
        area.add(PASS, ".gitignore present.")
    suggested = suggested_gitignore_entries(root)
    missing = [e for e in suggested if not covered_by_gitignore(existing, e)]
    if missing:
        for entry in missing:
            area.add(WARN, f".gitignore missing entry: {entry}")
        area.earned = max(0, area.earned - len(missing))
    elif gi.is_file():
        area.earned += 3
        area.add(PASS, ".gitignore covers the suggested entries for this project.")
    else:
        area.add(FAIL, "No .gitignore file; create one with the entries suggested above.")
    area.add(INFO, f"Entries checked: {', '.join(suggested)}")
    return area


# ---------------------------------------------------------------- runner & output


def audit_folder(root: Path, excludes: set[str], skip_tests: bool = False) -> Report:
    report: Report = {}
    files = iter_files(root, excludes)
    report["README"] = check_readme(root)
    report["LICENSE"] = check_license(root)
    if skip_tests:
        skipped = AreaResult("TESTS", max_points=20, earned=8)
        skipped.add(INFO, "Test run skipped (--skip-tests); test files still counted.")
        report["TESTS"] = skipped
    else:
        report["TESTS"] = check_tests(root, files)
    report["TODO markers"] = check_todos(files, root)
    report["Secret-shaped strings"] = check_secrets(files, root)
    report["Dead local links"] = check_dead_links(files, root)
    report["Stray personal paths"] = check_personal_paths(files, root)
    report[".gitignore"] = check_gitignore(root)
    return report


def report_totals(report: Report) -> tuple[float, float]:
    return sum(a.earned for a in report.values()), sum(a.max_points for a in report.values())


def grade_for(percent: float) -> str:
    if percent >= 90:
        return "A"
    if percent >= 80:
        return "B"
    if percent >= 70:
        return "C"
    if percent >= 60:
        return "D"
    return "F"


def print_report(name: str, report: Report) -> None:
    earned, total = report_totals(report)
    percent = round(earned / total * 100) if total else 0
    grade = grade_for(percent)
    print("=" * 66)
    print(f"Folder: {name}")
    print(f"Score : {int(earned)}/{int(total)} points ({percent}%)  Grade: {grade}")
    print("=" * 66)
    for area in report.values():
        print(f"\n{area.name} ({int(area.earned)}/{int(area.max_points)})")
        for finding in area.findings:
            print(f"  {MARKERS[finding.severity]} {finding.message}")
    fails = [f.message for a in report.values() for f in a.findings if f.severity == FAIL]
    warns = [f.message for a in report.values() for f in a.findings if f.severity == WARN]
    print("\nFix list:")
    number = 0
    for msg in [*fails, *warns]:
        if msg.startswith("  "):
            print(f"       {msg.strip()}")
            continue
        number += 1
        print(f"  {number}. {msg}")
    if not fails and not warns:
        print("  Nothing to fix; this folder looks ready to publish.")
    print()


def build_json(entries: list[tuple[str, Report]], excludes: set[str]) -> dict:
    folders = []
    for name, report in entries:
        checks = []
        for area in report.values():
            checks.append({
                "name": area.name,
                "earned": int(area.earned),
                "max": int(area.max_points),
                "findings": [{"severity": f.severity, "message": f.message} for f in area.findings],
            })
        earned, total = report_totals(report)
        percent = round(earned / total * 100) if total else 0
        folders.append({
            "folder": name,
            "score": int(earned),
            "max": int(total),
            "percent": percent,
            "grade": grade_for(percent),
            "checks": checks,
        })
    return {"excludes": sorted(excludes), "folders": folders}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="polish_checker",
        description="Audit project folders for publish readiness with a friendly scorecard.")
    parser.add_argument("folders", nargs="*", help="folders to audit (default: current directory)")
    parser.add_argument("--json", action="store_true", help="print results as JSON to stdout")
    parser.add_argument("--json-output", metavar="FILE", help="also write results as JSON to FILE")
    parser.add_argument("--exclude", action="append", default=[], metavar="NAME",
                        help="exclude a folder name from scanning (repeatable)")
    parser.add_argument("--skip-tests", action="store_true", help="detect test files but do not run them")
    args = parser.parse_args(argv)

    raw = args.folders or ["."]
    targets = []
    for f in raw:
        target = Path(f).resolve()
        if not target.is_dir():
            print(f"error: '{f}' is not a folder.", file=sys.stderr)
            return 2
        targets.append(target)

    excludes = merge_excludes(args.exclude)
    entries: list[tuple[str, Report]] = []
    for target in targets:
        report = audit_folder(target, excludes, skip_tests=args.skip_tests)
        entries.append((str(target), report))

    if args.json:
        print(json.dumps(build_json(entries, excludes), indent=2))
    else:
        for name, report in entries:
            print_report(name, report)
        if len(entries) > 1:
            print("Summary by folder:")
            for name, report in entries:
                earned, total = report_totals(report)
                percent = round(earned / total * 100) if total else 0
                print(f"  {name}: {percent}% (Grade {grade_for(percent)})")
            print()

    if args.json_output:
        with open(args.json_output, "w", encoding="utf-8") as fh:
            json.dump(build_json(entries, excludes), fh, indent=2)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
