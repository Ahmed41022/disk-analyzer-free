#include "hashers.hpp"

#include <bit>

// Based on Brad Conte's public-domain SHA-256. This adaptation processes full spans
// directly and uses fixed-width unsigned words with std::rotr and explicit byte order.
namespace dafree::detail {
namespace {

constexpr std::array<std::uint32_t, 64> kRound{
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u,
    0xab1c5ed5u, 0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu,
    0x9bdc06a7u, 0xc19bf174u, 0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu,
    0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau, 0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
    0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u, 0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu,
    0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u, 0xa2bfe8a1u, 0xa81a664bu,
    0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u, 0x19a4c116u,
    0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u,
    0xc67178f2u,
};

} // namespace

// The SHA-256 schedule and digest packing use fixed, algorithm-bounded array indices.
// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers,
// cppcoreguidelines-pro-bounds-constant-array-index)
void Sha256::transform(std::span<const std::byte, block_size> block) {
    std::array<std::uint32_t, kRound.size()> schedule{};
    for (std::size_t i = 0; i < 16; ++i) {
        for (const auto byte : block.subspan(i * 4, 4))
            schedule[i] = (schedule[i] << 8u) | std::to_integer<std::uint32_t>(byte);
    }
    for (std::size_t i = 16; i < schedule.size(); ++i) {
        const auto left = schedule[i - 15], right = schedule[i - 2];
        schedule[i] = schedule[i - 16] + schedule[i - 7] +
                      (std::rotr(left, 7) ^ std::rotr(left, 18) ^ (left >> 3u)) +
                      (std::rotr(right, 17) ^ std::rotr(right, 19) ^ (right >> 10u));
    }
    auto [a, b, c, d, e, f, g, h] = words_;
    for (std::size_t i = 0; i < schedule.size(); ++i) {
        const auto left =
            (std::rotr(a, 2) ^ std::rotr(a, 13) ^ std::rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        const auto right = h + (std::rotr(e, 6) ^ std::rotr(e, 11) ^ std::rotr(e, 25)) +
                           ((e & f) ^ (~e & g)) + kRound[i] + schedule[i];
        h = g;
        g = f;
        f = e;
        e = d + right;
        d = c;
        c = b;
        b = a;
        a = left + right;
    }
    const std::array working{a, b, c, d, e, f, g, h};
    for (std::size_t i = 0; i < words_.size(); ++i)
        words_[i] += working[i];
}

void Sha256::update(std::span<const std::byte> bytes) {
    total_ += bytes.size();
    if (pending_ != 0) {
        const auto filled = std::min(bytes.size(), block_size - pending_);
        std::ranges::copy(bytes.first(filled), std::span(tail_).subspan(pending_).begin());
        bytes = bytes.subspan(filled);
        pending_ += filled;
        if (pending_ != block_size)
            return;
        transform(tail_);
        pending_ = 0;
    }
    while (bytes.size() >= block_size) {
        transform(bytes.first<block_size>());
        bytes = bytes.subspan(block_size);
    }
    std::ranges::copy(bytes, tail_.begin());
    pending_ = bytes.size();
}

auto Sha256::finish() -> ContentHash {
    tail_[pending_++] = std::byte{0x80};
    std::ranges::fill(std::span(tail_).subspan(pending_), std::byte{0});
    if (pending_ > 56) {
        transform(tail_);
        tail_.fill(std::byte{0});
    }
    const auto bits = total_ * 8u;
    for (std::size_t i = 0; i < 8; ++i)
        tail_[block_size - 1 - i] = static_cast<std::byte>(bits >> (i * 8u));
    transform(tail_);

    ContentHash result{};
    for (std::size_t i = 0; i < words_.size(); ++i)
        for (std::size_t j = 0; j < 4; ++j)
            result[i * 4 + j] = static_cast<std::uint8_t>(words_[i] >> ((3u - j) * 8u));
    return result;
}
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers,
// cppcoreguidelines-pro-bounds-constant-array-index)

} // namespace dafree::detail
