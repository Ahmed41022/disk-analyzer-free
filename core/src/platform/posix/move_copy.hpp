#pragma once

#include "action_path.hpp"
#include "dafree/move.hpp"

#include <array>
#include <map>
#include <span>
#include <sys/stat.h>

namespace dafree::platform::detail {

using AttributeStamp = std::array<std::uint8_t, 32>;
struct CopyRecord {
    struct stat metadata{};
    AttributeStamp attributes{};
};
using CopyManifest = std::map<std::string, CopyRecord, std::less<>>;

struct MoveCopyOptions {
    std::span<std::byte> buffer;
    bool verify;
};

/// Copy one regular file or symbolic link into an exclusive name in a private workspace.
auto copy_action_leaf(int source, int target, const RawEntry &entry, std::string_view display,
                      const MoveCopyOptions &options) -> CopyRecord;

/// Copy a whole subtree without following links and record its source identities.
auto copy_action_tree(int source, int target, const RawEntry &root, const std::string &path,
                      const MoveCopyOptions &options) -> CopyManifest;

void move_across_volumes(const ActionPath &source, const ActionPath &dest,
                         const std::optional<RawEntry> &existing, const std::string &path,
                         const MoveOptions &options, MoveReport &report);

void sync_copy_directory(int directory, std::string_view display);

auto action_stat(int parent, const RawEntry &entry, std::string_view display) -> struct stat;
void set_copied_attributes(int fd, const struct stat &original, std::string_view display);
auto same_copy_stat(const struct stat &a, const struct stat &b) noexcept -> bool;
auto stamp_entry_attributes(int parent, const RawEntry &entry, std::string_view display)
    -> AttributeStamp;

} // namespace dafree::platform::detail
