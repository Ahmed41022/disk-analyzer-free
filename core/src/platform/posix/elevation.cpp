#include "dafree/platform.hpp"

#include <unistd.h>

namespace dafree::platform {

auto is_elevated() -> bool { return ::geteuid() == 0; }

void relaunch_elevated(std::span<const std::string>, std::string_view) {
    throw Unsupported("elevated relaunch is unsupported on POSIX");
}

} // namespace dafree::platform
