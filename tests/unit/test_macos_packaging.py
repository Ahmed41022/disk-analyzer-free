"""Exercise macOS packaging and credential cleanup without system tools or secrets."""

# ruff: noqa: PLR2004 -- fixed command counts and argument positions.

import base64
import json
import shutil
from pathlib import Path

import pytest

from tools.dist import package_macos as macos


@pytest.fixture
def app_bundle(tmp_path: Path) -> Path:
    """Create a minimal test-owned app with a Mach-O executable."""
    bundle = tmp_path / "DiskAnalyzerFree.app"
    executables = bundle / "Contents/MacOS"
    executables.mkdir(parents=True)
    (executables / "DiskAnalyzerFree").write_bytes(b"\xcf\xfa\xed\xfeexample")
    (executables / "dafree").write_bytes(b"\xcf\xfa\xed\xfecli")
    return bundle


def test_unsigned_macos_packages_preserve_input(
    app_bundle: Path, tmp_path: Path, monkeypatch
) -> None:
    calls = []

    def run(args: list[str], *, sensitive: bool = False) -> str:
        calls.append(args)
        assert not sensitive
        if args[0] == "/usr/bin/ditto" and args[1] != "-c":
            shutil.copytree(args[1], args[2], symlinks=True)
        elif args[0] == "/usr/bin/ditto":
            Path(args[-1]).write_bytes(b"archive")
        elif args[0] == "/usr/bin/hdiutil":
            Path(args[-1]).write_bytes(b"disk image")
        else:
            pytest.fail(f"Unexpected command {args[0]}")
        return ""

    monkeypatch.setattr(macos, "_run", run)
    output = tmp_path / "out"
    dmg, archive = macos.package_macos(app_bundle, output, version="1.2.3", arch="arm64")
    assert dmg.name == "DiskAnalyzerFree-1.2.3-macos-arm64.dmg"
    assert archive.name == "DiskAnalyzerFree-1.2.3-macos-arm64.app.zip"
    assert dmg.read_bytes() == b"disk image"
    assert archive.read_bytes() == b"archive"
    assert len(calls) == 3
    assert (app_bundle / "Contents/MacOS/dafree").is_file()
    with pytest.raises(FileExistsError):
        macos.package_macos(app_bundle, output, version="1.2.3", arch="arm64")


def test_signed_macos_packages_are_verified_and_notarized(
    app_bundle: Path, tmp_path: Path, monkeypatch
) -> None:
    calls = []

    def run(args: list[str], *, sensitive: bool = False) -> str:
        calls.append(args)
        assert not sensitive
        if args[0] == "/usr/bin/ditto" and args[1] != "-c":
            shutil.copytree(args[1], args[2], symlinks=True)
        elif args[0] == "/usr/bin/ditto":
            Path(args[-1]).write_bytes(b"archive")
        elif args[0] == "/usr/bin/hdiutil":
            Path(args[-1]).write_bytes(b"disk image")
        elif args[0] == "/usr/bin/xcrun" and "submit" in args:
            return json.dumps({"status": "Accepted"})
        return ""

    monkeypatch.setattr(macos, "_run", run)
    macos.package_macos(
        app_bundle,
        tmp_path / "out",
        version="1.2.3",
        arch="x86_64",
        codesign_identity="Developer ID",
        notary_profile="test-profile",
        keychain=tmp_path / "keychain",
    )
    signs = [args for args in calls if args[0] == "/usr/bin/codesign"]
    assert len(signs) == 6
    assert all("--options" in args and "runtime" in args for args in signs[:3])
    assert "--deep" in signs[2] and "--entitlements" in signs[2]
    assert signs[3][1:4] == ["--verify", "--deep", "--strict"]
    assert signs[5][1:3] == ["--verify", "--strict"]
    assert len([args for args in calls if "submit" in args]) == 2
    assert len([args for args in calls if "staple" in args]) == 2
    assert len([args for args in calls if "validate" in args]) == 2


def test_notary_rejection_leaves_no_release_files(
    app_bundle: Path, tmp_path: Path, monkeypatch
) -> None:
    def run(args: list[str], *, sensitive: bool = False) -> str:
        if args[0] == "/usr/bin/ditto" and args[1] != "-c":
            shutil.copytree(args[1], args[2], symlinks=True)
        elif args[0] == "/usr/bin/ditto":
            Path(args[-1]).write_bytes(b"archive")
        elif "submit" in args:
            return json.dumps({"status": "Invalid"})
        return ""

    monkeypatch.setattr(macos, "_run", run)
    output = tmp_path / "out"
    with pytest.raises(RuntimeError, match="not accepted"):
        macos.package_macos(
            app_bundle,
            output,
            version="1.2.3",
            arch="arm64",
            codesign_identity="Developer ID",
            notary_profile="test-profile",
        )
    assert list(output.iterdir()) == []
    with pytest.raises(ValueError, match="requires a signing identity"):
        macos.package_macos(
            app_bundle, output, version="1.2.3", arch="arm64", notary_profile="test"
        )


def test_busy_disk_image_is_retried_without_partial_output(tmp_path: Path, monkeypatch) -> None:
    output = tmp_path / "image.dmg"
    attempts, delays = [], []

    def run(args: list[str]) -> str:
        assert not output.exists()
        attempts.append(args)
        output.write_bytes(b"partial")
        if len(attempts) < 3:
            raise RuntimeError("/usr/bin/hdiutil failed: hdiutil: create failed - Resource busy")
        output.write_bytes(b"disk image")
        return ""

    monkeypatch.setattr(macos, "_run", run)
    monkeypatch.setattr(macos, "sleep", delays.append)
    macos._create_dmg(tmp_path, output)
    assert output.read_bytes() == b"disk image"
    assert len(attempts) == 3
    assert delays == [5, 10]


@pytest.mark.parametrize(
    ("message", "expected"), [("Resource busy", macos._DMG_ATTEMPTS), ("No space left", 1)]
)
def test_disk_image_failure_is_reported(
    tmp_path: Path, monkeypatch, message: str, expected: int
) -> None:
    attempts = []

    def run(args: list[str]) -> str:
        attempts.append(args)
        raise RuntimeError(f"/usr/bin/hdiutil failed: hdiutil: create failed - {message}")

    monkeypatch.setattr(macos, "_run", run)
    monkeypatch.setattr(macos, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError, match=message):
        macos._create_dmg(tmp_path, tmp_path / "image.dmg")
    assert len(attempts) == expected


@pytest.mark.parametrize("fail_import", [False, True])
def test_signing_credentials_restore_keychain(
    monkeypatch, tmp_path: Path, fail_import: bool
) -> None:
    values = {
        "APPLE_CERTIFICATE": base64.b64encode(b"test certificate").decode(),
        "APPLE_CERTIFICATE_PASSWORD": "test certificate password",
        "APPLE_SIGNING_IDENTITY": "test identity",
        "APPLE_ID": "test@example.invalid",
        "APPLE_PASSWORD": "test password",
        "APPLE_TEAM_ID": "test team",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    calls = []

    def run(args: list[str], *, sensitive: bool = False) -> str:
        assert sensitive
        calls.append(args)
        if args[1:4] == ["list-keychains", "-d", "user"]:
            return '"/test/login.keychain-db"\n'
        if fail_import and args[1] == "import":
            raise RuntimeError("import failed")
        return ""

    monkeypatch.setattr(macos, "_run", run)
    if fail_import:
        with pytest.raises(RuntimeError, match="import failed"), macos.signing_credentials():
            pytest.fail("Credentials should not be yielded")
    else:
        with macos.signing_credentials() as credentials:
            assert credentials.identity == values["APPLE_SIGNING_IDENTITY"]
            assert credentials.keychain.is_absolute()
            assert credentials.keychain.parent.exists()
    assert calls[-2][1] == "delete-keychain"
    assert calls[-1][1:] == ["list-keychains", "-d", "user", "-s", "/test/login.keychain-db"]
    assert not Path(calls[-2][-1]).parent.exists()


def test_signing_credentials_require_complete_valid_inputs(monkeypatch) -> None:
    for name in macos._SIGNING_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError, match="Missing signing variables"), macos.signing_credentials():
        pytest.fail("Missing credentials should not be yielded")
    for name in macos._SIGNING_VARIABLES:
        monkeypatch.setenv(name, "not base64!")
    with pytest.raises(ValueError, match="not valid base64"), macos.signing_credentials():
        pytest.fail("Invalid credentials should not be yielded")
