#include "../remove_internal.hpp"
#include "action_path.hpp"
#include "move_copy_win.hpp"

#include "dafree/move.hpp"
#include <memory>
#include <random>
#include <sddl.h>

namespace dafree::platform {
namespace {

auto final_name(std::string_view path) -> std::wstring {
    const auto native = detail::from_wtf8(path);
    const auto separator = native.find_last_of(L'\\');
    return native.substr(separator == std::wstring::npos ? 0 : separator + 1);
}

auto candidate(HANDLE directory, std::wstring_view name) -> std::optional<RawEntry> {
    try {
        const auto existing = detail::open_action_component(directory, name, false);
        return detail::action_metadata(existing.get());
    } catch (const IoError &error) {
        if (error.kind() == IssueKind::NotFound)
            return std::nullopt;
        throw;
    }
}

void require_copy_acl_support(HANDLE directory, std::string_view display) {
    DWORD flags = 0;
    if (!::GetVolumeInformationByHandleW(directory, nullptr, 0, nullptr, nullptr, &flags, nullptr,
                                         0))
        detail::fail(display, ::GetLastError());
    if ((flags & FILE_PERSISTENT_ACLS) == 0)
        detail::fail(display, ERROR_NOT_SUPPORTED);
}

auto copy_workspace(HANDLE directory, std::string_view display) -> detail::UniqueHandle {
    require_copy_acl_support(directory, display);
    const auto acl = L"D:P(A;OICI;FA;;;" + detail::action_user_sid() + L")";
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    if (!::ConvertStringSecurityDescriptorToSecurityDescriptorW(acl.c_str(), SDDL_REVISION_1,
                                                                &descriptor, nullptr))
        detail::fail(display, ::GetLastError());
    const auto free = [](void *value) { ::LocalFree(value); };
    const std::unique_ptr<void, decltype(free)> security(descriptor, free);
    std::random_device random;
    const auto name =
        L".dafree-action-" + std::to_wstring(random()) + L"-" + std::to_wstring(random());
    return detail::create_action_directory(
        directory, name, FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY | FILE_LIST_DIRECTORY,
        security.get());
}

void discard_workspace(HANDLE workspace, std::string_view reason, MoveReport &report) {
    try {
        RemoveReport cleanup;
        if (!detail::dispose_action_tree(workspace, detail::action_metadata(workspace), reason,
                                         cleanup))
            report.failures.insert(report.failures.end(), cleanup.failures.begin(),
                                   cleanup.failures.end());
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, reason);
    }
}

} // namespace

void detail::move_across_volumes(const ActionPath &source, HANDLE destination,
                                 const std::wstring &leaf, const std::string &path,
                                 const MoveOptions &options, MoveReport &report,
                                 const std::optional<RawEntry> &existing) {
    const auto &captured = source.capture;
    const auto input = source.leaf.get();
    const auto workspace = copy_workspace(destination, path);
    detail::CopyManifest manifest;
    try {
        const auto output = detail::create_copy_target(workspace.get(), leaf,
                                                       detail::copy_stamp(input, captured.path));
        constexpr std::size_t capacity = std::size_t{1024} * 1024;
        std::vector<std::byte> buffer(capacity);
        manifest = detail::copy_action_tree(input, output.get(), captured.entry, captured.path,
                                            buffer, options.verify);
        if (existing) {
            const auto current = candidate(destination, leaf);
            if (!current || !same_remove_identity(*current, remove_identity(*existing), true))
                throw IoError(path, IssueKind::Changed, "move destination entry changed");
        }
        const auto code =
            rename_action_entry(output.get(), destination, leaf, existing.has_value());
        if (code == ERROR_FILE_EXISTS || code == ERROR_ALREADY_EXISTS ||
            code == ERROR_DIR_NOT_EMPTY) {
            report.conflict = true;
        } else if (code != ERROR_SUCCESS) {
            detail::fail(path, code);
        } else {
            report.destination_written = true;
            if (captured.entry.kind == EntryKind::File && !::FlushFileBuffers(output.get()))
                fail(path, ::GetLastError());
        }
    } catch (...) {
        discard_workspace(workspace.get(), path, report);
        throw;
    }
    discard_workspace(workspace.get(), path, report);
    if (report.conflict)
        return;

    try {
        report.complete = detail::dispose_action_tree(
            input, captured.entry, captured.path, report,
            [&](HANDLE handle, const RawEntry &entry, std::string_view display,
                detail::RemovalPhase phase) {
                const auto planned = manifest.find(display);
                if (planned == manifest.end())
                    throw IoError(std::string(display), IssueKind::Changed,
                                  "source entry was not copied");
                const auto actual = detail::copy_stamp(handle, display);
                auto expected = planned->second;
                if (entry.kind == EntryKind::Dir && phase == detail::RemovalPhase::BeforeUnlink) {
                    expected.size = actual.size;
                    expected.attributes.LastWriteTime = actual.attributes.LastWriteTime;
                }
                if (!detail::same_copy_stamp(expected, actual))
                    throw IoError(std::string(display), IssueKind::Changed,
                                  "source changed after copy verification");
            });
    } catch (const IoError &error) {
        detail::append_remove_failure(report, error, captured.path);
    }
    if (report.complete) {
        report.partial_removals.clear();
    } else {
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
        const bool cross_device = options.source.entry.dev != target.identity.dev;
        const DWORD read_access =
            options.source.entry.kind == EntryKind::Dir
                ? FILE_LIST_DIRECTORY
                : (cross_device && !options.source.dry_run ? FILE_READ_DATA : 0u);
        const DWORD access = DELETE | read_access;
        const auto source = detail::open_action_path(request, access);
        const auto &captured = source.capture;
        if (!detail::same_remove_identity(captured.root, options.source.root, false))
            throw IoError(std::string(request.root), IssueKind::Changed, "action anchor changed");
        if (captured.crossed_mount || captured.entry.kind == EntryKind::MountPoint) {
            report.skipped_mounts.push_back(captured.path);
            return report;
        }
        if (!detail::same_remove_identity(captured.entry, options.source.entry, true))
            throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");

        const auto dest = detail::open_action_path({.root = target.directory, .relative = {}}, 0,
                                                   FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY);
        if (dest.capture.root.kind != EntryKind::Dir ||
            !detail::same_remove_identity(dest.capture.root, target.identity, false))
            throw IoError(std::string(target.directory), IssueKind::Changed,
                          "move destination changed");
        const auto leaf = final_name(captured.path);
        const auto directory = dest.ancestors.back().get();
        auto path = dest.capture.path;
        if (!path.ends_with('\\'))
            path.push_back('\\');
        path.append(detail::to_wtf8(leaf));

        const auto parent = detail::action_metadata(source.ancestors.back().get());
        if (detail::same_remove_identity(parent, target.identity, false)) {
            report.conflict = true;
            return report;
        }
        if (cross_device && options.source.dry_run)
            require_copy_acl_support(directory, path);
        const auto existing = candidate(directory, leaf);
        if (existing) {
            if (existing->kind == EntryKind::MountPoint) {
                report.skipped_mounts.push_back(path);
                return report;
            }
            if (!options.overwrite) {
                report.conflict = true;
                return report;
            }
        }

        RemoveReport checked;
        if (!detail::check_trash_contents(source.leaf.get(), captured.entry, captured.path,
                                          checked)) {
            report.failures = std::move(checked.failures);
            report.skipped_mounts = std::move(checked.skipped_mounts);
            return report;
        }
        if (cross_device && !options.source.dry_run) {
            detail::move_across_volumes(source, directory, leaf, path, options, report, existing);
            return report;
        }
        if (!options.source.dry_run) {
            const auto code = detail::rename_action_entry(source.leaf.get(), directory, leaf,
                                                          existing.has_value());
            if (code == ERROR_FILE_EXISTS || code == ERROR_ALREADY_EXISTS ||
                code == ERROR_DIR_NOT_EMPTY) {
                report.conflict = true;
                return report;
            }
            if (code != ERROR_SUCCESS)
                detail::fail(path, code);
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
