#pragma once

#include <cstddef>
#include <span>
#include <string_view>
#include <vector>

namespace dafree::platform {
/// Read a snapshot into bounded storage using the platform's native filename encoding.
auto read_snapshot_file(std::string_view path, std::size_t max_bytes) -> std::vector<std::byte>;
/// Flush a temporary sibling and publish it atomically using the selected overwrite policy.
void write_snapshot_file(std::string_view path, std::span<const std::byte> bytes, bool overwrite);
} // namespace dafree::platform
