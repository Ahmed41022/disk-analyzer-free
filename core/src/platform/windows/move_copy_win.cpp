#include "move_copy_win.hpp"
#include "../remove_internal.hpp"
#include "blake3.h"

#include <winioctl.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstring>
#include <vector>

namespace dafree::platform {
namespace {

using Digest = std::array<std::uint8_t, BLAKE3_OUT_LEN>;

auto digest(blake3_hasher &hasher) -> Digest {
    Digest result{};
    blake3_hasher_finalize(&hasher, result.data(), result.size());
    return result;
}

auto read_block(HANDLE input, std::span<std::byte> buffer, std::string_view display) -> DWORD {
    DWORD size = 0;
    if (!::ReadFile(input, buffer.data(), static_cast<DWORD>(buffer.size()), &size, nullptr))
        detail::fail(display, ::GetLastError());
    return size;
}

void write_block(HANDLE output, std::span<const std::byte> bytes, std::string_view display) {
    while (!bytes.empty()) {
        DWORD size = 0;
        if (!::WriteFile(output, bytes.data(), static_cast<DWORD>(bytes.size()), &size, nullptr))
            detail::fail(display, ::GetLastError());
        if (size == 0)
            detail::fail(display, ERROR_WRITE_FAULT);
        bytes = bytes.subspan(size);
    }
}

auto hash_stream(HANDLE target, std::span<std::byte> buffer, std::string_view display) -> Digest {
    if (!::SetFilePointerEx(target, {}, nullptr, FILE_BEGIN))
        detail::fail(display, ::GetLastError());
    blake3_hasher hasher{};
    blake3_hasher_init(&hasher);
    while (const auto size = read_block(target, buffer, display))
        blake3_hasher_update(&hasher, buffer.data(), size);
    return digest(hasher);
}

void require_no_named_streams(HANDLE handle, std::string_view display) {
    constexpr std::size_t limit = 4u * 1024u * 1024u;
    std::vector<std::byte> buffer(4096);
    DWORD error = ERROR_SUCCESS;
    for (;;) {
        if (::GetFileInformationByHandleEx(handle, FileStreamInfo, buffer.data(),
                                           static_cast<DWORD>(buffer.size())))
            break;
        error = ::GetLastError();
        if (error == ERROR_HANDLE_EOF)
            return; // Directories and reparse entries may have no data streams.
        if (error != ERROR_MORE_DATA || buffer.size() >= limit)
            detail::fail(display, error == ERROR_MORE_DATA ? ERROR_NOT_SUPPORTED : error);
        buffer.resize(std::min(limit, buffer.size() * 2));
    }

    constexpr auto header = offsetof(FILE_STREAM_INFO, StreamName);
    std::size_t offset = 0;
    for (;;) {
        if (offset > buffer.size() || buffer.size() - offset < header)
            detail::fail(display, ERROR_INVALID_DATA);
        FILE_STREAM_INFO stream{};
        std::memcpy(&stream, buffer.data() + offset, header);
        if (stream.StreamNameLength % sizeof(wchar_t) != 0 ||
            stream.StreamNameLength > buffer.size() - offset - header)
            detail::fail(display, ERROR_INVALID_DATA);
        constexpr std::wstring_view unnamed = L"::$DATA";
        if (stream.StreamNameLength != unnamed.size() * sizeof(wchar_t) ||
            std::memcmp(buffer.data() + offset + header, unnamed.data(), stream.StreamNameLength) !=
                0)
            throw IoError(std::string(display), IssueKind::Io,
                          "named or unsupported data streams cannot be moved safely");
        if (stream.NextEntryOffset == 0)
            return;
        if (stream.NextEntryOffset < header + stream.StreamNameLength ||
            stream.NextEntryOffset > buffer.size() - offset)
            detail::fail(display, ERROR_INVALID_DATA);
        offset += stream.NextEntryOffset;
    }
}

void copy_link(HANDLE source, HANDLE target, std::string_view display) {
    std::array<std::byte, MAXIMUM_REPARSE_DATA_BUFFER_SIZE> buffer{};
    DWORD length = 0;
    if (!::DeviceIoControl(source, FSCTL_GET_REPARSE_POINT, nullptr, 0, buffer.data(),
                           static_cast<DWORD>(buffer.size()), &length, nullptr))
        detail::fail(display, ::GetLastError());
    DWORD unused = 0;
    if (!::DeviceIoControl(target, FSCTL_SET_REPARSE_POINT, buffer.data(), length, nullptr, 0,
                           &unused, nullptr))
        detail::fail(display, ::GetLastError());
}

void copy_bytes(HANDLE source, HANDLE target, std::uint64_t expected, std::span<std::byte> buffer,
                bool verify, std::string_view display) {
    blake3_hasher hasher{};
    if (verify)
        blake3_hasher_init(&hasher);
    std::uint64_t total = 0;
    while (const auto size = read_block(source, buffer, display)) {
        if (size > expected - total)
            throw IoError(std::string(display), IssueKind::Changed,
                          "source changed during the copy");
        write_block(target, buffer.first(size), display);
        if (verify)
            blake3_hasher_update(&hasher, buffer.data(), size);
        total += size;
    }
    LARGE_INTEGER target_size{};
    if (!::GetFileSizeEx(target, &target_size))
        detail::fail(display, ::GetLastError());
    if (total != expected || target_size.QuadPart < 0 ||
        static_cast<std::uint64_t>(target_size.QuadPart) != expected)
        throw IoError(std::string(display), IssueKind::Changed,
                      "file size changed during the copy");
    if (verify && digest(hasher) != hash_stream(target, buffer, display))
        throw IoError(std::string(display), IssueKind::Io,
                      "the copied file failed BLAKE3 verification");
}

} // namespace

auto detail::copy_stamp(HANDLE source, std::string_view display) -> CopyStamp {
    FILE_BASIC_INFO attributes{};
    if (!::GetFileInformationByHandleEx(source, FileBasicInfo, &attributes, sizeof(attributes)))
        fail(display, ::GetLastError());
    auto identity = action_metadata(source);
    const auto size = identity.size;
    require_no_named_streams(source, display);
    return {std::move(identity), attributes, size};
}

auto detail::same_copy_stamp(const CopyStamp &left, const CopyStamp &right) noexcept -> bool {
    return same_remove_identity(left.identity, remove_identity(right.identity), false) &&
           left.size == right.size &&
           left.attributes.LastWriteTime.QuadPart == right.attributes.LastWriteTime.QuadPart &&
           left.attributes.FileAttributes == right.attributes.FileAttributes;
}

void detail::set_copied_attributes(HANDLE target, const FILE_BASIC_INFO &source,
                                   std::string_view display) {
    FILE_BASIC_INFO attributes{};
    attributes.LastAccessTime = source.LastAccessTime;
    attributes.LastWriteTime = source.LastWriteTime;
    attributes.FileAttributes = source.FileAttributes & FILE_ATTRIBUTE_READONLY;
    if (!::SetFileInformationByHandle(target, FileBasicInfo, &attributes, sizeof(attributes)))
        fail(display, ::GetLastError());
}

auto detail::copy_action_leaf(HANDLE source, HANDLE target, const RawEntry &entry,
                              std::span<std::byte> buffer, bool verify, std::string_view display)
    -> CopyStamp {
    auto before = copy_stamp(source, display);
    if (!same_remove_identity(before.identity, remove_identity(entry), true))
        throw IoError(std::string(display), IssueKind::Changed, "source changed during the copy");
    if (entry.kind == EntryKind::File) {
        copy_bytes(source, target, before.size, buffer, verify, display);
    } else if (entry.kind == EntryKind::Symlink || entry.kind == EntryKind::Junction) {
        copy_link(source, target, display);
    } else {
        fail(display, ERROR_NOT_SUPPORTED);
    }

    if (!same_copy_stamp(before, copy_stamp(source, display)))
        throw IoError(std::string(display), IssueKind::Changed, "source changed during the copy");
    set_copied_attributes(target, before.attributes, display);
    if (entry.kind == EntryKind::File && !::FlushFileBuffers(target))
        fail(display, ::GetLastError());
    return before;
}

auto detail::create_copy_target(HANDLE parent, std::wstring_view name, const CopyStamp &source)
    -> UniqueHandle {
    constexpr DWORD access = FILE_READ_DATA | FILE_WRITE_ATTRIBUTES;
    if ((source.attributes.FileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0) {
        constexpr DWORD directory_access =
            access | FILE_LIST_DIRECTORY | FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY;
        return create_action_directory(parent, name, directory_access);
    }
    return create_action_file(parent, name, access);
}

auto detail::copy_action_tree(HANDLE source, HANDLE target, const RawEntry &root,
                              const std::string &path, std::span<std::byte> buffer, bool verify)
    -> CopyManifest {
    CopyManifest manifest;
    if (root.kind != EntryKind::Dir) {
        manifest.emplace(path, copy_action_leaf(source, target, root, buffer, verify, path));
        return manifest;
    }
    struct Frame {
        UniqueHandle source, target;
        DirListing listing;
        CopyStamp stamp;
        std::size_t path_size;
        std::size_t next = 0;
    };
    const auto open = [&manifest](UniqueHandle input, UniqueHandle output, CopyStamp before,
                                  const std::string &display) -> Frame {
        auto listing = action_children(input.get(), display);
        if (listing.partial || !listing.issues.empty())
            throw IoError(display, IssueKind::Io, "could not enumerate all source entries");
        manifest.emplace(display, before);
        return {std::move(input), std::move(output), std::move(listing), std::move(before),
                display.size()};
    };
    std::vector<Frame> stack;
    auto display = path;
    stack.push_back(open(duplicate_action_handle(source, display),
                         duplicate_action_handle(target, display), copy_stamp(source, display),
                         display));
    while (!stack.empty()) {
        auto &frame = stack.back();
        display.resize(frame.path_size);
        if (frame.next == frame.listing.entries.size()) {
            if (!same_copy_stamp(frame.stamp, copy_stamp(frame.source.get(), display)))
                throw IoError(display, IssueKind::Changed, "source changed during the copy");
            set_copied_attributes(frame.target.get(), frame.stamp.attributes, display);
            stack.pop_back();
            continue;
        }
        const auto &child = frame.listing.entries.at(frame.next++);
        display.push_back('\\');
        display.append(child.name);
        const auto name = from_wtf8(child.name);
        auto input = open_action_component(frame.source.get(), name, false, FILE_READ_DATA);
        auto before = copy_stamp(input.get(), display);
        if (before.identity.kind == EntryKind::MountPoint || before.identity.dev != root.dev)
            fail(display, ERROR_NOT_SAME_DEVICE);
        auto expected = remove_identity(child);
        if (expected.kind == EntryKind::OtherReparse && before.identity.kind != EntryKind::Dir &&
            before.identity.kind != EntryKind::File)
            expected.kind = before.identity.kind;
        if (!same_remove_identity(before.identity, expected, true))
            throw IoError(display, IssueKind::Changed, "source changed during the copy");
        auto output = create_copy_target(frame.target.get(), name, before);
        if (before.identity.kind == EntryKind::Dir) {
            stack.push_back(open(std::move(input), std::move(output), std::move(before), display));
        } else {
            const auto copied = copy_action_leaf(input.get(), output.get(), before.identity, buffer,
                                                 verify, display);
            manifest.emplace(display, copied);
        }
    }
    return manifest;
}

} // namespace dafree::platform
