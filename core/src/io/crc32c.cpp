#include "dafree/snapshot.hpp"

#include <array>
#include <limits>

namespace dafree::snapshot_detail {
namespace {
constexpr unsigned bits_per_byte = std::numeric_limits<unsigned char>::digits;
// Reflected Castagnoli polynomial and eight bits per byte define CRC32C.
// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers)
constexpr auto make_table() {
    std::array<std::uint32_t, 256> table{};
    for (std::size_t index = 0; index < table.size(); ++index) {
        auto value = static_cast<std::uint32_t>(index);
        for (unsigned bit = 0; bit < bits_per_byte; ++bit)
            value = (value >> 1u) ^ ((value & 1u) != 0 ? 0x82F63B78u : 0u);
        table.at(index) = value;
    }
    return table;
}
constexpr auto table = make_table();
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers)
} // namespace

auto crc32c(std::span<const std::byte> bytes) noexcept -> std::uint32_t {
    auto crc = ~std::uint32_t{0};
    for (const auto value : bytes)
        crc = table.at(static_cast<unsigned char>(crc ^ std::to_integer<unsigned>(value))) ^
              (crc >> bits_per_byte);
    return ~crc;
}
} // namespace dafree::snapshot_detail
