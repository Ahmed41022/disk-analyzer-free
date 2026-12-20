#include "dafree/platform.hpp"
#include "volume_magic.hpp"

#include <array>
#include <cstdint>
#include <limits>

namespace dafree::platform {

auto is_network_fs(std::string_view type, std::uint64_t magic) noexcept -> bool {
    constexpr std::array<std::string_view, 13> types{
        "nfs",   "nfs4",       "cifs",  "smb3", "smbfs", "afpfs", "webdav",
        "davfs", "fuse.sshfs", "sshfs", "ceph", "afs",   "9p"};
    for (const auto candidate : types)
        if (type == candidate)
            return true;
    // Linux include/uapi/linux/magic.h. FUSE alone does not identify a network filesystem.
    // NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers)
    constexpr std::array<std::uint64_t, 5> magics{0x6969, 0x5346414f, 0x00c36400, 0x564c,
                                                  0x01021997};
    // NOLINTEND(cppcoreguidelines-avoid-magic-numbers)
    for (const auto candidate : magics)
        if (magic == candidate)
            return true;
    return detail::is_smb_magic(magic);
}

auto volume_bytes(std::uint64_t blocks, std::uint64_t fragment_size) noexcept -> std::uint64_t {
    if (fragment_size != 0 && blocks > std::numeric_limits<std::uint64_t>::max() / fragment_size)
        return std::numeric_limits<std::uint64_t>::max();
    return blocks * fragment_size;
}

} // namespace dafree::platform
