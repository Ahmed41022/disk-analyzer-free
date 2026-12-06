#pragma once

#include "dafree/dupes.hpp"

namespace dafree::platform {
auto inspect_content(std::string_view path) -> ContentInfo;
auto open_content(std::string_view path) -> std::unique_ptr<ContentFile>;
} // namespace dafree::platform
