#include "dafree/platform.hpp"

#include <algorithm>
#include <cstdint>
#include <limits>
#include <string>
#include <sys/mount.h>
#include <utility>
#include <vector>

namespace dafree::platform {

std::uint64_t volume_bytes(std::uint64_t blocks, std::uint64_t fragment_size) noexcept;

// Convert cached mount statistics without issuing a fresh remote filesystem probe.
static auto from_mount(const struct statfs &fs) -> VolumeInfo {
    VolumeInfo info;
    info.mount = fs.f_mntonname;
    info.fs_type = fs.f_fstypename;
    info.total = volume_bytes(fs.f_blocks, static_cast<std::uint64_t>(fs.f_bsize));
    info.free = volume_bytes(fs.f_bavail, static_cast<std::uint64_t>(fs.f_bsize));
    info.cluster_size = static_cast<std::uint32_t>(std::min<std::uint64_t>(
        static_cast<std::uint64_t>(fs.f_bsize), std::numeric_limits<std::uint32_t>::max()));
    info.serial = static_cast<std::uint32_t>(fs.f_fsid.val[0]);
    info.is_network = is_network_fs(info.fs_type);
    return info;
}

std::optional<VolumeInfo> volume_info(std::string_view path) {
    const std::string owned(path);
    struct statfs fs{};
    if (::statfs(owned.c_str(), &fs) != 0)
        return std::nullopt;
    return from_mount(fs);
}

std::vector<VolumeInfo> list_volumes() {
    struct statfs *mounts = nullptr;
    const int count = ::getmntinfo(&mounts, MNT_NOWAIT);
    std::vector<VolumeInfo> volumes;
    for (int index = 0; index < count; ++index)
        volumes.push_back(from_mount(mounts[index]));
    return volumes;
}

} // namespace dafree::platform
