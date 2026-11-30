#include "dafree/platform.hpp"
#include "dafree/snapshot.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <doctest/doctest.h>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <random>
#include <string>
#include <vector>

namespace {
class TempDirectory {
  public:
    TempDirectory() {
        std::random_device random;
        path_ =
            std::filesystem::temp_directory_path() /
            ("dafree-snapshot-test-" + std::to_string(random()) + "-" + std::to_string(random()));
        if (!std::filesystem::create_directory(path_))
            throw std::runtime_error("temp collision");
    }
    ~TempDirectory() {
        std::error_code ignored;
        std::filesystem::remove_all(path_, ignored);
    }
    auto file() const -> std::filesystem::path { return path_ / "test.dafsnap"; }
    auto directory() const -> const std::filesystem::path & { return path_; }

  private:
    std::filesystem::path path_;
};

auto native_path(const std::filesystem::path &path) -> std::string {
    const auto encoded = path.u8string();
    return {reinterpret_cast<const char *>(encoded.data()), encoded.size()};
}
auto bytes(const std::filesystem::path &path) -> std::vector<std::byte> {
    std::ifstream input(path, std::ios::binary);
    const std::vector<char> data((std::istreambuf_iterator<char>(input)), {});
    const auto span = std::as_bytes(std::span(data));
    return {span.begin(), span.end()};
}
void write(const std::filesystem::path &path, std::span<const std::byte> data) {
    std::ofstream output(path, std::ios::binary | std::ios::trunc);
    output.write(reinterpret_cast<const char *>(data.data()),
                 static_cast<std::streamsize>(data.size()));
}
// The little-endian header and CRC32C fields have four-byte wire widths.
// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers)
auto u32(std::span<const std::byte> data, std::size_t start) -> std::uint32_t {
    std::uint32_t value = 0;
    for (unsigned i = 0; i < 4; ++i)
        value |= std::to_integer<std::uint32_t>(data[start + i]) << (8u * i);
    return value;
}
void u32(std::span<std::byte> data, std::size_t start, std::uint32_t value) {
    for (unsigned i = 0; i < 4; ++i)
        data[start + i] = static_cast<std::byte>(value >> (8u * i));
}
void checksum(std::vector<std::byte> &data) {
    u32(data, data.size() - 4,
        dafree::snapshot_detail::crc32c(std::span(data).first(data.size() - 4)));
}
auto header_text(const std::vector<std::byte> &data) -> std::string {
    return {reinterpret_cast<const char *>(data.data() + 20), u32(data, 16)};
}
auto replace_header(const std::vector<std::byte> &data, const std::string &header)
    -> std::vector<std::byte> {
    REQUIRE(data.size() >= 20);
    const auto old_header_size = u32(data, 16);
    REQUIRE(old_header_size <= data.size() - 20);
    const auto input = std::span(data);
    std::vector<std::byte> out;
    out.reserve(data.size() - old_header_size + header.size());
    for (const auto byte : input.first(20))
        out.push_back(byte);
    for (const auto byte : std::as_bytes(std::span(header)))
        out.push_back(byte);
    for (const auto byte : input.subspan(20 + old_header_size))
        out.push_back(byte);
    u32(out, 16, static_cast<std::uint32_t>(header.size()));
    checksum(out);
    return out;
}
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers)

auto fixture(std::uint32_t seed) -> dafree::Tree {
    std::mt19937 random(seed);
    const auto timestamp = [&random] { return static_cast<std::uint32_t>(random()); };
    dafree::TreeBuilder builder({"/snapshot-a", "/snapshot-b"});
    std::vector<std::string> names;
    std::vector<dafree::TreeBuilder::NewNode> nodes;
    constexpr std::size_t base_entries = 12, extra_entries = 52;
    const auto entries = base_entries + random() % extra_entries;
    names.reserve(entries);
    nodes.reserve(entries);
    for (std::size_t i = 0; i < entries; ++i) {
        names.push_back("entry-" + std::to_string(i) + ".txt");
        const auto flags = i == 0 || random() % 5 == 0 ? dafree::kDir
                           : random() % 7 == 0         ? dafree::kHidden
                                                       : 0;
        nodes.push_back({names.back(), static_cast<std::uint16_t>(flags), random(), random(),
                         timestamp(), timestamp(), timestamp(),
                         dafree::OwnerKey::posix_uid(static_cast<std::uint32_t>(i))});
    }
    const auto [first, last] = builder.add_children(1, nodes);
    for (auto id = first; id < last; ++id)
        if ((nodes[id - first].flags & dafree::kDir) != 0) {
            const std::array child{dafree::TreeBuilder::NewNode{
                "deep\"name\n.bin", dafree::kSparse, random(), random(), 0, 1, 2, {}}};
            builder.add_children(id, child);
        }
    dafree::ScanMeta meta;
    meta.started_at = -123;
    meta.finished_at = 2'000'000'000;
    meta.mode = dafree::ScanModeUsed::Mft;
    meta.host = "host-\"quoted\"";
    meta.os = dafree::platform::windows_paths() ? "Windows" : "Linux";
    meta.app_version = "test-version";
    meta.options.targets = {"/snapshot-a", "/snapshot-b"};
    meta.options.exclude.globs = {"*.tmp", "new\nline"};
    meta.options.exclude.paths = {"/skip"};
    meta.options.exclude.hidden = true;
    meta.options.threads = 3;
    meta.options.follow_symlinks = true;
    meta.options.cross_filesystems = true;
    meta.options.include_ads = true;
    meta.options.show_ntfs_metafiles = false;
    meta.options.owner = dafree::OwnerMode::Eager;
    meta.options.hardlinks = dafree::HardlinkMode::CountAll;
    meta.volumes.push_back({"/", "mock", "disk", 17, 19, 13, 4096, false, true, true, false});
    meta.issues.first.push_back({"/denied", dafree::IssueKind::AccessDenied, "denied\nmessage"});
    meta.issues.counts[0] = 1;
    meta.issues.total = 1;
    meta.cancelled = true;
    auto tree = std::move(builder).finish(std::move(meta));
    tree.set_owner(first, dafree::OwnerKey::posix_uid(42), "A user");
    return tree;
}

void identical(const dafree::Tree &a, const dafree::Tree &b) {
    REQUIRE(a.size() == b.size());
    for (dafree::NodeId id = 0; id < a.size(); ++id) {
        const auto &left = a.node(id), &right = b.node(id);
        CHECK(left.parent == right.parent);
        CHECK(left.first_child == right.first_child);
        CHECK(left.child_count == right.child_count);
        CHECK(left.name_off == right.name_off);
        CHECK(left.name_len == right.name_len);
        CHECK(left.flags == right.flags);
        CHECK(left.ext_id == right.ext_id);
        CHECK(left.size == right.size);
        CHECK(left.alloc == right.alloc);
        CHECK(left.mtime == right.mtime);
        CHECK(left.btime == right.btime);
        CHECK(left.atime == right.atime);
        CHECK(left.owner == right.owner);
        CHECK(a.counts(id).files == b.counts(id).files);
        CHECK(a.counts(id).dirs == b.counts(id).dirs);
        CHECK(a.name_bytes(id) == b.name_bytes(id));
        CHECK(a.path_bytes(id) == b.path_bytes(id));
        CHECK(a.ext(id) == b.ext(id));
        CHECK(a.owner_name(id) == b.owner_name(id));
    }
    CHECK(a.meta().started_at == b.meta().started_at);
    CHECK(a.meta().finished_at == b.meta().finished_at);
    CHECK(a.meta().host == b.meta().host);
    CHECK(a.meta().os == b.meta().os);
    CHECK(a.meta().app_version == b.meta().app_version);
    CHECK(a.meta().mode == b.meta().mode);
    CHECK(a.meta().cancelled == b.meta().cancelled);
    CHECK(a.meta().options.targets == b.meta().options.targets);
    CHECK(a.meta().options.exclude.globs == b.meta().options.exclude.globs);
    CHECK(a.meta().options.exclude.paths == b.meta().options.exclude.paths);
    CHECK(a.meta().options.exclude.hidden == b.meta().options.exclude.hidden);
    CHECK(a.meta().options.threads == b.meta().options.threads);
    CHECK(a.meta().options.follow_symlinks == b.meta().options.follow_symlinks);
    CHECK(a.meta().options.cross_filesystems == b.meta().options.cross_filesystems);
    CHECK(a.meta().options.include_ads == b.meta().options.include_ads);
    CHECK(a.meta().options.show_ntfs_metafiles == b.meta().options.show_ntfs_metafiles);
    CHECK(a.meta().options.owner == b.meta().options.owner);
    CHECK(a.meta().options.hardlinks == b.meta().options.hardlinks);
    CHECK(a.meta().issues.total == b.meta().issues.total);
    REQUIRE(a.meta().issues.first.size() == b.meta().issues.first.size());
    CHECK(a.meta().issues.first[0].path == b.meta().issues.first[0].path);
    CHECK(a.meta().issues.first[0].message == b.meta().issues.first[0].message);
    CHECK(a.meta().issues.counts == b.meta().issues.counts);
    REQUIRE(a.meta().volumes.size() == b.meta().volumes.size());
    CHECK(a.meta().volumes[0].serial == b.meta().volumes[0].serial);
    CHECK(a.meta().volumes[0].is_rotational == b.meta().volumes[0].is_rotational);
}
} // namespace

TEST_CASE("roundtrip_identical") {
    TempDirectory temporary;
    for (std::uint32_t seed = 0; seed < 200; ++seed) {
        CAPTURE(seed);
        const auto original = fixture(seed);
        dafree::save_snapshot(original, native_path(temporary.file()));
        const auto loaded = dafree::load_snapshot(native_path(temporary.file()));
        identical(original, loaded);
        CHECK_FALSE(original.is_snapshot());
        CHECK(loaded.is_snapshot());
        CHECK_FALSE(loaded.meta().foreign_names);
        const auto header = dafree::read_snapshot_header(native_path(temporary.file()));
        CHECK(header.node_count == original.size());
        CHECK(header.meta.host == original.meta().host);
        CHECK(header.root_paths.size() == 2);
    }
    CHECK(std::distance(std::filesystem::directory_iterator(temporary.directory()),
                        std::filesystem::directory_iterator{}) == 1);
}

TEST_CASE("snapshot_crc32c_standard_vector") {
    constexpr std::string_view input = "123456789";
    CHECK(dafree::snapshot_detail::crc32c(std::as_bytes(std::span(input))) == 0xE3069283u);
}

TEST_CASE("snapshot_failed_replace_preserves_destination") {
    TempDirectory temporary;
    const auto destination = temporary.file();
    REQUIRE(std::filesystem::create_directory(destination));
    const auto sentinel = destination / "sentinel";
    constexpr std::string_view contents = "existing entry";
    write(sentinel, std::as_bytes(std::span(contents)));

    CHECK_THROWS_AS(dafree::save_snapshot(fixture(1), native_path(destination)), std::system_error);
    CHECK(std::filesystem::is_directory(destination));
    CHECK(std::ranges::equal(bytes(sentinel), std::as_bytes(std::span(contents))));
    CHECK(std::distance(std::filesystem::directory_iterator(temporary.directory()),
                        std::filesystem::directory_iterator{}) == 1);
}
TEST_CASE("truncated_is_corrupt") {
    TempDirectory temporary;
    dafree::save_snapshot(fixture(0), native_path(temporary.file()));
    const auto complete = bytes(temporary.file());
    for (std::size_t length = 0; length < complete.size(); ++length)
        CHECK_THROWS_AS(dafree::snapshot_detail::decode(std::span(complete).first(length)),
                        dafree::CorruptSnapshot);
}
TEST_CASE("bad_crc_is_corrupt") {
    TempDirectory temporary;
    dafree::save_snapshot(fixture(0), native_path(temporary.file()));
    auto data = bytes(temporary.file());
    data.back() ^= std::byte{1};
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(data), dafree::CorruptSnapshot);
    write(temporary.file(), data);
    CHECK_THROWS_AS(dafree::read_snapshot_header(native_path(temporary.file())),
                    dafree::CorruptSnapshot);
}
TEST_CASE("wrong_magic") {
    TempDirectory temporary;
    dafree::save_snapshot(fixture(0), native_path(temporary.file()));
    auto data = bytes(temporary.file());
    data.front() = std::byte{'X'};
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(data), dafree::NotASnapshot);
}
TEST_CASE("future_major_version") {
    TempDirectory temporary;
    dafree::save_snapshot(fixture(0), native_path(temporary.file()));
    auto data = bytes(temporary.file());
    u32(data, 8, 2);
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(data), dafree::UnsupportedVersion);
    u32(data, 8, 1);
    u32(data, 12, 3);
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(data), dafree::UnsupportedVersion);
}
TEST_CASE("snapshot_header_unknown_keys_and_resource_limits") {
    TempDirectory temporary;
    dafree::save_snapshot(fixture(0), native_path(temporary.file()));
    auto data = bytes(temporary.file());
    auto header = header_text(data);
    header.insert(header.size() - 1, ",\"future-key\":{\"ignored\":[null,1.5,true]}");
    const auto extended = replace_header(data, header);
    CHECK_NOTHROW(dafree::snapshot_detail::decode(extended));
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(data, 32), dafree::CorruptSnapshot);
    const auto count_field = header.find("\"node_count\":");
    REQUIRE(count_field != std::string::npos);
    const auto count_start = header.find(':', count_field) + 1;
    const auto count_end = header.find(',', count_start);
    REQUIRE(count_end != std::string::npos);
    header.replace(count_start, count_end - count_start, "4000000");
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(replace_header(data, header)),
                    dafree::CorruptSnapshot);
    header.insert(0, "[");
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(replace_header(data, header)),
                    dafree::CorruptSnapshot);
}

TEST_CASE("snapshot_preserves_name_offsets_across_arena_chunks") {
    TempDirectory temporary;
    dafree::TreeBuilder builder({"/long-names"});
    constexpr std::size_t length = 65'000, files = 18;
    const std::string name(length, 'a');
    const std::vector<dafree::TreeBuilder::NewNode> entries(files, {name, 0, 0, 0, 0, 0, 0, {}});
    builder.add_children(1, entries);
    const auto original = std::move(builder).finish({});
    dafree::save_snapshot(original, native_path(temporary.file()));
    const auto loaded = dafree::load_snapshot(native_path(temporary.file()));
    for (dafree::NodeId id = 2; id < loaded.size(); ++id) {
        CHECK(loaded.node(id).name_off == original.node(id).name_off);
        CHECK(loaded.name_bytes(id) == name);
    }
}
TEST_CASE("snapshot_rejects_corrupt_zstd_even_with_valid_crc") {
    TempDirectory temporary;
    dafree::save_snapshot(fixture(0), native_path(temporary.file()));
    auto data = bytes(temporary.file());
    constexpr std::size_t prefix = 20, length_offset = 16;
    data[prefix + u32(data, length_offset)] ^= std::byte{0xFF};
    checksum(data);
    CHECK_THROWS_AS(dafree::snapshot_detail::decode(data), dafree::CorruptSnapshot);
}
TEST_CASE("snapshot_preserves_native_names_and_marks_foreign_names") {
    TempDirectory temporary;
    dafree::TreeBuilder builder({"/native"});
    const std::string invalid =
        dafree::platform::windows_paths() ? "a\xed\xa0\x80.bin" : "a\xff.bin";
    const std::array entries{dafree::TreeBuilder::NewNode{invalid, 0, 42, 64, 0, 0, 0, {}}};
    builder.add_children(1, entries);
    auto original = std::move(builder).finish({});
    dafree::save_snapshot(original, native_path(temporary.file()));
    const auto data = bytes(temporary.file());
    const auto loaded = dafree::snapshot_detail::decode(data);
    CHECK(loaded.name_bytes(2) == invalid);
    auto header = header_text(data);
    const std::string from = dafree::platform::windows_paths() ? "\"wtf8\"" : "\"posix-bytes\"";
    const std::string to = dafree::platform::windows_paths() ? "\"posix-bytes\"" : "\"wtf8\"";
    const auto position = header.find(from);
    REQUIRE(position != std::string::npos);
    header.replace(position, from.size(), to);
    const auto foreign = dafree::snapshot_detail::decode(replace_header(data, header));
    CHECK(foreign.meta().foreign_names);
    CHECK(foreign.name_bytes(2) == "a\xef\xbf\xbd.bin");
}
