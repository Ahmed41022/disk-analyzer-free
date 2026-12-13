#pragma once

#include "action_path.hpp"
#include "dafree/move.hpp"

#include <map>
#include <span>

namespace dafree::platform::detail {

struct CopyStamp {
    RawEntry identity;
    FILE_BASIC_INFO attributes;
    std::uint64_t size;
};

using CopyManifest = std::map<std::string, CopyStamp, std::less<>>;

auto copy_stamp(HANDLE source, std::string_view display) -> CopyStamp;
auto same_copy_stamp(const CopyStamp &left, const CopyStamp &right) noexcept -> bool;
void set_copied_attributes(HANDLE target, const FILE_BASIC_INFO &source, std::string_view display);
void move_across_volumes(const ActionPath &source, HANDLE destination, const std::wstring &leaf,
                         const std::string &path, const MoveOptions &options, MoveReport &report,
                         const std::optional<RawEntry> &existing = {});
auto create_copy_target(HANDLE parent, std::wstring_view name, const CopyStamp &source)
    -> UniqueHandle;
auto copy_action_tree(HANDLE source, HANDLE target, const RawEntry &root, const std::string &path,
                      std::span<std::byte> buffer, bool verify) -> CopyManifest;
auto copy_action_leaf(HANDLE source, HANDLE target, const RawEntry &entry,
                      std::span<std::byte> buffer, bool verify, std::string_view display)
    -> CopyStamp;

} // namespace dafree::platform::detail
