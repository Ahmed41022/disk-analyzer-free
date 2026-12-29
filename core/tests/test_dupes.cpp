#include "../src/analysis/dupes/hashers.hpp"
#include "../src/analysis/dupes/pipeline.hpp"
#include "dafree/dupes.hpp"
#include "dafree/platform.hpp"

#include <doctest/doctest.h>

#include <atomic>
#include <chrono>
#include <functional>
#include <map>
#include <random>
#include <semaphore>

namespace {

using namespace std::chrono_literals;
using dafree::ContentHash;
using dafree::ContentInfo;
using dafree::DupOptions;
using dafree::HashAlgo;
using dafree::NodeId;

auto from_hex(std::string_view text) -> std::vector<std::byte> {
    constexpr std::string_view digits = "0123456789abcdef";
    std::vector<std::byte> data;
    for (std::size_t i = 0; i < text.size(); i += 2)
        data.push_back(
            static_cast<std::byte>(digits.find(text[i]) * 16 + digits.find(text[i + 1])));
    return data;
}

auto hex(ContentHash hash) -> std::string {
    constexpr std::string_view digits = "0123456789abcdef";
    std::string text;
    for (const auto byte : hash) {
        text.push_back(digits[byte >> 4u]);
        text.push_back(digits[byte & 0xfu]);
    }
    return text;
}

auto digest(HashAlgo algorithm, std::span<const std::byte> data) -> ContentHash {
    dafree::detail::ContentHasher hash(algorithm);
    while (!data.empty()) {
        const auto count = std::min<std::size_t>(19, data.size());
        hash.update(data.first(count));
        data = data.subspan(count);
    }
    return hash.finish();
}

struct Source {
    std::string bytes;
    ContentInfo info;
};

class MemFile final : public dafree::ContentFile {
  public:
    MemFile(const Source &source, std::function<void(std::uint64_t)> on_read)
        : source_(source), on_read_(std::move(on_read)) {}

    [[nodiscard]] auto info() const -> ContentInfo override { return source_.info; }

    auto read(std::uint64_t offset, std::span<std::byte> bytes) -> std::size_t override {
        const auto from =
            std::as_bytes(std::span(source_.bytes)).subspan(static_cast<std::size_t>(offset));
        const auto count = std::min(bytes.size(), from.size());
        if (on_read_)
            on_read_(offset + count);
        std::ranges::copy(from.first(count), bytes.begin());
        return count;
    }

  private:
    const Source &source_;
    std::function<void(std::uint64_t)> on_read_;
};

class MemReader final : public dafree::ContentReader {
  public:
    std::map<std::string, Source, std::less<>> entries;
    std::atomic<unsigned> opens{0};
    std::function<void(std::uint64_t)> on_read;

    auto inspect(std::string_view path) -> ContentInfo override { return entry(path).info; }

    auto open(std::string_view path) -> std::unique_ptr<dafree::ContentFile> override {
        opens.fetch_add(1, std::memory_order_relaxed);
        return std::make_unique<MemFile>(entry(path), on_read);
    }

  private:
    auto entry(std::string_view path) const -> const Source & {
        const auto slash = path.find_last_of("/\\");
        const auto it = entries.find(path.substr(slash == std::string_view::npos ? 0 : slash + 1));
        if (it == entries.end())
            throw dafree::IoError(std::string(path), dafree::IssueKind::NotFound,
                                  "test file does not exist");
        return it->second;
    }
};

struct Fixture {
    std::shared_ptr<const dafree::Tree> tree;
    std::shared_ptr<MemReader> reader;
};

auto fixture(std::vector<std::string> contents, dafree::ScanMeta meta = {}) -> Fixture {
    auto reader = std::make_shared<MemReader>();
    dafree::TreeBuilder tree({"/duplicates"});
    std::vector<dafree::TreeBuilder::NewNode> nodes;
    for (std::size_t i = 0; i < contents.size(); ++i) {
        auto name = "item-" + std::to_string(i);
        const ContentInfo info{contents[i].size(), 1, i + 1, 0, 12, 0, 1};
        const auto entry =
            reader->entries.emplace(std::move(name), Source{std::move(contents[i]), info});
        nodes.push_back({entry.first->first, 0, info.size, info.size, 12, 0, 0, std::nullopt});
    }
    tree.add_children(1, nodes);
    return {std::make_shared<const dafree::Tree>(std::move(tree).finish(std::move(meta))),
            std::move(reader)};
}

auto config() -> DupOptions {
    DupOptions options;
    options.min_size = 0;
    options.partial_bytes = 2;
    options.io_threads = 1;
    return options;
}

} // namespace

TEST_CASE("remote_duplicate_search_requires_explicit_reader") {
    dafree::ScanMeta meta;
    meta.mode = dafree::ScanModeUsed::Sftp;
    const auto input = fixture({"identical", "identical"}, std::move(meta));
    auto without_reader = dafree::start_find_duplicates(input.tree, dafree::kRoot, config());
    CHECK_THROWS_AS(without_reader.take_result(), dafree::Unsupported);

    auto with_reader =
        dafree::start_find_duplicates(input.tree, dafree::kRoot, config(), input.reader);
    CHECK(with_reader.take_result().groups.size() == 1);
}

TEST_CASE("sha256_nist_vectors") {
    // Byte-oriented CAVP SHA256ShortMsg and SHA256LongMsg vectors.
    constexpr auto cases = std::to_array<std::pair<std::string_view, std::string_view>>({
        {"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},
        {"d3", "28969cdfa74a12c82f3bad960b0b000aca2ac329deea5c2328ebc6f2ba9802c1"},
        {"3ebfb06db8c38d5ba037f1363e118550aad94606e26835a01af05078533cc25f2"
         "f39573c04b632f62f68c294ab31f2a3e2a1a0d8c2be51",
         "6595a2ef537a69ba8583dfbf7f5bec0ab1f93ce4c8ee1916eff44a93af5749c4"},
        {"2d52447d1244d2ebc28650e7b05654bad35b3a68eedc7f8515306b496d75f3e73"
         "385dd1b002625024b81a02f2fd6dffb6e6d561cb7d0bd7a",
         "cfb88d6faf2de3a69d36195acec2e255e2af2b7d933997f348e09f6ce5758360"},
        {"5a86b737eaea8ee976a0a24da63e7ed7eefad18a101c1211e2b3650c5187c2a8"
         "a650547208251f6d4237e661c7bf4c77f335390394c37fa1a9f9be836ac28509",
         "42e61e174fbb3897d6dd6cef3dd2802fe67b331953b06114a65c772859dfc1aa"},
        {"451101250ec6f26652249d59dc974b7361d571a8101cdfd36aba3b5854d3ae086"
         "b5fdd4597721b66e3c0dc5d8c606d9657d0e323283a5217d1f53f2f284f57b85"
         "c8a61ac8924711f895c5ed90ef17745ed2d728abd22a5f7a13479a462d71b56c"
         "19a74a40b655c58edfe0a188ad2cf46cbf30524f65d423c837dd1ff2bf462ac41"
         "98007345bb44dbb7b1c861298cdf61982a833afc728fae1eda2f87aa2c9480858bec",
         "3c593aa539fdcdae516cdf2f15000f6634185c88f505b39775fb9ab137a10aa2"},
    });
    for (const auto &[message, expected] : cases)
        CHECK(hex(digest(HashAlgo::Sha256, from_hex(message))) == expected);
}

TEST_CASE("blake3_official_vectors") {
    constexpr auto cases = std::to_array<std::pair<std::size_t, std::string_view>>({
        {0, "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262"},
        {63, "e9bc37a594daad83be9470df7f7b3798297c3d834ce80ba85d6e207627b7db7b"},
        {64, "4eed7141ea4a5cd4b788606bd23f46e212af9cacebacdc7d1f4c6dc7f2511b98"},
        {1024, "42214739f095a406f3fc83deb889744ac00df831c10daa55189b5d121c855af7"},
        {1025, "d00278ae47eb27b34faecf67b4fe263f82d5412916c1ffd97c8cb7fb814b8444"},
        {4096, "015094013f57a5277b59d8475c0501042c0b642e531b0a1c8f58d2163229e969"},
    });
    for (const auto &[length, expected] : cases) {
        std::vector<std::byte> data(length);
        for (std::size_t i = 0; i < length; ++i)
            data[i] = static_cast<std::byte>(i % 251);
        CHECK(hex(digest(HashAlgo::Blake3, data)) == expected);
    }
}

TEST_CASE("xxh3_reference_vectors") {
    CHECK(hex(digest(HashAlgo::Xxh3_128, {})) ==
          "99aa06d3014798d86001c324468d497f00000000000000000000000000000000");
    for (const auto length : {1u, 17u, 222u, 4096u}) {
        const std::string input(length, 'a');
        XXH128_canonical_t reference{};
        XXH128_canonicalFromHash(&reference, XXH3_128bits(input.data(), input.size()));
        ContentHash expected{};
        std::ranges::copy(reference.digest, expected.begin());
        CHECK(digest(HashAlgo::Xxh3_128, std::as_bytes(std::span(input))) == expected);
    }
}

TEST_CASE("groups_equal_content_oracle") {
    std::mt19937 rng(91);
    for (unsigned trial = 0; trial < 40; ++trial) {
        std::map<std::string, std::vector<NodeId>> groups;
        std::vector<std::string> inputs{
            "HHmiddle-A-TT", "HHmiddle-B-TT", "HHmiddle-A-TT", "distinct singleton length", "", ""};
        for (unsigned i = 0; i < 25; ++i)
            inputs.emplace_back((rng() % 10) + 1, static_cast<char>('a' + rng() % 4));
        for (std::size_t i = 0; i < inputs.size(); ++i)
            groups[inputs[i]].push_back(static_cast<NodeId>(i + 2));
        const auto data = fixture(std::move(inputs));
        auto opts = config();
        opts.io_threads = 3;
        opts.algo = static_cast<HashAlgo>(trial % 3);
        opts.verify_bytes = trial % 2 == 0;
        auto job = dafree::start_find_duplicates(data.tree, dafree::kRoot, opts, data.reader);
        const auto result = job.take_result();
        CHECK(!result.cancelled);
        CHECK(result.skipped.empty());

        std::vector<std::vector<NodeId>> expected, actual;
        std::uint64_t wasted = 0;
        for (const auto &[bytes, ids] : groups)
            if (ids.size() > 1) {
                expected.push_back(ids);
                wasted += bytes.size() * (ids.size() - 1);
            }
        for (const auto &group : result.groups)
            actual.push_back(group.files);
        std::ranges::sort(expected);
        std::ranges::sort(actual);
        CHECK(actual == expected);
        CHECK(result.wasted_bytes == wasted);
    }
}

TEST_CASE("changed_file_skipped") {
    const auto data = fixture({"contents", "contents", "contents"});
    data.reader->entries.at("item-0").info.mtime += 1;
    auto job = dafree::start_find_duplicates(data.tree, dafree::kRoot, config(), data.reader);
    const auto result = job.take_result();
    REQUIRE(result.groups.size() == 1);
    CHECK(result.groups[0].files == std::vector<NodeId>{3, 4});
    REQUIRE(result.skipped.size() == 1);
    CHECK(result.skipped.front() == std::pair{NodeId{2}, dafree::IssueKind::Changed});
}

TEST_CASE("hidden_scan_target_is_searched") {
    // Windows marks the root folder of every drive as hidden.
    auto reader = std::make_shared<MemReader>();
    dafree::TreeBuilder builder({"/drive"});
    builder.mark(1, dafree::kHidden);
    std::vector<dafree::TreeBuilder::NewNode> nodes;
    const auto add = [&](std::string name, std::uint16_t flags) {
        const ContentInfo info{4, 1, reader->entries.size() + 1, 0, 12, 0, 1};
        const auto entry = reader->entries.emplace(std::move(name), Source{"same", info});
        nodes.push_back({entry.first->first, flags, 4, 4, 12, 0, 0, std::nullopt});
    };
    add("first", 0);
    add("second", 0);
    add("secret", dafree::kHidden);
    builder.add_children(1, nodes);
    const auto tree = std::make_shared<const dafree::Tree>(std::move(builder).finish({}));
    REQUIRE((tree->node(1).flags & dafree::kHidden) != 0);

    const auto files = [&](NodeId scope, const DupOptions &options) {
        auto job = dafree::start_find_duplicates(tree, scope, options, reader);
        const auto report = job.take_result();
        return report.groups.empty() ? std::size_t{0} : report.groups.front().files.size();
    };
    auto options = config();
    CHECK(files(dafree::kRoot, options) == 2);
    CHECK(files(1, options) == 2);
    options.candidates = std::vector<NodeId>{2, 3, 4};
    CHECK(files(1, options) == 2);
    options.candidates.reset();
    options.include_hidden = true;
    CHECK(files(1, options) == 3);
}

TEST_CASE("cancel_stops_within_200ms") {
    const std::string bytes(12u << 20u, 'a');
    auto options = config();
    options.partial_bytes = 0;
    for (const bool final_read : {false, true}) {
        CAPTURE(final_read);
        std::binary_semaphore began_read{0};
        std::binary_semaphore finish_read{0};
        std::uint64_t read_end = 0;
        const auto data = fixture({bytes, bytes});
        data.reader->on_read = [&](std::uint64_t end) {
            if (read_end != 0 || (final_read && end != bytes.size()))
                return;
            read_end = end;
            began_read.release();
            finish_read.acquire();
        };
        auto job = dafree::start_find_duplicates(data.tree, dafree::kRoot, options, data.reader);
        const bool reading = began_read.try_acquire_for(2s);
        job.cancel();
        finish_read.release();
        REQUIRE(reading);
        REQUIRE(job.wait(200ms));
        const auto result = job.take_result();
        CHECK(result.cancelled);
        CHECK(result.groups.empty());
        CHECK(result.files_hashed == 0);
        CHECK(result.bytes_read == read_end);
        CHECK(data.reader->opens == 1);
    }
}

TEST_CASE("verify_bytes_splits_collision") {
    const auto data = fixture({"A", "B", "A", "B", "C"});
    auto options = config();
    const auto unverified = dafree::detail::find_duplicates_with_weak_hash(
        *data.tree, dafree::kRoot, options, *data.reader);
    REQUIRE(unverified.groups.size() == 1);
    CHECK(unverified.groups[0].files.size() == 5);
    options.verify_bytes = true;
    const auto verified = dafree::detail::find_duplicates_with_weak_hash(*data.tree, dafree::kRoot,
                                                                         options, *data.reader);
    REQUIRE(verified.groups.size() == 2);
    CHECK(verified.groups[0].files == std::vector<NodeId>{2, 4});
    CHECK(verified.groups[1].files == std::vector<NodeId>{3, 5});
}

TEST_CASE("size_and_sample_reject_without_full_read") {
    const auto data = fixture({"AAxxxZZ", "BByyyZZ", "CCzzzZZ", "unique longer"});
    auto job = dafree::start_find_duplicates(data.tree, dafree::kRoot, config(), data.reader);
    const auto result = job.take_result();
    CHECK(result.groups.empty());
    CHECK(result.bytes_read == 12);
    CHECK(result.files_hashed == 0);
    CHECK(data.reader->opens == 3);
}

TEST_CASE("same_volume_only_controls_candidate_groups") {
    const auto data = fixture({"contents", "contents", "contents"});
    data.reader->entries.at("item-0").info.dev = 2;
    auto opts = config();
    opts.same_volume_only = true;
    auto job = dafree::start_find_duplicates(data.tree, dafree::kRoot, opts, data.reader);
    const auto result = job.take_result();
    REQUIRE(result.groups.size() == 1);
    CHECK(result.groups[0].files == std::vector<NodeId>{3, 4});
    CHECK(job.progress().stage == dafree::DupStage::Done);
    CHECK_THROWS_AS(job.take_result(), std::logic_error);
}
