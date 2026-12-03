#pragma once

#include "dafree/dupes.hpp"

#include <blake3.h>
#include <xxhash.h>

namespace dafree::detail {

/// Streaming SHA-256 for file digests.
class Sha256 {
  public:
    void update(std::span<const std::byte> bytes);
    auto finish() -> ContentHash;

  private:
    static constexpr std::size_t block_size = 64;
    void transform(std::span<const std::byte, block_size> block);

    std::array<std::uint32_t, 8> words_{
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u,
    };
    std::array<std::byte, block_size> tail_{};
    std::uint64_t total_ = 0;
    std::size_t pending_ = 0;
};

/// Reuse the selected hash state across the files handled by one worker.
class ContentHasher {
  public:
    explicit ContentHasher(HashAlgo algorithm);
    void reset();
    void update(std::span<const std::byte> bytes);
    auto finish() -> ContentHash;

  private:
    struct FreeXxh {
        void operator()(XXH3_state_t *state) const noexcept;
    };

    HashAlgo algorithm_;
    blake3_hasher blake_{};
    std::unique_ptr<XXH3_state_t, FreeXxh> xxh_;
    Sha256 sha_;
};

/// Validate that the file still describes the same regular file and modification state.
bool same_content_info(const ContentInfo &before, const ContentInfo &after) noexcept;

} // namespace dafree::detail
