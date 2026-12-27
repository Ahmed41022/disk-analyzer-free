"""Run the frozen GUI's isolated, machine-readable self-test."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory


def isolated_environment(root: Path) -> dict[str, str]:
    """Direct application and toolkit state to test-owned directories."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DAFREE_", "_PYI_", "PYINSTALLER_"))
        and key not in {"PYTHONPATH", "PYTHONHOME", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH"}
    }
    for name in ("home", "config", "data", "cache", "runtime", "tmp"):
        (root / name).mkdir(mode=0o700)
    environment.update(
        HOME=str(root / "home"),
        USERPROFILE=str(root / "home"),
        APPDATA=str(root / "config"),
        LOCALAPPDATA=str(root / "data"),
        XDG_CONFIG_HOME=str(root / "config"),
        XDG_DATA_HOME=str(root / "data"),
        XDG_CACHE_HOME=str(root / "cache"),
        XDG_RUNTIME_DIR=str(root / "runtime"),
        DAFREE_CONFIG_DIR=str(root / "settings"),
        TMP=str(root / "tmp"),
        TEMP=str(root / "tmp"),
        TMPDIR=str(root / "tmp"),
        QT_QPA_PLATFORM="offscreen",
        PYTHONNOUSERSITE="1",
    )
    return environment


def run_executable(command: list[str], *, env: dict[str, str], cwd: Path) -> str:
    """Run a fixed executable and return its stdout, reporting failures."""
    result = subprocess.run(  # noqa: S603 -- caller supplies verified executable and owned paths.
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"{Path(command[0]).name} exited {result.returncode}: {result.stderr or result.stdout}"
        )
    return result.stdout


def selftest_gui(gui: Path, target: Path, size: int, *, env: dict[str, str], cwd: Path) -> None:
    """Check the GUI's actual scan and first model row."""
    output = run_executable(
        [str(gui), "--self-test", str(target), "--expect-size", str(size)], env=env, cwd=cwd
    )
    result = json.loads(output)
    if isinstance(result.get("name"), str):
        result["name"] = unicodedata.normalize("NFC", result["name"])
    expected = {
        "ok": True,
        "name": unicodedata.normalize("NFC", target.name),
        "size": size,
        "expected_size": size,
        "error": None,
    }
    if result != expected:
        raise RuntimeError(f"Unexpected GUI self-test result: {result!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gui", type=Path, required=True)
    args = parser.parse_args()
    gui = args.gui.resolve(strict=True)
    with TemporaryDirectory(prefix="dafree-selftest-") as directory:
        root = Path(directory)
        env = isolated_environment(root)
        target = root / "分析-é"
        target.mkdir()
        payload = b"frozen self-test"
        (target / "payload.bin").write_bytes(payload)
        selftest_gui(gui, target, len(payload), env=env, cwd=root)
    print("Frozen GUI self-test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
