"""Windowed PyInstaller entry point with stdout for diagnostics and legacy schedules."""

import os
import sys


def _restore_windows_streams() -> None:
    """Expose inherited output pipes to Python's Windows windowed bootloader."""
    if sys.platform != "win32" or (sys.stdout is not None and sys.stderr is not None):
        return
    import ctypes  # noqa: PLC0415 -- Used only by the Windows windowed executable.
    import msvcrt  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel.GetStdHandle.restype = wintypes.HANDLE
    kernel.AttachConsole.argtypes = [wintypes.DWORD]
    kernel.AttachConsole.restype = wintypes.BOOL
    kernel.DuplicateHandle.argtypes = [
        wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE),
        wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
    ]
    kernel.DuplicateHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    invalid = wintypes.HANDLE(-1).value
    outputs = (("stdout", -11), ("stderr", -12))
    if all(kernel.GetStdHandle(number) in (None, invalid) for _, number in outputs):
        kernel.AttachConsole(-1)  # ATTACH_PARENT_PROCESS
    process = kernel.GetCurrentProcess()
    for name, number in outputs:
        if getattr(sys, name) is not None:
            continue
        handle = kernel.GetStdHandle(number)
        if handle in (None, invalid):
            continue
        duplicate = wintypes.HANDLE()
        if not kernel.DuplicateHandle(process, handle, process, ctypes.byref(duplicate), 0, False, 2):
            continue
        try:
            fd = msvcrt.open_osfhandle(duplicate.value, os.O_WRONLY | os.O_BINARY)
        except OSError:
            kernel.CloseHandle(duplicate)
            raise
        stream = os.fdopen(fd, "w", buffering=1, encoding="utf-8", errors="backslashreplace")
        setattr(sys, name, stream)


def main(argv: list[str] | None = None) -> int:
    """Allow installed scheduler jobs to run without opening a window."""
    args = sys.argv[1:] if argv is None else argv
    command = args[1:] if args[:1] == ["--portable"] else args
    if command[:2] == ["schedule", "run"]:
        _restore_windows_streams()
        from dafree.cli.main import main as cli_main  # noqa: PLC0415

        return cli_main(args)
    if any(argument.partition("=")[0] in {"--self-test", "--expect-size"} for argument in args):
        _restore_windows_streams()
    from dafree.gui.app import main as gui_main  # noqa: PLC0415

    return gui_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
