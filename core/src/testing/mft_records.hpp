#pragma once

#include "dafree/mft.hpp"
#include "dafree/model.hpp"
#include "dafree/scan.hpp"

#include <algorithm>
#include <atomic>
#include <cstring>
#include <thread>

namespace dafree::testing::mft {

inline constexpr std::uint64_t kFirst = 16, kRootRecord = 5;
inline constexpr std::size_t kRecord = 1024, kSector = 512, kChunk = 8192;
inline constexpr std::size_t kNameAttribute = 0xA0, kNameLength = 16;
inline constexpr std::size_t kNameValue = kNameAttribute + 24, kNameText = kNameValue + 66;

inline void put(std::byte *bytes, std::size_t offset, std::uint64_t value, std::size_t width) {
    for (std::size_t index = 0; index < width; ++index)
        bytes[offset + index] = static_cast<std::byte>(value >> (index * 8));
}

/// A FILE record with standard information, one long name and one data run.
inline std::vector<std::byte> make_template() {
    std::vector<std::byte> bytes(kRecord);
    auto *record = bytes.data();
    std::memcpy(record, "FILE", 4);
    put(record, 4, 0x30, 2);    // Fixup array.
    put(record, 6, 3, 2);       // Its value and two sectors.
    put(record, 0x10, 1, 2);    // Sequence.
    put(record, 0x12, 1, 2);    // Links.
    put(record, 0x14, 0x38, 2); // First attribute.
    put(record, 0x1C, kRecord, 4);
    put(record, 0x30, 1, 2);
    put(record, kSector - 2, 1, 2);
    put(record, kRecord - 2, 1, 2);
    std::size_t at = 0x38;
    put(record, at, 0x10, 4);
    put(record, at + 4, 0x68, 4);
    put(record, at + 16, 72, 4);
    put(record, at + 20, 24, 2);
    for (std::size_t field = 0; field < 4; ++field)
        put(record, at + 24 + field * 8, 133'000'000'000'000'000, 8);
    at = kNameAttribute;
    constexpr std::size_t value = 66 + kNameLength * 2, length = (24 + value + 7) / 8 * 8;
    put(record, at, 0x30, 4);
    put(record, at + 4, length, 4);
    put(record, at + 16, value, 4);
    put(record, at + 20, 24, 2);
    put(record, at + 24 + 64, kNameLength, 1);
    put(record, at + 24 + 65, 1, 1);
    at += length;
    put(record, at, 0x80, 4);
    put(record, at + 4, 72, 4);
    put(record, at + 8, 1, 1);
    put(record, at + 32, 64, 2);
    put(record, at + 40, 4096, 8);
    put(record, at + 48, 3000, 8);
    put(record, at + 56, 3000, 8);
    put(record, at + 64, 0x10111, 3);
    at += 72;
    put(record, at, 0xFFFFFFFF, 4);
    put(record, 0x18, at + 8, 4);
    return bytes;
}

/// Every tenth record is a folder that holds the nine files after it.
inline void customize(std::byte *record, std::uint64_t number) {
    const auto position = number - kFirst, folder = position / 10;
    const bool directory = position % 10 == 0;
    auto parent = kFirst + (directory ? folder / 10 : folder) * 10;
    if (number == kRootRecord || (directory && folder == 0))
        parent = kRootRecord;
    put(record, 0x16, directory || number == kRootRecord ? 3 : 1, 2);
    put(record, kNameValue, parent | std::uint64_t{1} << 48, 8);
    auto digits = number;
    for (std::size_t index = kNameLength; index > 0; --index, digits /= 10)
        put(record, kNameText + (index - 1) * 2, index > 8 ? '0' + digits % 10 : 'n', 2);
}

/// Parse a synthetic volume with the scanner's division of work and build its tree.
inline Tree scan_volume(std::uint64_t count, unsigned workers) {
    const auto source = make_template();
    std::vector<MftIndex> indices(std::clamp(workers, 1u, 8u));
    std::atomic<std::uint64_t> next{0};
    {
        std::vector<std::jthread> parsers;
        for (auto &index : indices)
            parsers.emplace_back([&] {
                std::vector<std::byte> chunk(kChunk * kRecord);
                for (auto first = next.fetch_add(kChunk); first < count;
                     first = next.fetch_add(kChunk))
                    for (std::uint64_t slot = 0;
                         slot < std::min<std::uint64_t>(kChunk, count - first); ++slot) {
                        const auto number = first + slot;
                        if (number < kFirst && number != kRootRecord)
                            continue;
                        auto *record = chunk.data() + slot * kRecord;
                        std::memcpy(record, source.data(), kRecord);
                        customize(record, number);
                        index.ingest(number, {record, kRecord}, kSector);
                    }
            });
    }
    for (std::size_t index = 1; index < indices.size(); ++index)
        indices.front().merge(std::move(indices[index]));
    IssueSink sink;
    return build_tree_from_mft(indices.front(), platform::windows_paths() ? "C:\\" : "/",
                               std::nullopt, {}, sink);
}

/// Every record except the reserved ones, plus the volume root and the synthetic root.
inline NodeId expected_nodes(std::uint64_t count) {
    return static_cast<NodeId>(count - kFirst + 2);
}

} // namespace dafree::testing::mft
