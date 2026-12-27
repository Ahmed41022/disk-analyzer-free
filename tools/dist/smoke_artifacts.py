"""Exercise the frozen CLI and windowed GUI against an isolated filesystem fixture."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.dist.check_size import check_size
from tools.dist.selftest_bundle import isolated_environment, run_executable, selftest_gui

_LOCALES = (
    ("en_US", "en-US", "ltr", "Treemap"),
    ("de", "de", "ltr", "Baumkarte"),
    ("ar", "ar", "rtl", "خريطة المساحة"),
)
_ARABIC_FOLDER = "مجلد البيانات"


def project_version() -> str:
    """Read the version from the checked-out project metadata."""
    project = Path(__file__).resolve().parents[2] / "pyproject.toml"
    with project.open("rb") as stream:
        return str(tomllib.load(stream)["project"]["version"])


def check_arabic_pdf(path: Path) -> None:
    """Verify the frozen PDF renderer preserves logical Arabic text."""
    from pypdf import PdfReader  # noqa: PLC0415 -- release tooling uses the locked GUI extra.

    pages = PdfReader(path).pages
    text = "\n".join(page.extract_text(extraction_mode="layout") or "" for page in pages)
    if _ARABIC_FOLDER not in text:
        raise RuntimeError("CLI PDF report lost its Arabic text")


def run_cli_probe(
    command: list[str], *, env: dict[str, str], cwd: Path, expected_status: int = 0
) -> subprocess.CompletedProcess[bytes]:
    """Capture and validate UTF-8 human-oriented output on every platform."""
    result = subprocess.run(  # noqa: S603 -- caller supplies the verified CLI and owned paths.
        command, cwd=cwd, env=env, capture_output=True, timeout=120, check=False
    )
    if result.returncode != expected_status:
        raise RuntimeError(
            f"CLI probe exited {result.returncode}, expected {expected_status}: "
            f"{result.stderr[:500]!r}"
        )
    try:
        result.stdout.decode("utf-8")
        result.stderr.decode("utf-8")
    except UnicodeDecodeError as error:
        raise RuntimeError("CLI probe output is not UTF-8") from error
    return result


def check_cli_probes(cli: Path, target: Path, *, env: dict[str, str], cwd: Path) -> None:
    """Check help, error handling and forced progress without relying on a terminal."""
    probe_env = env.copy()
    probe_env.pop("FORCE_COLOR", None)
    probe_env.pop("CLICOLOR_FORCE", None)
    probe_env.update(NO_COLOR="1", COLUMNS="160", TERM="dumb")
    help_result = run_cli_probe([str(cli), "--help"], env=probe_env, cwd=cwd)
    if not all(marker in help_result.stdout for marker in (b"Usage:", b"Commands:", b"scan")):
        raise RuntimeError("CLI help output is incomplete")
    error = run_cli_probe(
        [str(cli), "--not-a-valid-option"], env=probe_env, cwd=cwd, expected_status=2
    )
    if b"No such option" not in error.stderr or b"--not-a-valid-option" not in error.stderr:
        raise RuntimeError("CLI invalid option did not produce the expected error")
    scan = run_cli_probe(
        [
            str(cli),
            "--locale",
            "en_US",
            "--format",
            "table",
            "--no-color",
            "--progress",
            "always",
            "scan",
            str(target),
            "--files",
        ],
        env=probe_env,
        cwd=cwd,
    )
    table = unicodedata.normalize("NFC", scan.stdout.decode("utf-8"))
    markers = ("Size", "Files", "Name", "flat.bin", unicodedata.normalize("NFC", target.name))
    if not all(marker in table for marker in markers):
        raise RuntimeError("CLI table output is incomplete")
    if not all(marker in scan.stderr for marker in (b"Scanning", b"files", b"directories")):
        raise RuntimeError("CLI forced progress output is incomplete")


def smoke_artifacts(cli: Path, gui: Path, *, expected_version: str) -> None:
    """Verify the CLI version, JSON scan, HTML treemap and actual GUI model."""
    cli, gui = cli.resolve(strict=True), gui.resolve(strict=True)
    with TemporaryDirectory(prefix="dafree-smoke-") as directory:
        root = Path(directory)
        env = isolated_environment(root)
        target = root / "分析-é"
        nested = target / "résumé"
        nested.mkdir(parents=True)
        first, second = b"first", b"nested\x00payload"
        (target / "flat.bin").write_bytes(first)
        (target / "empty.txt").write_bytes(b"")
        (nested / "deep.bin").write_bytes(second)
        check_cli_probes(cli, target, env=env, cwd=root)
        version = run_executable([str(cli), "--version"], env=env, cwd=root)
        if version.strip() != f"dafree, version {expected_version}":
            raise RuntimeError(f"Unexpected CLI version output: {version!r}")
        output = run_executable(
            [
                str(cli),
                "--format",
                "json",
                "--progress",
                "never",
                "scan",
                str(target),
                "--depth",
                "2",
                "--files",
            ],
            env=env,
            cwd=root,
        )
        report = json.loads(output)
        roots = report["roots"]
        size = len(first) + len(second)
        if (
            report["version"] != 1
            or report["meta"]["cancelled"]
            or report["meta"]["issues"] != 0
            or len(roots) != 1
            or roots[0]["size"] != size
            or roots[0]["files"] != 3  # noqa: PLR2004 -- fixed fixture count.
            or roots[0]["dirs"] != 1
        ):
            raise RuntimeError(f"Unexpected CLI scan result: {report!r}")
        children = {
            unicodedata.normalize("NFC", node["name"]): node for node in roots[0]["children"]
        }
        if set(children) != {"flat.bin", "empty.txt", "résumé"} or (
            children["résumé"]["children"][0]["name"] != "deep.bin"
            or children["résumé"]["children"][0]["size"] != len(second)
        ):
            raise RuntimeError(f"Unexpected CLI scan children: {children!r}")
        for locale, language, direction, title in _LOCALES:
            html = root / f"report-{locale}.html"
            run_executable(
                [
                    str(cli),
                    "--locale",
                    locale,
                    "--progress",
                    "never",
                    "export",
                    str(target),
                    "--to",
                    "html",
                    "-o",
                    str(html),
                ],
                env=env,
                cwd=root,
            )
            document = html.read_text(encoding="utf-8")
            heading = '<section aria-labelledby="treemap-heading">'
            section = document.partition(heading)[2].partition("</section>")[0]
            if (
                f'<html lang="{language}" dir="{direction}">' not in document
                or f'<h2 id="treemap-heading">{title}</h2>' not in section
                or "<svg " not in section
                or "<rect " not in section
            ):
                raise RuntimeError(f"CLI HTML report has an invalid {locale} treemap")
        arabic = root / "localized" / _ARABIC_FOLDER
        arabic.mkdir(parents=True)
        (arabic / "ملف.txt").write_text("Arabic fixture", encoding="utf-8")
        pdf = root / "report-ar.pdf"
        run_executable(
            [
                str(cli),
                "--locale",
                "ar",
                "--progress",
                "never",
                "export",
                str(arabic.parent),
                "--to",
                "pdf",
                "-o",
                str(pdf),
            ],
            env=env,
            cwd=root,
        )
        check_arabic_pdf(pdf)
        selftest_gui(gui, target, size, env=env, cwd=root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--gui", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, help="Also enforce the installed size budget")
    parser.add_argument("--expected-version", help="Defaults to the project version")
    args = parser.parse_args()
    if args.bundle:
        print(f"Installed bundle size: {check_size(args.bundle):,} bytes")
    smoke_artifacts(args.cli, args.gui, expected_version=args.expected_version or project_version())
    print("Frozen CLI and GUI smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
