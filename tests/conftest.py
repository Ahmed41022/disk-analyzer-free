"""Shared pytest configuration."""

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ["QT_QPA_PLATFORM"] == "offscreen":
    # The offscreen plugin does not use the Windows platform plugin's font discovery.
    # Read existing OS fonts rather than timing/rendering with missing-font boxes.
    os.environ.setdefault(
        "QT_QPA_FONTDIR", str(Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "Fonts")
    )


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Register project markers and the optional nightly Hypothesis profile."""
    if config.getoption("--hypothesis-profile", default=None) == "nightly":
        # Frozen-bundle jobs use pytest without Hypothesis.
        from hypothesis import settings  # noqa: PLC0415

        max_examples = int(os.environ.get("DAFREE_NIGHTLY_EXAMPLES", "10000"))
        seeded = config.getoption("--hypothesis-seed", default=None) is not None
        settings.register_profile(
            "nightly",
            parent=settings.get_profile("ci"),
            max_examples=max_examples,
            # Hypothesis checks derandomize before the CLI seed.
            derandomize=not seeded,
        )

    markers = (
        "gui: requires the Qt GUI dependencies",
        "slow: long-running tests",
        "main_only: wide/performance category included in the restored full CI tier",
        "windows_only: Windows-specific behavior",
        "needs_mounts: requires mount privileges",
        "needs_scheduler: requires OS scheduler integration",
        "needs_smb: requires an SMB share",
    )
    configured = {line.split(":", maxsplit=1)[0] for line in config.getini("markers")}
    for marker in markers:
        if marker.split(":", maxsplit=1)[0] not in configured:
            config.addinivalue_line("markers", marker)
