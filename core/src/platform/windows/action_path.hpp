#pragma once

#include "dafree/remove.hpp"
#include "internal.hpp"

namespace dafree::platform::detail {

struct ActionPath {
    std::vector<UniqueHandle> ancestors;
    UniqueHandle leaf;
    PathCapture capture;
};

auto open_action_path(const PathCaptureRequest &request, DWORD leaf_access) -> ActionPath;
auto open_action_component(HANDLE parent, std::wstring_view name, bool directory,
                           DWORD extra_access = 0) -> UniqueHandle;
auto create_action_file(HANDLE parent, std::wstring_view name) -> UniqueHandle;
auto action_metadata(HANDLE handle) -> RawEntry;
auto action_children(HANDLE directory, std::string_view display) -> DirListing;
void dispose_action_entry(HANDLE handle, std::string_view display);
auto check_trash_contents(HANDLE handle, const RawEntry &entry, std::string_view path,
                          RemoveReport &report) -> bool;
void recycle_in_directory(HANDLE source, HANDLE destination, std::wstring_view original,
                          std::uint64_t bytes);

} // namespace dafree::platform::detail
