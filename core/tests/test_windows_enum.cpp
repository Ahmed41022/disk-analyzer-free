#include "../src/platform/windows/action_path.hpp"
#include "../src/platform/windows/move_copy_win.hpp"
#include "dafree/platform.hpp"
#include "dafree/remove.hpp"

#include <doctest/doctest.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <stdexcept>
#include <vector>
#include <winioctl.h>

namespace {

namespace detail = dafree::platform::detail;

void cleanup_temp(const std::wstring &path) noexcept {
    WIN32_FIND_DATAW data{};
    const HANDLE search = ::FindFirstFileW((path + L"\\*").c_str(), &data);
    if (search != INVALID_HANDLE_VALUE) {
        do {
            const std::wstring_view name(data.cFileName);
            if (name == L"." || name == L"..")
                continue;
            const auto child = path + L"\\" + std::wstring(name);
            if ((data.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0) {
                if ((data.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) == 0)
                    cleanup_temp(child);
                else
                    ::RemoveDirectoryW(child.c_str());
            } else {
                ::DeleteFileW(child.c_str());
            }
        } while (::FindNextFileW(search, &data));
        ::FindClose(search);
    }
    ::RemoveDirectoryW(path.c_str());
}

class TempDir {
  public:
    TempDir() {
        std::array<wchar_t, MAX_PATH + 1> base{}, unique{};
        if (::GetTempPathW(static_cast<DWORD>(base.size()), base.data()) == 0 ||
            ::GetTempFileNameW(base.data(), L"daf", 0, unique.data()) == 0)
            throw std::runtime_error("temporary directory name failed");
        if (!::DeleteFileW(unique.data()) || !::CreateDirectoryW(unique.data(), nullptr))
            throw std::runtime_error("temporary directory creation failed");
        root = detail::native_path(detail::to_wtf8(unique.data()));
    }
    ~TempDir() { cleanup_temp(root); }
    TempDir(const TempDir &) = delete;
    TempDir &operator=(const TempDir &) = delete;
    std::wstring root;
};

void write_file(const std::wstring &path, std::string_view bytes) {
    detail::UniqueHandle file(::CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                                            FILE_ATTRIBUTE_NORMAL, nullptr));
    REQUIRE(file.get() != INVALID_HANDLE_VALUE);
    DWORD written = 0;
    REQUIRE(
        ::WriteFile(file.get(), bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr));
    REQUIRE(written == bytes.size());
}

void write_stream(const std::wstring &path, std::wstring_view stream, std::string_view bytes) {
    const auto name = path + L":" + std::wstring(stream) + L":$DATA";
    detail::UniqueHandle file(::CreateFileW(name.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                                            FILE_ATTRIBUTE_NORMAL, nullptr));
    REQUIRE(file.get() != INVALID_HANDLE_VALUE);
    DWORD written = 0;
    REQUIRE(
        ::WriteFile(file.get(), bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr));
    REQUIRE(written == bytes.size());
}

auto read_stream(const std::wstring &path, std::wstring_view stream) -> std::string {
    const auto name = path + L":" + std::wstring(stream) + L":$DATA";
    constexpr DWORD sharing = FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE;
    detail::UniqueHandle file(::CreateFileW(name.c_str(), GENERIC_READ, sharing, nullptr,
                                            OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
    REQUIRE(file.get() != INVALID_HANDLE_VALUE);
    std::array<char, 128> buffer{};
    DWORD read = 0;
    REQUIRE(
        ::ReadFile(file.get(), buffer.data(), static_cast<DWORD>(buffer.size()), &read, nullptr));
    return {buffer.data(), read};
}

const dafree::RawEntry *find(const dafree::DirListing &listing, std::string_view name) {
    for (const auto &entry : listing.entries)
        if (entry.name == name)
            return &entry;
    return nullptr;
}

void make_junction(const std::wstring &path, const std::wstring &target) {
    REQUIRE(::CreateDirectoryW(path.c_str(), nullptr));
    const std::wstring substitute = L"\\??\\" + target.substr(4);
    const std::wstring print = target.substr(4);
    const auto substitute_bytes = static_cast<USHORT>(substitute.size() * sizeof(wchar_t));
    const auto print_bytes = static_cast<USHORT>(print.size() * sizeof(wchar_t));
    const USHORT print_offset = static_cast<USHORT>(substitute_bytes + sizeof(wchar_t));
    const USHORT data_length =
        static_cast<USHORT>(8 + print_offset + print_bytes + sizeof(wchar_t));
    alignas(8) std::array<std::byte, MAXIMUM_REPARSE_DATA_BUFFER_SIZE> buffer{};
    const DWORD tag = IO_REPARSE_TAG_MOUNT_POINT;
    const USHORT zero = 0;
    std::memcpy(buffer.data(), &tag, sizeof(tag));
    std::memcpy(buffer.data() + 4, &data_length, sizeof(data_length));
    std::memcpy(buffer.data() + 8, &zero, sizeof(zero));
    std::memcpy(buffer.data() + 10, &substitute_bytes, sizeof(substitute_bytes));
    std::memcpy(buffer.data() + 12, &print_offset, sizeof(print_offset));
    std::memcpy(buffer.data() + 14, &print_bytes, sizeof(print_bytes));
    std::memcpy(buffer.data() + 16, substitute.data(), substitute_bytes);
    std::memcpy(buffer.data() + 16 + print_offset, print.data(), print_bytes);
    detail::UniqueHandle handle(
        ::CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, OPEN_EXISTING,
                      FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, nullptr));
    REQUIRE(handle.get() != INVALID_HANDLE_VALUE);
    DWORD returned = 0;
    REQUIRE(::DeviceIoControl(handle.get(), FSCTL_SET_REPARSE_POINT, buffer.data(),
                              static_cast<DWORD>(8u + data_length), nullptr, 0, &returned,
                              nullptr));
}

} // namespace

TEST_CASE("volume_listing_restores_thread_error_mode") {
    const DWORD before = ::GetThreadErrorMode();
    const auto volumes = dafree::platform::list_volumes();
    CHECK(::GetThreadErrorMode() == before);
    TempDir temp;
    const auto own_volume = dafree::platform::volume_info(detail::to_wtf8(temp.root));
    REQUIRE(own_volume.has_value());
    CHECK(std::any_of(volumes.begin(), volumes.end(),
                      [&](const auto &volume) { return volume.serial == own_volume->serial; }));
}

TEST_CASE("lists_files_with_sizes") {
    TempDir temp;
    write_file(temp.root + L"\\five.bin", "12345");
    REQUIRE(::CreateDirectoryW((temp.root + L"\\sub").c_str(), nullptr));
    const auto listing = dafree::platform::read_dir(detail::to_wtf8(temp.root));
    CHECK_FALSE(listing.partial);
    REQUIRE(listing.entries.size() == 2);
    const auto *file = find(listing, "five.bin");
    REQUIRE(file != nullptr);
    CHECK(file->size == 5);
    CHECK(file->kind == dafree::EntryKind::File);
    const auto stat = dafree::platform::stat_nofollow(detail::to_wtf8(temp.root + L"\\five.bin"));
    CHECK(file->dev == stat.dev);
    CHECK(file->ino_lo == stat.ino_lo);
    CHECK(file->ino_hi == stat.ino_hi);
}

TEST_CASE("junction_detected_not_followed") {
    TempDir temp;
    const auto target = temp.root + L"\\target";
    REQUIRE(::CreateDirectoryW(target.c_str(), nullptr));
    write_file(target + L"\\child", "123");
    const auto junction = temp.root + L"\\junction";
    make_junction(junction, target);
    const auto listing = dafree::platform::read_dir(detail::to_wtf8(temp.root));
    const auto *entry = find(listing, "junction");
    REQUIRE(entry != nullptr);
    CHECK(entry->kind == dafree::EntryKind::Junction);
    CHECK_THROWS_AS(dafree::platform::read_dir(detail::to_wtf8(junction)), dafree::IoError);
    CHECK(dafree::platform::stat_follow(detail::to_wtf8(junction)).kind == dafree::EntryKind::Dir);
    const auto followed = dafree::platform::read_dir_follow(detail::to_wtf8(junction));
    REQUIRE(followed.entries.size() == 1);
    CHECK(followed.entries[0].size == 3);
}

TEST_CASE("remove_tree_leaves_a_junction_target_in_place") {
    TempDir temp;
    const auto target = temp.root + L"\\outside";
    const auto selected = temp.root + L"\\selected";
    REQUIRE(::CreateDirectoryW(target.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(selected.c_str(), nullptr));
    write_file(target + L"\\keep", "123");
    make_junction(selected + L"\\junction", target);
    const auto root = detail::to_wtf8(temp.root);
    const dafree::platform::PathCaptureRequest request{.root = root, .relative = "selected"};
    const auto captured = dafree::platform::capture_path_nofollow(request);
    const auto identity = [](const dafree::RawEntry &entry) -> dafree::platform::RemoveIdentity {
        return {entry.kind, entry.dev, entry.ino_lo, entry.ino_hi, entry.size, entry.mtime};
    };
    const auto report = dafree::platform::remove_tree_nofollow(
        request, {.root = identity(captured.root), .entry = identity(captured.entry)});
    CHECK(report.complete);
    CHECK(report.removed_files == 1);
    CHECK(report.removed_dirs == 1);
    CHECK(::GetFileAttributesW(selected.c_str()) == INVALID_FILE_ATTRIBUTES);
    CHECK(dafree::platform::stat_nofollow(detail::to_wtf8(target + L"\\keep")).size == 3);
}

TEST_CASE("recycle_bucket_keeps_data_and_original_name_metadata") {
    TempDir temp;
    const auto bucket = temp.root + L"\\bucket";
    const auto original = temp.root + L"\\selected.txt";
    REQUIRE(::CreateDirectoryW(bucket.c_str(), nullptr));
    write_file(original, "retained");
    const auto root = detail::to_wtf8(temp.root);
    {
        const auto source =
            detail::open_action_path({.root = root, .relative = "selected.txt"}, DELETE);
        const auto bucket_path = detail::to_wtf8(bucket);
        const auto destination = detail::open_action_path({.root = bucket_path, .relative = {}}, 0);
        detail::recycle_in_directory(source.leaf.get(), destination.ancestors.back().get(),
                                     std::wstring_view(original).substr(4), 8);
    }
    CHECK(::GetFileAttributesW(original.c_str()) == INVALID_FILE_ATTRIBUTES);
    const auto items = dafree::platform::read_dir(detail::to_wtf8(bucket));
    REQUIRE(items.entries.size() == 2);
    for (const auto &entry : items.entries) {
        CHECK(entry.name.ends_with(".txt"));
        if (entry.name.starts_with("$R")) {
            CHECK(entry.size == 8);
        } else {
            CHECK(entry.name.starts_with("$I"));
            // The index holds three 64-bit fields, a path length, and the UTF-16 path.
            constexpr auto header_size = 28u;
            const auto characters = original.size() - 4 + 1;
            CHECK(entry.size == header_size + characters * sizeof(wchar_t));
        }
    }
}

TEST_CASE("entries_already_in_the_recycle_bin_are_recognized") {
    TempDir temp;
    const auto bin = temp.root + L"\\Bin";
    REQUIRE(::CreateDirectoryW(bin.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW((bin + L"\\user").c_str(), nullptr));
    write_file(bin + L"\\user\\old.txt", "old");
    write_file(temp.root + L"\\Binder.txt", "other");
    const auto root = detail::to_wtf8(temp.root);
    const auto bin_path = detail::to_wtf8(bin);
    const auto directory = detail::open_action_path({.root = bin_path, .relative = {}}, 0);
    const auto inside = [&](std::string_view relative) {
        return detail::is_within_directory(
            detail::open_action_path({.root = root, .relative = relative}, 0),
            directory.ancestors.back().get());
    };
    CHECK(inside("Bin"));
    CHECK(inside("Bin\\user"));
    CHECK(inside("BIN\\user\\old.txt"));
    CHECK_FALSE(inside("Binder.txt"));
}

TEST_CASE("long_path_over_260") {
    TempDir temp;
    std::wstring path = temp.root;
    for (int index = 0; index < 16; ++index) {
        path += L"\\segment-abcdefghijklmnop";
        REQUIRE(::CreateDirectoryW(path.c_str(), nullptr));
    }
    REQUIRE(path.size() > 400);
    write_file(path + L"\\leaf", "data");
    const auto listing = dafree::platform::read_dir(detail::to_wtf8(path));
    const auto *leaf = find(listing, "leaf");
    REQUIRE(leaf != nullptr);
    CHECK(leaf->size == 4);
}

TEST_CASE("hidden_system_attrs") {
    TempDir temp;
    const auto path = temp.root + L"\\hidden";
    write_file(path, "data");
    REQUIRE(::SetFileAttributesW(path.c_str(), FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM));
    const auto listing = dafree::platform::read_dir(detail::to_wtf8(temp.root));
    const auto *hidden = find(listing, "hidden");
    REQUIRE(hidden != nullptr);
    CHECK(hidden->hidden);
    CHECK(hidden->system);
}

TEST_CASE("windows_native_names_and_volume") {
    TempDir temp;
    std::wstring name = L"emoji-\U0001F600-";
    name.push_back(static_cast<wchar_t>(0xD800));
    write_file(temp.root + L"\\" + name, "data");
    CHECK(detail::from_wtf8(detail::to_wtf8(name)) == name);
    const auto listing = dafree::platform::read_dir(detail::to_wtf8(temp.root));
    REQUIRE(listing.entries.size() == 1);
    CHECK(detail::from_wtf8(listing.entries.front().name) == name);
    const auto volume = dafree::platform::volume_info(detail::to_wtf8(temp.root));
    REQUIRE(volume.has_value());
    CHECK(volume->total >= volume->free);
    CHECK(volume->cluster_size > 0);
}

TEST_CASE("windows_multiple_directory_batches") {
    TempDir temp;
    constexpr unsigned count = 1200;
    for (unsigned index = 0; index < count; ++index)
        write_file(temp.root + L"\\entry-" + std::to_wstring(index), "");
    const auto listing = dafree::platform::read_dir(detail::to_wtf8(temp.root));
    CHECK_FALSE(listing.partial);
    CHECK(listing.entries.size() == count);
    for (unsigned index = 0; index < count; ++index)
        CHECK(find(listing, "entry-" + std::to_string(index)) != nullptr);
}

TEST_CASE("windows_cloud_tags_remain_unopened_files") {
    for (DWORD index = 0; index < 16; ++index) {
        dafree::RawEntry entry;
        detail::set_attributes(entry, FILE_ATTRIBUTE_REPARSE_POINT,
                               IO_REPARSE_TAG_CLOUD | (index << 12u), L"");
        CHECK(entry.kind == dafree::EntryKind::File);
        CHECK(entry.cloud);
    }
}

TEST_CASE("windows_cloud_folders_open_only_when_they_are_local") {
    constexpr DWORD folder = FILE_ATTRIBUTE_DIRECTORY, link = FILE_ATTRIBUTE_REPARSE_POINT;
    constexpr DWORD root_tag = 0x9000701a, folder_tag = 0x9000601a;
    const auto read = [](DWORD attributes, DWORD tag) {
        dafree::RawEntry entry;
        detail::set_attributes(entry, attributes, tag, L"");
        return std::pair{entry.kind, entry.cloud};
    };
    using dafree::EntryKind;
    // Values of a OneDrive folder and its subfolders, as listed and as Windows disguises them.
    CHECK(read(0x431, root_tag) == std::pair{EntryKind::Dir, false});
    CHECK(read(folder | link, folder_tag) == std::pair{EntryKind::Dir, false});
    CHECK(read(folder, 0) == std::pair{EntryKind::Dir, false});
    // Opening any of these could contact the provider.
    for (const DWORD fetch : {FILE_ATTRIBUTE_RECALL_ON_OPEN, FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS})
        for (const auto &[attributes, tag] :
             {std::pair{link, folder_tag}, std::pair{DWORD{0}, DWORD{0}}})
            CHECK(read(folder | attributes | fetch, tag) == std::pair{EntryKind::File, true});
    CHECK(read(folder | link | FILE_ATTRIBUTE_OFFLINE, folder_tag) ==
          std::pair{EntryKind::File, true});
    // A file that is only online, disguised and not.
    CHECK(read(0x400020, 0) == std::pair{EntryKind::File, true});
    CHECK(read(0x401620, 0x9000401a) == std::pair{EntryKind::File, true});
}

TEST_CASE("verified_move_copies_a_windows_tree_before_removing_source") {
    const TempDir temp;
    const auto origin = temp.root + L"\\source";
    const auto selected = origin + L"\\selected";
    const auto dest = temp.root + L"\\dest";
    const auto keep = temp.root + L"\\keep";
    REQUIRE(::CreateDirectoryW(origin.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(selected.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(dest.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(keep.c_str(), nullptr));
    write_file(selected + L"\\data.bin", "source data");
    write_file(keep + L"\\outside.txt", "untouched");
    make_junction(selected + L"\\link", keep);

    const auto source_root = detail::to_wtf8(origin);
    const auto target_root = detail::to_wtf8(dest);
    const auto source = detail::open_action_path({.root = source_root, .relative = "selected"},
                                                 DELETE | FILE_LIST_DIRECTORY);
    const auto target = detail::open_action_path({.root = target_root, .relative = {}}, 0,
                                                 FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY);
    dafree::platform::MoveReport report;
    detail::move_across_volumes(source, target.ancestors.back().get(), L"selected",
                                target_root + "\\selected", {}, report);
    for (const auto &issue : report.failures)
        INFO(issue.path << ": " << issue.message);
    REQUIRE(report.complete);
    CHECK(report.destination_written);
    CHECK(report.removed_files == 2);
    CHECK(report.removed_dirs == 1);
    const auto moved = dafree::platform::read_dir(target_root + "\\selected");
    const auto *file = find(moved, "data.bin");
    REQUIRE(file != nullptr);
    CHECK(file->size == 11);
    const auto *link = find(moved, "link");
    REQUIRE(link != nullptr);
    CHECK(link->kind == dafree::EntryKind::Junction);
    CHECK(::GetFileAttributesW(selected.c_str()) == INVALID_FILE_ATTRIBUTES);
    CHECK(::GetFileAttributesW((keep + L"\\outside.txt").c_str()) != INVALID_FILE_ATTRIBUTES);
}

TEST_CASE("cross_volume_move_refuses_named_streams_on_files_and_directories") {
    TempDir temp;
    const auto origin = temp.root + L"\\source";
    const auto selected = origin + L"\\selected";
    const auto dest = temp.root + L"\\dest";
    REQUIRE(::CreateDirectoryW(origin.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(selected.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(dest.c_str(), nullptr));
    const auto file = selected + L"\\payload.bin";
    write_file(file, "main bytes");
    write_stream(file, L"metadata", "file stream bytes");
    write_stream(selected, L"directory-metadata", "directory stream bytes");

    const auto source_root = detail::to_wtf8(origin);
    const auto target_root = detail::to_wtf8(dest);
    const auto source = detail::open_action_path({.root = source_root, .relative = "selected"},
                                                 DELETE | FILE_LIST_DIRECTORY);
    const auto target = detail::open_action_path({.root = target_root, .relative = {}}, 0,
                                                 FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY);
    dafree::platform::MoveReport report;
    CHECK_THROWS_AS(detail::move_across_volumes(source, target.ancestors.back().get(), L"selected",
                                                target_root + "\\selected", {}, report),
                    dafree::IoError);
    CHECK(::GetFileAttributesW(selected.c_str()) != INVALID_FILE_ATTRIBUTES);
    CHECK(::GetFileAttributesW((dest + L"\\selected").c_str()) == INVALID_FILE_ATTRIBUTES);
    CHECK(read_stream(file, L"metadata") == "file stream bytes");
    CHECK(read_stream(selected, L"directory-metadata") == "directory stream bytes");
}

TEST_CASE("cross_volume_move_refuses_named_streams_on_files") {
    TempDir temp;
    const auto origin = temp.root + L"\\source";
    const auto selected = origin + L"\\selected";
    const auto dest = temp.root + L"\\dest";
    REQUIRE(::CreateDirectoryW(origin.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(selected.c_str(), nullptr));
    REQUIRE(::CreateDirectoryW(dest.c_str(), nullptr));
    const auto file = selected + L"\\payload.bin";
    write_file(file, "main bytes");
    write_stream(file, L"metadata", "file stream bytes");

    const auto source_root = detail::to_wtf8(origin);
    const auto target_root = detail::to_wtf8(dest);
    const auto source = detail::open_action_path({.root = source_root, .relative = "selected"},
                                                 DELETE | FILE_LIST_DIRECTORY);
    const auto target = detail::open_action_path({.root = target_root, .relative = {}}, 0,
                                                 FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY);
    dafree::platform::MoveReport report;
    CHECK_THROWS_AS(detail::move_across_volumes(source, target.ancestors.back().get(), L"selected",
                                                target_root + "\\selected", {}, report),
                    dafree::IoError);
    CHECK(::GetFileAttributesW(file.c_str()) != INVALID_FILE_ATTRIBUTES);
    CHECK(::GetFileAttributesW((dest + L"\\selected").c_str()) == INVALID_FILE_ATTRIBUTES);
    CHECK(read_stream(file, L"metadata") == "file stream bytes");
}
