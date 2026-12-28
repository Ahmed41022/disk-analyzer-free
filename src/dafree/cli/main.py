"""Command line entry point for Disk Analyzer Free."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

import click
from click.core import ParameterSource

from dafree.cli.exit_codes import Exit
from dafree.cli.progress import interrupt

if TYPE_CHECKING:
    from dafree import api
    from dafree.cli.output import OutputFormat

# Commands load on first use; importing all of them made every start several times slower.
_COMMANDS = (
    "age",
    "completion",
    "config",
    "delete",
    "diff",
    "dupes",
    "empty",
    "export",
    "find",
    "mv",
    "scan",
    "schedule",
    "snapshot",
    "top",
    "types",
)


@dataclass(frozen=True)
class CliState:
    """Resolved global options shared by commands in one invocation."""

    format: OutputFormat
    units: api.UnitMode
    unit_style: api.UnitStyle
    color: bool
    locale: str
    verbosity: int
    progress: Literal["auto", "always", "never"]
    threads: int
    config: Path | None
    portable: bool


_UNITS = {
    "auto": "AUTO",
    "b": "BYTES",
    "kb": "KILO",
    "mb": "MEGA",
    "gb": "GIGA",
    "tb": "TERA",
}


def _config_defaults(ctx: click.Context, param: click.Parameter, path: Path | None) -> Path | None:
    if path is None or ctx.resilient_parsing:
        return path
    try:
        with path.open("rb") as stream:
            values = tomllib.load(stream)
    except (OSError, ValueError) as error:
        raise click.BadParameter(str(error), ctx=ctx, param=param) from error
    options = {
        flag.removeprefix("--"): option.name
        for option in ctx.command.params
        if isinstance(option, click.Option) and not option.is_eager
        for flag in option.opts
        if flag.startswith("--") and option.name is not None
    }
    if unknown := values.keys() - options.keys():
        keys = ", ".join(sorted(unknown))
        raise click.BadParameter(f"unknown global option(s): {keys}", ctx=ctx, param=param)
    ctx.default_map = dict(ctx.default_map or {}) | {
        options[key]: value for key, value in values.items()
    }
    return path


def _print_version(ctx: click.Context, param: click.Parameter, value: bool) -> None:
    """Read the version that the build recorded, without loading the native module."""
    if not value or ctx.resilient_parsing:
        return
    try:
        version = import_module("dafree._version").VERSION
    except ModuleNotFoundError:
        # A source tree that was not installed has only the native module's version.
        version = import_module("dafree.api").__version__
    click.echo(f"dafree, version {version}")
    ctx.exit()


class _CliGroup(click.Group):
    def list_commands(self, ctx: click.Context) -> list[str]:
        """List every command without importing its module."""
        return sorted({*super().list_commands(ctx), *_COMMANDS})

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        """Import a command's module when it is first requested."""
        command = super().get_command(ctx, cmd_name)
        if command is None and cmd_name in _COMMANDS:
            module = import_module(f"dafree.cli.commands.{cmd_name}")
            command = cast(click.Command, getattr(module, f"{cmd_name}_command"))
            self.add_command(command)
        return command

    def invoke(self, ctx: click.Context) -> object:
        from dafree.api import DafreeError  # noqa: PLC0415 -- --version needs no native module.

        try:
            return super().invoke(ctx)
        except DafreeError as error:
            raise click.ClickException(str(error)) from error
        except KeyboardInterrupt:
            interrupt(ctx)
            ctx.exit(Exit.INTERRUPTED)


@click.group(cls=_CliGroup)
@click.option(
    "--version",
    is_flag=True,
    is_eager=True,
    expose_value=False,
    callback=_print_version,
    help="Show the version and exit.",
)
@click.option("--format", "format_", type=click.Choice(["table", "json", "ndjson", "csv"]))
@click.option("--units", type=click.Choice(list(_UNITS)), default="auto", show_default=True)
@click.option("--si", is_flag=True, help="Use decimal SI units.")
@click.option("--iec-labels", is_flag=True, help="Use IEC binary unit labels.")
@click.option("--no-color", is_flag=True, help="Disable colored output.")
@click.option("--locale", metavar="TAG", help="Select an output locale.")
@click.option("-q", "--quiet", count=True, help="Decrease verbosity.")
@click.option("-v", "--verbose", count=True, help="Increase verbosity.")
@click.option(
    "--progress", type=click.Choice(["auto", "always", "never"]), default="auto", show_default=True
)
@click.option("--threads", type=click.IntRange(0), default=0, help="Worker count, or 0 for auto.")
@click.option(
    "--config",
    type=click.Path(dir_okay=False, path_type=Path),
    is_eager=True,
    callback=_config_defaults,
    help="Read global defaults from a TOML file.",
)
@click.option("--portable", is_flag=True, help="Request portable mode.")
@click.pass_context
def cli(  # noqa: PLR0913 -- Click supplies each declared global option by name.
    ctx: click.Context,
    *,
    format_: OutputFormat | None,
    units: str,
    si: bool,
    iec_labels: bool,
    no_color: bool,
    locale: str | None,
    quiet: int,
    verbose: int,
    progress: Literal["auto", "always", "never"],
    threads: int,
    config: Path | None,
    portable: bool,
) -> None:
    """Inspect disk usage from the command line or desktop interface."""
    # --help and --version finish before this function, so they skip these imports.
    from dafree import api, i18n  # noqa: PLC0415
    from dafree.cli.output import output_format, use_color  # noqa: PLC0415
    from dafree.paths import detect, using_paths  # noqa: PLC0415

    if si and iec_labels:
        explicit_si = ctx.get_parameter_source("si") == ParameterSource.COMMANDLINE
        explicit_iec = ctx.get_parameter_source("iec_labels") == ParameterSource.COMMANDLINE
        if explicit_si == explicit_iec:
            raise click.UsageError("--si and --iec-labels cannot be combined.")
        si, iec_labels = explicit_si, explicit_iec
    selected_locale = i18n.setup(locale)
    if ctx.invoked_subcommand != "gui":
        paths = detect(
            cli_flag=portable, warn=lambda message: click.echo(i18n._(message), err=True)
        )
        ctx.with_resource(using_paths(paths))
    resolved_format = output_format(format_)
    color = use_color(resolved_format, no_color)
    system = (
        api.UnitSystem.SI
        if si
        else api.UnitSystem.IEC
        if iec_labels
        else api.UnitSystem.TRADITIONAL
    )
    ctx.color = color
    ctx.obj = CliState(
        resolved_format,
        api.UnitMode[_UNITS[units]],
        api.UnitStyle(system),
        color,
        selected_locale,
        verbose - quiet,
        progress,
        threads,
        config,
        portable,
    )


@cli.command("gui")
@click.pass_context
def gui_command(ctx: click.Context) -> None:
    """Launch the desktop interface."""
    try:
        # Keep the optional Qt dependency out of CLI startup unless requested.
        from dafree.gui.app import main as gui_main  # noqa: PLC0415

        state: CliState = ctx.obj
        exit_code = gui_main([], portable=state.portable)
    except ImportError as error:
        raise click.UsageError(
            'GUI dependencies are not installed. Install "disk-analyzer-free[gui]".'
        ) from error

    ctx.exit(exit_code)


def main(argv: list[str] | None = None) -> int:
    """Run the command and preserve exit 130 even if interrupted during parsing."""
    try:
        return int(cli.main(args=argv, standalone_mode=False) or Exit.OK)
    except click.ClickException as error:
        error.show()
        return error.exit_code
    except click.Abort as error:
        if isinstance(error.__cause__, KeyboardInterrupt):
            interrupt()
            return Exit.INTERRUPTED
        click.echo("Aborted!", err=True)
        return Exit.RUNTIME
