#pragma once

#include "dafree/dupes.hpp"

namespace dafree::detail {

/// Exercise collision handling with a deliberately constant digest in native tests.
auto find_duplicates_with_weak_hash(const Tree &, NodeId, DupOptions, ContentReader &) -> DupReport;

} // namespace dafree::detail
