#include "../remove_internal.hpp"
#include "action_path.hpp"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <random>
#include <sys/stat.h>
#include <unistd.h>
#include <utility>

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;

namespace {

struct DirectoryFrame {
    detail::UniqueFd directory;
    RawEntry entry;
    DirListing children;
    std::size_t path_length;
    std::size_t removal_start;
    std::size_t next = 0;
    bool kept_child = false;
};

// NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
auto append_path(std::string_view parent, std::string_view child) -> std::string {
    std::string path(parent);
    path.push_back('/');
    path.append(child);
    return path;
}

void check_current(const RawEntry &actual, const RawEntry &expected, std::string_view display) {
    if (!detail::same_remove_identity(actual, detail::remove_identity(expected), true)) {
        throw IoError(std::string(display), IssueKind::Changed, "action entry identity changed");
    }
}

class RemovalDirectory {
  public:
    RemovalDirectory(int parent, std::string_view display) : parent_(parent), directory_(-1) {
        std::random_device random;
        constexpr unsigned int retries = 16;
        for (unsigned int attempt = 0; attempt < retries; ++attempt) {
            name_ = ".dafree-remove-" + std::to_string(random());
            if (::mkdirat(parent_, name_.c_str(), S_IRWXU) == 0) {
                try {
                    directory_.reset(
                        detail::open_action_directory(parent_, name_, display).release());
                    struct stat metadata{};
                    if (::fstat(directory_.get(), &metadata) != 0) {
                        const int code = errno;
                        throw IoError(std::string(display), issue_kind(code), std::strerror(code));
                    }
                    if (metadata.st_uid != ::geteuid() ||
                        (metadata.st_mode & (S_IRWXG | S_IRWXO)) != 0)
                        throw IoError(std::string(display), IssueKind::Changed,
                                      "removal directory is no longer private");
                    const auto root = display.substr(0, display.rfind('/'));
                    recovery_ = append_path(append_path(root, name_), "entry");
                } catch (...) {
                    cleanup();
                    throw;
                }
                return;
            }
            if (errno != EEXIST) {
                const int code = errno;
                throw IoError(std::string(display), issue_kind(code), std::strerror(code));
            }
        }
        throw IoError(std::string(display), IssueKind::Io,
                      "cannot create a private removal directory");
    }

    ~RemovalDirectory() { cleanup(); }
    RemovalDirectory(const RemovalDirectory &) = delete;
    auto operator=(const RemovalDirectory &) -> RemovalDirectory & = delete;
    RemovalDirectory(RemovalDirectory &&) = delete;
    auto operator=(RemovalDirectory &&) -> RemovalDirectory & = delete;

    void remove(int parent, const RawEntry &expected, std::string_view display) const {
        constexpr const char *staged_name = "entry";
        const int directory = directory_.get();
        if (detail::rename_action_entry(parent, expected.name.c_str(), directory, staged_name) !=
            0) {
            const int code = errno;
            throw IoError(std::string(display), issue_kind(code), std::strerror(code));
        }
        try {
            // The final unlink uses a name in a private directory. If the source name was
            // replaced before the rename, revalidation stops before anything is destroyed.
            const auto current = detail::action_entry(directory, staged_name, display);
            check_current(current, expected, display);
            const int flags = current.kind == EntryKind::Dir ? AT_REMOVEDIR : 0;
            if (::unlinkat(directory, staged_name, flags) != 0) {
                const int code = errno;
                throw IoError(std::string(display), issue_kind(code), std::strerror(code));
            }
        } catch (...) {
            if (detail::rename_action_entry(directory, staged_name, parent,
                                            expected.name.c_str()) != 0)
                throw IoError(recovery_, IssueKind::Changed,
                              "entry retained in the private directory because its original name "
                              "is unavailable");
            throw;
        }
    }

  private:
    void cleanup() const noexcept {
        struct stat opened{}, named{};
        if (::fstat(directory_.get(), &opened) == 0 && opened.st_uid == ::geteuid() &&
            ::fstatat(parent_, name_.c_str(), &named, AT_SYMLINK_NOFOLLOW) == 0 &&
            opened.st_dev == named.st_dev && opened.st_ino == named.st_ino)
            ::unlinkat(parent_, name_.c_str(), AT_REMOVEDIR);
    }

    int parent_;
    detail::UniqueFd directory_;
    std::string name_, recovery_;
};

auto open_frame(int parent, RawEntry entry, std::string_view display, RemoveReport &report)
    -> DirectoryFrame {
    auto directory = detail::open_action_directory(parent, entry.name, display);
    check_current(detail::action_entry(directory.get(), ".", display), entry, display);
    auto contents = detail::action_children(directory.get(), display);
    for (auto &issue : contents.issues)
        report.failures.push_back(std::move(issue));
    const auto keep = contents.partial;
    return {std::move(directory),
            std::move(entry),
            std::move(contents),
            display.size(),
            report.partial_removals.size(),
            0,
            keep};
}

auto remove_entry(int parent, const RawEntry &expected, std::string_view display,
                  const RemovalDirectory *staging, RemoveReport &report) -> bool {
    try {
        detail::require_action_directory_write(parent, display);
        const auto current = detail::action_entry(parent, expected.name.c_str(), display);
        check_current(current, expected, display);
        if (staging != nullptr) {
            report.partial_removals.emplace_back(display);
            try {
                staging->remove(parent, expected, display);
            } catch (...) {
                report.partial_removals.pop_back();
                throw;
            }
        }
        detail::count_removed(report, current);
        return true;
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, display);
        return false;
    }
}

auto remove_descendants(int parent, const RawEntry &root, std::string path,
                        const RemovalDirectory *staging, RemoveReport &report) -> bool {
    std::vector<DirectoryFrame> frames;
    frames.push_back(open_frame(parent, root, path, report));
    while (!frames.empty()) {
        auto &frame = frames.back();
        path.resize(frame.path_length);
        if (frame.next < frame.children.entries.size()) {
            const auto &child = frame.children.entries.at(frame.next++);
            if (child.access_denied) {
                frame.kept_child = true;
                continue;
            }
            const auto display = append_path(path, child.name);
            if (child.kind == EntryKind::MountPoint || child.dev != root.dev) {
                report.skipped_mounts.push_back(display);
                frame.kept_child = true;
                continue;
            }
            if (child.kind == EntryKind::Dir) {
                try {
                    frames.push_back(open_frame(frame.directory.get(), child, display, report));
                    path = display;
                } catch (const IoError &error) {
                    detail::append_remove_failure(report, error, display);
                    frame.kept_child = true;
                }
            } else if (!remove_entry(frame.directory.get(), child, display, staging, report)) {
                frame.kept_child = true;
            }
            continue;
        }

        const int directory =
            frames.size() == 1 ? parent : frames[frames.size() - 2].directory.get();
        const bool removed =
            !frame.kept_child && remove_entry(directory, frame.entry, path, staging, report);
        if (removed && staging != nullptr)
            detail::collapse_removed_subtree(report, frame.removal_start);
        frames.pop_back();
        if (frames.empty())
            return removed;
        if (!removed)
            frames.back().kept_child = true;
    }
    return false;
}

} // namespace

auto remove_tree_nofollow(const PathCaptureRequest &request, const RemoveOptions &options)
    -> RemoveReport {
    RemoveReport report;
    try {
        if (request.relative.empty())
            throw IoError(std::string(request.root), IssueKind::InvalidName,
                          "a scan anchor cannot be removed");
        auto location = detail::open_action_path(request);
        const auto &captured = location.capture;
        if (!detail::same_remove_identity(captured.root, options.root, false))
            throw IoError(std::string(request.root), IssueKind::Changed, "action anchor changed");
        if (captured.crossed_mount || captured.entry.kind == EntryKind::MountPoint) {
            report.skipped_mounts.push_back(captured.path);
            return report;
        }
        if (!detail::same_remove_identity(captured.entry, options.entry, true))
            throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");
        const int parent = location.parent.get();
        detail::require_action_directory_write(parent, captured.path);
        std::optional<RemovalDirectory> staging;
        if (!options.dry_run)
            staging.emplace(parent, captured.path);
        const auto *work = staging ? &*staging : nullptr;
        report.complete =
            captured.entry.kind == EntryKind::Dir
                ? remove_descendants(parent, captured.entry, captured.path, work, report)
                : remove_entry(parent, captured.entry, captured.path, work, report);
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, request.relative);
    }
    if (report.complete)
        report.partial_removals.clear();
    return report;
}

} // namespace dafree::platform
