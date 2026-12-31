# Installing the desktop application

Choose the package for your operating system and processor architecture. Release
packages include the desktop application and the `dafree` command-line tool.
The `SHA256SUMS.txt` manifest lists the SHA-256 checksums for the release
artifacts. Compare the checksum of each downloaded file with its entry before
installing it.

## Windows

The packages are not signed yet, so Windows may show a warning from SmartScreen. Check the
checksum of the download before you choose **More info** and **Run anyway**.

Most people should use the setup executable (`-setup.exe`). Its last page can start
the app. It also offers an optional task to add `dafree` to PATH. Open a new terminal
after enabling that task.

A copy that was installed with this setup executable can [update itself](updates.md).

The MSI is for managed computers and unattended installations. It has no pages of its
own, so its progress window closes without a message. Then open **Disk Analyzer Free**
from the Start menu.

Use one of the two. They install into separate folders, so using both leaves two copies
of the app and two entries in **Installed apps**.

The portable ZIP contains both launchers and `portable.txt`. Extract the
complete ZIP into a writable folder. See [Portable mode](portable.md) for
storage and schedule details.

The frozen Windows CLI writes redirected output as UTF-8. Configure scripts
and editors that read its output to use UTF-8.

## macOS

Open the DMG and drag **Disk Analyzer Free** to Applications. You can also
expand the `.app.zip` with Finder and move the resulting app to Applications.
Keep the entire app bundle together.

To make `dafree` available in Terminal, open the installed app and choose
**File → Install command-line tool**. Confirm the request and use the macOS
administrator prompt. The app creates a symlink at `/usr/local/bin/dafree`
and leaves an existing destination unchanged. If you move the app later,
update the symlink to point to its new location. Install from Applications
before creating the link so it remains available after ejecting the DMG.

Signed and notarized packages are produced when release signing is configured.
Unsigned packages may show a macOS security warning. Check the download's
checksum and source before deciding whether to open it. If the installed app
does not launch, confirm that the package matches your processor and that you
are using macOS 13 or newer. For a signed installation, inspect its signature
and notarization with the following commands.

```console
codesign --verify --deep --strict --verbose=2 "/Applications/DiskAnalyzerFree.app"
spctl --assess --type execute --verbose=2 "/Applications/DiskAnalyzerFree.app"
xcrun stapler validate "/Applications/DiskAnalyzerFree.app"
```

If command-line installation fails, check whether `/usr/local/bin/dafree`
already exists with `ls -l /usr/local/bin/dafree`. The app will not replace it.
An app opened from a mounted image or a translocated location must be moved
to Applications before installing the link.

## Linux

Choose the package for your distribution and architecture. On Debian or
Ubuntu, install the downloaded `.deb` using the system package manager. On
RPM-based distributions, install the `.rpm` with your package manager.
These packages install `dafree` at `/usr/bin/dafree`.

The x86_64 packages require glibc 2.35 or newer. The ARM64 packages require
glibc 2.39 or newer. Check the installed version with `ldd --version`.
The native packages declare system dependencies for OpenGL/EGL, D-Bus,
Fontconfig, X11/XCB and XKB, and other runtime libraries. Install them through
your distribution's package manager. AppImage and tar.gz users must provide
the corresponding system libraries themselves. The desktop uses Qt's XCB
platform plugin, so Wayland sessions also require XWayland. The CLI does not
require a display server.

An AppImage can be made executable and launched directly. The `dafree`
launcher is available through the AppImage's `--cli` option. AppImage
execution may require the distribution's FUSE support. The `tar.gz` archive
contains the complete application directory for manual extraction.

## Verify the command

After installation, run

```console
dafree --version
```

For a Python package installation, see [Python distributions](../reference/python-distributions.md).
