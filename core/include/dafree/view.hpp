#pragma once

#include "dafree/analysis.hpp"
#include "dafree/model.hpp"

#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace dafree {

/// Compile and discard a PCRE2 pattern with the evaluator's exact resource limits.
void validate_regex(std::string_view pattern);
/// Validate a query glob with the same compiler used by native predicates.
void validate_glob(std::string_view pattern);

/// A numeric comparison in a compiled filter expression.
struct Cmp64 {
    enum Op : std::uint8_t { Lt, Le, Eq, Ge, Gt } op{};
    std::uint64_t v = 0;
    /// Compare filter values without recompiling unchanged predicates.
    friend auto operator==(const Cmp64 &, const Cmp64 &) -> bool = default;
};

/// Native filter expression; strings remain lossless native UTF-8/WTF-8 bytes.
struct FilterSpec {
    enum class Kind : std::uint8_t {
        And,
        Or,
        Not,
        Size,
        Alloc,
        Ext,
        NameGlob,
        PathGlob,
        Regex,
        Owner,
        Time,
        Type,
        Files,
        Flag
    };
    Kind kind = Kind::And;
    std::vector<FilterSpec> children;
    Cmp64 cmp{};
    TimeField time_field{};
    std::vector<std::string> values;
    std::string regex;
    std::uint16_t flag = 0;
    bool type_dir = false;
    /// Compare expression structure when only display/sort options change.
    friend auto operator==(const FilterSpec &, const FilterSpec &) -> bool = default;
};

/// Per-directory sort key; percentages have the same order as size within a parent.
enum class SortKey : std::uint8_t { Name, Size, Alloc, PctParent, Files, Dirs, Mtime, Owner, Ext };

/// Display and filtering policy without modifying the underlying node arena.
struct ViewOptions {
    SortKey sort = SortKey::Size;
    bool descending = true;
    bool dirs_first = false;
    bool show_files = true;
    std::optional<FilterSpec> filter;
    bool resolve_owner = false;
};

/// Copied metadata for a single visible table row.
struct Row {
    NodeId id;
    std::uint16_t depth;
    bool has_children, expanded;
    std::string name;
    std::uint64_t size, alloc;
    float pct_parent;
    std::uint32_t files, dirs, mtime;
    std::optional<std::string> owner, ext;
    std::uint16_t flags;
    std::uint8_t ext_category;
};

/// A flattened, paged tree view with cached sibling sorts and stable node IDs.
class TreeView {
  public:
    /// Read an immutable tree snapshot; owner display names use its cached data.
    TreeView(std::shared_ptr<const Tree> tree, ViewOptions options);
    /// Reuse a live tree's lock and backend for coherent lazy owner resolution.
    TreeView(std::shared_ptr<TreeHandle> tree, std::shared_ptr<FsBackend> backend,
             ViewOptions options);
    ~TreeView();
    /// Keep views immobile because their implementation owns stable row state.
    TreeView(TreeView &&) = delete;
    auto operator=(TreeView &&) -> TreeView & = delete;
    TreeView(const TreeView &) = delete;
    auto operator=(const TreeView &) -> TreeView & = delete;
    /// Return the number of visible rows, excluding the synthetic root.
    [[nodiscard]] auto row_count() const -> std::uint32_t;
    /// Copy a window of at most 500 rows; an out-of-range start returns an empty window.
    [[nodiscard]] auto rows(std::uint32_t start, std::uint32_t count) const -> std::vector<Row>;
    /// Expand a directory and return the number of inserted visible rows.
    auto expand(NodeId id) -> std::uint32_t;
    /// Count rows an expansion would insert, without changing rows or sort caches.
    [[nodiscard]] auto expansion_count(NodeId id) const -> std::uint32_t;
    /// Count visible descendants a collapse would remove, without changing expansion state.
    [[nodiscard]] auto collapse_count(NodeId id) const -> std::uint32_t;
    /// Expand a directory and its eligible immediate child directories in native code.
    void expand_children(NodeId id);
    /// Return recorded expansions, including directories hidden by a collapsed ancestor.
    [[nodiscard]] auto expanded_nodes() const -> std::vector<NodeId>;
    /// Restore expansions for surviving directories and rebuild visible rows in one pass.
    void set_expanded_nodes(std::span<const NodeId> nodes);
    /// Collapse a directory while retaining descendant expansion preferences.
    auto collapse(NodeId id) -> std::uint32_t;
    /// Expand ancestors and return the node's visible row index; hidden nodes are rejected.
    auto expand_to(NodeId id) -> std::uint32_t;
    /// Re-sort/re-filter while retaining expanded paths.
    void set_options(ViewOptions options);
    /// Copy the active options so clients preserve unrelated settings during a sort.
    [[nodiscard]] auto options() const -> ViewOptions;
    /// Locate a visible node; absent/filtered nodes have no row index.
    [[nodiscard]] auto index_of(NodeId id) const -> std::optional<std::uint32_t>;

  private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

} // namespace dafree
