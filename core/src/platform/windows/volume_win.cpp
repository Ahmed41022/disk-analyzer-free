#include "internal.hpp"

#include <array>
#include <cwchar>
#include <winioctl.h>

namespace dafree::platform {

// GetDriveType requires a root with a trailing separator. Strip the verbatim
// prefix for drive classification while retaining it for filesystem calls.
static auto drive_root(std::wstring_view path) -> std::wstring {
    constexpr std::wstring_view unc = LR"(\\?\UNC\)";
    constexpr std::wstring_view prefix = LR"(\\?\)";
    if (path.starts_with(unc)) {
        const auto server_end = path.find(L'\\', unc.size());
        if (server_end == std::wstring_view::npos || server_end == unc.size())
            return {};
        const auto share_end = path.find(L'\\', server_end + 1);
        const auto end = share_end == std::wstring_view::npos ? path.size() : share_end;
        if (end == server_end + 1)
            return {};
        return LR"(\\)" + std::wstring(path.substr(unc.size(), end - unc.size())) + L"\\";
    }
    if (path.starts_with(prefix))
        path.remove_prefix(prefix.size());
    if (path.size() >= 3 && path[1] == L':' && path[2] == L'\\')
        return std::wstring(path.substr(0, 3));
    return {};
}

std::optional<VolumeInfo> volume_info(std::string_view path) {
    const auto native = detail::native_path(path);
    const auto input_root = drive_root(native);
    const bool input_unc = input_root.starts_with(LR"(\\)");
    const bool input_remote =
        input_unc || (!input_root.empty() && ::GetDriveTypeW(input_root.c_str()) == DRIVE_REMOTE);
    std::wstring mount;
    if (input_remote) {
        // Keep the UNC share or mapped drive root even when its server is unavailable.
        mount = detail::native_path(detail::to_wtf8(input_root));
    } else {
        mount.resize(32768, L'\0');
        if (!::GetVolumePathNameW(native.c_str(), mount.data(), static_cast<DWORD>(mount.size())))
            return std::nullopt;
        mount.resize(std::wcslen(mount.c_str()));
        mount = detail::native_path(detail::to_wtf8(mount));
    }
    if (!mount.ends_with(L'\\'))
        mount.push_back(L'\\');
    constexpr std::wstring_view prefix = LR"(\\?\)";
    const auto root = drive_root(mount);
    const bool mount_unc = root.starts_with(LR"(\\)");
    const auto type_path = mount_unc ? root : mount.substr(prefix.size());
    const UINT type = input_remote || mount_unc ? DRIVE_REMOTE : ::GetDriveTypeW(type_path.c_str());
    VolumeInfo info;
    info.mount = detail::to_wtf8(mount);
    info.is_network = type == DRIVE_REMOTE;
    info.is_removable = type == DRIVE_REMOVABLE;
    std::array<wchar_t, 261> label{}, filesystem{};
    DWORD serial = 0, maximum_component = 0, flags = 0;
    const bool have_info =
        ::GetVolumeInformationW(mount.c_str(), label.data(), static_cast<DWORD>(label.size()),
                                &serial, &maximum_component, &flags, filesystem.data(),
                                static_cast<DWORD>(filesystem.size())) != FALSE;
    ULARGE_INTEGER available{}, total{}, free{};
    const bool have_space =
        ::GetDiskFreeSpaceExW(mount.c_str(), &available, &total, &free) != FALSE;
    DWORD sectors = 0, bytes = 0, free_clusters = 0, clusters = 0;
    const bool have_clusters =
        ::GetDiskFreeSpaceW(mount.c_str(), &sectors, &bytes, &free_clusters, &clusters) != FALSE;
    if ((!have_info || !have_space || !have_clusters) && !info.is_network)
        return std::nullopt;
    if (have_info) {
        info.fs_type = detail::to_wtf8(filesystem.data());
        info.label = detail::to_wtf8(label.data());
        info.serial = serial;
    }
    if (have_space) {
        info.total = total.QuadPart;
        info.free = available.QuadPart;
    }
    if (have_clusters)
        info.cluster_size = sectors * bytes;
    if (!info.is_network) {
        detail::UniqueHandle directory(
            ::CreateFileW(mount.c_str(), FILE_READ_ATTRIBUTES,
                          FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                          OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, nullptr));
        if (directory.get() != INVALID_HANDLE_VALUE)
            info.serial = detail::volume_serial(directory.get(), path);
    }
    info.supports_mft = !info.is_network && info.fs_type == "NTFS";
    if (!info.is_network && mount.starts_with(L"\\\\?\\") && mount.size() == 7 &&
        mount[5] == L':') {
        const std::wstring device = L"\\\\.\\" + mount.substr(4, 2);
        detail::UniqueHandle handle(::CreateFileW(device.c_str(), 0,
                                                  FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
                                                  OPEN_EXISTING, 0, nullptr));
        STORAGE_PROPERTY_QUERY query{};
        query.PropertyId = StorageDeviceSeekPenaltyProperty;
        query.QueryType = PropertyStandardQuery;
        DEVICE_SEEK_PENALTY_DESCRIPTOR descriptor{};
        DWORD returned = 0;
        if (handle.get() != INVALID_HANDLE_VALUE &&
            ::DeviceIoControl(handle.get(), IOCTL_STORAGE_QUERY_PROPERTY, &query, sizeof(query),
                              &descriptor, sizeof(descriptor), &returned, nullptr))
            info.is_rotational = descriptor.IncursSeekPenalty != 0;
    }
    return info;
}

std::vector<VolumeInfo> list_volumes() {
    struct RestoreErrorMode {
        DWORD previous;
        bool changed;
        ~RestoreErrorMode() {
            if (changed)
                ::SetThreadErrorMode(previous, nullptr);
        }
    };
    const DWORD previous_mode = ::GetThreadErrorMode();
    const RestoreErrorMode restore{
        previous_mode,
        ::SetThreadErrorMode(previous_mode | SEM_FAILCRITICALERRORS, nullptr) != FALSE};
    // Capacity probes of empty removable drives must report failure, not show an OS dialog.
    const DWORD length = ::GetLogicalDriveStringsW(0, nullptr);
    if (length == 0)
        return {};
    std::wstring drives(length + 1, L'\0');
    const DWORD written =
        ::GetLogicalDriveStringsW(static_cast<DWORD>(drives.size()), drives.data());
    if (written == 0 || written >= drives.size())
        return {};
    std::vector<VolumeInfo> volumes;
    for (const wchar_t *drive = drives.data(); *drive != L'\0'; drive += std::wcslen(drive) + 1) {
        if (auto info = volume_info(detail::to_wtf8(drive)))
            volumes.push_back(std::move(*info));
    }
    return volumes;
}

} // namespace dafree::platform
