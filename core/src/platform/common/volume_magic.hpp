#pragma once

#include <cstdint>

namespace dafree::platform::detail {

// Linux statfs values from include/uapi/linux/magic.h. The kernel reports these
// values even when the build environment ships older userspace headers.
inline constexpr std::uint64_t kSmbMagic = 0x517b;
inline constexpr std::uint64_t kCifsMagic = 0xff534d42;
inline constexpr std::uint64_t kSmb2Magic = 0xfe534d42;

constexpr auto is_smb_magic(std::uint64_t magic) noexcept -> bool {
    return magic == kSmbMagic || magic == kCifsMagic || magic == kSmb2Magic;
}

} // namespace dafree::platform::detail
