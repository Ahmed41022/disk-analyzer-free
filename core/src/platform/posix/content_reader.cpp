#include "../content_reader.hpp"
#include "dafree/platform.hpp"
#include "fd.hpp"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sys/stat.h>

namespace dafree::platform {

auto open_parent_directory(std::string_view path) -> int;
auto issue_kind(int code) noexcept -> IssueKind;

namespace {

[[noreturn]] void io_failure(std::string_view path, int code) {
    const auto kind = code == ELOOP ? IssueKind::Changed : issue_kind(code);
    throw IoError(std::string(path), kind, std::strerror(code));
}

auto parent_and_leaf(std::string_view path) -> std::pair<std::string_view, std::string> {
    if (path.empty() || path.find('\0') != std::string_view::npos)
        throw IoError(std::string(path), IssueKind::InvalidName, "invalid file path");
    const auto separator = path.rfind('/');
    if (separator == std::string_view::npos)
        return {".", std::string(path)};
    return {path.substr(0, std::max<std::size_t>(1, separator)),
            std::string(path.substr(separator + 1))};
}

auto inspected(std::string_view path, const struct stat &data) -> ContentInfo {
    if (!S_ISREG(data.st_mode))
        throw IoError(std::string(path), IssueKind::Changed, "path is not a regular file");
#ifdef __APPLE__
    const auto modified = data.st_mtimespec;
#else
    const auto modified = data.st_mtim;
#endif
    return {static_cast<std::uint64_t>(data.st_size),
            static_cast<std::uint64_t>(data.st_dev),
            static_cast<std::uint64_t>(data.st_ino),
            0,
            static_cast<std::int64_t>(modified.tv_sec),
            static_cast<std::uint32_t>(modified.tv_nsec),
            static_cast<std::uint32_t>(
                std::min<std::uint64_t>(data.st_nlink, std::numeric_limits<std::uint32_t>::max()))};
}

auto open_regular_at(int parent, const std::string &leaf) -> int {
    const int flags = O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK;
#ifdef O_NOATIME
    // The read-only POSIX API uses a variadic signature even without a mode argument.
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    const int file = ::openat(parent, leaf.c_str(), flags | O_NOATIME);
    if (file >= 0 || errno != EPERM)
        return file;
#endif
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    return ::openat(parent, leaf.c_str(), flags);
}

class PosixContent final : public ContentFile {
  public:
    PosixContent(int parent, const std::string &leaf, std::string_view path)
        : path_(path), file_(open_regular_at(parent, leaf)) {
        if (file_.get() < 0)
            io_failure(path_, errno);
        (void)info();
    }

    [[nodiscard]] auto info() const -> ContentInfo override {
        struct stat data{};
        if (::fstat(file_.get(), &data) != 0)
            io_failure(path_, errno);
        return inspected(path_, data);
    }

    auto read(std::uint64_t offset, std::span<std::byte> bytes) -> std::size_t override {
        if (offset > static_cast<std::uint64_t>(std::numeric_limits<off_t>::max()))
            io_failure(path_, EOVERFLOW);
        const auto size =
            std::min(bytes.size(), static_cast<std::size_t>(std::numeric_limits<ssize_t>::max()));
        for (;;) {
            const auto count = ::pread(file_.get(), bytes.data(), size, static_cast<off_t>(offset));
            if (count >= 0)
                return static_cast<std::size_t>(count);
            if (errno != EINTR)
                io_failure(path_, errno);
        }
    }

  private:
    std::string path_;
    detail::UniqueFd file_;
};

} // namespace

auto inspect_content(std::string_view path) -> ContentInfo {
    const auto [parent, leaf] = parent_and_leaf(path);
    const detail::UniqueFd directory(open_parent_directory(parent));
    if (directory.get() < 0)
        io_failure(path, errno);
    struct stat data{};
    if (::fstatat(directory.get(), leaf.c_str(), &data, AT_SYMLINK_NOFOLLOW) != 0)
        io_failure(path, errno);
    return inspected(path, data);
}

auto open_content(std::string_view path) -> std::unique_ptr<ContentFile> {
    const auto [parent, leaf] = parent_and_leaf(path);
    const detail::UniqueFd directory(open_parent_directory(parent));
    if (directory.get() < 0)
        io_failure(path, errno);
    return std::make_unique<PosixContent>(directory.get(), leaf, path);
}

} // namespace dafree::platform
