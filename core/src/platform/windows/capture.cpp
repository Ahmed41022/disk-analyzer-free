#include "action_path.hpp"

#include <sddl.h>
#include <winioctl.h>
#include <winternl.h>

#include <array>
#include <bit>
#include <cstddef>
#include <cstring>
#include <limits>
#include <memory>
#include <string>
#include <vector>

namespace dafree::platform {
namespace {
constexpr ULONG kOpenReparsePoint = 0x00200000;
constexpr ULONG kSynchronousIo = 0x00000020;
constexpr ULONG kDirectory = 0x00000001;
constexpr ULONG kOpenExisting = 1;
constexpr ULONG kCreateNew = 2;
constexpr ULONG kNonDirectory = 0x00000040;
constexpr ULONG kCaseInsensitive = 0x40;

auto open_relative(HANDLE parent, std::wstring_view name, bool directory, DWORD extra_access,
                   bool create, PSECURITY_DESCRIPTOR security = nullptr) -> detail::UniqueHandle {
    const auto library = ::GetModuleHandleW(L"ntdll.dll");
    const auto open =
        std::bit_cast<decltype(&::NtCreateFile)>(::GetProcAddress(library, "NtCreateFile"));
    using ConvertStatus = ULONG(WINAPI *)(NTSTATUS);
    const auto error =
        std::bit_cast<ConvertStatus>(::GetProcAddress(library, "RtlNtStatusToDosError"));
    if (!open || !error)
        detail::fail("", ERROR_CALL_NOT_IMPLEMENTED);
    if (name.size() > std::numeric_limits<USHORT>::max() / sizeof(wchar_t))
        detail::fail("", ERROR_FILENAME_EXCED_RANGE);
    UNICODE_STRING text{};
    text.Buffer = const_cast<wchar_t *>(name.data());
    text.Length = static_cast<USHORT>(name.size() * sizeof(wchar_t));
    text.MaximumLength = text.Length;
    OBJECT_ATTRIBUTES attributes{};
    attributes.Length = sizeof(attributes);
    attributes.RootDirectory = parent;
    attributes.ObjectName = &text;
    attributes.SecurityDescriptor = security;
    // The DOS device anchor is case insensitive. Leaf components come from
    // the scan and retain their exact spelling, including on case-sensitive dirs.
    attributes.Attributes = parent == nullptr ? kCaseInsensitive : 0;
    IO_STATUS_BLOCK status{};
    HANDLE handle = INVALID_HANDLE_VALUE;
    // Omitting SHARE_DELETE pins ancestor names while their directory handles are held.
    const auto result =
        open(&handle,
             FILE_READ_ATTRIBUTES | SYNCHRONIZE | (directory ? FILE_TRAVERSE : 0) | extra_access,
             &attributes, &status, nullptr, create ? FILE_ATTRIBUTE_NORMAL : 0,
             create ? 0 : FILE_SHARE_READ | FILE_SHARE_WRITE, create ? kCreateNew : kOpenExisting,
             kOpenReparsePoint | kSynchronousIo | (directory ? kDirectory : 0) |
                 (create && !directory ? kNonDirectory : 0),
             nullptr, 0);
    if (result < 0)
        detail::fail("", error(result));
    return detail::UniqueHandle(handle);
}

auto is_volume_link(HANDLE handle) -> bool {
    alignas(wchar_t) std::array<std::byte, MAXIMUM_REPARSE_DATA_BUFFER_SIZE> buffer{};
    DWORD written = 0;
    if (!::DeviceIoControl(handle, FSCTL_GET_REPARSE_POINT, nullptr, 0, buffer.data(),
                           static_cast<DWORD>(buffer.size()), &written, nullptr))
        detail::fail("", ::GetLastError());
    constexpr auto kSubstituteOffset = 8;
    constexpr auto kSubstituteLength = 10;
    constexpr std::size_t kPathBuffer = 16;
    if (written < kPathBuffer)
        detail::fail("", ERROR_INVALID_REPARSE_DATA);
    USHORT offset = 0;
    USHORT length = 0;
    std::memcpy(&offset, buffer.data() + kSubstituteOffset, sizeof(offset));
    std::memcpy(&length, buffer.data() + kSubstituteLength, sizeof(length));
    if (kPathBuffer + offset + length > written || offset % sizeof(wchar_t) != 0 ||
        length % sizeof(wchar_t) != 0)
        detail::fail("", ERROR_INVALID_REPARSE_DATA);
    std::wstring target(length / sizeof(wchar_t), L'\0');
    std::memcpy(target.data(), buffer.data() + kPathBuffer + offset, length);
    return target.starts_with(L"\\??\\Volume{");
}
} // namespace

auto detail::open_action_component(HANDLE parent, std::wstring_view name, bool directory,
                                   DWORD extra_access) -> UniqueHandle {
    return open_relative(parent, name, directory, extra_access, false);
}

auto detail::create_action_file(HANDLE parent, std::wstring_view name, DWORD access)
    -> UniqueHandle {
    return open_relative(parent, name, false, DELETE | FILE_WRITE_DATA | access, true);
}

auto detail::create_action_directory(HANDLE parent, std::wstring_view name, DWORD access,
                                     PSECURITY_DESCRIPTOR security) -> UniqueHandle {
    return open_relative(parent, name, true, DELETE | access, true, security);
}

auto detail::action_user_sid() -> std::wstring {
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

auto detail::action_metadata(HANDLE handle) -> RawEntry {
    FILE_BASIC_INFO basic{};
    FILE_STANDARD_INFO standard{};
    FILE_ATTRIBUTE_TAG_INFO tag{};
    FILE_ID_INFO id{};
    if (!::GetFileInformationByHandleEx(handle, FileBasicInfo, &basic, sizeof(basic)) ||
        !::GetFileInformationByHandleEx(handle, FileStandardInfo, &standard, sizeof(standard)) ||
        !::GetFileInformationByHandleEx(handle, FileAttributeTagInfo, &tag, sizeof(tag)) ||
        !::GetFileInformationByHandleEx(handle, FileIdInfo, &id, sizeof(id)))
        detail::fail("", ::GetLastError());
    RawEntry entry;
    if ((basic.FileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) == 0) {
        entry.kind = (basic.FileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0 ? EntryKind::Dir
                                                                            : EntryKind::File;
    } else if (tag.ReparseTag == IO_REPARSE_TAG_SYMLINK) {
        entry.kind = EntryKind::Symlink;
    } else if (tag.ReparseTag == IO_REPARSE_TAG_MOUNT_POINT) {
        entry.kind = is_volume_link(handle) ? EntryKind::MountPoint : EntryKind::Junction;
    } else {
        entry.kind = EntryKind::OtherReparse;
    }
    entry.size = standard.EndOfFile.QuadPart > 0
                     ? static_cast<std::uint64_t>(standard.EndOfFile.QuadPart)
                     : 0;
    entry.mtime = detail::unix_time(basic.LastWriteTime.QuadPart);
    entry.dev = id.VolumeSerialNumber;
    std::memcpy(&entry.ino_lo, id.FileId.Identifier, sizeof(entry.ino_lo));
    std::memcpy(&entry.ino_hi, id.FileId.Identifier + sizeof(entry.ino_lo), sizeof(entry.ino_hi));
    return entry;
}

namespace {
auto parts(std::wstring_view path) -> std::vector<std::wstring> {
    std::vector<std::wstring> result;
    std::size_t begin = 0;
    while (begin < path.size()) {
        const auto slash = path.find_first_of(L"\\/", begin);
        const auto stop = slash == std::wstring_view::npos ? path.size() : slash;
        const auto name = path.substr(begin, stop - begin);
        if (name.empty() || name == L"." || name == L".." ||
            name.find(L':') != std::wstring_view::npos ||
            name.find(L'\0') != std::wstring_view::npos)
            detail::fail("", ERROR_INVALID_NAME);
        result.emplace_back(name);
        begin = stop + 1;
    }
    return result;
}

auto final_path(HANDLE handle) -> std::string {
    constexpr DWORD flags = FILE_NAME_NORMALIZED | VOLUME_NAME_DOS;
    const auto size = ::GetFinalPathNameByHandleW(handle, nullptr, 0, flags);
    if (size == 0)
        detail::fail("", ::GetLastError());
    std::wstring name(size, L'\0');
    const auto written = ::GetFinalPathNameByHandleW(handle, name.data(), size, flags);
    if (written == 0 || written >= size)
        detail::fail("", ::GetLastError());
    name.resize(written);
    return detail::to_wtf8(name);
}

auto descend(HANDLE parent, const std::wstring &name, DWORD access = 0) -> detail::UniqueHandle {
    auto next = detail::open_action_component(parent, name, true, access);
    if (detail::action_metadata(next.get()).kind != EntryKind::Dir)
        detail::fail("", ERROR_CANT_ACCESS_FILE);
    return next;
}
} // namespace

auto detail::open_action_path(const PathCaptureRequest &request, DWORD leaf_access,
                              DWORD anchor_access) -> ActionPath {
    const auto &[root, relative] = request;
    if (root.find('\0') != std::string_view::npos || root.starts_with("\\\\.\\") ||
        !(root.starts_with("\\\\") ||
          (root.size() >= 3 && root[1] == ':' && (root[2] == '\\' || root[2] == '/'))))
        detail::fail(root, ERROR_INVALID_NAME);
    const auto native = detail::native_path(root);
    constexpr std::size_t kDriveAnchor = 7; // \\?\C:\ volume anchor.
    constexpr std::size_t kUncPrefix = 8;
    std::size_t end = kDriveAnchor;
    if (native.starts_with(L"\\\\?\\UNC\\")) {
        const auto server = native.find(L'\\', kUncPrefix);
        if (server == std::wstring::npos || server == kUncPrefix || server + 1 == native.size())
            detail::fail(root, ERROR_INVALID_NAME);
        const auto share = server == std::wstring::npos ? server : native.find(L'\\', server + 1);
        if (share == server + 1)
            detail::fail(root, ERROR_INVALID_NAME);
        end = share == std::wstring::npos ? native.size() : share + 1;
    } else if (native.size() < end || native[5] != L':' || native[6] != L'\\') {
        detail::fail(root, ERROR_INVALID_NAME);
    }
    const auto root_parts = parts(std::wstring_view(native).substr(end));
    const auto relative_name = detail::from_wtf8(relative);
    const auto relative_parts = parts(relative_name);
    if (!relative_name.empty() && (relative_name.front() == L'\\' || relative_name.front() == L'/'))
        detail::fail(relative, ERROR_INVALID_NAME);
    const auto anchor = L"\\??\\" + native.substr(4, end - 4);
    std::vector<detail::UniqueHandle> handles;
    handles.reserve(root_parts.size() + relative_parts.size() + 1);
    const DWORD volume_access = root_parts.empty() ? anchor_access : 0;
    auto volume = open_action_component(nullptr, anchor, true, volume_access);
    if (action_metadata(volume.get()).kind != EntryKind::Dir)
        detail::fail(root, ERROR_CANT_ACCESS_FILE);
    handles.push_back(std::move(volume));
    for (const auto &name : root_parts) {
        const DWORD access = &name == &root_parts.back() ? anchor_access : 0;
        handles.push_back(descend(handles.back().get(), name, access));
    }
    PathCapture result;
    result.root = action_metadata(handles.back().get());
    if (relative_parts.empty()) {
        result.entry = result.root;
        result.path = final_path(handles.back().get());
        return {std::move(handles), UniqueHandle(INVALID_HANDLE_VALUE), std::move(result)};
    }
    for (std::size_t index = 0; index + 1 < relative_parts.size(); ++index) {
        handles.push_back(descend(handles.back().get(), relative_parts[index]));
        if (action_metadata(handles.back().get()).dev != result.root.dev) {
            result.crossed_mount = true;
            return {std::move(handles), UniqueHandle(INVALID_HANDLE_VALUE), std::move(result)};
        }
    }
    auto leaf =
        open_action_component(handles.back().get(), relative_parts.back(), false, leaf_access);
    result.entry = action_metadata(leaf.get());
    result.path = final_path(leaf.get());
    if (result.entry.dev != result.root.dev)
        result.entry.kind = EntryKind::MountPoint;
    return {std::move(handles), std::move(leaf), std::move(result)};
}

auto capture_path_nofollow(const PathCaptureRequest &request) -> PathCapture {
    return detail::open_action_path(request, 0).capture;
}
} // namespace dafree::platform
