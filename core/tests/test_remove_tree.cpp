#include "dafree/move.hpp"

#ifndef _WIN32
#include "../src/platform/posix/move_copy.hpp"
#include <sys/stat.h>
#include <sys/xattr.h>
#include <unistd.h>
#endif

#include <doctest/doctest.h>

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <optional>
#include <random>
#include <tuple>
#include <vector>

namespace {
namespace fs = std::filesystem;
using namespace dafree;
using namespace dafree::platform;

class TestDirectory {
  public:
    explicit TestDirectory(const fs::path &parent = fs::temp_directory_path()) {
        const auto base = fs::canonical(parent);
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

// The tests below interrupt an action at the worst moment. Whatever happens, every file
// that was not reported as removed must still exist with its contents.
namespace {
namespace action = dafree::platform::detail;

auto contents(const fs::path &path) -> std::string {
    std::ifstream file(path);
    return {std::istreambuf_iterator<char>(file), {}};
}

auto names(const fs::path &directory) -> std::vector<std::string> {
    std::vector<std::string> result;
    for (const auto &item : fs::directory_iterator(directory))
        result.push_back(item.path().filename().native());
    std::ranges::sort(result);
    return result;
}

auto dispose(const fs::path &path, const action::RemovalGuard &guard) -> RemoveReport {
    const auto folder = path_bytes(path.parent_path());
    const auto parent = action::open_action_path({.root = folder, .relative = {}});
    const auto entry =
        action::action_entry(parent.parent.get(), path.filename().c_str(), path_bytes(path));
    RemoveReport report;
    report.complete =
        action::dispose_action_tree(parent.parent.get(), entry, path_bytes(path), report, guard);
    return report;
}

auto directory_target(const std::string &path) -> MoveTarget {
    const auto root = capture_path_nofollow({.root = path, .relative = {}}).root;
    return {path, {root.kind, root.dev, root.ino_lo, root.ino_hi, root.size, root.mtime}};
}

#ifdef __linux__
/// A directory on another volume, or nothing if there is no shared memory disk.
auto other_volume(const fs::path &first) -> std::optional<fs::path> {
    const fs::path shared("/dev/shm");
    struct stat one{}, two{};
    if (::stat(shared.c_str(), &one) != 0 || ::stat(first.c_str(), &two) != 0 ||
        one.st_dev == two.st_dev || ::access(shared.c_str(), W_OK | X_OK) != 0)
        return std::nullopt;
    return shared;
}
#endif

} // namespace

TEST_CASE("interrupted_removal_restores_the_entry") {
    const TestDirectory temp;
    const auto selected = temp.path / "selected";
    std::ofstream(selected) << "important";
    const auto report = dispose(
        selected, [&](int, const RawEntry &, std::string_view display, action::RemovalPhase) {
            // The entry has left its place, so this is the last check before it is destroyed.
            if (!fs::exists(selected))
                throw IoError(std::string(display), IssueKind::Changed, "interrupted");
        });
    CHECK_FALSE(report.complete);
    CHECK(report.removed_files == 0);
    CHECK(report.partial_removals.empty());
    REQUIRE(report.failures.size() == 1);
    CHECK(report.failures.front().path == path_bytes(selected));
    CHECK(contents(selected) == "important");
    CHECK(names(temp.path) == std::vector<std::string>{"selected"});
}

TEST_CASE("interrupted_removal_reports_where_the_entry_is_if_its_name_was_taken") {
    const TestDirectory temp;
    const auto selected = temp.path / "selected";
    std::ofstream(selected) << "important";
    const auto report = dispose(
        selected, [&](int, const RawEntry &, std::string_view display, action::RemovalPhase) {
            if (!fs::exists(selected)) {
                std::ofstream(selected) << "newcomer";
                throw IoError(std::string(display), IssueKind::Changed, "interrupted");
            }
        });
    CHECK_FALSE(report.complete);
    CHECK(report.removed_files == 0);
    REQUIRE(report.failures.size() == 1);
    CHECK(report.failures.front().path != path_bytes(selected));
    CHECK(contents(report.failures.front().path) == "important");
    CHECK(contents(selected) == "newcomer");
}

TEST_CASE("removal_keeps_a_file_that_was_replaced_after_the_check") {
    const TestDirectory temp;
    const auto selected = temp.path / "selected";
    std::ofstream(selected) << "important";
    const auto report =
        dispose(selected, [&](int, const RawEntry &, std::string_view, action::RemovalPhase) {
            fs::rename(selected, temp.path / "original");
            std::ofstream(selected) << "replacement";
        });
    CHECK_FALSE(report.complete);
    REQUIRE(report.failures.size() == 1);
    CHECK(report.failures.front().kind == IssueKind::Changed);
    CHECK(contents(temp.path / "original") == "important");
    CHECK(contents(selected) == "replacement");
}

TEST_CASE("removal_keeps_a_file_that_arrives_in_a_folder_at_the_last_moment") {
    const TestDirectory temp;
    const auto selected = temp.path / "selected";
    REQUIRE(fs::create_directory(selected));
    std::ofstream(selected / "child") << "12345";
    const auto report = dispose(selected, [&](int directory, const RawEntry &entry,
                                              std::string_view, action::RemovalPhase phase) {
        if (entry.kind != EntryKind::Dir || phase != action::RemovalPhase::BeforeUnlink)
            return;
        const auto folder = action::open_action_directory(directory, "entry", "entry");
        REQUIRE(::symlinkat("arrived", folder.get(), "late") == 0);
    });
    CHECK_FALSE(report.complete);
    CHECK(report.removed_files == 1);
    CHECK(report.removed_dirs == 0);
    CHECK(report.partial_removals == std::vector<std::string>{path_bytes(selected / "child")});
    CHECK(report.failures.size() == 1);
    CHECK(fs::read_symlink(selected / "late") == "arrived");
}

TEST_CASE("protected_folders_stop_actions_without_losing_files") {
    if (::geteuid() == 0) {
        MESSAGE("root ignores permissions");
        return;
    }
    const TestDirectory temp;
    const auto selected = temp.path / "scan" / "selected";
    const auto locked = selected / "deep" / "locked";
    const auto target = path_bytes(temp.path / "target");
    REQUIRE(fs::create_directories(locked));
    REQUIRE(fs::create_directory(target));
    std::ofstream(locked / "kept") << "important";
    std::ofstream(selected / "child") << "12345";
    fs::permissions(locked, fs::perms::none);
    const auto anchor = path_bytes(temp.path / "scan");
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto options = options_for(request);

    // Moving and trashing check everything first, so they change nothing.
    const auto moved = move_tree_nofollow(request, directory_target(target), {.source = options});
    CHECK_FALSE(moved.complete);
    CHECK_FALSE(moved.failures.empty());
    CHECK(names(target).empty());
    const auto home = path_bytes(temp.path);
    const auto trashed = trash_tree_nofollow(request, options, {.home = home, .data_home = {}});
    CHECK_FALSE(trashed.complete);
    CHECK_FALSE(trashed.failures.empty());
    CHECK(trashed.removed_files == 0);
    CHECK(contents(selected / "child") == "12345");

    // Permanent removal deletes what it can and names what it could not.
    const auto report = remove_tree_nofollow(request, options);
    fs::permissions(locked, fs::perms::owner_all);
    CHECK_FALSE(report.complete);
    CHECK(report.removed_files == 1);
    CHECK(report.removed_dirs == 0);
    REQUIRE_FALSE(report.failures.empty());
    CHECK(report.failures.front().kind == IssueKind::AccessDenied);
    CHECK(report.failures.front().path == path_bytes(locked));
    CHECK(contents(locked / "kept") == "important");
}

TEST_CASE("actions_refuse_scan_targets_and_changed_plans") {
    const TestDirectory temp;
    const auto scan = temp.path / "scan";
    REQUIRE(fs::create_directory(scan));
    std::ofstream(scan / "selected") << "important";
    const auto anchor = path_bytes(scan);
    const auto home = path_bytes(temp.path);
    const auto run = [&](std::string_view relative, const RemoveOptions &options) {
        const PathCaptureRequest request{.root = anchor, .relative = relative};
        return std::vector<RemoveReport>{
            remove_tree_nofollow(request, options),
            trash_tree_nofollow(request, options, {.home = home, .data_home = {}}),
            move_tree_nofollow(request, directory_target(home), {.source = options})};
    };
    const auto valid = options_for({.root = anchor, .relative = "selected"});
    auto anchor_changed = valid;
    ++anchor_changed.root.ino_lo;
    auto entry_changed = valid;
    ++entry_changed.entry.size;
    const std::vector<std::tuple<std::string_view, RemoveOptions, IssueKind>> cases{
        {"", valid, IssueKind::InvalidName},
        {"selected", anchor_changed, IssueKind::Changed},
        {"selected", entry_changed, IssueKind::Changed}};
    for (const auto &[relative, options, kind] : cases) {
        for (const auto &report : run(relative, options)) {
            CHECK_FALSE(report.complete);
            REQUIRE(report.failures.size() == 1);
            CHECK(report.failures.front().kind == kind);
        }
    }
    CHECK(contents(scan / "selected") == "important");
    CHECK(names(temp.path) == std::vector<std::string>{"scan"});
}

#ifdef __linux__
TEST_CASE("actions_skip_mounted_volumes") {
    // A dry run cannot change anything, even if the check under test were broken.
    const PathCaptureRequest request{.root = "/", .relative = "proc"};
    const auto options = options_for(request, true);
    const std::string target = "/";
    for (const auto &report :
         {remove_tree_nofollow(request, options),
          trash_tree_nofollow(request, options, {.home = "/", .data_home = {}}),
          static_cast<RemoveReport>(
              move_tree_nofollow(request, directory_target(target), {.source = options}))}) {
        CHECK_FALSE(report.complete);
        CHECK(report.skipped_mounts == std::vector<std::string>{"/proc"});
    }
}
#endif

TEST_CASE("trash_keeps_folders_and_entries_with_equal_names") {
    const TestDirectory temp;
    const auto scan = temp.path / "scan";
    const auto anchor = path_bytes(scan);
    const auto home = path_bytes(temp.path);
    const auto data_home = path_bytes(temp.path / "data");
    const TrashLocations locations{.home = home, .data_home = data_home};
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    for (const std::string_view text : {"first", "again"}) {
        REQUIRE(fs::create_directories(scan / "selected" / "nested"));
        std::ofstream(scan / "selected" / "nested" / "file") << text;
        const auto report = trash_tree_nofollow(request, options_for(request), locations);
        REQUIRE(report.complete);
        CHECK(report.removed_dirs == 2);
        CHECK(report.removed_files == 1);
        CHECK(report.bytes == 5);
        CHECK(names(scan).empty());
    }
#ifndef __APPLE__
    const auto trash = temp.path / "data" / "Trash";
    const auto kept = names(trash / "files");
    REQUIRE(kept.size() == 2);
    CHECK(names(trash / "info").size() == 2);
    CHECK(contents(trash / "files" / "selected" / "nested" / "file") == "first");
    const auto renamed = kept.front() == "selected" ? kept.back() : kept.front();
    CHECK(contents(trash / "files" / renamed / "nested" / "file") == "again");
    CHECK(fs::exists(trash / "info" / (renamed + ".trashinfo")));

    // Trashing an entry again would free nothing and lose the record of its original place.
    const auto record = contents(trash / "info" / "selected.trashinfo");
    CHECK(record.find("/scan/selected") != std::string::npos);
    const auto files = path_bytes(trash / "files");
    const PathCaptureRequest nested{.root = files, .relative = "selected"};
    for (const bool dry_run : {true, false}) {
        const auto again = trash_tree_nofollow(nested, options_for(nested, dry_run), locations);
        CHECK_FALSE(again.complete);
        CHECK(again.trash_unavailable);
    }
    CHECK(names(trash / "files") == kept);
    CHECK(contents(trash / "info" / "selected.trashinfo") == record);

    // Other users could read or replace files in a trash with open permissions.
    fs::permissions(trash, fs::perms::owner_all | fs::perms::group_all);
    std::ofstream(scan / "selected") << "important";
    const auto open = trash_tree_nofollow(request, options_for(request), locations);
    CHECK(open.trash_unavailable);
    CHECK(contents(scan / "selected") == "important");
#else
    const auto trash = path_bytes(temp.path / ".Trash");
    const auto kept = names(trash);
    CHECK(kept.size() == 2);
    const PathCaptureRequest nested{.root = trash, .relative = "selected"};
    CHECK(trash_tree_nofollow(nested, options_for(nested), locations).trash_unavailable);
    CHECK(names(trash) == kept);
#endif
}

#ifdef __linux__
TEST_CASE("trash_on_another_volume_is_previewed_without_creating_it") {
    const TestDirectory temp;
    const auto volume = other_volume(temp.path);
    if (!volume) {
        MESSAGE("no second volume is available");
        return;
    }
    const TestDirectory remote(*volume);
    const auto trash = *volume / (".Trash-" + std::to_string(::geteuid()));
    const bool existed = fs::exists(trash);
    std::ofstream(remote.path / "selected") << "important";
    const auto anchor = path_bytes(remote.path);
    const auto home = path_bytes(temp.path);
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto report =
        trash_tree_nofollow(request, options_for(request, true), {.home = home, .data_home = home});
    CHECK(report.complete);
    CHECK(fs::exists(trash) == existed);
    CHECK(contents(remote.path / "selected") == "important");
}

TEST_CASE("move_to_another_volume_copies_then_removes_the_source") {
    const TestDirectory temp;
    const auto volume = other_volume(temp.path);
    if (!volume) {
        MESSAGE("no second volume is available");
        return;
    }
    const TestDirectory remote(*volume);
    REQUIRE(fs::create_directories(temp.path / "selected" / "nested"));
    std::ofstream(temp.path / "selected" / "nested" / "file") << "important";
    const auto anchor = path_bytes(temp.path);
    const auto target = path_bytes(remote.path);
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto report =
        move_tree_nofollow(request, directory_target(target), {.source = options_for(request)});
    CHECK(report.complete);
    CHECK(report.destination_written);
    CHECK(names(temp.path).empty());
    CHECK(names(remote.path) == std::vector<std::string>{"selected"});
    CHECK(contents(remote.path / "selected" / "nested" / "file") == "important");
}
#endif

TEST_CASE("move_refuses_a_destination_inside_the_selection") {
    const TestDirectory temp;
    const auto inside = temp.path / "selected" / "inside";
    REQUIRE(fs::create_directories(inside));
    const auto anchor = path_bytes(temp.path);
    const auto target = path_bytes(inside);
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto report =
        move_tree_nofollow(request, directory_target(target), {.source = options_for(request)});
    CHECK_FALSE(report.complete);
    REQUIRE(report.failures.size() == 1);
    CHECK(report.failures.front().kind == IssueKind::InvalidName);
    CHECK(fs::is_directory(inside));
}

TEST_CASE("overwriting_a_filled_folder_keeps_both_folders") {
    const TestDirectory temp;
    REQUIRE(fs::create_directories(temp.path / "scan" / "selected"));
    REQUIRE(fs::create_directories(temp.path / "target" / "selected"));
    std::ofstream(temp.path / "scan" / "selected" / "file") << "important";
    std::ofstream(temp.path / "target" / "selected" / "other") << "existing";
    const auto anchor = path_bytes(temp.path / "scan");
    const auto target = path_bytes(temp.path / "target");
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto report = move_tree_nofollow(request, directory_target(target),
                                           {.source = options_for(request), .overwrite = true});
    CHECK_FALSE(report.complete);
    CHECK_FALSE(report.destination_written);
    CHECK(report.failures.size() == 1);
    CHECK(names(temp.path / "scan") == std::vector<std::string>{"selected"});
    CHECK(contents(temp.path / "scan" / "selected" / "file") == "important");
    CHECK(contents(temp.path / "target" / "selected" / "other") == "existing");
}

TEST_CASE("copying_move_stops_if_either_side_changes") {
    const TestDirectory temp;
    const auto source = temp.path / "scan" / "selected";
    REQUIRE(fs::create_directory(temp.path / "scan"));
    REQUIRE(fs::create_directory(temp.path / "target"));
    const auto existing_file = temp.path / "target" / "selected";
    std::ofstream(source) << "important";
    std::ofstream(existing_file) << "existing";
    const auto anchor = path_bytes(temp.path / "scan");
    const auto target = path_bytes(temp.path / "target");
    const PathCaptureRequest request{.root = anchor, .relative = "selected"};
    const auto output = action::open_action_path({.root = target, .relative = {}});
    const auto move = [&](const action::ActionPath &input, const RawEntry &existing) {
        MoveReport report;
        action::move_across_volumes(input, output, existing, path_bytes(existing_file),
                                    {.source = options_for(request), .overwrite = true}, report);
        return report;
    };
    const auto current =
        action::action_entry(output.parent.get(), "selected", path_bytes(existing_file));
    const auto input = action::open_action_path(request);

    auto stale = current;
    ++stale.size;
    CHECK_THROWS_AS(move(input, stale), IoError);
    CHECK(contents(source) == "important");
    CHECK(contents(existing_file) == "existing");

    std::ofstream(source, std::ios::app) << " and newer";
    CHECK_THROWS_AS(move(input, current), IoError);
    CHECK(contents(source) == "important and newer");
    CHECK(contents(existing_file) == "existing");
    // Neither attempt may leave a private working folder behind.
    CHECK(names(temp.path / "scan") == std::vector<std::string>{"selected"});
    CHECK(names(temp.path / "target") == std::vector<std::string>{"selected"});

    const auto report = move(action::open_action_path(request), current);
    CHECK(report.complete);
    CHECK_FALSE(fs::exists(source));
    CHECK(contents(existing_file) == "important and newer");
}
#endif
