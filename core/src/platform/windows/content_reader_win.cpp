#include "../content_reader.hpp"
#include "internal.hpp"

#include <cstring>

namespace dafree::platform {
namespace {

constexpr DWORD kReadSharing = FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE;
constexpr DWORD kNoFollow = FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_OPEN_NO_RECALL;
constexpr LONGLONG kTicksPerSecond = 10'000'000;

auto open_handle(std::string_view path, DWORD access) -> HANDLE {
    if (path.empty() || path.find('\0') != std::string_view::npos)
        throw IoError(std::string(path), IssueKind::InvalidName, "invalid file path");
    const auto native = detail::native_path(path);
    const auto handle = ::CreateFileW(native.c_str(), access, kReadSharing, nullptr, OPEN_EXISTING,
                                      kNoFollow | FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    if (handle == INVALID_HANDLE_VALUE)
        detail::fail(path, ::GetLastError());
    return handle;
}

auto inspected(std::string_view path, HANDLE file) -> ContentInfo {
    FILE_BASIC_INFO basic{};
    FILE_STANDARD_INFO standard{};
    if (!::GetFileInformationByHandleEx(file, FileBasicInfo, &basic, sizeof(basic)) ||
        !::GetFileInformationByHandleEx(file, FileStandardInfo, &standard, sizeof(standard)))
        detail::fail(path, ::GetLastError());
    constexpr DWORD blocked = FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT |
                              FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS |
                              FILE_ATTRIBUTE_RECALL_ON_OPEN;
    if ((basic.FileAttributes & blocked) != 0 || ::GetFileType(file) != FILE_TYPE_DISK)
        throw IoError(std::string(path), IssueKind::Changed, "path is not a local regular file");

    ContentInfo info;
    info.size = static_cast<std::uint64_t>(standard.EndOfFile.QuadPart);
    info.mtime = detail::unix_time(basic.LastWriteTime.QuadPart).value_or(0);
    info.fraction = static_cast<std::uint32_t>(basic.LastWriteTime.QuadPart % kTicksPerSecond);
    info.links = standard.NumberOfLinks;

    FILE_ID_INFO id{};
    if (::GetFileInformationByHandleEx(file, FileIdInfo, &id, sizeof(id))) {
        info.dev = id.VolumeSerialNumber;
        std::memcpy(&info.ino_lo, id.FileId.Identifier, sizeof(info.ino_lo));
        // The Win32 identifier occupies two contiguous 64-bit words.
        // NOLINTNEXTLINE(cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-bounds-pointer-arithmetic)
        std::memcpy(&info.ino_hi, id.FileId.Identifier + sizeof(info.ino_lo), sizeof(info.ino_hi));
    } else {
        BY_HANDLE_FILE_INFORMATION legacy{};
        if (!::GetFileInformationByHandle(file, &legacy))
            detail::fail(path, ::GetLastError());
        info.dev = legacy.dwVolumeSerialNumber;
        info.ino_lo =
            (static_cast<std::uint64_t>(legacy.nFileIndexHigh) << 32u) | legacy.nFileIndexLow;
    }
    return info;
}

class WindowsContent final : public ContentFile {
  public:
    explicit WindowsContent(std::string_view path)
        : path_(path), file_(open_handle(path_, GENERIC_READ)) {
        (void)info();
    }

    [[nodiscard]] auto info() const -> ContentInfo override {
        return inspected(path_, file_.get());
    }

    auto read(std::uint64_t offset, std::span<std::byte> bytes) -> std::size_t override {
        if (offset > static_cast<std::uint64_t>(std::numeric_limits<LONGLONG>::max()))
            detail::fail(path_, ERROR_INVALID_PARAMETER);
        LARGE_INTEGER position{};
        position.QuadPart = static_cast<LONGLONG>(offset);
        if (!::SetFilePointerEx(file_.get(), position, nullptr, FILE_BEGIN))
            detail::fail(path_, ::GetLastError());
        DWORD actual = 0;
        const auto size = static_cast<DWORD>(
            std::min<std::size_t>(bytes.size(), std::numeric_limits<DWORD>::max()));
        if (!::ReadFile(file_.get(), bytes.data(), size, &actual, nullptr))
            detail::fail(path_, ::GetLastError());
        return actual;
    }

  private:
    std::string path_;
    detail::UniqueHandle file_;
};

} // namespace

auto inspect_content(std::string_view path) -> ContentInfo {
    const detail::UniqueHandle file(open_handle(path, FILE_READ_ATTRIBUTES));
    return inspected(path, file.get());
}

auto open_content(std::string_view path) -> std::unique_ptr<ContentFile> {
    return std::make_unique<WindowsContent>(path);
}

} // namespace dafree::platform
