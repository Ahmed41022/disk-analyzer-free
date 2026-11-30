#include "dafree/snapshot.hpp"

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

/// Exercise the actual snapshot decoder without touching the filesystem.
extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t *data, std::size_t size) {
    constexpr std::size_t input_limit = 1024u * 1024u, expansion_limit = 4u * 1024u * 1024u;
    if (size > input_limit)
        return 0;
    const auto bytes = std::as_bytes(std::span(data, size));
    std::vector<std::byte> input(bytes.begin(), bytes.end());
    constexpr std::size_t checksum_bytes = sizeof(std::uint32_t);
    if (input.size() > checksum_bytes) {
        // Preserve coverage after the envelope check as the seed is mutated.
        // The native suite separately checks rejection of invalid checksums.
        auto tail = std::span(input).last(checksum_bytes);
        auto crc = dafree::snapshot_detail::crc32c(std::span(input).first(size - checksum_bytes));
        for (auto &byte : tail) {
            byte = static_cast<std::byte>(crc);
            crc >>= 8u;
        }
    }
    try {
        const auto tree = dafree::snapshot_detail::decode(input, expansion_limit);
        if (!tree.is_snapshot())
            __builtin_trap();
        for (dafree::NodeId id = 0; id < tree.size(); ++id) {
            (void)tree.node(id);
            (void)tree.counts(id);
            (void)tree.name_bytes(id);
        }
    } catch (const dafree::Error &) {
    }
    return 0;
}
