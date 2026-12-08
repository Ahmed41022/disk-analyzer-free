#include "dafree/move.hpp"
#include "../remove_internal.hpp"
#include "action_path.hpp"
#include "action_workspace.hpp"
#include "move_copy.hpp"

#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <unistd.h>

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;

namespace {

[[noreturn]] void fail(std::string_view path, int code) {
    throw IoError(std::string(path), issue_kind(code), std::strerror(code));
}

// NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
auto destination_name(std::string_view parent, std::string_view leaf) -> std::string {
    auto path = std::string(parent);
    if (!path.ends_with('/'))
        path.push_back('/');
    path.append(leaf);
    return path;
}

void replace_destination(const detail::ActionPath &source, const detail::ActionPath &dest,
                         const RawEntry &expected, std::string_view path) {
    const auto &original = source.capture.path;
    const detail::ActionWorkspace staging(source.parent.get(), original);
    constexpr const char *held = "source";
    if (detail::rename_action_entry(source.parent.get(), source.leaf.c_str(), staging.get(),
                                    held) != 0)
        fail(original, errno);
    try {
        const auto staged = detail::action_entry(staging.get(), held, original);
        if (!detail::same_remove_identity(staged, detail::remove_identity(source.capture.entry),
                                          true))
            throw IoError(original, IssueKind::Changed, "action entry identity changed");
        const auto current = detail::action_entry(dest.parent.get(), source.leaf.c_str(), path);
        if (!detail::same_remove_identity(current, detail::remove_identity(expected), true))
            throw IoError(std::string(path), IssueKind::Changed, "move destination entry changed");
        if (::renameat(staging.get(), held, dest.parent.get(), source.leaf.c_str()) != 0)
            fail(path, errno);
    } catch (...) {
        if (detail::rename_action_entry(staging.get(), held, source.parent.get(),
                                        source.leaf.c_str()) != 0) {
            const auto parent = std::string_view(original).substr(0, original.rfind('/'));
            const auto recovery = destination_name(destination_name(parent, staging.name()), held);
            throw IoError(recovery, IssueKind::Changed,
                          "source retained in the private directory because the original name is "
                          "unavailable");
        }
        throw;
    }
}

void discard_workspace_copy(const detail::ActionWorkspace &workspace, const std::string &name,
                            const std::string &parent_path, MoveReport &report) {
    const auto display = destination_name(destination_name(parent_path, workspace.name()), name);
    try {
        if (const auto copy = detail::action_entry_if_present(workspace.get(), name, display)) {
            RemoveReport cleanup;
            if (!detail::dispose_action_tree(workspace.get(), *copy, display, cleanup))
                report.failures.insert(report.failures.end(), cleanup.failures.begin(),
                                       cleanup.failures.end());
        }
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, display);
    }
}

} // namespace

void detail::move_across_volumes(const ActionPath &source, const ActionPath &dest,
                                 const std::optional<RawEntry> &existing, const std::string &path,
                                 const MoveOptions &options, MoveReport &report) {
    const auto &original = source.capture.path;
    const auto &name = source.leaf;
    const auto parent = original.substr(0, original.rfind('/'));
    const detail::ActionWorkspace copy_space(dest.parent.get(), path);
    const detail::ActionWorkspace source_space(source.parent.get(), original);
    bool held = false;
    const auto restore = [&] {
        if (held && detail::rename_action_entry(source_space.get(), name.c_str(),
                                                source.parent.get(), name.c_str()) != 0) {
            const auto recovery =
                destination_name(destination_name(parent, source_space.name()), name);
            report.failures.push_back({recovery, IssueKind::Changed,
                                       "source retained in the private directory because the "
                                       "original name is unavailable"});
        }
    };

    detail::CopyManifest manifest;
    try {
        constexpr std::size_t capacity = std::size_t{1024} * 1024;
        std::vector<std::byte> buffer(capacity);
        manifest =
            detail::copy_action_tree(source.parent.get(), copy_space.get(), source.capture.entry,
                                     original, {.buffer = buffer, .verify = options.verify});
        sync_copy_directory(copy_space.get(), path);
        if (detail::rename_action_entry(source.parent.get(), name.c_str(), source_space.get(),
                                        name.c_str()) != 0)
            fail(original, errno);
        held = true;
        const auto &expected = manifest.at(original);
        if (!detail::same_copy_stat(
                expected.metadata,
                detail::action_stat(source_space.get(), source.capture.entry, original)) ||
            expected.attributes !=
                detail::stamp_entry_attributes(source_space.get(), source.capture.entry, original))
            throw IoError(original, IssueKind::Changed, "source changed after copy verification");

        if (existing) {
            const auto current = detail::action_entry(dest.parent.get(), name.c_str(), path);
            if (!detail::same_remove_identity(current, detail::remove_identity(*existing), true))
                throw IoError(path, IssueKind::Changed, "move destination entry changed");
        }
        const int result =
            existing ? ::renameat(copy_space.get(), name.c_str(), dest.parent.get(), name.c_str())
                     : detail::rename_action_entry(copy_space.get(), name.c_str(),
                                                   dest.parent.get(), name.c_str());
        if (result != 0) {
            const int code = errno;
            if (code == EEXIST || code == ENOTEMPTY) {
                report.conflict = true;
                restore();
                discard_workspace_copy(copy_space, name, dest.capture.path, report);
                return;
            }
            fail(path, code);
        }
        report.destination_written = true;
        sync_copy_directory(dest.parent.get(), path);
    } catch (...) {
        restore();
        discard_workspace_copy(copy_space, name, dest.capture.path, report);
        throw;
    }

    try {
        report.complete = detail::dispose_action_tree(
            source_space.get(), source.capture.entry, original, report,
            [&](int directory, const RawEntry &entry, std::string_view display,
                detail::RemovalPhase phase) {
                const auto planned = manifest.find(display);
                if (planned == manifest.end())
                    throw IoError(std::string(display), IssueKind::Changed,
                                  "source entry was not copied");
                const auto actual = detail::action_stat(directory, entry, display);
                auto expected = planned->second.metadata;
                if (entry.kind == EntryKind::Dir && phase == detail::RemovalPhase::BeforeUnlink) {
                    // Removing children changes these two fields in the opened directory.
                    expected.st_size = actual.st_size;
#ifdef __APPLE__
                    expected.st_mtimespec = actual.st_mtimespec;
#else
                    expected.st_mtim = actual.st_mtim;
#endif
                }
                if (!detail::same_copy_stat(expected, actual) ||
                    planned->second.attributes !=
                        detail::stamp_entry_attributes(directory, entry, display))
                    throw IoError(std::string(display), IssueKind::Changed,
                                  "source changed after copy verification");
            });
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, original);
    }
    if (report.complete) {
        report.partial_removals.clear();
    } else {
        restore();
        report.failures.push_back(
            {path, IssueKind::Io, "verified copy is available at the destination"});
    }
}

auto move_tree_nofollow(const PathCaptureRequest &request, const MoveTarget &target,
                        const MoveOptions &options) -> MoveReport {
    MoveReport report;
    try {
        if (request.relative.empty())
            throw IoError(std::string(request.root), IssueKind::InvalidName,
                          "a scan anchor cannot be moved");
        auto source = detail::open_action_path(request);
        const auto &captured = source.capture;
        if (!detail::same_remove_identity(captured.root, options.source.root, false))
            throw IoError(std::string(request.root), IssueKind::Changed, "action anchor changed");
        if (captured.crossed_mount || captured.entry.kind == EntryKind::MountPoint) {
            report.skipped_mounts.push_back(captured.path);
            return report;
        }
        if (!detail::same_remove_identity(captured.entry, options.source.entry, true))
            throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");

        auto dest = detail::open_action_path({.root = target.directory, .relative = {}});
        if (dest.capture.root.kind != EntryKind::Dir ||
            !detail::same_remove_identity(dest.capture.root, target.identity, false))
            throw IoError(std::string(target.directory), IssueKind::Changed,
                          "move destination changed");
        if (captured.entry.kind == EntryKind::Dir && target.directory.starts_with(captured.path) &&
            (target.directory.size() == captured.path.size() ||
             target.directory[captured.path.size()] == '/'))
            throw IoError(std::string(target.directory), IssueKind::InvalidName,
                          "the destination is inside the selected directory");

        const auto path = destination_name(target.directory, source.leaf);
        detail::require_action_directory_write(source.parent.get(), captured.path);
        detail::require_action_directory_write(dest.parent.get(), target.directory);
        const auto existing = detail::action_entry_if_present(dest.parent.get(), source.leaf, path);
        if (existing) {
            if (existing->kind == EntryKind::MountPoint) {
                report.skipped_mounts.push_back(path);
                return report;
            }
            if (!options.overwrite ||
                detail::same_remove_identity(*existing, options.source.entry, false)) {
                report.conflict = true;
                return report;
            }
        }
        RemoveReport checked;
        detail::inspect_action_contents(source.parent.get(), captured.entry, captured.path,
                                        checked);
        if (!checked.failures.empty() || !checked.skipped_mounts.empty()) {
            report.failures = std::move(checked.failures);
            report.skipped_mounts = std::move(checked.skipped_mounts);
            return report;
        }

        if (captured.entry.dev != dest.capture.root.dev && !options.source.dry_run) {
            detail::move_across_volumes(source, dest, existing, path, options, report);
            return report;
        }
        if (!options.source.dry_run) {
            const auto rechecked =
                detail::action_entry(source.parent.get(), source.leaf.c_str(), captured.path);
            if (!detail::same_remove_identity(rechecked, options.source.entry, true))
                throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");
            if (options.overwrite && existing) {
                replace_destination(source, dest, *existing, path);
                static_cast<RemoveReport &>(report) = std::move(checked);
                report.complete = true;
                report.destination_written = true;
                return report;
            }
            if (detail::rename_action_entry(source.parent.get(), source.leaf.c_str(),
                                            dest.parent.get(), source.leaf.c_str()) != 0) {
                const int code = errno;
                if (code == EEXIST || code == ENOTEMPTY) {
                    report.conflict = true;
                    return report;
                }
                fail(path, code);
            }
            const auto moved = detail::action_entry(dest.parent.get(), source.leaf.c_str(), path);
            if (!detail::same_remove_identity(moved, options.source.entry, true)) {
                const auto restored =
                    detail::rename_action_entry(dest.parent.get(), source.leaf.c_str(),
                                                source.parent.get(), source.leaf.c_str());
                throw IoError(restored == 0 ? captured.path : path, IssueKind::Changed,
                              "the moved entry changed during execution");
            }
        }
        static_cast<RemoveReport &>(report) = std::move(checked);
        report.complete = true;
        report.destination_written = !options.source.dry_run;
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, request.relative);
    }
    return report;
}

} // namespace dafree::platform
