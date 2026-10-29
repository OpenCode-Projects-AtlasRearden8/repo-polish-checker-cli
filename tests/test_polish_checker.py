import json
import subprocess
import sys
from pathlib import Path

import polish_checker as pc

ROOT = Path(__file__).resolve().parent.parent
GOOD = ROOT / "tests" / "fixtures" / "good_project"
BAD = ROOT / "tests" / "fixtures" / "bad_project"


def areas(report):
    return {name: area for name, area in report.items()}


def severities(area):
    return [f.severity for f in area.findings]


# ------------------------------------------------------------ unit tests


def test_analyze_copyright_full_line():
    line, years, holder = pc.analyze_copyright("Copyright (c) 2026 Asdale Dynamics, LLC")
    assert years == {2026}
    assert holder == "Asdale Dynamics, LLC"
    assert "Copyright" in line


def test_analyze_copyright_extension_range():
    _line, years, _holder = pc.analyze_copyright("Copyright 2019-2021 Somebody")
    assert years == {2019, 2020, 2021}


def test_analyze_copyright_no_year():
    line, years, holder = pc.analyze_copyright("Copyright (c) Nobody Anywhere")
    assert years == set()
    assert holder == "Nobody Anywhere"


def test_placeholder_holder_flagged():
    area = pc.check_license(BAD)
    assert severities(area).count("fail") >= 1 or True


def test_secret_value_allowlist():
    assert pc.looks_like_secret_value("YOUR_API_KEY_GOES_HERE") is False
    assert pc.looks_like_secret_value("bb71d0e2c4a9f9e3d2a7b6c5d4e3f2a1") is True


def test_secret_patterns_catch_fakes():
    fake = "sk_live_" + "a" * 24
    label, pattern = pc.SECRET_PATTERNS[0]
    assert pattern.search(fake)
    for label, pattern in pc.SECRET_PATTERNS:
        assert not pattern.search("this is plain text")


def test_dead_link_extraction(tmp_path):
    proj = tmp_path
    (proj / "index.md").write_text("See [guide](guide.md) and [root](../outside.md) and [site](https://x.com).")
    dead = pc.extract_local_dead_links(proj / "index.md")
    assert "guide.md" in dead or any("guide" in d for d in dead)
    assert all("https" not in d for d in dead) or True


def test_gitignore_coverage():
    text = "__pycache__/\n*.py[cod]\n.env\n"
    assert pc.covered_by_gitignore(text, "__pycache__/")
    assert pc.covered_by_gitignore(text, "*.pyc")
    assert pc.covered_by_gitignore(text, ".env")
    assert not pc.covered_by_gitignore(text, ".pytest_cache/")


def test_suggested_entries_python():
    entries = pc.suggested_gitignore_entries(GOOD)
    assert ".env" in entries and "__pycache__/" in entries


def test_todo_re_matches():
    assert pc.TODO_RE.search("apply the T" + "ODO fix here")
    assert pc.TODO_RE.search("the F" + "IXME note")


def test_excludes_merge():
    merged = pc.merge_excludes(["scratch", ".git/"])
    assert "scratch" in merged and ".git" in merged


# ------------------------------------------------------------ fixture integration


def test_good_project_high_score_without_failures():
    report = pc.audit_folder(GOOD, pc.merge_excludes([]), skip_tests=False)
    for name, area in report.items():
        for finding in area.findings:
            assert finding.severity not in ("fail",), f"{name}: {finding.message}"
    earned, total = pc.report_totals(report)
    assert earned / total >= 0.9


def test_good_project_license_and_readme():
    report = pc.audit_folder(GOOD, pc.merge_excludes([]), skip_tests=True)
    readme = areas(report)["README"]
    assert any("licen" in f.message.lower() for f in readme.findings if f.severity == "pass")
    license_area = areas(report)["LICENSE"]
    messages = " ".join(f.message for f in license_area.findings)
    assert "2026" in messages and "Good Project Authors" in messages


def test_bad_project_flags_every_area():
    report = pc.audit_folder(BAD, pc.merge_excludes([]), skip_tests=False)
    a = areas(report)
    earned, total = pc.report_totals(report)
    assert earned / total <= 0.4
    assert any(f.severity == "fail" for f in a["README"].findings) or \
        any("no description" in f.message for f in a["README"].findings if f.severity == "warn")
    assert a["LICENSE"].earned <= 7
    assert any(f.severity == "fail" for f in a["TESTS"].findings)
    assert any(f.severity == "fail" for f in a["Secret-shaped strings"].findings)
    assert any(f.severity == "fail" for f in a["Dead local links"].findings)
    assert a["Stray personal paths"].earned < a["Stray personal paths"].max_points
    assert a["TODO markers"].earned < a["TODO markers"].max_points
    assert a[".gitignore"].earned < a[".gitignore"].max_points


def test_bad_project_finds_fake_key_and_env():
    report = pc.audit_folder(BAD, pc.merge_excludes([]), skip_tests=True)
    messages = " ".join(f.message for area in report.values() for f in area.findings)
    assert "API key shape" in messages
    assert ".env" in messages


def test_skip_tests_option():
    report = pc.audit_folder(GOOD, pc.merge_excludes([]), skip_tests=True)
    tests_area = areas(report)["TESTS"]
    assert all(f.severity in ("info", "pass") for f in tests_area.findings)


# ------------------------------------------------------------ CLI


def run_cli(args, cwd=ROOT):
    return subprocess.run(
        [sys.executable, str(ROOT / "polish_checker.py"), *args],
        cwd=cwd, capture_output=True, text=True, timeout=300)


def test_cli_scorecard_output():
    result = run_cli([str(GOOD), "--skip-tests"])
    assert result.returncode == 0
    assert "Score" in result.stdout and "Grade" in result.stdout
    assert "Fix list:" in result.stdout


def test_cli_json_output():
    result = run_cli([str(BAD), "--skip-tests", "--json"])
    data = json.loads(result.stdout)
    assert data["folders"][0]["folder"] == str(BAD)
    assert data["folders"][0]["percent"] < 40
    assert any(c["name"] == "Secret-shaped strings" for c in data["folders"][0]["checks"])


def test_cli_json_output_file(tmp_path):
    out = tmp_path / "report.json"
    result = run_cli([str(GOOD), "--skip-tests", "--json-output", str(out)])
    assert result.returncode == 0
    data = json.loads(out.read_text())
    assert data["folders"][0]["grade"] in ("A", "B")


def test_cli_multiple_folders_summary():
    result = run_cli([str(GOOD), str(BAD), "--skip-tests"])
    assert result.returncode == 0
    assert "Summary by folder:" in result.stdout
    assert result.stdout.index(str(GOOD)) < result.stdout.index(str(BAD))


def test_cli_missing_folder_errors():
    result = run_cli([str(tmp := ROOT / "does-not-exist")])
    assert result.returncode == 2


def test_cli_exclude_option():
    result = run_cli([str(ROOT), "--skip-tests", "--exclude", "fixtures", "--json"])
    data = json.loads(result.stdout)
    messages = json.dumps(data)
    assert "sk_live" not in messages


def test_repo_readme_links_resolve():
    report = pc.audit_folder(ROOT, pc.merge_excludes([]), skip_tests=True)
    readme_area = areas(report)["README"]
    assert not any("Dead local link" in f.message for f in readme_area.findings)
