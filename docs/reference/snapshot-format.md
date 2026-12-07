# Snapshot format

A `.dafsnap` file preserves the node tree and metadata from one scan. The Python API provides `dafree.api.save_snapshot(tree, path)`, `load_snapshot(path)`, and `read_snapshot_header(path)`. The header reader validates the checksum without decompressing the tree. Loaded trees have read-only snapshot provenance (`tree.is_snapshot`) and display the owner names recorded when they were saved.

| Offset | Data |
| --- | --- |
| 0 | Eight bytes `DAFSNAP\0` |
| 8 | Little-endian `u32` format version, currently `1` |
| 12 | Little-endian `u32` flags, exactly `1` for zstd in v1 |
| 16 | Little-endian `u32` byte length of the UTF-8 JSON header |
| 20 | JSON header |
| Next | One zstd frame compressed at level 3 with long-distance matching |
| Last 4 bytes | Little-endian CRC32C of all preceding bytes |

The header contains `app_version`, `created_at` (Unix seconds in UTC), `host`, `os`, `root_paths`, `node_count` (including the synthetic root), `name_encoding` (`posix-bytes` or `wtf8`), and `meta`. The `meta` object records scan times, mode, options, volumes, issue summaries and cancellation state. The reader ignores unknown JSON keys and validates required values. Metadata strings use JSON escapes for unpaired WTF-8 surrogates and use `\udc80`–`\udcff` for undecodable POSIX bytes.

The zstd frame contains five ordered sections, each preceded by its little-endian `u64` byte length.

1. **Nodes.** Each 56-byte record holds `parent`, `first_child`, `child_count`, `name_off` (`u32` each), `name_len`, `flags` (`u16` each), `ext_id` (`u32`), `size`, `alloc` (`u64` each), then `mtime`, `btime`, `atime`, `owner` (`u32` each).
2. **Counts.** Two `u32` values per node, `files` then `dirs`.
3. **Names.** Concatenated native name bytes with zero padding at 1 MiB arena boundaries where a name did not fit in the previous chunk. Node offsets refer to positions in this section.
4. **Extensions.** A `u32` count followed by `u32` length and native bytes for each name. ID zero is the empty string.
5. **Owners.** The same framing as extensions, storing display strings by ID.

The reader checks the section lengths, references, contiguous child ranges, and root paths. The header is limited to 16 MiB and the expanded body to 1 GiB. Loading from the other native filename family replaces incompatible bytes or surrogates with `U+FFFD` and sets `meta.foreign_names`. These converted names are for display. Snapshots retain their original scan metadata and never resolve owners from local paths.

Saving creates a temporary file alongside the requested destination, flushes it, and atomically replaces the destination. `NotASnapshot` identifies unrelated input, `UnsupportedVersion` identifies unknown format versions or mandatory flags, and `CorruptSnapshot` identifies truncated input, checksum failures and invalid structure.

The CLI and desktop use `save_snapshot(..., overwrite=False)` to publish a new
file without replacing an existing path. On POSIX this mode requires a
destination filesystem that supports hard links. The v1 snapshot layout is
identical under either overwrite policy.

## Native comparison

Use the desktop **Compare** tab to load a baseline snapshot and compare it with
a second snapshot or the latest completed scan. Expand rows with a double-click
or the arrow keys. Sort by any column, filter by status, or enter a minimum
absolute size change and run the comparison again. Ancestor rows retain context
for matching descendants. On the command line, use [`dafree diff`](../cli.md#compare-scans).

A diff pairs scan roots by their exact recorded paths. Within a matched root,
Windows and macOS use case-insensitive child matches based on the
new scan's metadata. Linux compares name bytes. A rename or move appears as a
removal at the old path and an addition at the new path.

Unchanged parent totals can contain changes that offset each other. The engine
keeps the ancestor rows needed to show those changes. Added and removed subtrees
are shown as aggregate rows. The synthetic root is excluded from visible rows,
and each scan root starts at depth zero. Signed deltas use the recorded logical
size, and the percentage is omitted for a zero or absent baseline.
