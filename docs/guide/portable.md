# Portable mode

Portable mode stores preferences in `data/settings.json` and keeps logs,
snapshots and saved schedules under the same `data` folder beside the
application executable. Extract the complete portable
ZIP into a folder you can write to and keep `portable.txt` beside
`DiskAnalyzerFree.exe`.

For a single invocation, use the global option before the command

```console
dafree --portable gui
dafree --portable config path
```

You can also set `DAFREE_PORTABLE=1` in the process environment. The standalone
desktop executable accepts `--portable` as well. The executable directory is the
directory containing the launcher for an installed command or the executable
for a frozen application.

If the portable directory cannot be used safely or written to, the desktop
displays a warning and the CLI writes a warning to stderr. The application uses
the normal application folders for that session. macOS application bundles do
not support portable mode.

Close the application before moving the folder or copying its `data` directory
to another installation. Saved schedules also have operating-system
registrations. Review and register them on the destination machine as needed.
Explicit report, snapshot and other output destinations can still be outside
the portable folder.
