#pragma once

#include "dafree/platform.hpp"
#include "fd.hpp"

#include <string>
#include <vector>

namespace dafree::platform::detail {

struct ActionPath {
    UniqueFd parent;
    PathCapture capture;
    std::string leaf;
};

auto action_path_components(std::string_view input, bool absolute) -> std::vector<std::string>;

// Keep the parent open for the caller so reading metadata and acting use the same anchor.
auto open_action_path(const PathCaptureRequest &request) -> ActionPath;

auto action_entry(int parent, const char *name, std::string_view display) -> RawEntry;
auto open_action_directory(int parent, const std::string &name, std::string_view display)
    -> UniqueFd;
void require_action_directory_write(int directory, std::string_view display);
auto action_children(int directory, std::string_view display) -> DirListing;
auto rename_action_entry(int source, const char *leaf, int destination, const char *name) -> int;

} // namespace dafree::platform::detail
