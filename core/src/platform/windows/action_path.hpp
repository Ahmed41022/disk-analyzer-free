#pragma once

#include "dafree/remove.hpp"
#include "internal.hpp"

#include <functional>

namespace dafree::platform::detail {

struct ActionPath {
    std::vector<UniqueHandle> ancestors;
    UniqueHandle leaf;
    PathCapture capture;
};

auto open_action_path(const PathCaptureRequest &request, DWORD leaf_access, DWORD anchor_access = 0)
    -> ActionPath;
auto open_action_component(HANDLE parent, std::wstring_view name, bool directory,
                           DWORD extra_access = 0) -> UniqueHandle;
auto create_action_file(HANDLE parent, std::wstring_view name, DWORD access = 0) -> UniqueHandle;
auto create_action_directory(HANDLE parent, std::wstring_view name, DWORD access = 0,
                             PSECURITY_DESCRIPTOR security = nullptr) -> UniqueHandle;
auto action_user_sid() -> std::wstring;
auto action_metadata(HANDLE handle) -> RawEntry;
auto action_children(HANDLE directory, std::string_view display) -> DirListing;
auto rename_action_entry(HANDLE source, HANDLE destination, std::wstring_view name,
                         bool overwrite = false) -> DWORD;
auto duplicate_action_handle(HANDLE handle, std::string_view display) -> UniqueHandle;
enum class RemovalPhase { BeforeChildren, BeforeUnlink };
using RemovalGuard = std::function<void(HANDLE, const RawEntry &, std::string_view, RemovalPhase)>;
auto dispose_action_tree(HANDLE handle, const RawEntry &entry, std::string_view path,
                         RemoveReport &report, const RemovalGuard &guard = {}) -> bool;
void dispose_action_entry(HANDLE handle, std::string_view display);
auto check_trash_contents(HANDLE handle, const RawEntry &entry, std::string_view path,
                          RemoveReport &report) -> bool;
// Compare identities, because one directory can have several names.
auto is_within_directory(const ActionPath &path, HANDLE directory) -> bool;
void recycle_in_directory(HANDLE source, HANDLE destination, std::wstring_view original,
                          std::uint64_t bytes);

} // namespace dafree::platform::detail
