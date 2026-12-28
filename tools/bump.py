"""Set the project version and date its changelog section."""

import argparse
import re
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
_PROJECT_VERSION = re.compile(r'(?m)^version = "([^"]+)"$')
_UNRELEASED = "## [Unreleased]\n"


def _parts(version: str) -> tuple[int, ...]:
    match = _VERSION.fullmatch(version)
    if match is None:
        raise ValueError(f"expected a version such as 1.0.0, got {version!r}")
    return tuple(map(int, match.groups()))


def bump_project(text: str, version: str) -> str:
    """Replace the single version source and refuse to go backwards."""
    found = _PROJECT_VERSION.findall(text)
    if len(found) != 1:
        raise ValueError("pyproject.toml must contain exactly one project version")
    if _parts(version) <= _parts(found[0]):
        raise ValueError(f"{version} is not newer than {found[0]}")
    return _PROJECT_VERSION.sub(f'version = "{version}"', text)


def bump_changelog(text: str, version: str, released: date) -> str:
    """Turn the collected entries into a dated section and start an empty one."""
    if text.count(_UNRELEASED) != 1:
        raise ValueError("CHANGELOG.md must contain exactly one Unreleased section")
    if f"## [{version}]" in text:
        raise ValueError(f"CHANGELOG.md already contains {version}")
    before, after = text.split(_UNRELEASED)
    entries = after.split("\n## [", 1)[0]
    if not re.search(r"(?m)^- ", entries):
        raise ValueError("the Unreleased section has no entries")
    return f"{before}{_UNRELEASED}\n## [{version}] - {released.isoformat()}\n{after}"


def main() -> int:
    """Update both files only when both can be updated."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=datetime.now(UTC).date(),
        help="Release date as YYYY-MM-DD. The default is today in UTC.",
    )
    args = parser.parse_args()
    project, changelog = ROOT / "pyproject.toml", ROOT / "CHANGELOG.md"
    try:
        new_project = bump_project(project.read_text(encoding="utf-8"), args.version)
        new_changelog = bump_changelog(
            changelog.read_text(encoding="utf-8"), args.version, args.date
        )
    except ValueError as error:
        parser.error(str(error))
    project.write_text(new_project, encoding="utf-8", newline="\n")
    changelog.write_text(new_changelog, encoding="utf-8", newline="\n")
    print(f"Version {args.version}, {args.date.isoformat()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
