#include "../remove_internal.hpp"
#include "action_path.hpp"

#include <sddl.h>
#include <winternl.h>

#include <bit>
#include <cstddef>
#include <cstring>
#include <limits>
#include <memory>
#include <random>
#include <utility>

namespace dafree::platform {
namespace {

auto user_sid() -> std::wstring {
    HANDLE token = nullptr;
    if (!::OpenProcessToken(::GetCurrentProcess(), TOKEN_QUERY, &token))
        detail::fail("", ::GetLastError());
    const detail::UniqueHandle owner(token);
    DWORD length = 0;
    if (::GetTokenInformation(owner.get(), TokenUser, nullptr, 0, &length) ||
        ::GetLastError() != ERROR_INSUFFICIENT_BUFFER)
        detail::fail("", ::GetLastError());
    std::vector<std::byte> storage(length);
    if (!::GetTokenInformation(owner.get(), TokenUser, storage.data(), length, &length))
        detail::fail("", ::GetLastError());
    const auto *user = reinterpret_cast<const TOKEN_USER *>(storage.data());
    wchar_t *sid = nullptr;
    if (!::ConvertSidToStringSidW(user->User.Sid, &sid))
        detail::fail("", ::GetLastError());
    const auto free = [](wchar_t *value) { ::LocalFree(value); };
    const std::unique_ptr<wchar_t, decltype(free)> text(sid, free);
    return std::wstring(text.get());
}

struct RecycleDirectory {
    detail::UniqueHandle root;
    detail::UniqueHandle bucket;
};

auto open_recycle_directory(const detail::ActionPath &source, std::wstring_view original)
    -> RecycleDirectory {
    const auto drive = original.substr(0, 3);
    if (drive.size() != 3 || drive[1] != L':' || drive[2] != L'\\' ||
        ::GetDriveTypeW(std::wstring(drive).c_str()) != DRIVE_FIXED)
        detail::fail(source.capture.path, ERROR_NOT_SUPPORTED);
    const auto volume = source.ancestors.front().get();
    auto root = detail::open_action_component(volume, L"$Recycle.Bin", true);
    if (detail::action_metadata(root.get()).kind != EntryKind::Dir)
        detail::fail(source.capture.path, ERROR_CANT_ACCESS_FILE);
    auto bucket = detail::open_action_component(root.get(), user_sid(), true,
                                                FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY);
    const auto identity = detail::action_metadata(bucket.get());
    if (identity.kind != EntryKind::Dir || identity.dev != source.capture.entry.dev)
        detail::fail(source.capture.path, ERROR_NOT_SAME_DEVICE);
    return {std::move(root), std::move(bucket)};
}

template <class Integer> void append_le(std::vector<std::byte> &data, Integer value) {
    constexpr unsigned int byte_mask = 0xff;
    for (std::size_t index = 0; index < sizeof(Integer); ++index) {
        const auto byte = static_cast<unsigned char>(value & byte_mask);
        data.push_back(static_cast<std::byte>(byte));
        value = static_cast<Integer>(value >> 8u);
    }
}

auto recycle_record(std::wstring_view original, std::uint64_t size) -> std::vector<std::byte> {
    constexpr std::uint64_t format_version = 2;
    if (original.size() >= std::numeric_limits<std::uint32_t>::max())
        detail::fail("", ERROR_FILENAME_EXCED_RANGE);
    FILETIME now{};
    ::GetSystemTimeAsFileTime(&now);
    const auto ticks = (static_cast<std::uint64_t>(now.dwHighDateTime) << 32u) | now.dwLowDateTime;
    std::vector<std::byte> record;
    append_le(record, format_version);
    append_le(record, size);
    append_le(record, ticks);
    append_le(record, static_cast<std::uint32_t>(original.size() + 1));
    for (const auto ch : original)
        append_le(record, static_cast<std::uint16_t>(ch));
    append_le(record, std::uint16_t{0});
    return record;
}

auto recycle_name(std::wstring_view original) -> std::wstring {
    constexpr std::wstring_view alphabet = L"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    constexpr std::size_t name_length = 6;
    std::random_device random;
    std::wstring name;
    for (std::size_t index = 0; index < name_length; ++index)
        name.push_back(alphabet.at(random() % alphabet.size()));
    const auto dot = original.rfind(L'.');
    const auto slash = original.rfind(L'\\');
    constexpr std::size_t max_extension = 32;
    if (dot != std::wstring_view::npos && dot > slash && original.size() - dot <= max_extension)
        name.append(original.substr(dot));
    return name;
}

void rename_into(HANDLE source, HANDLE directory, std::wstring_view name) {
    // FileRenameInformation uses the target directory handle and a single relative name.
    struct RenameInformation {
        BOOLEAN replace;
        HANDLE root;
        ULONG name_length;
        wchar_t name[1];
    };
    const auto library = ::GetModuleHandleW(L"ntdll.dll");
    // Some Windows SDKs omit this declaration from winternl.h.
    using SetInformation =
        NTSTATUS(NTAPI *)(HANDLE, PIO_STATUS_BLOCK, PVOID, ULONG, FILE_INFORMATION_CLASS);
    const auto rename =
        std::bit_cast<SetInformation>(::GetProcAddress(library, "NtSetInformationFile"));
    using ConvertStatus = ULONG(WINAPI *)(NTSTATUS);
    const auto error =
        std::bit_cast<ConvertStatus>(::GetProcAddress(library, "RtlNtStatusToDosError"));
    if (!rename || !error)
        detail::fail("", ERROR_CALL_NOT_IMPLEMENTED);
    const auto bytes = name.size() * sizeof(wchar_t);
    constexpr auto prefix = offsetof(RenameInformation, name);
    if (bytes > std::numeric_limits<ULONG>::max() - sizeof(RenameInformation))
        detail::fail("", ERROR_FILENAME_EXCED_RANGE);
    const RenameInformation header{FALSE, directory, static_cast<ULONG>(bytes), {L'\0'}};
    std::vector<std::byte> buffer(sizeof(RenameInformation) + bytes);
    std::memcpy(buffer.data(), &header, prefix);
    std::memcpy(buffer.data() + prefix, name.data(), bytes);
    IO_STATUS_BLOCK status{};
    constexpr auto rename_information = static_cast<FILE_INFORMATION_CLASS>(10);
    const auto result = rename(source, &status, buffer.data(), static_cast<ULONG>(buffer.size()),
                               rename_information);
    if (result < 0)
        detail::fail("", error(result));
}

} // namespace

void detail::recycle_in_directory(HANDLE source, HANDLE destination, std::wstring_view original,
                                  std::uint64_t bytes) {
    if (action_metadata(source).dev != action_metadata(destination).dev)
        fail("", ERROR_NOT_SAME_DEVICE);
    const auto suffix = recycle_name(original);
    const auto record = recycle_record(original, bytes);
    auto metadata = create_action_file(destination, L"$I" + suffix);
    try {
        if (record.size() > std::numeric_limits<DWORD>::max())
            fail("", ERROR_FILENAME_EXCED_RANGE);
        DWORD written = 0;
        if (!::WriteFile(metadata.get(), record.data(), static_cast<DWORD>(record.size()), &written,
                         nullptr))
            fail("", ::GetLastError());
        if (written != record.size())
            fail("", ERROR_WRITE_FAULT);
        if (!::FlushFileBuffers(metadata.get()))
            fail("", ::GetLastError());
        rename_into(source, destination, L"$R" + suffix);
    } catch (...) {
        dispose_action_entry(metadata.get(), "");
        throw;
    }
}

auto trash_tree_nofollow(const PathCaptureRequest &request, const RemoveOptions &options,
                         const TrashLocations &) -> RemoveReport {
    RemoveReport report;
    try {
        if (request.relative.empty())
            throw IoError(std::string(request.root), IssueKind::InvalidName,
                          "a scan anchor cannot be trashed");
        const DWORD access =
            DELETE | (options.entry.kind == EntryKind::Dir ? FILE_LIST_DIRECTORY : 0u);
        const auto source = detail::open_action_path(request, access);
        const auto &captured = source.capture;
        if (!detail::same_remove_identity(captured.root, options.root, false))
            throw IoError(std::string(request.root), IssueKind::Changed, "action anchor changed");
        if (captured.crossed_mount || captured.entry.kind == EntryKind::MountPoint) {
            report.skipped_mounts.push_back(captured.path);
            return report;
        }
        if (!detail::same_remove_identity(captured.entry, options.entry, true))
            throw IoError(captured.path, IssueKind::Changed, "action entry identity changed");
        if (detail::check_trash_contents(source.leaf.get(), captured.entry, captured.path,
                                         report)) {
            const auto native = detail::from_wtf8(captured.path);
            constexpr std::size_t prefix = 4;
            const auto original = std::wstring_view(native).substr(prefix);
            std::optional<RecycleDirectory> destination;
            try {
                destination.emplace(open_recycle_directory(source, original));
            } catch (const IoError &) {
                report.trash_unavailable = true;
                throw;
            }
            if (!options.dry_run)
                detail::recycle_in_directory(source.leaf.get(), destination->bucket.get(), original,
                                             report.bytes);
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
