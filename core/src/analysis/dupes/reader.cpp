#include "../../platform/content_reader.hpp"

namespace dafree {

auto LocalReader::inspect(std::string_view path) -> ContentInfo {
    return platform::inspect_content(path);
}

auto LocalReader::open(std::string_view path) -> std::unique_ptr<ContentFile> {
    return platform::open_content(path);
}

} // namespace dafree
