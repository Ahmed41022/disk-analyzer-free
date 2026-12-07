#include "action_path.hpp"

#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <vector>
#ifdef __linux__
#include <sys/syscall.h>
#endif

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;
auto stat_entry_at(int dirfd, const char *name, bool follow, RawEntry &entry) -> int;

auto detail::action_path_components(std::string_view input, bool absolute)
    -> std::vector<std::string> {
    if (input.find('\0') != std::string_view::npos || absolute != input.starts_with('/'))
        throw IoError(std::string(input), IssueKind::InvalidName, "invalid action capture path");
    std::vector<std::string> parts;
    std::size_t begin = absolute ? 1 : 0;
    while (begin < input.size()) {
        const auto slash = input.find('/', begin);
        const auto stop = slash == std::string_view::npos ? input.size() : slash;
        const auto part = input.substr(begin, stop - begin);
        if (part.empty() || part == "." || part == "..")
            throw IoError(std::string(input), IssueKind::InvalidName,
                          "action capture requires literal path components");
        parts.emplace_back(part);
        begin = stop + 1;
    }
    return parts;
}

auto detail::open_action_directory(int parent, const std::string &name, std::string_view display)
    -> UniqueFd {
    // A single literal component and O_NOFOLLOW protect every ancestor, not only the leaf.
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    const int fd = ::openat(parent, name.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        const int code = errno;
        // On some platforms O_NOFOLLOW | O_DIRECTORY reports ENOTDIR for links.
        const auto kind = code == ENOTDIR || code == ELOOP ? IssueKind::Changed : issue_kind(code);
        throw IoError(std::string(display), kind, std::strerror(code));
    }
    return UniqueFd(fd);
}

auto detail::action_entry(int dirfd, const char *name, std::string_view display) -> RawEntry {
    RawEntry entry;
    const int code = stat_entry_at(dirfd, name, false, entry);
    if (code != 0)
        throw IoError(std::string(display), issue_kind(code), std::strerror(code));
    return entry;
}

auto detail::action_entry_if_present(int parent, const std::string &name, std::string_view display)
    -> std::optional<RawEntry> {
    RawEntry entry;
    const int code = stat_entry_at(parent, name.c_str(), false, entry);
    if (code == ENOENT)
        return std::nullopt;
    if (code != 0)
        throw IoError(std::string(display), issue_kind(code), std::strerror(code));
    return entry;
}

void detail::require_action_directory_write(int directory, std::string_view display) {
    if (::faccessat(directory, ".", W_OK | X_OK, AT_EACCESS) != 0) {
        const int code = errno;
        throw IoError(std::string(display), issue_kind(code), std::strerror(code));
    }
}

auto detail::rename_action_entry(int source, const char *leaf, int destination, const char *name)
    -> int {
#ifdef __APPLE__
    return ::renameatx_np(source, leaf, destination, name, RENAME_EXCL);
#else
    constexpr unsigned int no_replace = 1; // RENAME_NOREPLACE
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    return static_cast<int>(::syscall(SYS_renameat2, source, leaf, destination, name, no_replace));
#endif
}

auto detail::open_action_path(const PathCaptureRequest &request) -> ActionPath {
    const auto root = request.root;
    const auto relative = request.relative;
    const auto root_parts = action_path_components(root, true);
    const auto leaf_parts = action_path_components(relative, false);
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    detail::UniqueFd directory(::open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC));
    if (directory.get() < 0) {
        const int code = errno;
        throw IoError(std::string(root), issue_kind(code), std::strerror(code));
    }
    RawEntry root_metadata = action_entry(directory.get(), ".", root);
    auto preceding_dev = root_metadata.dev;
    for (const auto &part : root_parts) {
        preceding_dev = root_metadata.dev;
        directory.reset(open_action_directory(directory.get(), part, root).release());
        root_metadata = action_entry(directory.get(), ".", root);
    }
    PathCapture result;
    result.root = std::move(root_metadata);
    if (result.root.dev != preceding_dev)
        result.root.kind = EntryKind::MountPoint;
    result.path = root;
    if (leaf_parts.empty()) {
        result.entry = result.root;
        return {std::move(directory), std::move(result), {}};
    }
    if (result.path.back() != '/')
        result.path.push_back('/');
    result.path.append(relative);
    for (std::size_t index = 0; index + 1 < leaf_parts.size(); ++index) {
        directory.reset(
            open_action_directory(directory.get(), leaf_parts[index], relative).release());
        const auto parent = action_entry(directory.get(), ".", relative);
        if (parent.dev != result.root.dev || parent.kind == EntryKind::MountPoint) {
            result.crossed_mount = true;
            return {std::move(directory), std::move(result), {}};
        }
    }
    result.entry = action_entry(directory.get(), leaf_parts.back().c_str(), relative);
    if (result.entry.dev != result.root.dev)
        result.entry.kind = EntryKind::MountPoint;
    return {std::move(directory), std::move(result), leaf_parts.back()};
}

auto capture_path_nofollow(const PathCaptureRequest &request) -> PathCapture {
    return detail::open_action_path(request).capture;
}
} // namespace dafree::platform
