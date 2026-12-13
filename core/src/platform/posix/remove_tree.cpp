#include "../remove_internal.hpp"
#include "action_path.hpp"
#include "action_workspace.hpp"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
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
    RemovalDirectory(int parent, std::string_view display)
        : workspace_(parent, display),
          recovery_(append_path(
              append_path(display.substr(0, display.rfind('/')), workspace_.name()), "entry")) {}

    void remove(int parent, const RawEntry &expected, std::string_view display,
                const detail::RemovalGuard &guard) const {
        constexpr const char *staged_name = "entry";
        const int directory = workspace_.get();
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
            if (guard)
                guard(directory, current, display, detail::RemovalPhase::BeforeUnlink);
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
    detail::ActionWorkspace workspace_;
    std::string recovery_;
};

auto open_frame(int parent, RawEntry entry, std::string_view display, RemoveReport &report,
                const detail::RemovalGuard &guard) -> DirectoryFrame {
    if (guard)
        guard(parent, entry, display, detail::RemovalPhase::BeforeChildren);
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
                  const RemovalDirectory *staging, RemoveReport &report,
                  const detail::RemovalGuard &guard) -> bool {
    try {
        if (guard && expected.kind != EntryKind::Dir)
            guard(parent, expected, display, detail::RemovalPhase::BeforeUnlink);
        detail::require_action_directory_write(parent, display);
        const auto current = detail::action_entry(parent, expected.name.c_str(), display);
        check_current(current, expected, display);
        if (staging != nullptr) {
            report.partial_removals.emplace_back(display);
            try {
                staging->remove(parent, expected, display, guard);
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
                        const RemovalDirectory *staging, RemoveReport &report,
                        const detail::RemovalGuard &guard) -> bool {
    std::vector<DirectoryFrame> frames;
    frames.push_back(open_frame(parent, root, path, report, guard));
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
                    frames.push_back(
                        open_frame(frame.directory.get(), child, display, report, guard));
                    path = display;
                } catch (const IoError &error) {
                    detail::append_remove_failure(report, error, display);
                    frame.kept_child = true;
                }
            } else if (!remove_entry(frame.directory.get(), child, display, staging, report,
                                     guard)) {
                frame.kept_child = true;
            }
            continue;
        }

        const int directory =
            frames.size() == 1 ? parent : frames[frames.size() - 2].directory.get();
        const bool removed =
            !frame.kept_child && remove_entry(directory, frame.entry, path, staging, report, guard);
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

auto detail::dispose_action_tree(int parent, const RawEntry &entry, const std::string &path,
                                 RemoveReport &report, const RemovalGuard &guard) -> bool {
    require_action_directory_write(parent, path);
    RemovalDirectory staging(parent, path);
    return entry.kind == EntryKind::Dir
               ? remove_descendants(parent, entry, path, &staging, report, guard)
               : remove_entry(parent, entry, path, &staging, report, guard);
}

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
        if (!options.dry_run) {
            report.complete =
                detail::dispose_action_tree(parent, captured.entry, captured.path, report);
        } else {
            detail::require_action_directory_write(parent, captured.path);
            report.complete =
                captured.entry.kind == EntryKind::Dir
                    ? remove_descendants(parent, captured.entry, captured.path, nullptr, report, {})
                    : remove_entry(parent, captured.entry, captured.path, nullptr, report, {});
        }
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, request.relative);
    }
    if (report.complete)
        report.partial_removals.clear();
    return report;
}

} // namespace dafree::platform
