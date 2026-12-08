# Duplicate finder API

`dafree.api.start_find_duplicates(tree, scope=0, options=DupOptions())` launches a read-only job over a scan tree. Read `progress()` while it runs. `wait(timeout_ms)` returns whether the job has finished, and `take_result()` returns the report once. `cancel()` requests cancellation. A cancelled report has no incomplete duplicate groups.

The default minimum size is 1 MiB. The engine groups files by size, reads the first and last 16 KiB from remaining candidates, then fully hashes matches. It fully hashes small files in the sampling pass and reuses those digests. Set `partial_bytes=0` to hash every member of a shared-size group completely. BLAKE3 is the default. XXH3 uses 16 canonical bytes followed by 16 zero bytes in the common digest field. SHA-256 is also available.

The report lists distinct-file groups by decreasing file size, with node IDs sorted within each group. Hard links appear in separate groups, with one representative eligible for content matching. Wasted bytes measure only extra distinct copies. The report counts completed full hashes and all bytes read for sampling, hashing, or byte verification. Set `same_volume_only=True` to group copies within each volume or `verify_bytes=True` to compare likely duplicates byte for byte. Hidden subtrees are excluded by default. Owner filters require an owner-enabled scan. A live scan resolves missing owner names for candidates that pass the other restrictions.

File content is checked against recorded size and available modification time. The reader validates the live file identity and timestamp at each pass and reports entries that changed or could not be read. It opens regular files read-only without following the final component. The results describe files inspected during the job, and deleting a file requires a separate file-action plan against a live scan.

The default local reader accepts live local trees. A saved tree contains historical paths and metadata. Native callers who want to use those paths or remote scan metadata must supply an explicit ContentReader for that environment.

Use `auto_select(group, rule, tree=tree)` to select node IDs while keeping at least one member of the group. Oldest and newest use modification time. Shortest and longest use the full path. Pass an absolute `folder` for `KeepRule.IN_FOLDER` and `KeepRule.NOT_IN_FOLDER`. The helper raises `ValueError` when a folder rule would select every member.

`DupOptions.candidates` limits a job to specific node IDs within its scope. The desktop uses this with `verify_bytes=True` to check the affected groups before a protected Trash action.
