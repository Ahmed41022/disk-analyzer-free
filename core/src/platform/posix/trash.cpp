#include "../remove_internal.hpp"
#include "action_path.hpp"

#include <array>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <fcntl.h>
#include <random>
#include <sys/stat.h>
#include <unistd.h>

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;

namespace {

struct TrashDirectory {
    detail::UniqueFd handle;
    bool exists;
};

struct TrashDestination {
    TrashDirectory files;
#ifndef __APPLE__
    TrashDirectory info;
    std::string original;
#endif
};

[[noreturn]] void fail(std::string_view path, int code) {
    throw IoError(std::string(path), issue_kind(code), std::strerror(code));
}

// NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
auto child_path(std::string_view parent, std::string_view name) -> std::string {
    std::string result(parent);
    if (!result.ends_with('/'))
        result.push_back('/');
    result.append(name);
    return result;
}

void require_private_directory(int directory, std::string_view display) {
    struct stat info{};
    if (::fstat(directory, &info) != 0)
        fail(display, errno);
    if (info.st_uid != ::geteuid() || (info.st_mode & (S_IRWXG | S_IRWXO)) != 0)
        fail(display, EACCES);
}

auto open_trash_directory(int parent, const std::string &component, std::string_view display,
                          bool dry_run, bool require_private) -> TrashDirectory {
    detail::UniqueFd directory(-1);
    try {
        directory.reset(detail::open_action_directory(parent, component, display).release());
    } catch (const IoError &error) {
        if (error.kind() != IssueKind::NotFound)
            throw;
        if (dry_run) {
            if (::faccessat(parent, ".", W_OK | X_OK, AT_EACCESS) != 0)
                fail(display, errno);
            return {std::move(directory), false};
        }
        if (::mkdirat(parent, component.c_str(), S_IRWXU) != 0 && errno != EEXIST)
            fail(display, errno);
        directory.reset(detail::open_action_directory(parent, component, display).release());
    }
    if (require_private) {
        require_private_directory(directory.get(), display);
        if (::faccessat(directory.get(), ".", W_OK | X_OK, AT_EACCESS) != 0)
            fail(display, errno);
    }
    return {std::move(directory), true};
}

#ifndef __APPLE__
auto open_data_directory(std::string_view path, bool dry_run) -> TrashDirectory {
    const auto parts = detail::action_path_components(path, true);
    auto root = detail::open_action_path({.root = "/", .relative = {}});
    auto directory = std::move(root.parent);
    for (const auto &part : parts) {
        auto next = open_trash_directory(directory.get(), part, path, dry_run, false);
        if (!next.exists)
            return {std::move(directory), false};
        directory.reset(next.handle.release());
    }
    return {std::move(directory), true};
}
#endif

auto same_device(const TrashDirectory &directory, std::uint64_t dev, std::string_view display)
    -> bool {
    return detail::action_entry(directory.handle.get(), ".", display).dev == dev;
}

auto containing_volume(std::string_view path) -> std::string {
    std::string mount;
    for (const auto &volume : list_volumes()) {
        if (volume.mount.size() <= mount.size())
            continue;
        if (path.starts_with(volume.mount) &&
            (volume.mount.ends_with('/') || path.size() == volume.mount.size() ||
             path[volume.mount.size()] == '/'))
            mount = volume.mount;
    }
    return mount;
}

auto is_within(std::string_view path, std::string_view directory) -> bool {
    return path.starts_with(directory) &&
           (path.size() == directory.size() || directory.ends_with('/') ||
            path[directory.size()] == '/');
}

// Trashing an entry again would free nothing and replace the record of its original place.
void refuse_trashed(const PathCapture &source, std::string_view trash) {
    if (is_within(source.path, trash))
        throw IoError(source.path, IssueKind::InvalidName, "the entry is already in the trash");
}

#ifdef __APPLE__
auto find_trash(const PathCapture &source, const TrashLocations &locations, bool dry_run)
    -> TrashDestination {
    auto home = detail::open_action_path({.root = locations.home, .relative = {}});
    if (home.capture.root.dev == source.entry.dev) {
        const auto trash = child_path(locations.home, ".Trash");
        refuse_trashed(source, trash);
        if (is_within(trash, source.path))
            fail(source.path, EINVAL);
        return {open_trash_directory(home.parent.get(), ".Trash", locations.home, dry_run, true)};
    }
    const auto mount = containing_volume(source.path);
    if (mount.empty())
        fail(source.path, EXDEV);
    auto top = detail::open_action_path({.root = mount, .relative = {}});
    if (top.capture.root.dev != source.entry.dev)
        fail(source.path, EXDEV);
    const auto trash = child_path(mount, ".Trashes");
    refuse_trashed(source, trash);
    if (is_within(trash, source.path))
        fail(source.path, EINVAL);
    auto shared = detail::open_action_directory(top.parent.get(), ".Trashes", mount);
    return {open_trash_directory(shared.get(), std::to_string(::geteuid()), mount, dry_run, true)};
}

#else
auto trash_subdirectories(TrashDirectory root, std::string original, bool dry_run)
    -> TrashDestination {
    if (!root.exists)
        return {{detail::UniqueFd(-1), false}, {detail::UniqueFd(-1), false}, std::move(original)};
    auto files = open_trash_directory(root.handle.get(), "files", original, dry_run, true);
    auto info = open_trash_directory(root.handle.get(), "info", original, dry_run, true);
    return {std::move(files), std::move(info), std::move(original)};
}

auto find_trash(const PathCapture &source, const TrashLocations &locations, bool dry_run)
    -> TrashDestination {
    const auto data = locations.data_home.empty() ? child_path(locations.home, ".local/share")
                                                  : std::string(locations.data_home);
    auto probe = open_data_directory(data, true);
    if (same_device(probe, source.entry.dev, data)) {
        const auto trash = child_path(data, "Trash");
        refuse_trashed(source, trash);
        if (is_within(trash, source.path))
            fail(source.path, EINVAL);
        auto user_data =
            dry_run || probe.exists ? std::move(probe) : open_data_directory(data, false);
        auto root = user_data.exists
                        ? open_trash_directory(user_data.handle.get(), "Trash", data, dry_run, true)
                        : TrashDirectory{detail::UniqueFd(-1), false};
        return trash_subdirectories(std::move(root), source.path, dry_run);
    }
    const auto mount = containing_volume(source.path);
    if (mount.empty())
        fail(source.path, EXDEV);
    auto top = detail::open_action_path({.root = mount, .relative = {}});
    if (top.capture.root.dev != source.entry.dev)
        fail(source.path, EXDEV);

    const auto uid = std::to_string(::geteuid());
    std::string relative = source.path.substr(mount.size());
    if (relative.starts_with('/'))
        relative.erase(0, 1);
    const auto shared_path = child_path(mount, ".Trash");
    const auto private_path = child_path(mount, ".Trash-" + uid);
    refuse_trashed(source, shared_path);
    refuse_trashed(source, private_path);
    if (!is_within(shared_path, source.path)) {
        try {
            auto shared = detail::open_action_directory(top.parent.get(), ".Trash", shared_path);
            struct stat info{};
            if (::fstat(shared.get(), &info) == 0 && (info.st_mode & S_ISVTX) != 0) {
                auto root = open_trash_directory(shared.get(), uid, shared_path, dry_run, true);
                return trash_subdirectories(std::move(root), relative, dry_run);
            }
        } catch (const IoError &) { // NOLINT(bugprone-empty-catch)
            // A shared trash that is missing or unusable does not preclude the private form.
        }
    }
    if (is_within(private_path, source.path))
        fail(source.path, EINVAL);
    auto root = open_trash_directory(top.parent.get(), ".Trash-" + uid, mount, dry_run, true);
    return trash_subdirectories(std::move(root), std::move(relative), dry_run);
}

auto trash_record(std::string_view original) -> std::string {
    std::string record = "[Trash Info]\nPath=";
    constexpr std::string_view safe =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789/._~-";
    constexpr std::string_view hex = "0123456789ABCDEF";
    constexpr unsigned int nibble_mask = 0xf;
    for (const auto value : original) {
        if (safe.find(value) != std::string_view::npos) {
            record.push_back(value);
        } else {
            const auto byte = static_cast<unsigned char>(value);
            record.push_back('%');
            record.push_back(hex.at(byte >> 4u));
            record.push_back(hex.at(byte & nibble_mask));
        }
    }
    const auto now = std::time(nullptr);
    std::tm local{};
    constexpr std::size_t date_capacity = 32;
    std::array<char, date_capacity> date{};
    if (::localtime_r(&now, &local) == nullptr ||
        std::strftime(date.data(), date.size(), "%Y-%m-%dT%H:%M:%S", &local) == 0)
        fail(original, EIO);
    record += "\nDeletionDate=";
    record += date.data();
    record.push_back('\n');
    return record;
}

// NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
void write_record(int file, std::string_view record, std::string_view display) {
    while (!record.empty()) {
        const auto written = ::write(file, record.data(), record.size());
        if (written < 0 && errno == EINTR)
            continue;
        if (written <= 0)
            fail(display, written == 0 ? EIO : errno);
        record.remove_prefix(static_cast<std::size_t>(written));
    }
    if (::fsync(file) != 0)
        fail(display, errno);
}
#endif

} // namespace

void detail::inspect_action_contents(int parent, const RawEntry &root, const std::string &display,
                                     RemoveReport &report) {
    detail::count_removed(report, root);
    if (root.kind != EntryKind::Dir)
        return;
    struct Directory {
        detail::UniqueFd handle;
        DirListing children;
        std::size_t depth;
        std::size_t next = 0;
    };
    auto selected = detail::open_action_directory(parent, root.name, display);
    const auto current = detail::action_entry(selected.get(), ".", display);
    if (!detail::same_remove_identity(current, detail::remove_identity(root), false))
        throw IoError(display, IssueKind::Changed, "trash entry identity changed");
    auto frame = [&](detail::UniqueFd handle, std::string_view path) -> Directory {
        auto children = detail::action_children(handle.get(), path);
        for (auto &issue : children.issues)
            report.failures.push_back(std::move(issue));
        return {std::move(handle), std::move(children), path.size(), 0};
    };
    std::vector<Directory> pending;
    auto path = display;
    pending.push_back(frame(std::move(selected), path));
    while (!pending.empty()) {
        auto &directory = pending.back();
        path.resize(directory.depth);
        if (directory.next == directory.children.entries.size()) {
            pending.pop_back();
            continue;
        }
        const auto &child = directory.children.entries.at(directory.next++);
        if (child.access_denied)
            continue;
        const auto display_child = child_path(path, child.name);
        if (child.kind == EntryKind::MountPoint || child.dev != root.dev) {
            report.skipped_mounts.push_back(display_child);
            continue;
        }
        detail::count_removed(report, child);
        if (child.kind == EntryKind::Dir) {
            auto opened =
                detail::open_action_directory(directory.handle.get(), child.name, display_child);
            const auto entry = detail::action_entry(opened.get(), ".", display_child);
            if (!detail::same_remove_identity(entry, detail::remove_identity(child), false))
                throw IoError(display_child, IssueKind::Changed, "trash entry identity changed");
            pending.push_back(frame(std::move(opened), display_child));
            path = display_child;
        }
    }
}

namespace {

void move_to_trash(const detail::ActionPath &source, const TrashDestination &destination) {
    const auto &path = source.capture.path;
    const auto &entry = source.capture.entry;
    if (!same_device(destination.files, entry.dev, path))
        fail(path, EXDEV);
    std::random_device random;
    constexpr unsigned int retries = 16;
    for (unsigned int attempt = 0; attempt < retries; ++attempt) {
        const auto name = attempt == 0 ? source.leaf : "dafree-" + std::to_string(random());
#ifndef __APPLE__
        if (!same_device(destination.info, entry.dev, path))
            fail(path, EXDEV);
        const auto info_name = name + ".trashinfo";
        const int file =
            // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
            ::openat(destination.info.handle.get(), info_name.c_str(),
                     O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, S_IRUSR | S_IWUSR);
        if (file < 0) {
            if (errno == EEXIST || errno == ENAMETOOLONG)
                continue;
            fail(path, errno);
        }
        detail::UniqueFd info(file);
#endif
        bool retained = false;
        try {
#ifndef __APPLE__
            write_record(info.get(), trash_record(destination.original), path);
#endif
            const auto current =
                detail::action_entry(source.parent.get(), source.leaf.c_str(), path);
            if (!detail::same_remove_identity(current, detail::remove_identity(entry), true))
                throw IoError(path, IssueKind::Changed, "trash entry identity changed");
            const int trash = destination.files.handle.get();
            if (detail::rename_action_entry(source.parent.get(), source.leaf.c_str(), trash,
                                            name.c_str()) == 0) {
                try {
                    const auto moved = detail::action_entry(trash, name.c_str(), path);
                    if (detail::same_remove_identity(moved, detail::remove_identity(entry), true))
                        return;
                } catch (const IoError &) { // NOLINT(bugprone-empty-catch)
                    // A failed recheck is also unsafe. Attempt the same exclusive rollback.
                }
                retained = detail::rename_action_entry(trash, name.c_str(), source.parent.get(),
                                                       source.leaf.c_str()) != 0;
                throw IoError(
                    path, IssueKind::Changed,
                    retained
                        ? "entry retained in the trash because its original name is unavailable"
                        : "trash entry identity changed");
            }
            const int code = errno;
            if (code != EEXIST && code != ENAMETOOLONG)
                fail(path, code);
        } catch (...) {
#ifndef __APPLE__
            if (!retained && ::unlinkat(destination.info.handle.get(), info_name.c_str(), 0) != 0)
                fail(path, errno);
#endif
            throw;
        }
#ifndef __APPLE__
        if (::unlinkat(destination.info.handle.get(), info_name.c_str(), 0) != 0)
            fail(path, errno);
#endif
    }
    fail(path, EEXIST);
}

} // namespace

auto trash_tree_nofollow(const PathCaptureRequest &request, const RemoveOptions &options,
                         const TrashLocations &locations) -> RemoveReport {
    RemoveReport report;
    try {
        if (request.relative.empty())
            throw IoError(std::string(request.root), IssueKind::InvalidName,
                          "a scan anchor cannot be trashed");
        const auto source = detail::open_action_path(request);
        const auto &captured = source.capture;
        if (!detail::same_remove_identity(captured.root, options.root, false))
            throw IoError(std::string(request.root), IssueKind::Changed, "action anchor changed");
        if (captured.crossed_mount || captured.entry.kind == EntryKind::MountPoint) {
            report.skipped_mounts.push_back(captured.path);
            return report;
        }
        if (!detail::same_remove_identity(captured.entry, options.entry, true))
            throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");

        detail::require_action_directory_write(source.parent.get(), captured.path);
        detail::inspect_action_contents(source.parent.get(), captured.entry, captured.path, report);
        if (report.failures.empty() && report.skipped_mounts.empty()) {
            std::optional<TrashDestination> destination;
            try {
                destination.emplace(find_trash(captured, locations, options.dry_run));
            } catch (const IoError &) {
                report.trash_unavailable = true;
                throw;
            }
            if (!options.dry_run)
                move_to_trash(source, *destination);
            report.complete = true;
        }
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, request.relative);
    }
    if (!report.complete) {
        report.removed_files = 0;
        report.removed_dirs = 0;
        report.bytes = 0;
    }
    return report;
}

} // namespace dafree::platform
