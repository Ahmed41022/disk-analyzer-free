#pragma once

#include "dafree/platform.hpp"

#include <iosfwd>
#include <optional>
#include <string_view>

namespace dafree::platform::detail {

auto volume_info_from_mountinfo(std::string_view path, std::istream &mountinfo)
    -> std::optional<VolumeInfo>;

} // namespace dafree::platform::detail
