"""Check smoke validation and installed-size accounting with private fixtures."""

# ruff: noqa: PLR2004 -- fixed fixture sizes and counts.

import json
import subprocess
from pathlib import Path

import pytest

from tools.dist import check_size, selftest_bundle, smoke_artifacts


def test_size_counts_files_and_rejects_overage(tmp_path: Path, monkeypatch) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "launcher").write_bytes(b"1234")
    (bundle / "lib").mkdir()
    (bundle / "lib/library").write_bytes(b"123")
    monkeypatch.setattr(check_size, "MAX_BUNDLE_BYTES", 7)
    assert check_size.check_size(bundle) == 7
    monkeypatch.setattr(check_size, "MAX_BUNDLE_BYTES", 6)
    with pytest.raises(ValueError, match="exceeding"):
        check_size.check_size(bundle)


def test_size_rejects_links_outside_bundle(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"outside")
    try:
        (bundle / "link").symlink_to(outside)
    except OSError:
        pytest.skip("Creating symlinks is unavailable")
    with pytest.raises(ValueError, match="outside"):
        check_size.check_size(bundle)


def test_smoke_environment_is_private(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DAFREE_PORTABLE", "1")
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "stale")
    environment = selftest_bundle.isolated_environment(tmp_path)
    assert "DAFREE_PORTABLE" not in environment
    assert "_PYI_APPLICATION_HOME_DIR" not in environment
    for name in ("HOME", "APPDATA", "LOCALAPPDATA", "DAFREE_CONFIG_DIR", "TMPDIR"):
        assert Path(environment[name]).is_relative_to(tmp_path)


@pytest.mark.parametrize(
    "bad", ["", "help", "error", "table", "progress", "status", "unicode", "encoding"]
)
def test_cli_probes_validate_channels_and_status(tmp_path: Path, monkeypatch, bad: str) -> None:
    def run(command: list[str], **options) -> subprocess.CompletedProcess[bytes]:
        assert options["cwd"] == tmp_path
        assert options["capture_output"] and not options["check"]
        assert "FORCE_COLOR" not in options["env"]
        if "--help" in command:
            stdout = b"broken" if bad == "help" else b"Usage: dafree\nCommands:\n scan"
            return subprocess.CompletedProcess(command, 0, stdout, b"")
        if "--not-a-valid-option" in command:
            stderr = b"broken" if bad == "error" else b"No such option: --not-a-valid-option"
            return subprocess.CompletedProcess(command, 1 if bad == "status" else 2, b"", stderr)
        assert "--progress" in command and "always" in command and "table" in command
        stdout = "Size Files Name flat.bin 分析-é".encode()
        if bad == "table":
            stdout = b"broken"
        elif bad == "unicode":
            stdout = b"Size Files Name flat.bin"
        elif bad == "encoding":
            stdout = b"Size Files Name flat.bin \x85"
        stderr = b"broken" if bad == "progress" else "Scanning · files directories".encode()
        return subprocess.CompletedProcess(command, 0, stdout, stderr)

    monkeypatch.setattr(smoke_artifacts.subprocess, "run", run)
    if bad:
        with pytest.raises(RuntimeError, match="CLI"):
            smoke_artifacts.check_cli_probes(
                tmp_path / "dafree", tmp_path / "分析-é", env={"FORCE_COLOR": "1"}, cwd=tmp_path
            )
    else:
        smoke_artifacts.check_cli_probes(
            tmp_path / "dafree", tmp_path / "分析-é", env={"FORCE_COLOR": "1"}, cwd=tmp_path
        )


@pytest.mark.parametrize("bad", ["", "version", "scan", "html", "translation", "pdf"])
def test_smoke_validates_version_scan_and_treemap(tmp_path: Path, monkeypatch, bad: str) -> None:
    cli, gui = tmp_path / "dafree", tmp_path / "gui"
    cli.touch()
    gui.touch()
    gui_calls = []

    def run(command: list[str], *, env: dict[str, str], cwd: Path) -> str:
        assert Path(env["DAFREE_CONFIG_DIR"]).is_relative_to(cwd)
        if "--version" in command:
            return "dafree, version 9.9.9" if bad == "version" else "dafree, version 1.2.3\n"
        if "scan" in command:
            roots = [
                {
                    "size": 19,
                    "files": 3,
                    "dirs": 1,
                    "children": [
                        {"name": "flat.bin"},
                        {"name": "empty.txt"},
                        {"name": "résumé", "children": [{"name": "deep.bin", "size": 14}]},
                    ],
                }
            ]
            if bad == "scan":
                roots[0]["size"] = 0
            return json.dumps(
                {"version": 1, "meta": {"cancelled": False, "issues": 0}, "roots": roots}
            )
        if "export" in command:
            if "pdf" in command:
                Path(command[-1]).write_bytes(b"test PDF")
                return ""
            locale = command[command.index("--locale") + 1]
            language, direction, title = {
                "en_US": ("en-US", "ltr", "Treemap"),
                "de": ("de", "ltr", "Baumkarte"),
                "ar": ("ar", "rtl", "خريطة المساحة"),
            }[locale]
            if bad == "translation":
                title = "untranslated"
            document = (
                f'<html lang="{language}" dir="{direction}">'
                f'<section aria-labelledby="treemap-heading"><h2 id="treemap-heading">{title}</h2>'
                "<svg ><rect /></svg></section>"
            )
            Path(command[-1]).write_text("broken" if bad == "html" else document, encoding="utf-8")
            return ""
        pytest.fail(f"Unexpected command {command}")

    monkeypatch.setattr(smoke_artifacts, "run_executable", run)
    monkeypatch.setattr(smoke_artifacts, "check_cli_probes", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        smoke_artifacts, "selftest_gui", lambda *args, **kwargs: gui_calls.append(args)
    )

    def check_pdf(path: Path) -> None:
        assert path.read_bytes() == b"test PDF"
        if bad == "pdf":
            raise RuntimeError("CLI PDF report lost its Arabic text")

    monkeypatch.setattr(smoke_artifacts, "check_arabic_pdf", check_pdf)
    if bad:
        with pytest.raises(RuntimeError, match=r"Unexpected CLI|treemap|CLI PDF"):
            smoke_artifacts.smoke_artifacts(cli, gui, expected_version="1.2.3")
        assert not gui_calls
    else:
        smoke_artifacts.smoke_artifacts(cli, gui, expected_version="1.2.3")
        assert len(gui_calls) == 1
