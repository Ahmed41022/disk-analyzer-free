#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace dafree::detail {

/// What decides whether one scan target can use the fast mode.
struct FastCandidate {
    /// Volume root, or an empty text when the volume is unknown.
    std::string mount;
    /// Device identity of the target; the same value at two mounts is one volume.
    std::uint64_t dev = 0;
    /// The target itself allows the fast mode.
    bool eligible = false;
};

/// One volume whose file table serves all of its targets.
struct FastVolume {
    std::string mount;
    /// Positions of the targets in the scan request.
    std::vector<std::size_t> targets;
};

/// A volume that the fast mode could not read.
struct FastFailure {
    std::string mount, reason;
};

/// Group targets by volume and keep the volumes that the fast mode can read. Targets on the
/// same volume must have an identical mount text.
///
/// All targets of a volume use the same mode, because only then are hard links between them
/// counted once.
auto plan_fast_volumes(std::span<const FastCandidate> candidates) -> std::vector<FastVolume>;

/// Explain which locations need a normal scan. One reason that applies to the whole scan is
/// returned as it is; otherwise each explanation names its locations.
auto explain_normal_scan(std::span<const FastFailure> failures,
                         std::span<const std::string> other_targets, bool any_fast)
    -> std::vector<std::string>;

} // namespace dafree::detail
