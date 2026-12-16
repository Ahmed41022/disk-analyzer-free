"""Tests for JUnit failure summaries."""

import base64
import subprocess
import sys
from pathlib import Path

import pytest


def _run_summary(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    """Run the summary tool against a report path."""
    script = Path(__file__).parents[2] / "tools" / "junit_summary.py"
    return subprocess.run(  # noqa: S603
        [sys.executable, str(script), *map(str, arguments)],
        capture_output=True,
        check=False,
        text=True,
    )


def test_junit_summary_ignores_missing_reports(tmp_path: Path) -> None:
    """A missing test report is informational and does not fail the job."""
    result = _run_summary(tmp_path / "missing.xml")

    assert result.returncode == 0
    assert result.stdout.strip() == "No JUnit reports found."


def test_junit_summary_renders_failures(tmp_path: Path) -> None:
    """JUnit failures become readable Markdown rows."""
    report = tmp_path / "results.xml"
    report.write_text(
        '<testsuites><testsuite name="unit"><testcase name="broken">'
        '<failure message="expected | actual">trace</failure>'
        "</testcase></testsuite></testsuites>",
        encoding="utf-8",
    )

    result = _run_summary(report)

    assert result.returncode == 0
    assert "| unit | broken | failure | expected \\| actual |" in result.stdout


def _write_campaign_report(
    report: Path, passing: int | None, result_marker: str = "", test_name: str = "test_x"
) -> None:
    statistics = ""
    if passing is not None:
        data = (
            "  - during generate phase (2.00 seconds):\n"
            "    - Typical runtimes: < 1ms, of which < 1ms in data generation\n"
            f"    - {passing - 1} passing, 0 failing, and 1 invalid test cases\n"
            "  - during target phase (1.00 seconds):\n"
            "    - Typical runtimes: < 1ms, of which < 1ms in data generation\n"
            "    - 1 passing, 0 failing, and 0 invalid test cases\n"
            "  - Stopped because settings.max_examples=10000"
        )
        encoded = base64.b64encode(data.encode()).decode()
        statistics = (
            f'<properties><property name="hypothesis-statistics-tests/property/test_x.py::'
            f'{test_name}" value="{encoded}"/></properties>'
        )
    report.write_text(
        f'<testsuites><testsuite>{statistics}<testcase name="{test_name}">{result_marker}'
        "</testcase></testsuite></testsuites>",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("passing", "result_marker", "expected_exit", "expected"),
    [
        (10_000, "", 0, "ran 10,000 passing examples"),
        (9_999, "", 1, "ran 9,999"),
        (10_000, "<skipped/>", 1, "must contain only passing tests"),
        (None, "", 1, "statistics for 1 tests, found 0"),
    ],
)
def test_verify_hypothesis_campaign(
    tmp_path: Path, passing: int | None, result_marker: str, expected_exit: int, expected: str
) -> None:
    """A short, skipped, or unrecorded campaign fails even if pytest exits successfully."""
    report = tmp_path / "properties.xml"
    _write_campaign_report(report, passing, result_marker)

    result = _run_summary("--min-hypothesis-examples", "10000", report)

    assert result.returncode == expected_exit
    assert expected in (result.stderr if expected_exit else result.stdout)


@pytest.mark.parametrize(
    ("passing", "test_name", "expected_exit", "expected"),
    [
        ((5000, 5000), "test_x", 0, "ran 10,000 passing examples"),
        ((5001, 4999), "test_x", 1, "ran 4,999"),
        ((5000, 5000), "test_y", 1, "different property test IDs"),
    ],
)
def test_verify_hypothesis_batches(
    tmp_path: Path, passing: tuple[int, int], test_name: str, expected_exit: int, expected: str
) -> None:
    """Every report must cover the same properties and its share of generated examples."""
    first = tmp_path / "first.xml"
    second = tmp_path / "second.xml"
    _write_campaign_report(first, passing[0])
    _write_campaign_report(second, passing[1], test_name=test_name)

    result = _run_summary("--min-hypothesis-examples", "10000", first, second)

    assert result.returncode == expected_exit
    assert expected in (result.stderr if expected_exit else result.stdout)
