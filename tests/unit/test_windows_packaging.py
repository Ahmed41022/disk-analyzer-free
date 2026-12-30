"""Exercise the installer compiler contracts with synthetic payloads."""

import struct
from pathlib import Path

import pytest

from tools.dist import make_inno, make_msi, sign_windows
from tools.dist.windows_bundle import windows_payload


def _write_pe(path: Path, machine: int) -> None:
    header = bytearray(70)
    header[:2] = b"MZ"
    struct.pack_into("<I4sH", header, 60, 64, b"PE\0\0", machine)
    path.write_bytes(header)


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    root = tmp_path / "shared runtime"
    root.mkdir()
    for name in ("DiskAnalyzerFree.exe", "dafree.exe"):
        _write_pe(root / name, 0x8664)
    return root


def test_installers_publish_only_compiler_success(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DAFREE_SIGN_PFX_PASSWORD", "fixture secret")
    output = tmp_path / "dist"

    def run(argv: list[str], **kwargs: object) -> None:
        assert "DAFREE_SIGN_PFX_PASSWORD" not in kwargs["env"]
        if argv[0] == "wix":
            assert argv[argv.index("-arch") + 1] == "x64"
            assert "Version=1.2.3" in argv
            staged = Path(argv[argv.index("-o") + 1])
        else:
            assert argv[0] == "iscc"
            assert "/DArchitecture=x64compatible" in argv
            assert "/DVersion=1.2.3rc1" in argv
            folder = Path(next(arg[2:] for arg in argv if arg.startswith("/O")))
            name = next(arg[2:] for arg in argv if arg.startswith("/F"))
            staged = folder / f"{name}.exe"
        staged.write_bytes(b"compiled installer")

    monkeypatch.setattr(make_msi.subprocess, "run", run)
    for pack, suffix in ((make_msi.make_msi, ".msi"), (make_inno.make_inno, ".exe")):
        with pytest.raises(ValueError, match="outside the frozen bundle"):
            pack(bundle, bundle / f"setup{suffix}", version="1.2.3rc1", arch="x64")
        installer = pack(bundle, output / f"setup{suffix}", version="1.2.3rc1", arch="x64")
        assert installer.read_bytes() == b"compiled installer"
        with pytest.raises(FileExistsError):
            pack(bundle, installer, version="1.2.3rc1", arch="x64")
    assert sorted(path.name for path in output.iterdir()) == ["setup.exe", "setup.msi"]


def test_windows_installers_use_separate_locations() -> None:
    packaging = Path(__file__).resolve().parents[2] / "packaging/windows"
    setup = (packaging / "inno/setup.iss").read_text(encoding="utf-8")
    product = (packaging / "wix/Product.wxs").read_text(encoding="utf-8")
    assert 'Id="INSTALLFOLDER" Name="Disk Analyzer Free"' in product
    assert "DefaultDirName={localappdata}\\Programs\\DiskAnalyzerFree\n" in setup
    assert 'Id="AppProgramsFolder" Name="Disk Analyzer Free"' in product
    assert 'Name: "{userprograms}\\Disk Analyzer Free"' in setup


def test_setup_offers_to_launch_the_app_only_when_someone_is_watching() -> None:
    """An unattended installation must not open a window."""
    path = Path(__file__).resolve().parents[2] / "packaging/windows/inno/setup.iss"
    section = path.read_text(encoding="utf-8").split("[Run]\n", 1)[1].split("\n[", 1)[0]
    assert 'Filename: "{app}\\DiskAnalyzerFree.exe"' in section
    flags = section.split("Flags:", 1)[1].split()
    assert {"nowait", "postinstall", "skipifsilent"} <= set(flags)


def test_windows_payload_rejects_wrong_arch_and_portable_state(bundle: Path) -> None:
    with pytest.raises(ValueError, match="native arm64"):
        windows_payload(bundle, "arm64")
    (bundle / "portable.txt").touch()
    with pytest.raises(ValueError, match="fresh bundle"):
        windows_payload(bundle, "x64")


def test_requested_signing_requires_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DAFREE_SIGN_PFX_FILE", raising=False)
    with pytest.raises(ValueError, match="required"):
        sign_windows.sign_windows(())
