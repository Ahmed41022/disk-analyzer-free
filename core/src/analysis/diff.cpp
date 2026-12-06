#include "dafree/diff.hpp"

#include "../view/view_internal.hpp"

#include <algorithm>
#include <limits>
#include <span>
#include <stdexcept>

namespace dafree {
namespace {

constexpr std::uint32_t rows_fetch_limit = 500;

struct Sources {
    NodeId old = kNone;
    NodeId now = kNone;
};

struct Sibling {
    std::string_view name;
    NodeId id;
};

auto compare_names(std::string_view left, std::string_view right, bool folded) -> int {
    return folded ? detail::natural_compare(left, right) : left.compare(right);
}

auto sorted_children(const Tree &tree, NodeId parent, bool folded) -> std::vector<Sibling> {
    const auto [first, end] = tree.children(parent);
    std::vector<Sibling> siblings;
    siblings.reserve(end - first);
    for (auto id = first; id != end; ++id)
        siblings.push_back({tree.name_bytes(id), id});
    std::ranges::sort(siblings, [folded](const Sibling &left, const Sibling &right) {
        const auto primary = compare_names(left.name, right.name, folded);
        if (primary != 0)
            return primary < 0;
        return left.name == right.name ? left.id < right.id : left.name < right.name;
    });
    return siblings;
}

// A folded group can contain distinct spellings from a case-sensitive directory.
// Keep exact matches first, then pair the remaining aliases in recorded byte order.
void append_name_group(std::vector<Sources> &pairs, std::span<const Sibling> old,
                       std::span<const Sibling> now) {
    if (old.size() == 1 && now.size() == 1) {
        pairs.push_back({old.front().id, now.front().id});
        return;
    }
    std::vector<NodeId> unmatched_old, unmatched_now;
    while (!old.empty() && !now.empty()) {
        if (old.front().name < now.front().name) {
            unmatched_old.push_back(old.front().id);
            old = old.subspan(1);
        } else if (now.front().name < old.front().name) {
            unmatched_now.push_back(now.front().id);
            now = now.subspan(1);
        } else {
            pairs.push_back({old.front().id, now.front().id});
            old = old.subspan(1);
            now = now.subspan(1);
        }
    }
    for (const auto &sibling : old)
        unmatched_old.push_back(sibling.id);
    for (const auto &sibling : now)
        unmatched_now.push_back(sibling.id);
    const auto count = std::max(unmatched_old.size(), unmatched_now.size());
    for (std::size_t i = 0; i < count; ++i) {
        pairs.push_back({i < unmatched_old.size() ? unmatched_old.at(i) : kNone,
                         i < unmatched_now.size() ? unmatched_now.at(i) : kNone});
    }
}

auto name_group_size(std::span<const Sibling> siblings, bool folded) -> std::size_t {
    const auto name = siblings.front().name;
    const auto end = std::ranges::find_if(siblings, [name, folded](const Sibling &sibling) {
        return compare_names(name, sibling.name, folded) != 0;
    });
    return static_cast<std::size_t>(end - siblings.begin());
}

auto merge_children(const Tree &old, const Tree &now, Sources parent, bool folded)
    -> std::vector<Sources> {
    const auto old_names = sorted_children(old, parent.old, folded);
    const auto now_names = sorted_children(now, parent.now, folded);
    auto left = std::span(old_names);
    auto right = std::span(now_names);
    std::vector<Sources> pairs;
    pairs.reserve(std::max(left.size(), right.size()));
    while (!left.empty() && !right.empty()) {
        const auto order = compare_names(left.front().name, right.front().name, folded);
        if (order < 0) {
            pairs.push_back({.old = left.front().id});
            left = left.subspan(1);
        } else if (order > 0) {
            pairs.push_back({.now = right.front().id});
            right = right.subspan(1);
        } else {
            const auto left_count = name_group_size(left, folded);
            const auto right_count = name_group_size(right, folded);
            append_name_group(pairs, left.first(left_count), right.first(right_count));
            left = left.subspan(left_count);
            right = right.subspan(right_count);
        }
    }
    for (const auto &sibling : left)
        pairs.push_back({.old = sibling.id});
    for (const auto &sibling : right)
        pairs.push_back({.now = sibling.id});
    return pairs;
}

auto values(const Tree &tree, NodeId id) -> DiffValues {
    if (id == kNone)
        return {};
    const auto &node = tree.node(id);
    return {node.size, node.alloc, tree.counts(id).files, node.flags, true};
}

auto abs_delta(const DiffValues &old, const DiffValues &now) noexcept -> std::uint64_t {
    return old.size > now.size ? old.size - now.size : now.size - old.size;
}

auto signed_delta(const DiffValues &old, const DiffValues &now) -> std::int64_t {
    constexpr auto positive_limit =
        static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max());
    const auto magnitude = abs_delta(old, now);
    const auto negative = now.size < old.size;
    if (negative && magnitude == positive_limit + 1u)
        return std::numeric_limits<std::int64_t>::min();
    if (magnitude > positive_limit)
        throw std::overflow_error("snapshot logical size delta exceeds signed 64-bit range");
    const auto delta = static_cast<std::int64_t>(magnitude);
    return negative ? -delta : delta;
}

auto diff_status(const DiffValues &old, const DiffValues &now) noexcept -> DiffStatus {
    if (!old.present)
        return DiffStatus::Added;
    if (!now.present)
        return DiffStatus::Removed;
    if (now.size > old.size)
        return DiffStatus::Grown;
    if (now.size < old.size)
        return DiffStatus::Shrunk;
    return DiffStatus::Unchanged;
}

struct ChildBlock {
    NodeId first = kNone;
    std::uint32_t count = 0;
};

struct PendingNode {
    Sources sources;
    ChildBlock children;
};

struct DiffFrame {
    Sources sources;
    std::vector<Sources> pairs;
    std::vector<PendingNode> kept;
    std::size_t next = 0;
};

} // namespace

namespace detail {

class DiffBuilder {
  public:
    // Source argument order is the baseline and the new scan, like diff().
    // NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
    DiffBuilder(const Tree &old, const Tree &now, DiffOptions options)
        : old_(&old), now_(&now), options_(options),
          fold_(now.meta().os == "Windows" || now.meta().os == "Darwin" ||
                now.meta().os == "macOS") {}

    auto build() -> DiffTree {
        constexpr Sources root{kRoot, kRoot};
        tree_.nodes_.push_back(make_node(root));
        std::vector<DiffFrame> stack;
        stack.push_back({root, merge_children(*old_, *now_, root, false), {}});
        while (!stack.empty()) {
            auto &frame = stack.back();
            if (frame.next != frame.pairs.size()) {
                const auto sources = frame.pairs.at(frame.next++);
                if (can_descend(sources, stack.size() - 1u)) {
                    auto pairs = merge_children(*old_, *now_, sources, fold_);
                    if (!pairs.empty()) {
                        stack.push_back({sources, std::move(pairs), {}});
                        continue;
                    }
                }
                if (keep(sources))
                    frame.kept.push_back({sources, {}});
                continue;
            }

            const auto sources = frame.sources;
            const auto children = append(frame.kept);
            stack.pop_back();
            if (stack.empty()) {
                attach(kRoot, children);
            } else if (children.count != 0 || keep(sources)) {
                stack.back().kept.push_back({sources, children});
            }
        }
        return std::move(tree_);
    }

  private:
    [[nodiscard]] auto make_node(Sources sources) const -> DiffNode {
        DiffNode node;
        node.old = values(*old_, sources.old);
        node.now = values(*now_, sources.now);
        node.status = diff_status(node.old, node.now);
        node.delta = signed_delta(node.old, node.now);
        return node;
    }

    [[nodiscard]] auto can_descend(Sources sources, std::size_t depth) const -> bool {
        return sources.old != kNone && sources.now != kNone &&
               (!options_.max_depth || depth < *options_.max_depth) &&
               (old_->node(sources.old).flags & kDir) != 0 &&
               (now_->node(sources.now).flags & kDir) != 0;
    }

    [[nodiscard]] auto keep(Sources sources) const -> bool {
        const auto old = values(*old_, sources.old);
        const auto now = values(*now_, sources.now);
        return (!options_.prune_unchanged || old != now) &&
               abs_delta(old, now) >= options_.min_abs_delta;
    }

    auto append(std::span<const PendingNode> pending) -> ChildBlock {
        if (pending.empty())
            return {};
        if (pending.size() > (kNone - 1u) - tree_.nodes_.size())
            throw CapacityError();
        const auto first = tree_.size();
        for (const auto &entry : pending) {
            auto node = make_node(entry.sources);
            const auto name = entry.sources.now == kNone ? old_->name_bytes(entry.sources.old)
                                                         : now_->name_bytes(entry.sources.now);
            const auto [offset, length] = tree_.names_.push(name);
            node.name_off = offset;
            node.name_len = length;
            const auto id = tree_.size();
            tree_.nodes_.push_back(node);
            attach(id, entry.children);
        }
        return {first, tree_.size() - first};
    }

    void attach(NodeId id, ChildBlock children) {
        auto &parent = tree_.nodes_.at(id);
        parent.first_child = children.first;
        parent.child_count = children.count;
        for (std::uint32_t i = 0; i < children.count; ++i)
            tree_.nodes_.at(children.first + i).parent = id;
    }

    const Tree *old_;
    const Tree *now_;
    DiffOptions options_;
    bool fold_;
    DiffTree tree_;
};

} // namespace detail

auto DiffNode::delta_percent() const noexcept -> std::optional<double> {
    if (old.size == 0)
        return std::nullopt;
    constexpr double percent = 100.0;
    return static_cast<double>(delta) / static_cast<double>(old.size) * percent;
}

auto DiffTree::size() const noexcept -> std::uint32_t {
    return static_cast<std::uint32_t>(nodes_.size());
}

auto DiffTree::node(NodeId id) const -> const DiffNode & { return nodes_.at(id); }

auto DiffTree::name_bytes(NodeId id) const -> std::string_view {
    const auto &row = node(id);
    return id == kRoot ? std::string_view{} : names_.get(row.name_off, row.name_len);
}

auto DiffTree::children(NodeId id) const -> std::pair<NodeId, NodeId> {
    const auto &parent = node(id);
    return {parent.first_child, parent.first_child + parent.child_count};
}

// Source argument order is the baseline and the new scan.
// NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
auto diff(const Tree &old, const Tree &now, const DiffOptions &options) -> DiffTree {
    if (old.size() == 0 || now.size() == 0)
        throw std::invalid_argument("snapshot diff requires initialized source trees");
    return detail::DiffBuilder(old, now, options).build();
}

namespace {

template <typename T> auto compare_values(const T &left, const T &right) -> int {
    return left < right ? -1 : (right < left ? 1 : 0);
}

} // namespace

struct DiffView::Impl {
    std::shared_ptr<const DiffTree> tree;
    detail::VisibleRows visible;
    std::vector<bool> expanded, eligible, eligible_children;
    DiffSortKey key = DiffSortKey::Name;
    bool descending = false;
    std::optional<DiffStatus> status_filter;

    explicit Impl(std::shared_ptr<const DiffTree> input)
        : tree(std::move(input)), visible(tree->size()), expanded(tree->size(), false) {
        reset_rows();
    }

    [[nodiscard]] auto has_children(NodeId id) const -> bool {
        return status_filter ? eligible_children.at(id) : tree->node(id).child_count != 0;
    }

    [[nodiscard]] auto primary_compare(NodeId left, NodeId right) const -> int {
        const auto &a = tree->node(left);
        const auto &b = tree->node(right);
        switch (key) {
        case DiffSortKey::Name:
            return detail::natural_compare(tree->name_bytes(left), tree->name_bytes(right));
        case DiffSortKey::OldSize:
            return compare_values(a.old.size, b.old.size);
        case DiffSortKey::NewSize:
            return compare_values(a.now.size, b.now.size);
        case DiffSortKey::Delta:
            return compare_values(a.delta, b.delta);
        case DiffSortKey::DeltaPercent:
            return compare_values(a.delta_percent(), b.delta_percent());
        case DiffSortKey::Status:
            return compare_values(a.status, b.status);
        }
        throw std::invalid_argument("unknown snapshot diff sort key");
    }

    [[nodiscard]] auto child_rows(NodeId parent, std::uint32_t depth) const
        -> std::vector<detail::RowRef> {
        std::vector<detail::RowRef> result, pending;
        const auto push_children = [&](NodeId id, std::uint32_t child_depth) {
            if (!has_children(id))
                return;
            const auto [first, end] = tree->children(id);
            const auto start = pending.size();
            for (auto child = first; child != end; ++child) {
                if (!status_filter || eligible.at(child))
                    pending.push_back({child, child_depth});
            }
            std::ranges::sort(std::span(pending).subspan(start),
                              [&](const detail::RowRef &left, const detail::RowRef &right) {
                                  // The stack consumes sibling rows from back to front.
                                  const auto order = primary_compare(left.id, right.id);
                                  if (order != 0)
                                      return descending ? order < 0 : order > 0;
                                  return left.id > right.id;
                              });
        };
        push_children(parent, depth);
        while (!pending.empty()) {
            const auto row = pending.back();
            pending.pop_back();
            result.push_back(row);
            if (expanded.at(row.id))
                push_children(row.id, row.depth + 1u);
        }
        return result;
    }

    void reset_rows() {
        auto rows = detail::VisibleRows(tree->size());
        rows.insert(0, child_rows(kRoot, 0));
        visible = std::move(rows);
    }

    void filter(std::optional<DiffStatus> status) {
        if (status_filter == status)
            return;
        status_filter = status;
        eligible.clear();
        eligible_children.clear();
        if (status) {
            eligible.resize(tree->size(), false);
            eligible_children.resize(tree->size(), false);
            // Children have lower IDs than their non-synthetic parent.
            for (NodeId id = 1; id < tree->size(); ++id) {
                const auto &node = tree->node(id);
                eligible.at(id) = eligible.at(id) || node.status == *status;
                if (eligible.at(id)) {
                    eligible.at(node.parent) = true;
                    eligible_children.at(node.parent) = true;
                }
            }
        }
        reset_rows();
    }
};

DiffView::DiffView(std::shared_ptr<const DiffTree> tree) {
    if (!tree)
        throw std::invalid_argument("a diff view requires a comparison tree");
    impl_ = std::make_unique<Impl>(std::move(tree));
}

DiffView::~DiffView() = default;

auto DiffView::row_count() const -> std::uint32_t { return impl_->visible.size(); }

auto DiffView::rows(std::uint32_t start, std::uint32_t count) const -> std::vector<DiffRow> {
    if (start >= row_count() || count == 0)
        return {};
    count = std::min({count, rows_fetch_limit, row_count() - start});
    std::vector<DiffRow> result;
    result.reserve(count);
    impl_->visible.visit(start, count, [&](const detail::RowRef &ref) {
        const auto &node = impl_->tree->node(ref.id);
        const auto has_children = impl_->has_children(ref.id);
        result.push_back({ref.id, ref.depth, has_children,
                          has_children && impl_->expanded.at(ref.id),
                          std::string(impl_->tree->name_bytes(ref.id)), node.old, node.now,
                          node.delta, node.delta_percent(), node.status});
        return true;
    });
    return result;
}

auto DiffView::index_of(NodeId id) const -> std::optional<std::uint32_t> {
    return impl_->visible.index_of(id);
}

auto DiffView::expand(NodeId id) -> std::uint32_t {
    const auto already_expanded = impl_->expanded.at(id);
    const auto index = index_of(id);
    if (!index || already_expanded || !impl_->has_children(id))
        return 0;
    const auto depth = impl_->visible.at(*index).depth;
    const auto extra = impl_->child_rows(id, depth + 1u);
    impl_->visible.insert(*index + 1u, extra);
    impl_->expanded.at(id) = true;
    return static_cast<std::uint32_t>(extra.size());
}

auto DiffView::collapse(NodeId id) -> std::uint32_t {
    if (!impl_->expanded.at(id))
        return 0;
    impl_->expanded.at(id) = false;
    const auto index = index_of(id);
    if (!index)
        return 0;
    const auto depth = impl_->visible.at(*index).depth;
    auto count = std::uint32_t{0};
    impl_->visible.visit(*index + 1u, row_count() - *index - 1u, [&](const detail::RowRef &ref) {
        if (ref.depth <= depth)
            return false;
        ++count;
        return true;
    });
    impl_->visible.erase(*index + 1u, count);
    return count;
}

void DiffView::set_sort(DiffSortKey key, bool descending) {
    if (impl_->key == key && impl_->descending == descending)
        return;
    impl_->key = key;
    impl_->descending = descending;
    impl_->reset_rows();
}

void DiffView::set_status_filter(std::optional<DiffStatus> status) { impl_->filter(status); }

} // namespace dafree
