#pragma once

#include "dafree/remove.hpp"

#include <limits>
#include <utility>

namespace dafree::platform::detail {

inline auto remove_identity(const RawEntry &entry) noexcept -> RemoveIdentity {
    return {entry.kind, entry.dev, entry.ino_lo, entry.ino_hi, entry.size, entry.mtime};
}

inline auto same_remove_identity(const RawEntry &actual, const RemoveIdentity &expected,
                                 bool check_file_metadata) noexcept -> bool {
    return (expected.ino_lo != 0 || expected.ino_hi != 0) && actual.kind == expected.kind &&
           actual.dev == expected.dev && actual.ino_lo == expected.ino_lo &&
           actual.ino_hi == expected.ino_hi &&
           (!check_file_metadata || actual.kind != EntryKind::File ||
            (actual.size == expected.size && actual.mtime == expected.mtime));
}

inline void count_removed(RemoveReport &report, const RawEntry &entry) noexcept {
    if (entry.kind == EntryKind::Dir) {
        ++report.removed_dirs;
        return;
    }
    ++report.removed_files;
    if (entry.kind == EntryKind::File) {
        const auto capacity = std::numeric_limits<std::uint64_t>::max() - report.bytes;
        report.bytes += entry.size < capacity ? entry.size : capacity;
    }
}

inline void collapse_removed_subtree(RemoveReport &report, std::size_t start) {
    auto &paths = report.partial_removals;
    if (start + 1 < paths.size()) {
        paths[start] = std::move(paths.back());
        paths.resize(start + 1);
    }
}

inline void append_remove_failure(RemoveReport &report, const IoError &error,
                                  std::string_view display) {
    report.failures.push_back(
        {error.path().empty() ? std::string(display) : error.path(), error.kind(), error.what()});
}

} // namespace dafree::platform::detail
