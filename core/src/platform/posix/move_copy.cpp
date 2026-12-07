#include "move_copy.hpp"
#include "blake3.h"
#include "dafree/error.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sys/xattr.h>
#include <unistd.h>
#include <vector>

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;

namespace {

using ExtendedAttributes = std::vector<std::pair<std::string, std::vector<std::byte>>>;
constexpr std::size_t kAttributeLimit = std::size_t{64} * 1024u * 1024u;

[[noreturn]] void fail(std::string_view path, int code);

auto unsupported_xattrs(int error) noexcept -> bool {
    return error == ENOTSUP
#if defined(EOPNOTSUPP) && EOPNOTSUPP != ENOTSUP
           || error == EOPNOTSUPP
#endif
        ;
}

auto list_fd_xattrs(int fd, char *buffer, std::size_t capacity) -> ssize_t {
#ifdef __APPLE__
    return ::flistxattr(fd, buffer, capacity, 0);
#else
    return ::flistxattr(fd, buffer, capacity);
#endif
}

auto get_fd_xattr(int fd, const char *name, void *buffer, std::size_t capacity) -> ssize_t {
#ifdef __APPLE__
    return ::fgetxattr(fd, name, buffer, capacity, 0, 0);
#else
    return ::fgetxattr(fd, name, buffer, capacity);
#endif
}

auto set_fd_xattr(int fd, const char *name, const void *value, std::size_t size) -> int {
#ifdef __APPLE__
    return ::fsetxattr(fd, name, value, size, 0, 0);
#else
    return ::fsetxattr(fd, name, value, size, 0);
#endif
}

template <typename List, typename Get>
auto read_attributes(const List &list, const Get &get, std::string_view display)
    -> ExtendedAttributes {
    const auto length = list(nullptr, 0);
    if (length < 0) {
        if (unsupported_xattrs(errno))
            return {};
        fail(display, errno);
    }
    if (static_cast<std::size_t>(length) > kAttributeLimit)
        fail(display, E2BIG);
    std::vector<char> names(static_cast<std::size_t>(length));
    if (length != 0) {
        const auto actual = list(names.data(), names.size());
        if (actual < 0)
            fail(display, errno);
        if (actual != length)
            throw IoError(std::string(display), IssueKind::Changed,
                          "extended attributes changed during enumeration");
    }
    ExtendedAttributes result;
    std::size_t offset = 0;
    std::size_t remaining = kAttributeLimit - names.size();
    while (offset < names.size()) {
        const auto begin = names.begin() + static_cast<std::ptrdiff_t>(offset);
        const auto end = std::find(begin, names.end(), '\0');
        if (end == names.end() || begin == end)
            throw IoError(std::string(display), IssueKind::Io,
                          "filesystem returned an invalid extended attribute name");
        const std::string name(begin, end);
        offset += static_cast<std::size_t>(std::distance(begin, end)) + 1;
        const auto size = get(name.c_str(), nullptr, 0);
        if (size < 0)
            fail(display, errno);
        const auto capacity = static_cast<std::size_t>(size);
        if (capacity > remaining)
            fail(display, E2BIG);
        remaining -= capacity;
        std::vector<std::byte> value(capacity);
        if (size != 0) {
            const auto actual = get(name.c_str(), value.data(), value.size());
            if (actual < 0)
                fail(display, errno);
            if (actual != size)
                throw IoError(std::string(display), IssueKind::Changed,
                              "extended attribute changed during copy");
        }
        result.emplace_back(name, std::move(value));
    }
    std::sort(result.begin(), result.end(),
              [](const auto &left, const auto &right) { return left.first < right.first; });
    return result;
}

auto read_extended_attributes(int fd, std::string_view display) -> ExtendedAttributes {
    return read_attributes(
        [fd](char *buffer, std::size_t size) { return list_fd_xattrs(fd, buffer, size); },
        [fd](const char *name, void *buffer, std::size_t size) {
            return get_fd_xattr(fd, name, buffer, size);
        },
        display);
}

void write_extended_attributes(int fd, const ExtendedAttributes &attributes,
                               std::string_view display) {
    for (const auto &[name, value] : attributes) {
        const auto result = set_fd_xattr(fd, name.c_str(), value.data(), value.size());
        if (result != 0)
            fail(display, errno);
    }
}

#ifndef __APPLE__
auto anchored_link_path(int parent, const std::string &name) -> std::string {
    return "/proc/self/fd/" + std::to_string(parent) + "/" + name;
}
#endif

auto read_link_attributes(int parent, const std::string &name, std::string_view display)
    -> ExtendedAttributes {
#ifdef __APPLE__
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    const int link = ::openat(parent, name.c_str(), O_SYMLINK | O_CLOEXEC);
    if (link < 0)
        fail(display, errno);
    const detail::UniqueFd handle(link);
    return read_extended_attributes(link, display);
#else
    const auto path = anchored_link_path(parent, name);
    return read_attributes(
        [&path](char *buffer, std::size_t size) {
            return ::llistxattr(path.c_str(), buffer, size);
        },
        [&path](const char *attr, void *buffer, std::size_t size) {
            return ::lgetxattr(path.c_str(), attr, buffer, size);
        },
        display);
#endif
}

void write_link_attributes(int parent, const std::string &name,
                           const ExtendedAttributes &attributes, std::string_view display) {
#ifdef __APPLE__
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    const int link = ::openat(parent, name.c_str(), O_SYMLINK | O_CLOEXEC);
    if (link < 0)
        fail(display, errno);
    const detail::UniqueFd handle(link);
    write_extended_attributes(link, attributes, display);
#else
    const auto path = anchored_link_path(parent, name);
    for (const auto &[attr, value] : attributes) {
        if (::lsetxattr(path.c_str(), attr.c_str(), value.data(), value.size(), 0) != 0)
            fail(display, errno);
    }
#endif
}

[[noreturn]] void fail(std::string_view path, int code) {
    throw IoError(std::string(path), issue_kind(code), std::strerror(code));
}

auto stamp(const struct stat &metadata) noexcept -> std::array<timespec, 2> {
#ifdef __APPLE__
    return {metadata.st_atimespec, metadata.st_mtimespec};
#else
    return {metadata.st_atim, metadata.st_mtim};
#endif
}

auto changed(std::string_view path) -> IoError {
    return {std::string(path), IssueKind::Changed, "source changed during the copy"};
}

auto metadata(int descriptor, std::string_view display) -> struct stat {
    struct stat info{};
    if (::fstat(descriptor, &info) != 0)
        fail(display, errno);
    return info;
}

auto lookup_link(int source, const std::string &name, std::string_view display) -> std::string {
    constexpr std::size_t capacity = 512;
    std::string target(capacity, '\0');
    for (;;) {
        const auto size = ::readlinkat(source, name.c_str(), target.data(), target.size());
        if (size < 0)
            fail(display, errno);
        const auto length = static_cast<std::size_t>(size);
        if (length < target.size()) {
            target.resize(length);
            return target;
        }
        target.resize(target.size() * 2);
    }
}

auto read_block(int input, std::span<std::byte> buffer, std::string_view display) -> std::size_t {
    for (;;) {
        const auto read = ::read(input, buffer.data(), buffer.size());
        if (read >= 0)
            return static_cast<std::size_t>(read);
        if (errno != EINTR)
            fail(display, errno);
    }
}

void write_block(int output, std::span<const std::byte> bytes, std::string_view display) {
    while (!bytes.empty()) {
        const auto size = ::write(output, bytes.data(), bytes.size());
        if (size < 0 && errno == EINTR)
            continue;
        if (size <= 0)
            fail(display, size == 0 ? EIO : errno);
        bytes = bytes.subspan(static_cast<std::size_t>(size));
    }
}

using Digest = std::array<std::uint8_t, BLAKE3_OUT_LEN>;

auto digest(blake3_hasher &hasher) -> Digest {
    Digest result{};
    blake3_hasher_finalize(&hasher, result.data(), result.size());
    return result;
}

auto attributes_digest(const ExtendedAttributes &attributes) -> detail::AttributeStamp {
    if (attributes.empty())
        return {};
    blake3_hasher hasher{};
    blake3_hasher_init(&hasher);
    for (const auto &[name, value] : attributes) {
        const std::array sizes{name.size(), value.size()};
        blake3_hasher_update(&hasher, sizes.data(), sizeof(sizes));
        blake3_hasher_update(&hasher, name.data(), name.size());
        blake3_hasher_update(&hasher, value.data(), value.size());
    }
    return digest(hasher);
}

auto hash_stream(int descriptor, std::span<std::byte> buffer, std::string_view name) -> Digest {
    if (::lseek(descriptor, 0, SEEK_SET) < 0)
        fail(name, errno);
    blake3_hasher hasher{};
    blake3_hasher_init(&hasher);
    while (const auto size = read_block(descriptor, buffer, name))
        blake3_hasher_update(&hasher, buffer.data(), size);
    return digest(hasher);
}

auto copy_regular(int source, int target, const RawEntry &entry, std::string_view display,
                  const detail::MoveCopyOptions &options) -> detail::CopyRecord {
    // NOLINTBEGIN(cppcoreguidelines-pro-type-vararg)
    const int input =
        ::openat(source, entry.name.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    // NOLINTEND(cppcoreguidelines-pro-type-vararg)
    if (input < 0)
        fail(display, errno);
    const detail::UniqueFd source_file(input);
    const auto before = metadata(input, display);
    const auto planned = detail::action_stat(source, entry, display);
    if (!S_ISREG(before.st_mode) || !detail::same_copy_stat(before, planned))
        throw changed(display);
    const auto attributes = read_extended_attributes(input, display);

    // NOLINTBEGIN(cppcoreguidelines-pro-type-vararg)
    const int output =
        ::openat(target, entry.name.c_str(), O_RDWR | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                 S_IRUSR | S_IWUSR);
    // NOLINTEND(cppcoreguidelines-pro-type-vararg)
    if (output < 0)
        fail(display, errno);
    const detail::UniqueFd stage_file(output);

    blake3_hasher hasher{};
    if (options.verify)
        blake3_hasher_init(&hasher);
    std::uint64_t total = 0;
    while (const auto size = read_block(input, options.buffer, display)) {
        if (size > entry.size - total)
            throw changed(display);
        write_block(output, options.buffer.first(size), display);
        if (options.verify)
            blake3_hasher_update(&hasher, options.buffer.data(), size);
        total += size;
    }
    if (total != entry.size || !detail::same_copy_stat(before, metadata(input, display)) ||
        metadata(output, display).st_size != before.st_size)
        throw changed(display);
    if (options.verify && digest(hasher) != hash_stream(output, options.buffer, display))
        throw IoError(std::string(display), IssueKind::Io,
                      "the copied file failed BLAKE3 verification");
    detail::set_copied_attributes(output, before, display);
    write_extended_attributes(output, attributes, display);
    if (read_extended_attributes(input, display) != attributes ||
        read_extended_attributes(output, display) != attributes)
        throw IoError(std::string(display), IssueKind::Changed,
                      "extended attributes changed after metadata was applied");
    if (::fsync(output) != 0)
        fail(display, errno);
    return {before, attributes_digest(attributes)};
}

} // namespace

auto detail::same_copy_stat(const struct stat &a, const struct stat &b) noexcept -> bool {
    const auto time_a = stamp(a).back();
    const auto time_b = stamp(b).back();
    return a.st_dev == b.st_dev && a.st_ino == b.st_ino && a.st_mode == b.st_mode &&
           a.st_size == b.st_size && time_a.tv_sec == time_b.tv_sec &&
           time_a.tv_nsec == time_b.tv_nsec;
}

auto detail::action_stat(int parent, const RawEntry &entry, std::string_view display)
    -> struct stat {
    struct stat info{};
    if (::fstatat(parent, entry.name.c_str(), &info, AT_SYMLINK_NOFOLLOW) != 0)
        fail(display, errno);
    if (static_cast<std::uint64_t>(info.st_dev) != entry.dev ||
        static_cast<std::uint64_t>(info.st_ino) != entry.ino_lo)
        throw changed(display);
    return info;
}

auto detail::stamp_entry_attributes(int parent, const RawEntry &entry, std::string_view display)
    -> AttributeStamp {
    if (entry.kind == EntryKind::Symlink) {
        const auto before = action_stat(parent, entry, display);
        auto attributes = read_link_attributes(parent, entry.name, display);
        const auto after = action_stat(parent, entry, display);
        if (!same_copy_stat(before, after))
            throw changed(display);
        return attributes_digest(attributes);
    }
    // NOLINTBEGIN(cppcoreguidelines-pro-type-vararg)
    const int fd =
        entry.kind == EntryKind::Dir
            ? open_action_directory(parent, entry.name, display).release()
            : ::openat(parent, entry.name.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    // NOLINTEND(cppcoreguidelines-pro-type-vararg)
    if (fd < 0)
        fail(display, errno);
    const UniqueFd handle(fd);
    const auto actual = metadata(fd, display);
    if ((entry.kind == EntryKind::File && !S_ISREG(actual.st_mode)) ||
        !same_copy_stat(actual, action_stat(parent, entry, display)))
        throw changed(display);
    auto attributes = read_extended_attributes(fd, display);
    if (!same_copy_stat(actual, action_stat(parent, entry, display)))
        throw changed(display);
    return attributes_digest(attributes);
}

void detail::set_copied_attributes(int fd, const struct stat &original, std::string_view display) {
    const auto times = stamp(original);
    const auto permissions = static_cast<mode_t>(original.st_mode & (S_IRWXU | S_IRWXG | S_IRWXO));
    if (::fchmod(fd, permissions) != 0 || ::futimens(fd, times.data()) != 0)
        fail(display, errno);
}

auto detail::copy_action_leaf(int source, int target, const RawEntry &entry,
                              std::string_view display, const MoveCopyOptions &options)
    -> CopyRecord {
    if (entry.kind == EntryKind::File)
        return copy_regular(source, target, entry, display, options);
    if (entry.kind != EntryKind::Symlink)
        fail(display, ENOTSUP);
    const auto original = action_stat(source, entry, display);
    const auto name = lookup_link(source, entry.name, display);
    const auto attributes = read_link_attributes(source, entry.name, display);
    if (!S_ISLNK(original.st_mode) ||
        !same_copy_stat(original, action_stat(source, entry, display)) ||
        attributes != read_link_attributes(source, entry.name, display))
        throw changed(display);
    if (::symlinkat(name.c_str(), target, entry.name.c_str()) != 0)
        fail(display, errno);
    write_link_attributes(target, entry.name, attributes, display);
    if (!same_copy_stat(original, action_stat(source, entry, display)) ||
        read_link_attributes(source, entry.name, display) != attributes ||
        read_link_attributes(target, entry.name, display) != attributes)
        throw IoError(std::string(display), IssueKind::Changed,
                      "symlink extended attributes changed or were not preserved during copy");
    const auto times = stamp(original);
    if (::utimensat(target, entry.name.c_str(), times.data(), AT_SYMLINK_NOFOLLOW) != 0)
        fail(display, errno);
    if (read_link_attributes(source, entry.name, display) != attributes ||
        read_link_attributes(target, entry.name, display) != attributes)
        throw IoError(std::string(display), IssueKind::Changed,
                      "symlink extended attributes changed after metadata was applied");
    return {original, attributes_digest(attributes)};
}

void detail::sync_copy_directory(int directory, std::string_view display) {
    if (::fsync(directory) != 0 && errno != EINVAL && errno != ENOTSUP)
        fail(display, errno);
}

auto detail::copy_action_tree(int source, int target, const RawEntry &root, const std::string &path,
                              const MoveCopyOptions &options) -> CopyManifest {
    CopyManifest manifest;
    if (root.kind != EntryKind::Dir) {
        manifest.emplace(path, copy_action_leaf(source, target, root, path, options));
        return manifest;
    }

    struct Frame {
        UniqueFd source, target;
        DirListing listing;
        struct stat stamp;
        std::size_t path_size;
        std::size_t next = 0;
    };
    const auto open = [&manifest](int from, int into, const RawEntry &entry,
                                  const std::string &display) -> Frame {
        const auto before = action_stat(from, entry, display);
        auto input = open_action_directory(from, entry.name, display);
        if (!same_copy_stat(before, metadata(input.get(), display)))
            throw changed(display);
        auto listing = action_children(input.get(), display);
        if (listing.partial || !listing.issues.empty())
            throw IoError(display, IssueKind::Io, "could not enumerate all source entries");
        if (::mkdirat(into, entry.name.c_str(), S_IRWXU) != 0)
            fail(display, errno);
        auto output = open_action_directory(into, entry.name, display);
        const auto attributes = attributes_digest(read_extended_attributes(input.get(), display));
        manifest.emplace(display, CopyRecord{before, attributes});
        return {std::move(input), std::move(output), std::move(listing), before, display.size()};
    };

    std::vector<Frame> stack;
    auto display = path;
    stack.push_back(open(source, target, root, display));
    while (!stack.empty()) {
        auto &frame = stack.back();
        display.resize(frame.path_size);
        if (frame.next == frame.listing.entries.size()) {
            if (!same_copy_stat(frame.stamp, metadata(frame.source.get(), display)))
                throw changed(display);
            const auto attributes = read_extended_attributes(frame.source.get(), display);
            if (attributes_digest(attributes) != manifest.at(display).attributes)
                throw changed(display);
            set_copied_attributes(frame.target.get(), frame.stamp, display);
            write_extended_attributes(frame.target.get(), attributes, display);
            if (read_extended_attributes(frame.source.get(), display) != attributes ||
                read_extended_attributes(frame.target.get(), display) != attributes)
                throw IoError(display, IssueKind::Io,
                              "directory extended attributes changed or were not preserved");
            sync_copy_directory(frame.target.get(), display);
            stack.pop_back();
            continue;
        }
        const auto &child = frame.listing.entries.at(frame.next++);
        display.push_back('/');
        display.append(child.name);
        if (child.dev != root.dev || child.kind == EntryKind::MountPoint)
            fail(display, EXDEV);
        if (child.kind == EntryKind::Dir) {
            stack.push_back(open(frame.source.get(), frame.target.get(), child, display));
        } else {
            manifest.emplace(display, copy_action_leaf(frame.source.get(), frame.target.get(),
                                                       child, display, options));
        }
    }
    return manifest;
}

} // namespace dafree::platform
