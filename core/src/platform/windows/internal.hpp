#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

#include "dafree/platform.hpp"

#include <utility>

namespace dafree::platform::detail {

class UniqueHandle {
  public:
    explicit UniqueHandle(HANDLE handle) noexcept : handle_(handle) {}
    ~UniqueHandle() {
        if (handle_ != INVALID_HANDLE_VALUE && handle_ != nullptr)
            ::CloseHandle(handle_);
    }
    UniqueHandle(const UniqueHandle &) = delete;
    UniqueHandle &operator=(const UniqueHandle &) = delete;
    UniqueHandle(UniqueHandle &&other) noexcept
        : handle_(std::exchange(other.handle_, INVALID_HANDLE_VALUE)) {}
    UniqueHandle &operator=(UniqueHandle &&) = delete;
    [[nodiscard]] HANDLE get() const noexcept { return handle_; }

  private:
    HANDLE handle_;
};

std::wstring from_wtf8(std::string_view input);
std::string to_wtf8(std::wstring_view input);
std::wstring native_path(std::string_view input);
[[noreturn]] void fail(std::string_view path, DWORD code);
std::uint64_t volume_serial(HANDLE handle, std::string_view path);
std::optional<std::int64_t> unix_time(LONGLONG ticks);
void set_attributes(RawEntry &entry, DWORD attributes, DWORD tag, std::wstring_view path);
/// Whether a visible reparse tag belongs to a cloud provider such as OneDrive.
bool cloud_tag(DWORD attributes, DWORD tag);
/// Whether opening the entry could make its provider fetch something.
bool listing_needs_fetch(DWORD attributes, DWORD tag);

} // namespace dafree::platform::detail
