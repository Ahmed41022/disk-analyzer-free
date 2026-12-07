#pragma once

#include "dafree/model.hpp"

#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace dafree {

/// Limits for the path comparison. Scan roots have depth zero.
struct DiffOptions {
    std::optional<std::uint16_t> max_depth;
    bool prune_unchanged = true;
    std::uint64_t min_abs_delta = 0;
};

/// A path's presence or logical size change between two recorded scans.
enum class DiffStatus : std::uint8_t { Added, Removed, Grown, Shrunk, Unchanged };

/// Recorded values on one side of the comparison. Absent sides have zero values.
struct DiffValues {
    std::uint64_t size = 0;
    std::uint64_t alloc = 0;
    std::uint32_t files = 0;
    std::uint16_t flags = 0;
    bool present = false;

    /// Compare recorded values when deciding whether an equal-size row can be pruned.
    friend auto operator==(const DiffValues &, const DiffValues &) -> bool = default;
};

/// A stored comparison node. Its direct children occupy a contiguous ID range.
struct DiffNode {
    NodeId parent = kNone;
    NodeId first_child = kNone;
    std::uint32_t child_count = 0;
    std::uint32_t name_off = 0;
    std::uint16_t name_len = 0;
    DiffStatus status = DiffStatus::Unchanged;
    DiffValues old, now;
    std::int64_t delta = 0;

    /// Return the logical percentage change, or no value without a positive baseline.
    [[nodiscard]] auto delta_percent() const noexcept -> std::optional<double>;
};

namespace detail {
class DiffBuilder;
}

/// An immutable comparison arena independent of the lifetimes of both source trees.
class DiffTree {
  public:
    DiffTree(const DiffTree &) = delete;
    auto operator=(const DiffTree &) -> DiffTree & = delete;
    DiffTree(DiffTree &&) noexcept = default;
    auto operator=(DiffTree &&) noexcept -> DiffTree & = default;
    ~DiffTree() = default;

    /// Return the number of nodes, including the synthetic root.
    [[nodiscard]] auto size() const noexcept -> std::uint32_t;
    /// Return a comparison node by ID.
    [[nodiscard]] auto node(NodeId id) const -> const DiffNode &;
    /// Return the recorded name bytes. Root names contain their original full path.
    [[nodiscard]] auto name_bytes(NodeId id) const -> std::string_view;
    /// Return the half-open direct child range, or {kNone, kNone} for a leaf.
    [[nodiscard]] auto children(NodeId id) const -> std::pair<NodeId, NodeId>;

  private:
    friend class detail::DiffBuilder;
    DiffTree() = default;
    std::vector<DiffNode> nodes_;
    NameArena names_;
};

/// Match recorded paths without accessing the filesystem.
[[nodiscard]] auto diff(const Tree &old, const Tree &now, const DiffOptions &options = {})
    -> DiffTree;

/// Per-directory sort key for the comparison view.
enum class DiffSortKey : std::uint8_t { Name, OldSize, NewSize, Delta, DeltaPercent, Status };

/// Copied comparison metadata for one visible row.
struct DiffRow {
    NodeId id;
    std::uint32_t depth;
    bool has_children, expanded;
    std::string name;
    DiffValues old, now;
    std::int64_t delta;
    std::optional<double> delta_percent;
    DiffStatus status;
};

/// A paged view of an immutable comparison. Expanded nodes retain their preferences.
class DiffView {
  public:
    /// Start with the scan-root rows visible and sorted by name.
    explicit DiffView(std::shared_ptr<const DiffTree> tree);
    ~DiffView();
    DiffView(const DiffView &) = delete;
    auto operator=(const DiffView &) -> DiffView & = delete;
    DiffView(DiffView &&) = delete;
    auto operator=(DiffView &&) -> DiffView & = delete;

    /// Return the number of visible rows, omitting the synthetic root.
    [[nodiscard]] auto row_count() const -> std::uint32_t;
    /// Copy up to 500 visible rows. An out-of-range start returns an empty window.
    [[nodiscard]] auto rows(std::uint32_t start, std::uint32_t count) const -> std::vector<DiffRow>;
    /// Return a visible row index, if any.
    [[nodiscard]] auto index_of(NodeId id) const -> std::optional<std::uint32_t>;
    /// Insert a visible node's children and return the number of inserted rows.
    auto expand(NodeId id) -> std::uint32_t;
    /// Remove visible descendants while retaining their expansion preferences.
    auto collapse(NodeId id) -> std::uint32_t;
    /// Change sibling order while retaining expansion preferences.
    void set_sort(DiffSortKey key, bool descending = false);
    /// Keep matches and the ancestor rows needed to navigate to them.
    void set_status_filter(std::optional<DiffStatus> status);

  private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

} // namespace dafree
