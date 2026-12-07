#pragma once

#include "dafree/platform.hpp"

namespace dafree::platform {

/// Identity captured when a file-action plan was prepared.
struct RemoveIdentity {
    EntryKind kind = EntryKind::Other;
    std::uint64_t dev = 0, ino_lo = 0, ino_hi = 0, size = 0;
    std::optional<std::int64_t> mtime;
};

/// The selected leaf and its scan anchor must both still match the plan.
struct RemoveOptions {
    RemoveIdentity root, entry;
    bool dry_run = false;
};

/// Counts for entries removed, or for checked entries during a dry run.
struct RemoveReport {
    std::uint64_t removed_files = 0, removed_dirs = 0, bytes = 0;
    std::vector<ScanIssue> failures;
    std::vector<std::string> skipped_mounts;
    /// Topmost entries removed during an incomplete operation. Empty for dry runs.
    std::vector<std::string> partial_removals;
    bool complete = false;
    bool trash_unavailable = false;
};

/// Remove a confirmed relative entry through pinned directory descriptors or handles.
/// A scan anchor itself cannot be removed, and nested mounts are kept.
[[nodiscard]] auto remove_tree_nofollow(const PathCaptureRequest &request,
                                        const RemoveOptions &options) -> RemoveReport;

/// User directory locations used by the platform's recoverable trash.
struct TrashLocations {
    std::string_view home, data_home;
};

/// Send the confirmed entry to a same-volume trash using native relative handles.
[[nodiscard]] auto trash_tree_nofollow(const PathCaptureRequest &request,
                                       const RemoveOptions &options,
                                       const TrashLocations &locations) -> RemoveReport;

} // namespace dafree::platform
