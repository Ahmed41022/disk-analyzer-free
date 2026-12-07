#pragma once

#include "dafree/remove.hpp"
#include "fd.hpp"

#include <functional>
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
auto action_entry_if_present(int parent, const std::string &name, std::string_view display)
    -> std::optional<RawEntry>;
enum class RemovalPhase { BeforeChildren, BeforeUnlink };
using RemovalGuard = std::function<void(int, const RawEntry &, std::string_view, RemovalPhase)>;
auto dispose_action_tree(int parent, const RawEntry &entry, const std::string &path,
                         RemoveReport &report, const RemovalGuard &guard = {}) -> bool;
void inspect_action_contents(int parent, const RawEntry &root, const std::string &display,
                             RemoveReport &report);
void require_action_directory_write(int directory, std::string_view display);
auto action_children(int directory, std::string_view display) -> DirListing;
auto rename_action_entry(int source, const char *leaf, int destination, const char *name) -> int;

} // namespace dafree::platform::detail
