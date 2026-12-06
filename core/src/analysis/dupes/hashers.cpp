#include "hashers.hpp"

#include "dafree/platform.hpp"

namespace dafree {
namespace detail {

void ContentHasher::FreeXxh::operator()(XXH3_state_t *state) const noexcept {
    (void)XXH3_freeState(state);
}

ContentHasher::ContentHasher(HashAlgo algorithm) : algorithm_(algorithm) {
    if (algorithm_ == HashAlgo::Xxh3_128) {
        xxh_.reset(XXH3_createState());
        if (!xxh_)
            throw std::bad_alloc();
    }
    reset();
}

void ContentHasher::reset() {
    switch (algorithm_) {
    case HashAlgo::Blake3:
        blake3_hasher_init(&blake_);
        break;
    case HashAlgo::Xxh3_128:
        if (XXH3_128bits_reset(xxh_.get()) != XXH_OK)
            throw Error("could not reset XXH3 state");
        break;
    case HashAlgo::Sha256:
        sha_ = Sha256{};
        break;
    default:
        throw std::invalid_argument("invalid duplicate hash algorithm");
    }
}

void ContentHasher::update(std::span<const std::byte> bytes) {
    switch (algorithm_) {
    case HashAlgo::Blake3:
        blake3_hasher_update(&blake_, bytes.data(), bytes.size());
        break;
    case HashAlgo::Xxh3_128:
        if (XXH3_128bits_update(xxh_.get(), bytes.data(), bytes.size()) != XXH_OK)
            throw Error("could not update XXH3 state");
        break;
    case HashAlgo::Sha256:
        sha_.update(bytes);
        break;
    }
}

auto ContentHasher::finish() -> ContentHash {
    ContentHash result{};
    switch (algorithm_) {
    case HashAlgo::Blake3:
        blake3_hasher_finalize(&blake_, result.data(), result.size());
        break;
    case HashAlgo::Xxh3_128: {
        XXH128_canonical_t canonical{};
        XXH128_canonicalFromHash(&canonical, XXH3_128bits_digest(xxh_.get()));
        std::ranges::copy(canonical.digest, result.begin());
        break;
    }
    case HashAlgo::Sha256:
        return sha_.finish();
    }
    return result;
}

auto same_content_info(const ContentInfo &before, const ContentInfo &after) noexcept -> bool {
    return before.size == after.size && before.dev == after.dev && before.ino_lo == after.ino_lo &&
           before.ino_hi == after.ino_hi && before.mtime == after.mtime &&
           before.fraction == after.fraction;
}

} // namespace detail

auto hash_file(std::string_view path, HashAlgo algo) -> ContentHash {
    constexpr std::size_t buffer_size = 1u << 20u;
    LocalReader reader;
    auto file = reader.open(path);
    const auto before = file->info();
    detail::ContentHasher hasher(algo);
    std::vector<std::byte> buffer(buffer_size);
    for (std::uint64_t offset = 0; offset < before.size;) {
        const auto size = std::min<std::uint64_t>(buffer.size(), before.size - offset);
        const auto bytes = std::span(buffer).first(static_cast<std::size_t>(size));
        const auto actual = file->read(offset, bytes);
        if (actual == 0 || actual > bytes.size())
            throw IoError(std::string(path), IssueKind::Changed, "file changed during hashing");
        hasher.update(bytes.first(actual));
        offset += actual;
    }
    if (!detail::same_content_info(before, file->info()))
        throw IoError(std::string(path), IssueKind::Changed, "file changed during hashing");
    return hasher.finish();
}

} // namespace dafree
