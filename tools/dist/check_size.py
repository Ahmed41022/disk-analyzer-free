"""Enforce the installed frozen application size budget."""

import argparse
import stat
from collections import Counter
from pathlib import Path

MAX_BUNDLE_BYTES = 90_000_000


def installed_sizes(bundle: Path) -> dict[Path, int]:
    """Measure each real installed file once and validate internal bundle links."""
    root = bundle.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Expected a frozen installation directory: {bundle}")
    pending = [root]
    sizes: dict[Path, int] = {}
    counted: set[tuple[int, int]] = set()
    while pending:
        for entry in sorted(pending.pop().iterdir()):
            info = entry.lstat()
            if stat.S_ISLNK(info.st_mode):
                if not entry.resolve(strict=True).is_relative_to(root):
                    raise ValueError(f"Bundle link resolves outside the installation: {entry}")
            elif getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f"Unexpected bundle reparse point: {entry}")
            elif stat.S_ISDIR(info.st_mode):
                pending.append(entry)
            elif stat.S_ISREG(info.st_mode):
                identity = (info.st_dev, info.st_ino)
                if not info.st_ino or identity not in counted:
                    counted.add(identity)
                    sizes[entry.relative_to(root)] = info.st_size
            else:
                raise ValueError(f"Unexpected bundle entry: {entry}")
    if not sizes:
        raise ValueError(f"Bundle contains no installed files: {bundle}")
    return sizes


def check_size(bundle: Path) -> int:
    """Return the installed byte count or raise with the largest files on overage."""
    sizes = installed_sizes(bundle)
    total = sum(sizes.values())
    if total > MAX_BUNDLE_BYTES:
        groups: Counter[str] = Counter()
        for path, size in sizes.items():
            groups[path.parts[0]] += size
        largest = sorted(sizes.items(), key=lambda item: item[1], reverse=True)[:10]
        details = ", ".join(f"{name}={size:,}" for name, size in largest)
        sections = ", ".join(f"{name}={size:,}" for name, size in groups.most_common(5))
        raise ValueError(
            f"Installed bundle is {total:,} bytes, exceeding {MAX_BUNDLE_BYTES:,}. "
            f"Directories and launchers ({sections}). Largest files ({details})."
        )
    return total


def main() -> int:
    """Check an unpacked bundle directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        total = check_size(args.bundle)
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
    print(f"Installed bundle size: {total:,} / {MAX_BUNDLE_BYTES:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
