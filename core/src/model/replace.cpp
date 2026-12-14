#include "dafree/model.hpp"

#include <limits>
#include <stdexcept>
#include <unordered_map>

namespace dafree {
namespace {

struct PendingNode {
    bool from_fresh;
    NodeId source;
    NodeId output;
};

auto children_range(const Tree &tree, NodeId parent) -> std::pair<NodeId, NodeId> {
    const auto range = tree.children(parent);
    if (range.first == kNone) {
        return {0, 0};
    }
    return range;
}

void validate_scope(const Tree &tree, NodeId id) {
    const auto flags = tree.node(id).flags;
    if ((flags & kDir) == 0 ||
        (flags & (kSymlink | kReparse | kMountPoint | kSynthetic | kExcluded)) != 0) {
        throw std::invalid_argument("subtree refresh requires a real directory");
    }
}

void validate_fresh_scope(const Tree &tree, NodeId id) {
    validate_scope(tree, id);
    if ((tree.node(id).flags & (kExcluded | kAccessDenied | kPartial | kError)) != 0) {
        throw std::invalid_argument("fresh scan root is incomplete or unusable");
    }
    std::vector<NodeId> pending{id};
    while (!pending.empty()) {
        const auto current = pending.back();
        pending.pop_back();
        const auto flags = tree.node(current).flags;
        if ((flags & (kAccessDenied | kPartial | kError)) != 0) {
            throw std::invalid_argument("fresh scan subtree is incomplete or unusable");
        }
        const auto [first, last] = children_range(tree, current);
        for (auto child = first; child < last; ++child) {
            pending.push_back(child);
        }
    }
}

} // namespace

auto Tree::replace_subtree(NodeId at, const Tree &fresh, NodeId fresh_root,
                           std::span<const NodeId> restore_ids) const -> TreeReplacement {
    if (snapshot_ || fresh.snapshot_) {
        throw std::invalid_argument("snapshot trees cannot be refreshed");
    }
    if (at == kRoot || at >= size() || fresh_root >= fresh.size()) {
        throw std::out_of_range("subtree refresh node is out of range");
    }
    validate_scope(*this, at);
    validate_fresh_scope(fresh, fresh_root);
    if (fresh.node(fresh_root).parent != kRoot) {
        throw std::invalid_argument("fresh subtree must be a scan root");
    }
    if (meta_.cancelled || fresh.meta_.cancelled) {
        throw std::invalid_argument("cancelled scans cannot be refreshed");
    }
    if (path_bytes(at) != fresh.path_bytes(fresh_root)) {
        throw std::invalid_argument("fresh scan root does not match the selected directory");
    }

    for (auto parent = node(at).parent; parent != kRoot;) {
        if (parent == kNone || parent >= size()) {
            throw std::invalid_argument("selected directory has an invalid ancestor chain");
        }
        const auto flags = node(parent).flags;
        if ((flags & kDir) == 0 || (flags & (kSymlink | kReparse | kMountPoint)) != 0) {
            throw std::invalid_argument("selected directory crosses an unsafe ancestor");
        }
        parent = node(parent).parent;
    }

    for (const auto id : restore_ids) {
        if (id >= size()) {
            throw std::out_of_range("restore node ID is out of range");
        }
    }

    Tree rebuilt;
    rebuilt.root_paths_ = root_paths_;
    rebuilt.meta_ = meta_;
    rebuilt.snapshot_ = false;
    rebuilt.nodes_.push_back(nodes_[kRoot]);
    rebuilt.counts_.push_back({});

    std::vector<NodeId> old_to_output(size(), kNone);
    std::vector<NodeId> fresh_to_output(fresh.size(), kNone);
    old_to_output[kRoot] = kRoot;
    std::vector<PendingNode> pending;

    const auto append_children = [&](NodeId output_parent, bool from_fresh, NodeId source_parent) {
        const Tree &parent_source = from_fresh ? fresh : *this;
        const auto [first, last] = children_range(parent_source, source_parent);
        const auto count = last - first;
        if (count > std::numeric_limits<std::uint32_t>::max() - rebuilt.nodes_.size()) {
            throw CapacityError();
        }
        auto &parent = rebuilt.nodes_[output_parent];
        parent.first_child = count == 0 ? kNone : rebuilt.nodes_.size();
        parent.child_count = count;
        for (auto source_id = first; source_id < last; ++source_id) {
            const bool replacement = !from_fresh && source_id == at;
            const bool use_fresh = from_fresh || replacement;
            const Tree &source = use_fresh ? fresh : *this;
            const auto actual_id = replacement ? fresh_root : source_id;
            const auto &source_node = source.node(actual_id);
            const auto name = replacement ? name_bytes(at) : source.name_bytes(actual_id);
            const auto [name_offset, name_length] = rebuilt.names_.push(name);
            Node output = source_node;
            output.parent = output_parent;
            output.first_child = kNone;
            output.child_count = 0;
            output.name_off = name_offset;
            output.name_len = name_length;
            output.ext_id = rebuilt.exts_.intern(name, (output.flags & kDir) != 0);
            output.owner = 0;
            if (source_node.owner != 0) {
                const auto *key = source.owners_.key(source_node.owner);
                if (key == nullptr) {
                    throw std::logic_error("tree node has an invalid owner identity");
                }
                output.owner = rebuilt.owners_.intern(*key, source.owners_.get(source_node.owner));
            }
            const auto output_id = rebuilt.nodes_.push_back(output);
            rebuilt.counts_.push_back({});
            if (use_fresh) {
                fresh_to_output[actual_id] = output_id;
                if (replacement) {
                    old_to_output[at] = output_id;
                }
            } else {
                old_to_output[source_id] = output_id;
            }
        }
        for (auto source_id = last; source_id > first; --source_id) {
            const auto id = source_id - 1;
            const bool replacement = !from_fresh && id == at;
            const bool use_fresh = from_fresh || replacement;
            const auto actual_id = replacement ? fresh_root : id;
            const Tree &source = use_fresh ? fresh : *this;
            const auto output_id = rebuilt.nodes_[output_parent].first_child + (id - first);
            if ((source.node(actual_id).flags & kDir) != 0) {
                pending.push_back({use_fresh, actual_id, output_id});
            }
        }
    };

    append_children(kRoot, false, kRoot);

    while (!pending.empty()) {
        const auto frame = pending.back();
        pending.pop_back();
        append_children(frame.output, frame.from_fresh, frame.source);
    }

    rebuilt.roots_.clear();
    const auto [root_first, root_last] = children_range(rebuilt, kRoot);
    rebuilt.roots_.reserve(root_last - root_first);
    for (auto id = root_first; id < root_last; ++id) {
        rebuilt.roots_.push_back(id);
    }

    // Pair paths inside the replaced directory. Exact native names avoid lossy conversion.
    std::vector<std::pair<NodeId, NodeId>> matching{{at, fresh_root}};
    while (!matching.empty()) {
        const auto [old_parent, fresh_parent] = matching.back();
        matching.pop_back();
        const auto [fresh_first, fresh_last] = children_range(fresh, fresh_parent);
        std::unordered_map<std::string_view, NodeId> fresh_by_name;
        fresh_by_name.reserve(fresh_last - fresh_first);
        for (auto id = fresh_first; id < fresh_last; ++id) {
            if (!fresh_by_name.emplace(fresh.name_bytes(id), id).second) {
                throw std::invalid_argument("fresh tree has ambiguous sibling paths");
            }
        }
        const auto [old_first, old_last] = children_range(*this, old_parent);
        for (auto old_id = old_first; old_id < old_last; ++old_id) {
            const auto found = fresh_by_name.find(name_bytes(old_id));
            if (found == fresh_by_name.end()) {
                continue;
            }
            const auto fresh_id = found->second;
            old_to_output[old_id] = fresh_to_output[fresh_id];
            if ((node(old_id).flags & kDir) != 0 && (fresh.node(fresh_id).flags & kDir) != 0) {
                matching.emplace_back(old_id, fresh_id);
            }
        }
    }

    aggregate(rebuilt.nodes_, rebuilt.counts_);
    rebuilt.nodes_.shrink_last();
    rebuilt.counts_.shrink_last();

    std::vector<std::pair<NodeId, NodeId>> mapped;
    mapped.reserve(restore_ids.size());
    for (const auto id : restore_ids) {
        const auto replacement_id = old_to_output[id];
        if (replacement_id != kNone) {
            mapped.emplace_back(id, replacement_id);
        }
    }
    return {std::move(rebuilt), std::move(mapped)};
}

} // namespace dafree
