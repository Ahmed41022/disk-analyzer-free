"""The release tool changes the version and changelog together or not at all."""

from datetime import date

import pytest

from tools.bump import bump_changelog, bump_project

PROJECT = '[project]\nname = "x"\nversion = "0.9.0"\nrequires-python = ">=3.12"\n'
CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- A thing.\n"
DAY = date(2027, 1, 2)


def test_bump_updates_version_and_dates_the_entries() -> None:
    assert 'version = "1.0.0"' in bump_project(PROJECT, "1.0.0")
    result = bump_changelog(CHANGELOG, "1.0.0", DAY)
    assert result == (
        "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2027-01-02\n\n### Added\n\n- A thing.\n"
    )
    # A second release keeps the first one unchanged below it.
    later = result.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n\n- Another.\n", 1)
    second = bump_changelog(later, "1.0.1", DAY)
    assert second.index("## [Unreleased]") < second.index("## [1.0.1]") < second.index("## [1.0.0]")


@pytest.mark.parametrize("version", ["0.9.0", "0.8.9", "1.0", "v1.0.0", "1.0.0rc1", "01.0.0"])
def test_bump_rejects_old_and_malformed_versions(version: str) -> None:
    with pytest.raises(ValueError, match=r"newer|expected a version"):
        bump_project(PROJECT, version)


def test_bump_rejects_empty_or_repeated_releases() -> None:
    released = bump_changelog(CHANGELOG, "1.0.0", DAY)
    with pytest.raises(ValueError, match="no entries"):
        bump_changelog(released, "1.0.1", DAY)
    with pytest.raises(ValueError, match="already contains"):
        bump_changelog(released, "1.0.0", DAY)
