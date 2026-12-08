#include "dafree/move.hpp"

#ifndef _WIN32
#include "../src/platform/posix/move_copy.hpp"
#include <sys/xattr.h>
#endif

#include <doctest/doctest.h>

#include <filesystem>
#include <fstream>
#include <random>

namespace {
namespace fs = std::filesystem;
using namespace dafree;
using namespace dafree::platform;

class TestDirectory {
  public:
    TestDirectory() {
        const auto base = fs::canonical(fs::temp_directory_path());
        std::random_device random;
        do {
            path = base / ("dafree-remove-" + std::to_string(random()));
        } while (!fs::create_directory(path));
    }

    ~TestDirectory() {
        std::error_code ignored;
        fs::remove_all(path, ignored);
    }

    TestDirectory(const TestDirectory &) = delete;
    auto operator=(const TestDirectory &) -> TestDirectory & = delete;
    TestDirectory(TestDirectory &&) = delete;
    auto operator=(TestDirectory &&) -> TestDirectory & = delete;

    fs::path path;
};

auto path_bytes(const fs::path &path) -> std::string {
#ifdef _WIN32
    const auto bytes = path.u8string();
    return {bytes.begin(), bytes.end()};
#else
    return path.native();
#endif
}

auto options_for(const PathCaptureRequest &request, bool dry_run = false) -> RemoveOptions {
    const auto captured = capture_path_nofollow(request);
    const auto copy = [](const RawEntry &entry) -> RemoveIdentity {
        return {entry.kind, entry.dev, entry.ino_lo, entry.ino_hi, entry.size, entry.mtime};
    };
    return {copy(captured.root), copy(captured.entry), dry_run};
}

#ifndef _WIN32
constexpr auto xattr_name = "user.dafree_fixture";
constexpr std::string_view xattr_value = "move fixture metadata";

void set_move_fixture_xattr(const fs::path &path) {
#ifdef __APPLE__
    REQUIRE(::setxattr(path.c_str(), xattr_name, xattr_value.data(), xattr_value.size(), 0, 0) ==
            0);
#else
    REQUIRE(::setxattr(path.c_str(), xattr_name, xattr_value.data(), xattr_value.size(), 0) == 0);
#endif
}

void check_move_fixture_xattr(const fs::path &path) {
    std::string observed(xattr_value.size(), '\0');
#ifdef __APPLE__
    const auto size = ::getxattr(path.c_str(), xattr_name, observed.data(), observed.size(), 0, 0);
#else
    const auto size = ::getxattr(path.c_str(), xattr_name, observed.data(), observed.size());
#endif
    REQUIRE(size == static_cast<ssize_t>(xattr_value.size()));
    CHECK(observed == xattr_value);
}
#endif

} // namespace

TEST_CASE("remove_tree_checks_dry_run_and_deletes_in_postorder") {
    const TestDirectory temp;
    const auto selected = temp.path / "selected";
    REQUIRE(fs::create_directories(selected / "empty"));
    std::ofstream(selected / "child") << "12345";
    const auto anchor = path_bytes(temp.path);
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};

    auto options = options_for(request, true);
    const auto preview = remove_tree_nofollow(request, options);
    REQUIRE(preview.complete);
    CHECK(preview.removed_dirs == 2);
    CHECK(preview.removed_files == 1);
    CHECK(preview.bytes == 5);
    CHECK(fs::exists(selected / "empty"));
    CHECK(fs::file_size(selected / "child") == 5);

    options.dry_run = false;
    const auto report = remove_tree_nofollow(request, options);
    CHECK(report.complete);
    CHECK(report.removed_dirs == 2);
    CHECK(report.removed_files == 1);
    CHECK(report.bytes == 5);
    CHECK_FALSE(fs::exists(selected));
    CHECK(fs::exists(temp.path));
}

TEST_CASE("remove_tree_rejects_a_replaced_entry") {
    const TestDirectory temp;
    const auto selected = temp.path / "selected";
    std::ofstream(selected) << "before";
    const auto anchor = path_bytes(temp.path);
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto options = options_for(request);
    fs::rename(selected, temp.path / "original");
    std::ofstream(selected) << "after";

    const auto report = remove_tree_nofollow(request, options);
    CHECK_FALSE(report.complete);
    REQUIRE(report.failures.size() == 1);
    CHECK(report.failures.front().kind == IssueKind::Changed);
    CHECK(fs::file_size(temp.path / "original") == 6);
    CHECK(fs::file_size(selected) == 5);
}

#ifndef _WIN32
TEST_CASE("trash_uses_a_private_directory_and_dry_run_does_not_create_it") {
    const TestDirectory temp;
    const auto scan = temp.path / "scan";
    const auto data = temp.path / "data";
    REQUIRE(fs::create_directory(scan));
    std::ofstream(scan / "with space.txt") << "retained";
    const auto anchor = path_bytes(scan);
    const auto home = path_bytes(temp.path);
    const auto data_home = path_bytes(data);
    const TrashLocations locations{.home = home, .data_home = data_home};
    const PathCaptureRequest request{.root = anchor, .relative = "with space.txt"};
    auto options = options_for(request, true);
    REQUIRE(trash_tree_nofollow(request, options, locations).complete);
    CHECK_FALSE(fs::exists(data));
    CHECK_FALSE(fs::exists(temp.path / ".Trash"));
    CHECK(fs::exists(scan / "with space.txt"));

    options.dry_run = false;
    const auto report = trash_tree_nofollow(request, options, locations);
    REQUIRE(report.complete);
    CHECK(report.removed_files == 1);
    CHECK(report.bytes == 8);
    CHECK_FALSE(fs::exists(scan / "with space.txt"));
#ifdef __APPLE__
    CHECK(fs::file_size(temp.path / ".Trash" / "with space.txt") == 8);
#else
    const auto trash = data / "Trash";
    CHECK(fs::file_size(trash / "files" / "with space.txt") == 8);
    std::ifstream metadata(trash / "info" / "with space.txt.trashinfo");
    REQUIRE(metadata.is_open());
    std::string line;
    REQUIRE(std::getline(metadata, line));
    CHECK(line == "[Trash Info]");
    REQUIRE(std::getline(metadata, line));
    CHECK(line.starts_with("Path=/"));
    CHECK(line.ends_with("/scan/with%20space.txt"));
#endif
}

TEST_CASE("remove_tree_does_not_follow_symlinks") {
    const TestDirectory temp;
    const auto scan = temp.path / "scan";
    const auto outside = temp.path / "outside";
    REQUIRE(fs::create_directories(scan / "selected"));
    REQUIRE(fs::create_directory(outside));
    std::ofstream(outside / "keep") << "not selected";
    fs::create_directory_symlink(outside, scan / "selected" / "link");
    fs::create_symlink(outside / "keep", scan / "leaf");
    const auto anchor = path_bytes(scan);

    for (const std::string_view relative : {"leaf", "selected"}) {
        const PathCaptureRequest request{.root = anchor, .relative = relative};
        const auto report = remove_tree_nofollow(request, options_for(request));
        CHECK(report.complete);
        CHECK(report.removed_files == 1);
        CHECK(report.bytes == 0);
    }
    CHECK_FALSE(fs::exists(scan / "selected"));
    CHECK_FALSE(fs::is_symlink(scan / "leaf"));
    CHECK(fs::file_size(outside / "keep") == 12);
}
#endif

TEST_CASE("move_between_owned_directories_checks_conflicts_and_dry_run") {
    const TestDirectory temp;
    const auto source = temp.path / "source";
    const auto dest = temp.path / "dest";
    REQUIRE(fs::create_directory(source));
    REQUIRE(fs::create_directory(dest));
    std::ofstream(source / "item.bin") << "payload";
    const auto anchor = path_bytes(source);
    const auto target = path_bytes(dest);
    const PathCaptureRequest request{.root = anchor, .relative = "item.bin"};
    const auto identity = capture_path_nofollow({.root = target, .relative = {}}).root;
    const MoveTarget target_path{target,
                                 {identity.kind, identity.dev, identity.ino_lo, identity.ino_hi,
                                  identity.size, identity.mtime}};
    MoveOptions options{.source = options_for(request, true)};
    const auto preview = move_tree_nofollow(request, target_path, options);
    REQUIRE(preview.complete);
    CHECK(fs::exists(source / "item.bin"));
    CHECK_FALSE(fs::exists(dest / "item.bin"));

    std::ofstream(dest / "item.bin") << "occupied";
    options.source.dry_run = false;
    const auto conflict = move_tree_nofollow(request, target_path, options);
    CHECK(conflict.conflict);
    CHECK_FALSE(conflict.complete);
    CHECK(fs::file_size(source / "item.bin") == 7);
    CHECK(fs::file_size(dest / "item.bin") == 8);

    fs::rename(dest / "item.bin", dest / "kept.bin");
    const auto moved = move_tree_nofollow(request, target_path, options);
    CHECK(moved.complete);
    CHECK(moved.removed_files == 1);
    CHECK(moved.bytes == 7);
    CHECK_FALSE(fs::exists(source / "item.bin"));
    CHECK(fs::file_size(dest / "item.bin") == 7);
    CHECK(fs::file_size(dest / "kept.bin") == 8);
}

#ifndef _WIN32
TEST_CASE("verified_posix_move_preserves_source_on_publish_conflict") {
    const TestDirectory temp;
    const auto source = temp.path / "source";
    const auto target = temp.path / "target";
    REQUIRE(fs::create_directories(source / "selected"));
    REQUIRE(fs::create_directory(target));
    std::ofstream(source / "selected" / "data") << "copied data";
    set_move_fixture_xattr(source / "selected");
    set_move_fixture_xattr(source / "selected" / "data");
    const auto outside = temp.path / "outside";
    std::ofstream(outside) << "keep outside file";
    fs::create_symlink(outside, source / "selected" / "link");
    REQUIRE(fs::create_directory(target / "selected"));
    std::ofstream(target / "selected" / "sentinel") << "existing data";
    const auto anchor = path_bytes(source);
    const auto destination = path_bytes(target);
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto input = dafree::platform::detail::open_action_path(request);
    const auto output =
        dafree::platform::detail::open_action_path({.root = destination, .relative = {}});
    const MoveOptions options{.source = options_for(request)};
    MoveReport conflict;
    dafree::platform::detail::move_across_volumes(
        input, output, {}, path_bytes(target / "selected"), options, conflict);
    REQUIRE(conflict.conflict);
    CHECK_FALSE(conflict.destination_written);
    CHECK(conflict.failures.empty());
    CHECK(fs::file_size(source / "selected" / "data") == 11);
    check_move_fixture_xattr(source / "selected" / "data");
    CHECK(fs::file_size(target / "selected" / "sentinel") == 13);

    fs::rename(target / "selected", target / "kept");
    MoveReport moved;
    dafree::platform::detail::move_across_volumes(input, output, {},
                                                  path_bytes(target / "selected"), options, moved);
    REQUIRE(moved.complete);
    CHECK(moved.destination_written);
    CHECK_FALSE(fs::exists(source / "selected"));
    CHECK(fs::file_size(target / "selected" / "data") == 11);
    check_move_fixture_xattr(target / "selected");
    check_move_fixture_xattr(target / "selected" / "data");
    CHECK(fs::read_symlink(target / "selected" / "link") == outside);
    CHECK(fs::file_size(outside) == 17);
    CHECK(fs::file_size(target / "kept" / "sentinel") == 13);
}
#endif
