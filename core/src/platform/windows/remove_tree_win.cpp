#include "../remove_internal.hpp"
#include "action_path.hpp"

namespace dafree::platform {
namespace {

struct DirectoryFrame {
    detail::UniqueHandle directory;
    DirListing contents;
    std::size_t path_length;
    std::size_t removal_start;
    std::size_t next = 0;
    bool kept_child = false;
};

auto append_path(std::string_view parent, std::string_view name) -> std::string {
    std::string path(parent);
    path.push_back('\\');
    path.append(name);
    return path;
}

auto open_frame(detail::UniqueHandle directory, std::string_view display, RemoveReport &report)
    -> DirectoryFrame {
    auto contents = detail::action_children(directory.get(), display);
    for (auto &issue : contents.issues)
        report.failures.push_back(std::move(issue));
    const auto keep = contents.partial;
    return {std::move(directory),
            std::move(contents),
            display.size(),
            report.partial_removals.size(),
            0,
            keep};
}

auto dispose_entry(HANDLE handle, const RawEntry &entry, std::string_view display, bool dry_run,
                   RemoveReport &report, const detail::RemovalGuard &guard) -> bool {
    try {
        if (guard)
            guard(handle, entry, display, detail::RemovalPhase::BeforeUnlink);
        if (!dry_run) {
            report.partial_removals.emplace_back(display);
            try {
                detail::dispose_action_entry(handle, display);
            } catch (...) {
                report.partial_removals.pop_back();
                throw;
            }
        }
        detail::count_removed(report, entry);
        return true;
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, display);
        return false;
    }
}

auto remove_descendants(detail::UniqueHandle directory, std::uint64_t device, std::string path,
                        bool dry_run, RemoveReport &report, const detail::RemovalGuard &guard)
    -> bool {
    std::vector<DirectoryFrame> frames;
    frames.push_back(open_frame(std::move(directory), path, report));
    while (!frames.empty()) {
        auto &frame = frames.back();
        path.resize(frame.path_length);
        if (frame.next < frame.contents.entries.size()) {
            const auto &listed = frame.contents.entries.at(frame.next++);
            const auto display = append_path(path, listed.name);
            try {
                const DWORD access =
                    DELETE | (listed.kind == EntryKind::Dir ? FILE_LIST_DIRECTORY : 0u);
                auto child = detail::open_action_component(
                    frame.directory.get(), detail::from_wtf8(listed.name), false, access);
                const auto entry = detail::action_metadata(child.get());
                if (entry.kind == EntryKind::MountPoint || entry.dev != device) {
                    report.skipped_mounts.push_back(display);
                    frame.kept_child = true;
                    continue;
                }
                auto expected = detail::remove_identity(listed);
                if (expected.kind == EntryKind::OtherReparse && entry.kind != EntryKind::Dir &&
                    entry.kind != EntryKind::File)
                    expected.kind = entry.kind;
                if (!detail::same_remove_identity(entry, expected, true))
                    throw IoError(display, IssueKind::Changed, "action entry identity changed");
                if (entry.kind == EntryKind::Dir) {
                    if (guard)
                        guard(child.get(), entry, display, detail::RemovalPhase::BeforeChildren);
                    frames.push_back(open_frame(std::move(child), display, report));
                    path = display;
                } else if (!dispose_entry(child.get(), entry, display, dry_run, report, guard)) {
                    frame.kept_child = true;
                }
            } catch (const IoError &error) {
                detail::append_remove_failure(report, error, display);
                frame.kept_child = true;
            }
            continue;
        }

        RawEntry entry;
        entry.kind = EntryKind::Dir;
        const bool removed = !frame.kept_child && dispose_entry(frame.directory.get(), entry, path,
                                                                dry_run, report, guard);
        if (removed && !dry_run)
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

void detail::dispose_action_entry(HANDLE handle, std::string_view display) {
    // Use the documented FileDispositionInfoEx ABI even when the SDK headers hide it
    // behind their target version. The information class takes a single DWORD.
    constexpr auto disposition_ex = static_cast<FILE_INFO_BY_HANDLE_CLASS>(21);
    constexpr DWORD erase = 0x1;
    constexpr DWORD posix_semantics = 0x2;
    constexpr DWORD ignore_readonly = 0x10;
    DWORD flags = erase | posix_semantics | ignore_readonly;
    if (!::SetFileInformationByHandle(handle, disposition_ex, &flags, sizeof(flags)))
        fail(display, ::GetLastError());
}

auto detail::duplicate_action_handle(HANDLE handle, std::string_view display) -> UniqueHandle {
    const auto process = ::GetCurrentProcess();
    HANDLE copy = INVALID_HANDLE_VALUE;
    if (!::DuplicateHandle(process, handle, process, &copy, 0, FALSE, DUPLICATE_SAME_ACCESS))
        fail(display, ::GetLastError());
    return UniqueHandle(copy);
}

auto detail::dispose_action_tree(HANDLE handle, const RawEntry &entry, std::string_view path,
                                 RemoveReport &report, const RemovalGuard &guard) -> bool {
    if (entry.kind != EntryKind::Dir)
        return dispose_entry(handle, entry, path, false, report, guard);
    if (guard)
        guard(handle, entry, path, detail::RemovalPhase::BeforeChildren);
    return remove_descendants(duplicate_action_handle(handle, path), entry.dev, std::string(path),
                              false, report, guard);
}

auto detail::check_trash_contents(HANDLE handle, const RawEntry &entry, std::string_view path,
                                  RemoveReport &report) -> bool {
    if (entry.kind != EntryKind::Dir) {
        count_removed(report, entry);
        return true;
    }
    return remove_descendants(duplicate_action_handle(handle, path), entry.dev, std::string(path),
                              true, report, {});
}

auto remove_tree_nofollow(const PathCaptureRequest &request, const RemoveOptions &options)
    -> RemoveReport {
    RemoveReport report;
    try {
        if (request.relative.empty())
            throw IoError(std::string(request.root), IssueKind::InvalidName,
                          "a scan anchor cannot be removed");
        const DWORD access =
            DELETE | (options.entry.kind == EntryKind::Dir ? FILE_LIST_DIRECTORY : 0u);
        auto location = detail::open_action_path(request, access);
        const auto &captured = location.capture;
        if (!detail::same_remove_identity(captured.root, options.root, false))
            throw IoError(std::string(request.root), IssueKind::Changed, "action anchor changed");
        if (captured.crossed_mount || captured.entry.kind == EntryKind::MountPoint) {
            report.skipped_mounts.push_back(captured.path);
            return report;
        }
        if (!detail::same_remove_identity(captured.entry, options.entry, true))
            throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");
        report.complete = captured.entry.kind == EntryKind::Dir
                              ? remove_descendants(std::move(location.leaf), captured.entry.dev,
                                                   captured.path, options.dry_run, report, {})
                              : dispose_entry(location.leaf.get(), captured.entry, captured.path,
                                              options.dry_run, report, {});
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, request.relative);
    }
    if (report.complete)
        report.partial_removals.clear();
    return report;
}

} // namespace dafree::platform
