"""Build and exercise a wheel using only the produced source distribution."""

import os
import subprocess
import sys
import venv
from pathlib import Path

import pytest

from tools.dist.check_wheels import check_sdist

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.slow
@pytest.mark.timeout(1800)
def test_sdist_builds_from_scratch(tmp_path: Path) -> None:
    """Build from the supplied release sdist in a new environment, then run its wheel."""
    environment = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    env = os.environ.copy()
    for variable in list(env):
        if variable.startswith(("SKBUILD_", "FETCHCONTENT_", "CMAKE_")):
            env.pop(variable)
    for variable in (
        "PYTHONPATH",
        "PYTHONHOME",
        "PIP_TARGET",
        "PIP_PREFIX",
        "PIP_USER",
        "VIRTUAL_ENV",
    ):
        env.pop(variable, None)
    env["CMAKE_BUILD_PARALLEL_LEVEL"] = "2"
    env["SKBUILD_CMAKE_BUILD_TYPE"] = "Release"
    env["SKBUILD_CMAKE_ARGS"] = "-DDAFREE_BUILD_TESTS=OFF"
    env["PIP_NO_CACHE_DIR"] = "1"

    def run(*args: str) -> None:
        subprocess.run(  # noqa: S603 -- fixed venv interpreter and test-owned paths
            [str(python), "-I", "-m", *args], cwd=tmp_path, env=env, check=True
        )

    if supplied := os.environ.get("DAFREE_TEST_SDIST"):
        sdist = Path(supplied).resolve(strict=True)
    else:
        run("pip", "install", "build==1.6.1")
        source_dir = tmp_path / "sdist"
        run("build", "--sdist", "--outdir", str(source_dir), str(ROOT))
        (sdist,) = source_dir.glob("*.tar.gz")
    check_sdist(sdist)

    wheels_dir = tmp_path / "wheels"
    run("pip", "wheel", "--no-cache-dir", "--no-deps", "--wheel-dir", str(wheels_dir), str(sdist))
    (wheel,) = wheels_dir.glob("*.whl")
    run("pip", "install", str(wheel))
    subprocess.run(  # noqa: S603 -- fixed smoke script and test-owned interpreter
        [str(python), "-I", str(ROOT / "tools" / "wheel_smoke.py")],
        cwd=tmp_path,
        env=env,
        check=True,
    )
