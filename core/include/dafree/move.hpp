#pragma once

#include "dafree/remove.hpp"

namespace dafree::platform {

/// The existing destination directory must still match the confirmed plan.
struct MoveTarget {
    std::string_view directory;
    RemoveIdentity identity;
};

struct MoveOptions {
    RemoveOptions source;
    bool overwrite = false;
    bool verify = true;
};

struct MoveReport : RemoveReport {
    bool conflict = false;
    bool destination_written = false;
};

/// Move a confirmed leaf using no-follow native directory descriptors or handles.
[[nodiscard]] auto move_tree_nofollow(const PathCaptureRequest &request, const MoveTarget &target,
                                      const MoveOptions &options) -> MoveReport;

} // namespace dafree::platform
