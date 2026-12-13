#include "action_workspace.hpp"
#include "action_path.hpp"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <random>
#include <sys/stat.h>
#include <unistd.h>

namespace dafree::platform {

auto issue_kind(int code) noexcept -> IssueKind;

namespace {
[[noreturn]] void fail(std::string_view display, int code) {
    throw IoError(std::string(display), issue_kind(code), std::strerror(code));
}
} // namespace

detail::ActionWorkspace::ActionWorkspace(int parent, std::string_view display) : parent_(parent) {
    std::random_device random;
    constexpr unsigned int retries = 16;
    for (unsigned int attempt = 0; attempt < retries; ++attempt) {
        name_ = ".dafree-action-" + std::to_string(random());
        if (::mkdirat(parent_, name_.c_str(), S_IRWXU) == 0) {
            try {
                directory_.reset(open_action_directory(parent_, name_, display).release());
                struct stat metadata{};
                if (::fstat(directory_.get(), &metadata) != 0)
                    fail(display, errno);
                if (metadata.st_uid != ::geteuid() || (metadata.st_mode & (S_IRWXG | S_IRWXO)) != 0)
                    throw IoError(std::string(display), IssueKind::Changed,
                                  "action workspace is no longer private");
            } catch (...) {
                cleanup();
                throw;
            }
            return;
        }
        if (errno != EEXIST)
            fail(display, errno);
    }
    throw IoError(std::string(display), IssueKind::Io, "cannot create a private action workspace");
}

detail::ActionWorkspace::~ActionWorkspace() { cleanup(); }

void detail::ActionWorkspace::cleanup() const noexcept {
    struct stat opened{}, named{};
    if (::fstat(directory_.get(), &opened) == 0 && opened.st_uid == ::geteuid() &&
        ::fstatat(parent_, name_.c_str(), &named, AT_SYMLINK_NOFOLLOW) == 0 &&
        opened.st_dev == named.st_dev && opened.st_ino == named.st_ino)
        ::unlinkat(parent_, name_.c_str(), AT_REMOVEDIR);
}

} // namespace dafree::platform
