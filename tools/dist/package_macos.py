"""Package a macOS app with optional Developer ID signing and notarization."""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import shlex
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

_ENTITLEMENTS = Path(__file__).resolve().parents[2] / "packaging/macos/entitlements.plist"
_MACHO_MAGIC = {
    b"\xfe\xed\xfa\xce",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
    b"\xca\xfe\xba\xbf",
    b"\xbf\xba\xfe\xca",
}
_SIGNING_VARIABLES = (
    "APPLE_CERTIFICATE",
    "APPLE_CERTIFICATE_PASSWORD",
    "APPLE_SIGNING_IDENTITY",
    "APPLE_ID",
    "APPLE_PASSWORD",
    "APPLE_TEAM_ID",
)
_DMG_ATTEMPTS = 5
_DMG_RETRY_SECONDS = 5


def _run(arguments: list[str], *, sensitive: bool = False) -> str:
    """Run a fixed packaging command and retain its diagnostic on failure."""
    try:
        environment = {
            key: value for key, value in os.environ.items() if key not in _SIGNING_VARIABLES
        }
        result = subprocess.run(  # noqa: S603 -- fixed tools and explicit argument lists.
            arguments, check=True, capture_output=True, text=True, env=environment
        )
    except subprocess.CalledProcessError as error:
        if sensitive:
            raise RuntimeError(f"{arguments[0]} failed during credential setup") from None
        raise RuntimeError(f"{arguments[0]} failed: {error.stderr}") from error
    return result.stdout


@dataclass(frozen=True)
class SigningCredentials:
    """References to the temporary signing keychain and its notarization profile."""

    identity: str
    profile: str
    keychain: Path


@contextmanager
def signing_credentials() -> Iterator[SigningCredentials]:
    """Import release credentials into an ephemeral keychain and remove it on exit."""
    missing = [name for name in _SIGNING_VARIABLES if not os.environ.get(name)]
    if missing:
        raise ValueError(f"Missing signing variables: {', '.join(missing)}")
    try:
        certificate = base64.b64decode(
            "".join(os.environ["APPLE_CERTIFICATE"].split()), validate=True
        )
    except ValueError:
        raise ValueError("APPLE_CERTIFICATE is not valid base64") from None
    password = secrets.token_urlsafe(32)
    original = shlex.split(
        _run(["/usr/bin/security", "list-keychains", "-d", "user"], sensitive=True)
    )
    if not original:
        raise RuntimeError("Cannot preserve the current keychain search list")
    with TemporaryDirectory(prefix="dafree-signing-") as directory:
        root = Path(directory)
        cert, keychain = root / "certificate.p12", root / "build.keychain-db"
        cert.write_bytes(certificate)
        cert.chmod(0o600)
        created = False
        try:
            _run(
                ["/usr/bin/security", "create-keychain", "-p", password, str(keychain)],
                sensitive=True,
            )
            created = True
            _run(
                ["/usr/bin/security", "set-keychain-settings", "-lut", "21600", str(keychain)],
                sensitive=True,
            )
            _run(
                ["/usr/bin/security", "unlock-keychain", "-p", password, str(keychain)],
                sensitive=True,
            )
            _run(
                [
                    "/usr/bin/security",
                    "import",
                    str(cert),
                    "-k",
                    str(keychain),
                    "-P",
                    os.environ["APPLE_CERTIFICATE_PASSWORD"],
                    "-T",
                    "/usr/bin/codesign",
                ],
                sensitive=True,
            )
            _run(
                [
                    "/usr/bin/security",
                    "set-key-partition-list",
                    "-S",
                    "apple-tool:,apple:,codesign:",
                    "-s",
                    "-k",
                    password,
                    str(keychain),
                ],
                sensitive=True,
            )
            profile = "dafree-notary"
            _run(
                [
                    "/usr/bin/xcrun",
                    "notarytool",
                    "store-credentials",
                    profile,
                    "--apple-id",
                    os.environ["APPLE_ID"],
                    "--password",
                    os.environ["APPLE_PASSWORD"],
                    "--team-id",
                    os.environ["APPLE_TEAM_ID"],
                    "--keychain",
                    str(keychain),
                ],
                sensitive=True,
            )
            yield SigningCredentials(os.environ["APPLE_SIGNING_IDENTITY"], profile, keychain)
        finally:
            try:
                if created:
                    _run(["/usr/bin/security", "delete-keychain", str(keychain)], sensitive=True)
            finally:
                _run(
                    ["/usr/bin/security", "list-keychains", "-d", "user", "-s", *original],
                    sensitive=True,
                )


def _zip_app(app: Path, destination: Path) -> None:
    # ditto retains framework symlinks, resource forks and extended attributes.
    _run(
        [
            "/usr/bin/ditto",
            "-c",
            "-k",
            "--sequesterRsrc",
            "--keepParent",
            str(app),
            str(destination),
        ]
    )


def _notarize(artifact: Path, profile: str, keychain: Path | None) -> None:
    keychain_args = ["--keychain", str(keychain)] if keychain else []
    output = _run(
        [
            "/usr/bin/xcrun",
            "notarytool",
            "submit",
            str(artifact),
            "--keychain-profile",
            profile,
            "--wait",
            "--output-format",
            "json",
            *keychain_args,
        ]
    )
    if json.loads(output).get("status") != "Accepted":
        raise RuntimeError(f"Notarization was not accepted for {artifact.name}")


def _sign_app(app: Path, identity: str, keychain: Path | None) -> None:
    """Sign Mach-O files and framework bundles inside out, then verify the app."""
    keychain_args = ["--keychain", str(keychain)] if keychain else []
    common = [
        "/usr/bin/codesign",
        "--force",
        "--options",
        "runtime",
        "--timestamp",
        *keychain_args,
        "--sign",
        identity,
    ]
    binaries, frameworks = [], []
    for path in app.rglob("*"):
        if path.is_symlink():
            continue
        if path.is_dir() and path.suffix == ".framework":
            frameworks.append(path)
        elif path.is_file():
            with path.open("rb") as stream:
                if stream.read(4) in _MACHO_MAGIC:
                    binaries.append(path)
    if not binaries:
        raise ValueError("App bundle contains no Mach-O binaries")
    for path in sorted(binaries, key=lambda item: len(item.parts), reverse=True):
        _run([*common, str(path)])
    for path in sorted(frameworks, key=lambda item: len(item.parts), reverse=True):
        _run([*common, str(path)])
    _run(
        [
            *common,
            "--deep",
            "--entitlements",
            str(_ENTITLEMENTS),
            str(app),
        ]
    )
    _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)])


def _create_dmg(stage: Path, output: Path) -> None:
    """Create a compressed disk image, retrying while macOS holds its volume."""
    # Spotlight or a security scan can briefly hold the volume that hdiutil mounts.
    # Only that error is retried, so a real packaging failure still stops at once.
    for attempt in range(1, _DMG_ATTEMPTS + 1):
        try:
            _run(
                [
                    "/usr/bin/hdiutil",
                    "create",
                    "-volname",
                    "Disk Analyzer Free",
                    "-srcfolder",
                    str(stage),
                    "-format",
                    "UDZO",
                    str(output),
                ]
            )
        except RuntimeError as error:
            if attempt == _DMG_ATTEMPTS or "Resource busy" not in str(error):
                raise
            # hdiutil refuses to overwrite a partial image from the failed attempt.
            output.unlink(missing_ok=True)
            sleep(_DMG_RETRY_SECONDS * attempt)
        else:
            return


def package_macos(  # noqa: PLR0913 -- signing and output options are explicit.
    bundle: Path,
    output_dir: Path,
    *,
    version: str,
    arch: str,
    codesign_identity: str | None = None,
    notary_profile: str | None = None,
    keychain: Path | None = None,
) -> tuple[Path, Path]:
    """Create a DMG and app ZIP without modifying the input bundle."""
    if arch not in {"arm64", "x86_64"} or not re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", version):
        raise ValueError("Invalid macOS architecture or version")
    if notary_profile and not codesign_identity:
        raise ValueError("Notarization requires a signing identity")
    if not bundle.is_dir() or bundle.name != "DiskAnalyzerFree.app":
        raise ValueError(f"Expected DiskAnalyzerFree.app: {bundle}")
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"DiskAnalyzerFree-{version}-macos-{arch}"
    dmg, archive = output_dir / f"{stem}.dmg", output_dir / f"{stem}.app.zip"
    if dmg.exists() or archive.exists():
        raise FileExistsError("Refusing to overwrite existing macOS release artifacts")
    with TemporaryDirectory(prefix=".macos-", dir=output_dir) as temporary:
        work = Path(temporary).resolve()
        stage = work / "image"
        stage.mkdir()
        app = stage / bundle.name
        _run(["/usr/bin/ditto", str(bundle.resolve()), str(app)])
        if codesign_identity:
            _sign_app(app, codesign_identity, keychain)
        if notary_profile:
            submission = work / "submission.zip"
            _zip_app(app, submission)
            _notarize(submission, notary_profile, keychain)
            _run(["/usr/bin/xcrun", "stapler", "staple", str(app)])
            _run(["/usr/bin/xcrun", "stapler", "validate", str(app)])
        temporary_zip = work / archive.name
        temporary_dmg = work / dmg.name
        _zip_app(app, temporary_zip)
        _create_dmg(stage, temporary_dmg)
        if codesign_identity:
            keychain_args = ["--keychain", str(keychain)] if keychain else []
            _run(
                [
                    "/usr/bin/codesign",
                    "--timestamp",
                    *keychain_args,
                    "--sign",
                    codesign_identity,
                    str(temporary_dmg),
                ]
            )
            _run(["/usr/bin/codesign", "--verify", "--strict", str(temporary_dmg)])
        if notary_profile:
            _notarize(temporary_dmg, notary_profile, keychain)
            _run(["/usr/bin/xcrun", "stapler", "staple", str(temporary_dmg)])
            _run(["/usr/bin/xcrun", "stapler", "validate", str(temporary_dmg)])
        temporary_dmg.replace(dmg)
        temporary_zip.replace(archive)
    return dmg, archive
