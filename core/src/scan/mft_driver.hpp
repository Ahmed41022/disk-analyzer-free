#pragma once

#include "dafree/mft.hpp"
#include "dafree/model.hpp"

#include <functional>

namespace dafree::detail {

/// Read one Windows MFT stream and add the targets on that volume to the tree.
///
/// A false checkpoint cancels without a value. Cancellation and errors while reading or finding
/// the targets leave the tree unchanged, so the caller can scan them in another way.
std::optional<MftAppended> scan_mft(std::string_view volume_root,
                                    std::span<const MftTarget> targets, const ScanOptions &options,
                                    const std::function<bool()> &checkpoint,
                                    const std::function<void(std::uint64_t)> &estimate,
                                    TreeBuilder &builder);

} // namespace dafree::detail
