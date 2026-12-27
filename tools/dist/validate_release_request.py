"""Validate a GitHub Actions request to build Python release artifacts."""

import os
import tomllib
from pathlib import Path


def publish_eligible(event: str, ref: str, dry_run: str, version: str) -> bool:
    """Allow manual dry runs and mark matching tag pushes eligible for publishing."""
    if event == "workflow_dispatch":
        if dry_run != "true":
            raise ValueError("Manual runs must use dry_run=true.")
        return False

    tag = f"v{version}"
    if event != "push" or ref != f"refs/tags/{tag}":
        raise ValueError(f"Expected a push of release tag {tag}.")
    return True


def main() -> None:
    """Write the validated eligibility flag for the release workflow."""
    with Path("pyproject.toml").open("rb") as project:
        version = tomllib.load(project)["project"]["version"]
    try:
        eligible = publish_eligible(
            os.environ["GITHUB_EVENT_NAME"],
            os.environ["GITHUB_REF"],
            os.environ.get("DRY_RUN", ""),
            version,
        )
    except ValueError as error:
        raise SystemExit(str(error)) from error

    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"publish_eligible={str(eligible).lower()}", file=output)
        print(f"version={version}", file=output)


if __name__ == "__main__":
    main()
