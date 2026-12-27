#include "volume_linux.hpp"

#include "../common/volume_magic.hpp"

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <limits>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/sysmacros.h>
#include <sys/vfs.h>
#include <unordered_set>
#include <utility>
#include <vector>

namespace dafree::platform {

auto volume_bytes(std::uint64_t blocks, std::uint64_t fragment_size) noexcept -> std::uint64_t;

static constexpr const char *kMountInfoPath = "/proc/self/mountinfo";

struct MountRow {
    std::string path;
    std::string fs_type;
    std::string device;
    std::string options;
};

static auto unescape_mount(std::string_view input) -> std::string {
    std::string output;
    output.reserve(input.size());
    for (std::size_t index = 0; index < input.size(); ++index) {
        if (input[index] == '\\' && index + 3u < input.size() && input[index + 1u] >= '0' &&
            input[index + 1u] <= '7' && input[index + 2u] >= '0' && input[index + 2u] <= '7' &&
            input[index + 3u] >= '0' && input[index + 3u] <= '7') {
            const unsigned value = static_cast<unsigned>(input[index + 1u] - '0') * 64u +
                                   static_cast<unsigned>(input[index + 2u] - '0') * 8u +
                                   static_cast<unsigned>(input[index + 3u] - '0');
            output.push_back(static_cast<char>(value));
            index += 3u;
        } else {
            output.push_back(input[index]);
        }
    }
    return output;
}

static auto mount_rows(std::istream &input) -> std::vector<MountRow> {
    std::vector<MountRow> rows;
    std::string line;
    while (std::getline(input, line)) {
        const std::size_t separator = line.find(" - ");
        if (separator == std::string::npos)
            continue;
        std::istringstream before(line.substr(0, separator));
        std::string id, parent, device, root, mount;
        if (!(before >> id >> parent >> device >> root >> mount))
            continue;
        std::istringstream after(line.substr(separator + 3u));
        std::string fs_type, source, super_options, mount_options;
        if (!(before >> mount_options) || !(after >> fs_type >> source >> super_options))
            continue;
        mount_options += ',';
        mount_options += super_options;
        rows.push_back({unescape_mount(mount), std::move(fs_type), std::move(device),
                        std::move(mount_options)});
    }
    return rows;
}

static auto has_option(std::string_view options, std::string_view option) -> bool {
    while (!options.empty()) {
        const auto end = options.find(',');
        if (options.substr(0, end) == option)
            return true;
        if (end == std::string_view::npos)
            break;
        options.remove_prefix(end + 1);
    }
    return false;
}

static auto contains_path(std::string_view path, std::string_view mount) -> bool {
    return mount == "/" ||
           (path.starts_with(mount) && (path.size() == mount.size() || path[mount.size()] == '/'));
}

static auto sysfs_flag(unsigned major_id, unsigned minor_id, std::string_view filename)
    -> std::optional<bool> {
    const std::string base =
        "/sys/dev/block/" + std::to_string(major_id) + ":" + std::to_string(minor_id);
    for (const std::string &candidate :
         {base + "/" + std::string(filename), base + "/../" + std::string(filename)}) {
        std::ifstream input(candidate);
        int value = 0;
        if (input >> value)
            return value != 0;
    }
    return std::nullopt;
}

static auto volume_for_path(std::string_view path, const std::vector<MountRow> &rows,
                            bool resolve_symlinks) -> std::optional<VolumeInfo> {
    const std::string owned(path);
    struct statvfs fs{};
    struct stat metadata{};
    const bool have_stat = ::stat(owned.c_str(), &metadata) == 0;
    const bool have_capacity = have_stat && ::statvfs(owned.c_str(), &fs) == 0;

    VolumeInfo info;
    std::string resolved = owned;
    if (resolve_symlinks && have_stat) {
        std::error_code canonical_error;
        const auto canonical = std::filesystem::canonical(owned, canonical_error);
        if (!canonical_error)
            resolved = canonical.native();
    }
    const auto device =
        std::to_string(major(metadata.st_dev)) + ":" + std::to_string(minor(metadata.st_dev));
    for (const MountRow &row : rows) {
        if ((!have_stat || row.device == device) && contains_path(resolved, row.path) &&
            row.path.size() >= info.mount.size()) {
            info.mount = row.path;
            info.fs_type = row.fs_type;
            if (row.fs_type == "cifs" || row.fs_type == "smb3" || row.fs_type == "smbfs")
                info.stable_file_ids =
                    has_option(row.options, "serverino") && !has_option(row.options, "noserverino");
            else
                info.stable_file_ids = true;
        }
    }
    struct statfs native_fs{};
    const auto magic = info.fs_type.empty() && have_stat && ::statfs(owned.c_str(), &native_fs) == 0
                           ? static_cast<std::uint32_t>(native_fs.f_type)
                           : 0u;
    info.is_network = is_network_fs(info.fs_type, magic);
    if (!info.is_network && (!have_stat || !have_capacity))
        return std::nullopt;
    if (info.mount.empty())
        info.mount.push_back('/');
    if (have_capacity) {
        const std::uint64_t fragment = fs.f_frsize != 0 ? fs.f_frsize : fs.f_bsize;
        info.total = volume_bytes(fs.f_blocks, fragment);
        info.free = volume_bytes(fs.f_bavail, fragment);
        info.cluster_size = static_cast<std::uint32_t>(
            std::min<std::uint64_t>(fragment, std::numeric_limits<std::uint32_t>::max()));
    }
    if (have_stat)
        info.serial = static_cast<std::uint64_t>(metadata.st_dev);
    // An SMB magic without a mount row cannot establish server inode stability.
    if (detail::is_smb_magic(magic))
        info.stable_file_ids = false;
    if (have_stat && !info.is_network) {
        info.is_removable =
            sysfs_flag(major(metadata.st_dev), minor(metadata.st_dev), "removable").value_or(false);
        info.is_rotational =
            sysfs_flag(major(metadata.st_dev), minor(metadata.st_dev), "queue/rotational");
    }
    return info;
}

auto detail::volume_info_from_mountinfo(std::string_view path, std::istream &mountinfo)
    -> std::optional<VolumeInfo> {
    return volume_for_path(path, mount_rows(mountinfo), true);
}

auto volume_info(std::string_view path) -> std::optional<VolumeInfo> {
    std::ifstream input(kMountInfoPath);
    return detail::volume_info_from_mountinfo(path, input);
}

auto list_volumes() -> std::vector<VolumeInfo> {
    std::vector<VolumeInfo> volumes;
    std::ifstream input(kMountInfoPath);
    const auto rows = mount_rows(input);
    std::unordered_set<std::string_view> seen;
    for (const MountRow &row : rows) {
        if (!seen.insert(row.path).second)
            continue;
        // Mount-table paths already identify the mount and need no symlink resolution.
        if (auto info = volume_for_path(row.path, rows, false); info && info->mount == row.path)
            volumes.push_back(std::move(*info));
    }
    return volumes;
}

} // namespace dafree::platform
