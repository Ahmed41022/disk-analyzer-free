#include "dafree/model.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <vector>

namespace dafree {
namespace {

template <typename T> auto saturating_add(T left, T right) noexcept -> T {
    const auto maximum = std::numeric_limits<T>::max();
    return right > maximum - left ? maximum : static_cast<T>(left + right);
}

template <typename T> auto saturating_subtract(T left, T right) noexcept -> T {
    return right > left ? 0 : static_cast<T>(left - right);
}

auto contribution(std::uint16_t flags, Counts below) noexcept -> Counts {
    if ((flags & kExcluded) != 0) {
        return {};
    }
    if ((flags & kDir) != 0) {
        return {below.files, saturating_add(std::uint32_t{1}, below.dirs)};
    }
    return {1, 0};
}

void recompute_directory(SegVector<Node> &nodes, SegVector<Counts> &counts, NodeId dir) {
    auto &directory = nodes[dir];
    directory.size = 0;
    directory.alloc = 0;
    counts[dir] = {};
    if (directory.child_count == 0) {
        return;
    }
    const auto end = directory.first_child + directory.child_count;
    for (auto child_id = directory.first_child; child_id < end; ++child_id) {
        const auto &child = nodes[child_id];
        if ((child.flags & (kHardlinkDup | kExcluded)) == 0) {
            directory.size = saturating_add(directory.size, child.size);
            directory.alloc = saturating_add(directory.alloc, child.alloc);
        }
        const auto child_counts = contribution(child.flags, counts[child_id]);
        counts[dir].files = saturating_add(counts[dir].files, child_counts.files);
        counts[dir].dirs = saturating_add(counts[dir].dirs, child_counts.dirs);
    }
}

} // namespace

void aggregate(SegVector<Node> &nodes, SegVector<Counts> &counts) {
    if (nodes.size() != counts.size()) {
        throw std::invalid_argument("node and count arrays must have equal sizes");
    }
    if (nodes.size() == 0)
        return;
    // One reverse pass meets every child before its parent. A parent starts from zero when
    // its first child is found, so old totals need no separate pass over the whole tree.
    std::vector<bool> started(nodes.size());
    const auto start = [&](NodeId id) {
        started[id] = true;
        counts[id] = {};
        auto &node = nodes[id];
        if ((node.flags & kDir) != 0) {
            node.size = 0;
            node.alloc = 0;
        }
    };
    // Siblings are adjacent, so keep one parent's totals in registers until it changes.
    NodeId parent_id = kNone;
    std::uint64_t size = 0, alloc = 0;
    Counts below;
    const auto store = [&] {
        if (parent_id == kNone)
            return;
        nodes[parent_id].size = size;
        nodes[parent_id].alloc = alloc;
        counts[parent_id] = below;
    };
    for (NodeId next = nodes.size(); next > 1; --next) {
        const auto id = next - 1;
        const auto &child = nodes[id];
        if (child.parent >= id) {
            throw std::invalid_argument("tree nodes must have an earlier parent");
        }
        if (child.parent != parent_id) {
            // This also completes the totals of this node before they are read below.
            store();
            parent_id = child.parent;
            if (!started[parent_id])
                start(parent_id);
            size = nodes[parent_id].size;
            alloc = nodes[parent_id].alloc;
            below = counts[parent_id];
        }
        if (!started[id])
            start(id); // No children.
        if ((child.flags & (kHardlinkDup | kExcluded)) == 0) {
            size = saturating_add(size, child.size);
            alloc = saturating_add(alloc, child.alloc);
        }
        const auto child_counts = contribution(child.flags, counts[id]);
        below.files = saturating_add(below.files, child_counts.files);
        below.dirs = saturating_add(below.dirs, child_counts.dirs);
    }
    store();
    if (!started[kRoot])
        start(kRoot);
}

auto TreeHandle::record_deleted(NodeId id, std::string_view expected_path) -> bool {
    std::unique_lock lock(mutex_);
    if (tree_->is_snapshot() || id == kRoot || id >= tree_->size() ||
        tree_->path_bytes(id) != expected_path)
        return false;
    const auto flags = tree_->node(id).flags;
    if (tree_->parent(id) == kRoot && (flags & kDir) != 0 && (flags & (kSymlink | kReparse)) == 0)
        return false;
    // TreeHandle wraps mutable engine-owned storage. Readers share this lock.
    std::const_pointer_cast<Tree>(tree_)->mark_deleted(id);
    return true;
}

void Tree::mark_deleted(NodeId id) {
    if (id == kRoot) {
        throw std::invalid_argument("the synthetic root cannot be deleted");
    }
    if (id >= nodes_.size()) {
        throw std::out_of_range("tree node ID is out of range");
    }
    auto &deleted = nodes_[id];
    if ((deleted.flags & kExcluded) != 0) {
        return;
    }

    Node old_child = deleted;
    auto old_child_counts = counts_[id];
    deleted.flags = static_cast<std::uint16_t>(deleted.flags | kExcluded);
    Node new_child = deleted;
    auto new_child_counts = counts_[id];

    while (old_child.parent != kNone) {
        const auto parent_id = old_child.parent;
        if (parent_id >= nodes_.size()) {
            throw std::logic_error("tree node has an invalid parent");
        }
        auto &parent = nodes_[parent_id];
        if ((parent.flags & kDir) == 0) {
            throw std::logic_error("tree parent is not a directory");
        }
        const Node old_parent = parent;
        const auto old_parent_counts = counts_[parent_id];

        if (parent.size == std::numeric_limits<std::uint64_t>::max() ||
            parent.alloc == std::numeric_limits<std::uint64_t>::max()) {
            recompute_directory(nodes_, counts_, parent_id);
        } else {
            if ((old_child.flags & (kHardlinkDup | kExcluded)) == 0) {
                parent.size = saturating_subtract(parent.size, old_child.size);
                parent.alloc = saturating_subtract(parent.alloc, old_child.alloc);
            }
            if ((new_child.flags & (kHardlinkDup | kExcluded)) == 0) {
                parent.size = saturating_add(parent.size, new_child.size);
                parent.alloc = saturating_add(parent.alloc, new_child.alloc);
            }

            const auto old_contribution = contribution(old_child.flags, old_child_counts);
            const auto new_contribution = contribution(new_child.flags, new_child_counts);
            counts_[parent_id].files = saturating_add(
                saturating_subtract(counts_[parent_id].files, old_contribution.files),
                new_contribution.files);
            counts_[parent_id].dirs =
                saturating_add(saturating_subtract(counts_[parent_id].dirs, old_contribution.dirs),
                               new_contribution.dirs);
        }

        old_child = old_parent;
        old_child_counts = old_parent_counts;
        new_child = parent;
        new_child_counts = counts_[parent_id];
        if ((parent.flags & kExcluded) != 0) {
            break;
        }
    }
}

} // namespace dafree
