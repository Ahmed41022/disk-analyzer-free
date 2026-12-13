#pragma once

#include "fd.hpp"

#include <string>
#include <string_view>

namespace dafree::platform::detail {

/// Restrict transient names to a private, handle-relative directory on the same volume.
class ActionWorkspace {
  public:
    ActionWorkspace(int parent, std::string_view display);
    ~ActionWorkspace();
    ActionWorkspace(const ActionWorkspace &) = delete;
    auto operator=(const ActionWorkspace &) -> ActionWorkspace & = delete;
    ActionWorkspace(ActionWorkspace &&) = delete;
    auto operator=(ActionWorkspace &&) -> ActionWorkspace & = delete;

    [[nodiscard]] auto get() const noexcept -> int { return directory_.get(); }
    [[nodiscard]] auto name() const noexcept -> const std::string & { return name_; }

  private:
    void cleanup() const noexcept;
    int parent_;
    UniqueFd directory_{-1};
    std::string name_;
};

} // namespace dafree::platform::detail
