#include "../snapshot_file.hpp"
#include "dafree/platform.hpp"

#include <algorithm>
#include <cerrno>
#include <filesystem>
#include <fstream>
#include <limits>
#include <random>
#include <system_error>
#include <utility>

#ifdef _WIN32
#include "../windows/internal.hpp"
#else
#include <fcntl.h>
#include <unistd.h>
#endif

namespace dafree::platform {
namespace {
auto native(std::string_view path) -> std::filesystem::path {
    if (path.find('\0') != std::string_view::npos)
        throw std::invalid_argument("snapshot path contains NUL");
#ifdef _WIN32
    return detail::native_path(path);
#else
    return std::string(path);
#endif
}

class TemporaryFile {
  public:
    explicit TemporaryFile(std::filesystem::path path) : path_(std::move(path)) {
#ifdef _WIN32
        handle_ = CreateFileW(path_.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                              FILE_ATTRIBUTE_NORMAL, nullptr);
        if (handle_ == INVALID_HANDLE_VALUE)
            throw std::system_error(static_cast<int>(GetLastError()), std::system_category(),
                                    "cannot create snapshot temporary file");
#else
        // Exclusive creation and O_NOFOLLOW cannot truncate somebody else's temporary file.
        constexpr int owner_read_write = 0600;
        // POSIX requires a variadic mode argument when O_CREAT is set.
        // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
        fd_ = ::open(path_.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                     owner_read_write);
        if (fd_ < 0)
            throw std::system_error(errno, std::generic_category(),
                                    "cannot create snapshot temporary file");
#endif
        created_ = true;
    }
    TemporaryFile(const TemporaryFile &) = delete;
    auto operator=(const TemporaryFile &) -> TemporaryFile & = delete;
    TemporaryFile(TemporaryFile &&) = delete;
    auto operator=(TemporaryFile &&) -> TemporaryFile & = delete;
    ~TemporaryFile() {
        close();
        if (created_) {
            std::error_code ignored;
            std::filesystem::remove(path_, ignored);
        }
    }

    void write(std::span<const std::byte> bytes) {
        while (!bytes.empty()) {
#ifdef _WIN32
            const auto amount = static_cast<DWORD>(std::min(
                bytes.size(), static_cast<std::size_t>(std::numeric_limits<DWORD>::max())));
            DWORD written = 0;
            if (!WriteFile(handle_, bytes.data(), amount, &written, nullptr) || written == 0)
                throw std::system_error(static_cast<int>(GetLastError()), std::system_category(),
                                        "cannot write snapshot");
            bytes = bytes.subspan(written);
#else
            const auto written = ::write(fd_, bytes.data(), bytes.size());
            if (written < 0 && errno == EINTR)
                continue;
            if (written <= 0)
                throw std::system_error(written < 0 ? errno : EIO, std::generic_category(),
                                        "cannot write snapshot");
            bytes = bytes.subspan(static_cast<std::size_t>(written));
#endif
        }
    }
    void commit(const std::filesystem::path &destination, bool overwrite) {
#ifdef _WIN32
        if (!FlushFileBuffers(handle_))
            throw std::system_error(static_cast<int>(GetLastError()), std::system_category(),
                                    "cannot flush snapshot");
        if (!CloseHandle(std::exchange(handle_, INVALID_HANDLE_VALUE)))
            throw std::system_error(static_cast<int>(GetLastError()), std::system_category(),
                                    "cannot close snapshot");
        const DWORD flags = MOVEFILE_WRITE_THROUGH | (overwrite ? MOVEFILE_REPLACE_EXISTING : 0u);
        if (!MoveFileExW(path_.c_str(), destination.c_str(), flags))
            throw std::system_error(static_cast<int>(GetLastError()), std::system_category(),
                                    "cannot publish snapshot");
#else
        while (::fsync(fd_) != 0) {
            if (errno != EINTR)
                throw std::system_error(errno, std::generic_category(), "cannot flush snapshot");
        }
        if (::close(std::exchange(fd_, -1)) != 0)
            throw std::system_error(errno, std::generic_category(), "cannot close snapshot");
        if (!overwrite) {
            // The destination appears atomically only if its name was unoccupied.
            std::filesystem::create_hard_link(path_, destination);
            return;
        }
        std::filesystem::rename(path_, destination);
#endif
        created_ = false;
    }

  private:
    void close() noexcept {
#ifdef _WIN32
        if (handle_ != INVALID_HANDLE_VALUE) {
            CloseHandle(handle_);
            handle_ = INVALID_HANDLE_VALUE;
        }
#else
        if (fd_ >= 0) {
            ::close(fd_);
            fd_ = -1;
        }
#endif
    }
    std::filesystem::path path_;
    bool created_ = false;
#ifdef _WIN32
    HANDLE handle_ = INVALID_HANDLE_VALUE;
#else
    int fd_ = -1;
#endif
};
} // namespace

auto read_snapshot_file(std::string_view path, std::size_t max_bytes) -> std::vector<std::byte> {
    const auto filename = native(path);
    std::ifstream input(filename, std::ios::binary | std::ios::ate);
    if (!input)
        throw std::system_error(errno != 0 ? errno : EIO, std::generic_category(),
                                "cannot open snapshot");
    const auto size = input.tellg();
    if (size < 0 || static_cast<std::uint64_t>(size) > max_bytes)
        throw Error("snapshot exceeds the input size limit");
    std::vector<std::byte> bytes(static_cast<std::size_t>(size));
    input.seekg(0);
    // The stream writes to the owned byte buffer through the standard char alias.
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)
    input.read(reinterpret_cast<char *>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
    if (!input)
        throw Error("could not read complete snapshot file");
    return bytes;
}

void write_snapshot_file(std::string_view path, std::span<const std::byte> bytes, bool overwrite) {
    const auto destination = native(path);
    std::random_device random;
    auto temporary = destination.parent_path() / (".dafsnap-" + std::to_string(random()) + "-" +
                                                  std::to_string(random()) + ".tmp");
    TemporaryFile output(std::move(temporary));
    output.write(bytes);
    output.commit(destination, overwrite);
}
} // namespace dafree::platform
