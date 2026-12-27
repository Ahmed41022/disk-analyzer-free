"""Fetch and verify pinned upstream packaging tools."""

import hashlib
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen


def fetch(cache: Path, url: str, expected: str) -> Path:
    """Keep an upstream release asset only after verifying its pinned digest."""
    cache.mkdir(parents=True, exist_ok=True)
    output = cache / url.rsplit("/", 1)[-1]
    if output.is_file():
        with output.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                return output
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as stream:
        partial = Path(stream.name)
        try:
            with urlopen(url, timeout=120) as response:  # noqa: S310 -- fixed HTTPS assets.
                shutil.copyfileobj(response, stream)
            stream.close()
            with partial.open("rb") as downloaded:
                if hashlib.file_digest(downloaded, "sha256").hexdigest() != expected:
                    raise ValueError(f"Unexpected SHA-256 for {url}")
            partial.replace(output)
        finally:
            stream.close()
            partial.unlink(missing_ok=True)
    return output
