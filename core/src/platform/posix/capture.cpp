#include "dafree/platform.hpp"
#include "fd.hpp"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <vector>

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;
auto stat_entry_at(int dirfd, const char *name, bool follow, RawEntry &entry) -> int;

namespace {
auto components(std::string_view input, bool absolute) -> std::vector<std::string> {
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

auto descend(int parent, const std::string &name, std::string_view display) -> int {
    // A single literal component and O_NOFOLLOW protect every ancestor, not only the leaf.
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    const int fd = ::openat(parent, name.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        const int code = errno;
        // On some platforms O_NOFOLLOW | O_DIRECTORY reports ENOTDIR for links.
        const auto kind = code == ENOTDIR || code == ELOOP ? IssueKind::Changed : issue_kind(code);
        throw IoError(std::string(display), kind, std::strerror(code));
    }
    return fd;
}

auto read_entry(int dirfd, const char *name, std::string_view display) -> RawEntry {
    RawEntry entry;
    const int code = stat_entry_at(dirfd, name, false, entry);
    if (code != 0)
        throw IoError(std::string(display), issue_kind(code), std::strerror(code));
    return entry;
}
} // namespace

auto capture_path_nofollow(const PathCaptureRequest &request) -> PathCapture {
    const auto root = request.root;
    const auto relative = request.relative;
    const auto root_parts = components(root, true);
    const auto leaf_parts = components(relative, false);
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    detail::UniqueFd directory(::open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC));
    if (directory.get() < 0) {
        const int code = errno;
        throw IoError(std::string(root), issue_kind(code), std::strerror(code));
    }
    RawEntry root_metadata = read_entry(directory.get(), ".", root);
    auto preceding_dev = root_metadata.dev;
    for (const auto &part : root_parts) {
        preceding_dev = root_metadata.dev;
        directory.reset(descend(directory.get(), part, root));
        root_metadata = read_entry(directory.get(), ".", root);
    }
    PathCapture result;
    result.root = std::move(root_metadata);
    if (result.root.dev != preceding_dev)
        result.root.kind = EntryKind::MountPoint;
    result.path = root;
    if (leaf_parts.empty()) {
        result.entry = result.root;
        return result;
    }
    if (result.path.back() != '/')
        result.path.push_back('/');
    result.path.append(relative);
    for (std::size_t index = 0; index + 1 < leaf_parts.size(); ++index) {
        directory.reset(descend(directory.get(), leaf_parts[index], relative));
        const auto parent = read_entry(directory.get(), ".", relative);
        if (parent.dev != result.root.dev || parent.kind == EntryKind::MountPoint) {
            result.crossed_mount = true;
            return result;
        }
    }
    result.entry = read_entry(directory.get(), leaf_parts.back().c_str(), relative);
    if (result.entry.dev != result.root.dev)
        result.entry.kind = EntryKind::MountPoint;
    return result;
}
} // namespace dafree::platform
