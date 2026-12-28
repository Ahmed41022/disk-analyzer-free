#include "view_internal.hpp"

#include <algorithm>

namespace dafree::detail {
namespace {

auto digit(char value) noexcept -> bool { return value >= '0' && value <= '9'; }

auto fold_name(char32_t value) noexcept -> char32_t {
    constexpr char32_t ascii_limit = 128;
    if (value < ascii_limit)
        return value >= U'A' && value <= U'Z' ? value + (U'a' - U'A') : value;
    return fold_codepoint(value);
}

} // namespace

auto natural_compare(std::string_view left, std::string_view right) noexcept -> int {
    std::size_t l = 0, r = 0;
    while (l < left.size() && r < right.size()) {
        if (digit(left[l]) && digit(right[r])) {
            const auto begin_l = l, begin_r = r;
            while (l < left.size() && left[l] == '0')
                ++l;
            while (r < right.size() && right[r] == '0')
                ++r;
            const auto significant_l = l, significant_r = r;
            while (l < left.size() && digit(left[l]))
                ++l;
            while (r < right.size() && digit(right[r]))
                ++r;
            const auto len_l = l - significant_l, len_r = r - significant_r;
            if (len_l != len_r)
                return len_l < len_r ? -1 : 1;
            const auto comparison =
                left.substr(significant_l, len_l).compare(right.substr(significant_r, len_r));
            if (comparison != 0)
                return comparison < 0 ? -1 : 1;
            if (l - begin_l != r - begin_r)
                return l - begin_l < r - begin_r ? -1 : 1;
        } else {
            const auto a = fold_name(next_codepoint(left, l));
            const auto b = fold_name(next_codepoint(right, r));
            if (a != b)
                return a < b ? -1 : 1;
        }
    }
    return l == left.size() ? (r == right.size() ? 0 : -1) : 1;
}

namespace {

/// Append big-endian bytes to a fixed 16-byte key and ignore the rest.
class PrefixWriter {
  public:
    [[nodiscard]] auto full() const noexcept -> bool { return used_ == kBytes; }

    void append(std::uint64_t byte) noexcept {
        if (full())
            return;
        auto &word = used_ < kWordBytes ? value_.high : value_.low;
        word |= byte << (kByteBits * (kWordBytes - 1u - used_ % kWordBytes));
        ++used_;
    }

    /// Return false when a length does not fit, which ends the comparable prefix.
    auto append_length(std::size_t length) noexcept -> bool {
        append(std::min(length, kLongRun));
        return length < kLongRun;
    }

    /// Bytes above ASCII keep the order of code points in a fixed width.
    void append_codepoint(char32_t value) noexcept {
        constexpr char32_t ascii_limit = 128;
        constexpr unsigned marker = 0x80u, mask = 0xFFu;
        if (value < ascii_limit) {
            append(value);
            return;
        }
        append(marker | (value >> (3u * kByteBits)));
        append((value >> (2u * kByteBits)) & mask);
        append((value >> kByteBits) & mask);
        append(value & mask);
    }

    [[nodiscard]] auto value() const noexcept -> NamePrefix { return value_; }

  private:
    static constexpr unsigned kByteBits = 8, kWordBytes = 8, kBytes = 16;
    static constexpr std::size_t kLongRun = 255;
    NamePrefix value_;
    unsigned used_ = 0;
};

} // namespace

auto name_prefix(std::string_view name) noexcept -> NamePrefix {
    PrefixWriter result;
    std::size_t position = 0;
    while (position < name.size() && !result.full()) {
        if (!digit(name[position])) {
            result.append_codepoint(fold_name(next_codepoint(name, position)));
            continue;
        }
        // Every number sorts at '0', then by magnitude, then by its leading zeros.
        const auto begin = position;
        while (position < name.size() && name[position] == '0')
            ++position;
        const auto significant = position;
        while (position < name.size() && digit(name[position]))
            ++position;
        result.append('0');
        if (!result.append_length(position - significant))
            break;
        for (const char value : name.substr(significant, position - significant))
            result.append(static_cast<unsigned char>(value));
        if (!result.append_length(position - begin))
            break;
    }
    return result.value();
}

} // namespace dafree::detail
