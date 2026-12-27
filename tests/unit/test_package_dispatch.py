"""Exercise dispatcher behavior for macOS with or without signing."""

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.dist import package, package_macos


@pytest.mark.parametrize("sign", [False, True])
def test_macos_dispatch_passes_signing_only_on_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, sign: bool
) -> None:
    frozen = tmp_path / "frozen"
    app = frozen / "DiskAnalyzerFree.app"
    app.mkdir(parents=True)
    out = tmp_path / "release"
    label = "macos-arm64"
    names = package.artifact_names(label, "0.1.0")
    keychain = tmp_path / "isolated.keychain"
    entered = []

    @contextmanager
    def credentials():
        entered.append("open")
        yield SimpleNamespace(identity="test identity", profile="test profile", keychain=keychain)
        entered.append("close")

    def build(received: Path, output: Path, **kwargs: object) -> None:
        assert received == app
        expected: dict[str, object] = {"arch": "arm64", "version": "0.1.0"}
        if sign:
            expected.update(
                codesign_identity="test identity", notary_profile="test profile", keychain=keychain
            )
        assert kwargs == expected
        for name in names:
            (output / name).write_bytes(name.encode("ascii"))

    monkeypatch.setattr(package_macos, "signing_credentials", credentials)
    monkeypatch.setattr(package_macos, "package_macos", build)
    args = SimpleNamespace(label=label, version="0.1.0", frozen=frozen, out=out, sign=sign)

    assert package._package(args) == names
    assert entered == (["open", "close"] if sign else [])
    assert {file.name for file in out.iterdir()} == set(names)
