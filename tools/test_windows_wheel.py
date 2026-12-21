"""Test a built Windows wheel using the runner's native CPython installation."""

import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path
from tempfile import TemporaryDirectory


def main(wheelhouse: Path) -> None:
    """Install one wheel in a fresh virtual environment and run the headless suite."""
    wheels = sorted(wheelhouse.resolve(strict=True).glob("*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected one wheel in {wheelhouse}, found {len(wheels)}")
    wheel = wheels[0]
    smoke = Path(__file__).resolve().with_name("wheel_smoke.py")

    # The restricted-token tests launch the installed dafree.exe. Use the
    # runner's shared temp directory and setup-python interpreter so that the
    # launcher and its base interpreter are accessible to that token.
    with TemporaryDirectory(prefix="dafree-wheel-", dir=os.environ.get("RUNNER_TEMP")) as directory:
        root = Path(directory)
        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = environment / "Scripts"
        python = str(scripts / "python.exe")
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        env["PATH"] = os.pathsep.join((str(scripts), env.get("PATH", os.defpath)))
        subprocess.run(  # noqa: S603 -- Fresh interpreter and the selected local wheel.
            [python, "-I", "-m", "pip", "--isolated", "install", f"{wheel}[dev]"],
            cwd=root,
            env=env,
            check=True,
        )
        subprocess.run(  # noqa: S603 -- Fresh interpreter and the checked-in smoke script.
            [python, "-I", str(smoke), "--pytest"],
            cwd=root,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This test harness requires Windows")
    main(args.wheelhouse)
