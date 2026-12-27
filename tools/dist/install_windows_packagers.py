"""Install checksum-verified Windows packaging tools into the release job's temp folder."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from xml.sax.saxutils import quoteattr

from tools.dist.packaging_tools import fetch


def install(destination: Path) -> tuple[Path, Path]:
    """Use only the pinned WiX NuGet package and Inno compiler release asset."""
    destination = destination.resolve()
    fetch(
        destination,
        "https://api.nuget.org/v3-flatcontainer/wix/5.0.2/wix.5.0.2.nupkg",
        "f30ef0c74e2a986126539c5780be93ac24e8136eaf723b1937b26272703ae173",
    )
    config = destination / "NuGet.Config"
    config.write_text(
        "<configuration><packageSources><clear />"
        f'<add key="pinned" value={quoteattr(str(destination))} />'
        "</packageSources></configuration>",
        encoding="utf-8",
    )
    wix = destination / "wix"
    dotnet = shutil.which("dotnet")
    if dotnet is None:
        raise FileNotFoundError("dotnet is required to install the WiX tool")
    subprocess.run(  # noqa: S603 -- framework tool against a verified local feed.
        [
            dotnet,
            "tool",
            "install",
            "wix",
            "--version",
            "5.0.2",
            "--tool-path",
            wix,
            "--configfile",
            config,
        ],
        check=True,
    )
    setup = fetch(
        destination,
        "https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe",
        "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c",
    )
    inno = destination / "inno"
    subprocess.run(  # noqa: S603 -- installed from a digest-verified official asset.
        [
            setup,
            "/PORTABLE=1",
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/CURRENTUSER",
            f"/DIR={inno}",
        ],
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=True,
    )
    outputs = wix / "wix.exe", inno / "ISCC.exe"
    if not all(tool.is_file() for tool in outputs):
        raise FileNotFoundError("WiX or Inno Setup did not install the expected executable")
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    wix, iscc = install(args.destination)
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as output:
        print(f"DAFREE_WIX={wix}", file=output)
        print(f"DAFREE_ISCC={iscc}", file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
