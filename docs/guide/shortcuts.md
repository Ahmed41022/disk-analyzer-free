# Keyboard shortcuts

Disk Analyzer Free provides keyboard shortcuts for common window actions. The **Settings → Shortcuts** page shows the active shortcut for each action. Defaults that use a platform standard key sequence can differ between Windows, macOS, and Linux.

| Action | Default |
| --- | --- |
| New scan | `Ctrl+N` / `Cmd+N` |
| Refresh selection | `F5` |
| Focus query | `Ctrl+F` / `Cmd+F` |
| Copy path | `Ctrl+C` / `Cmd+C` |
| Delete to Trash | `Delete` |
| Delete permanently | `Shift+Delete` |
| Save snapshot | `Ctrl+S` / `Cmd+S` |
| Open snapshot | `Ctrl+O` / `Cmd+O` |
| Export | `Ctrl+E` / `Cmd+E` |
| Switch to view 1–9 | `Ctrl+1` through `Ctrl+9` / `Cmd+1` through `Cmd+9` |
| Settings | Platform Preferences shortcut (usually `Ctrl+,` or `Cmd+,`) |
| Cancel scan | `Esc` while the scan progress panel has focus |
| Help | `F1` |
| Open menu | `F10` (not on macOS) |

To change a shortcut, open **Settings**, select **Shortcuts**, and edit its key sequence. Changes are staged with the other preferences and take effect only after selecting **OK**. **Cancel** discards them. Use **Restore default shortcuts** to restore the defaults.

Two actions cannot share the same sequence, and one action cannot use a sequence that is the beginning of another action's multi-key sequence. The settings page reports these conflicts and will not save until they are resolved. Clear a shortcut to leave that action unassigned. If two stored bindings conflict, the application suppresses both until the conflict is fixed.

Copy path, Delete to Trash and Delete permanently apply to the rows selected in the focused Tree, Treemap, Top, Find, Duplicates or Empty view of a completed scan. Both delete shortcuts open the same preview and confirmation as the context menu. In text fields and other tables, these keys keep their usual meaning.

## Move around with the keyboard

Press `Tab` and `Shift+Tab` to move between the bar at the top, lists, tables and buttons. The control with the focus has a visible outline. `Tab` also leaves tables and multi-line text boxes.

| Where | Keys |
| --- | --- |
| Any table | Arrow keys, `Page Up`, `Page Down`; `Enter` opens the row; the Menu key or `Shift+F10` opens its actions |
| Tree | `Right` and `Left` open and close folders; `*` opens every folder directly inside the current one |
| Treemap | Arrow keys, `Home` and `End` move between the largest items; `Enter` opens a folder; `Backspace` goes up |
| Charts | Arrow keys, `Home` and `End` move between slices; `Enter` selects the folder |
| Views | `Up` and `Down` change the view while the **Views** list has the focus |
| Tabs in a dialog | `Left` and `Right` change the tab while the tab bar has the focus |
