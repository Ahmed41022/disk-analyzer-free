#pragma once

#include "dafree/model.hpp"

#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace dafree {

/// Input does not start with the snapshot magic identifier.
class NotASnapshot : public Error {
  public:
    using Error::Error;
};
/// Input uses an unsupported snapshot format version or mandatory feature.
class UnsupportedVersion : public Error {
  public:
    using Error::Error;
};
/// Input is truncated, structurally invalid, or fails its checksum.
class CorruptSnapshot : public Error {
  public:
    using Error::Error;
};

/// Human-readable snapshot provenance, inspected without decoding its tree.
struct SnapshotHeader {
    std::uint32_t format_version = 1;
    std::string app_version;
    std::int64_t created_at = 0;
    std::string host, os;
    std::vector<std::string> root_paths;
    std::uint32_t node_count = 0;
    std::string name_encoding;
    ScanMeta meta;
};

/// Publish a coherent snapshot atomically, replacing an existing destination only when allowed.
void save_snapshot(const Tree &tree, std::string_view path, bool overwrite = true);
/// Load a validated read-only snapshot tree, retaining names losslessly on its OS family.
auto load_snapshot(std::string_view path) -> Tree;
/// Validate the file checksum and parse its header without decompressing the tree.
auto read_snapshot_header(std::string_view path) -> SnapshotHeader;

namespace snapshot_detail {
/// Maximum uncompressed size accepted by the v1 codec (1 GiB).
inline constexpr std::size_t max_decoded_size = 1'073'741'824;
/// Compute the standard reflected Castagnoli CRC32C over a byte span.
auto crc32c(std::span<const std::byte> bytes) noexcept -> std::uint32_t;
/// Decode bounded in-memory input; the fuzz harness can select a smaller expansion budget.
auto decode(std::span<const std::byte> bytes, std::size_t max_decoded_bytes = max_decoded_size)
    -> Tree;
} // namespace snapshot_detail
} // namespace dafree
