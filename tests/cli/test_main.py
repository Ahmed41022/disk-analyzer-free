"""Exercise the CLI framework through Click's command entry point."""

import pkgutil
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import click
import pytest
from click.testing import CliRunner
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.single_file import SingleFileSnapshotExtension

from dafree import __version__, api
from dafree.cli import commands
from dafree.cli.exit_codes import Exit
from dafree.cli.main import CliState, cli
from dafree.cli.progress import set_active_scan


class HelpSnapshot(SingleFileSnapshotExtension):
    """Store the exact help text without serializer indentation."""

    file_extension = "txt"


def test_help_snapshot(snapshot: SnapshotAssertion) -> None:
    result = CliRunner().invoke(cli, ["--help"], prog_name="dafree", terminal_width=80)
    assert result.exit_code == Exit.OK
    assert result.output.encode("utf8") == snapshot(extension_class=HelpSnapshot)


def test_bad_flag_exit_2() -> None:
    result = CliRunner().invoke(cli, ["--bad-option"])
    assert result.exit_code == Exit.USAGE
    assert "No such option" in result.stderr and "--bad-option" in result.stderr


def test_every_listed_command_loads() -> None:
    """The lazy command list matches the modules and their declared names."""
    context = click.Context(cli)
    names = cli.list_commands(context)
    modules = {
        module.name
        for module in pkgutil.iter_modules(commands.__path__)
        if module.name != "action_common"
    }
    assert set(names) == modules | {"gui"}
    for name in names:
        command = cli.get_command(context, name)
        assert command is not None and command.name == name
    assert cli.get_command(context, "missing") is None


@pytest.mark.skipif(
    find_spec("dafree._version") is None, reason="the build writes the version file"
)
def test_version_does_not_load_the_native_module() -> None:
    """Shell integrations call --version often, so it must stay quick."""
    code = (
        "import sys; from dafree.cli.main import main; main(['--version']); "
        "sys.exit(any(name in sys.modules for name in ('dafree._core', 'rich', 'numpy')))"
    )
    result = subprocess.run(  # noqa: S603 -- fixed code in the current interpreter.
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == f"dafree, version {__version__}\n"


def test_version_matches_package() -> None:
    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == Exit.OK
    assert result.stdout == f"dafree, version {__version__}\n"


def test_dafree_error_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    @click.command()
    def fail() -> None:
        raise api.DafreeError("cannot read target")

    monkeypatch.setitem(cli.commands, "fail", fail)
    result = CliRunner().invoke(cli, ["fail"])
    assert result.exit_code == Exit.RUNTIME
    assert result.stdout == ""
    assert result.stderr == "Error: cannot read target\n"


def test_toml_defaults_and_explicit_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "defaults.toml"
    path.write_text('threads = 7\nunits = "mb"\nprogress = "never"\nsi = true\n', encoding="utf8")
    observed: list[CliState] = []

    @click.command()
    @click.pass_obj
    def probe(state: CliState) -> None:
        observed.append(state)

    monkeypatch.setitem(cli.commands, "probe", probe)
    explicit_threads = 3
    result = CliRunner().invoke(
        cli,
        [
            "--threads",
            str(explicit_threads),
            "--config",
            str(path),
            "--iec-labels",
            "-vv",
            "-q",
            "probe",
        ],
    )
    assert result.exit_code == Exit.OK, result.output
    assert len(observed) == 1
    state = observed[0]
    assert state.format == "json" and not state.color
    assert state.units == api.UnitMode.MEGA
    assert state.unit_style.system == api.UnitSystem.IEC
    assert state.threads == explicit_threads and state.progress == "never"
    assert state.config == path and state.verbosity == 1


@pytest.mark.parametrize("toml", ['threads = "oops"', "unknown = true", "[malformed"])
def test_invalid_global_defaults_are_usage_errors(tmp_path: Path, toml: str) -> None:
    path = tmp_path / "defaults.toml"
    path.write_text(toml, encoding="utf8")
    result = CliRunner().invoke(cli, ["--config", str(path), "config", "path"])
    assert result.exit_code == Exit.USAGE
    assert result.stdout == ""
    assert "Error:" in result.stderr


def test_keyboard_interrupt_cancels_once_and_preserves_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class Scan:
        def cancel(self) -> None:
            events.append("cancelled")

    @click.command()
    @click.pass_context
    def stop(ctx: click.Context) -> None:
        set_active_scan(ctx, Scan())
        click.echo("partial output")
        raise KeyboardInterrupt

    monkeypatch.setitem(cli.commands, "stop", stop)
    result = CliRunner().invoke(cli, ["stop"])
    assert result.exit_code == Exit.INTERRUPTED
    assert result.stdout == "partial output\n"
    assert events == ["cancelled"]


def test_unit_flags_conflict() -> None:
    runner = CliRunner()
    conflict = runner.invoke(cli, ["--si", "--iec-labels", "config", "path"])
    assert conflict.exit_code == Exit.USAGE
    assert "cannot be combined" in conflict.stderr


def test_portable_flag_selects_and_saves_preferences(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install = tmp_path / "portable install"
    install.mkdir()
    launcher = install / "dafree.exe"
    launcher.touch()
    fallback = tmp_path / "fallback"
    monkeypatch.setattr("sys.argv", [str(launcher)])
    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(fallback))
    monkeypatch.delenv("DAFREE_PORTABLE", raising=False)
    runner = CliRunner()
    target = install.resolve() / "data" / "settings.json"

    result = runner.invoke(cli, ["--portable", "config", "path"])
    assert result.exit_code == Exit.OK
    assert Path(result.stdout.strip()) == target
    assert not target.parent.exists()

    result = runner.invoke(cli, ["--portable", "config", "set", "theme", "dark"])
    assert result.exit_code == Exit.OK
    assert target.is_file()
    assert runner.invoke(cli, ["--portable", "config", "get", "theme"]).stdout.strip() == '"dark"'
    assert Path(runner.invoke(cli, ["config", "path"]).stdout.strip()) == fallback / "settings.json"
    assert not fallback.exists()


def test_portable_fallback_warns_once_on_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install = tmp_path / "portable install"
    install.mkdir()
    launcher = install / "dafree.exe"
    launcher.touch()
    (install / "data").touch()
    fallback = tmp_path / "fallback"
    monkeypatch.setattr("sys.argv", [str(launcher)])
    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(fallback))
    result = CliRunner().invoke(cli, ["--locale", "en", "--portable", "config", "path"])

    assert result.exit_code == Exit.OK
    assert Path(result.stdout.strip()) == fallback / "settings.json"
    assert result.stderr.count("Using normal application folders for this session.") == 1
    assert not fallback.exists()
