#include "dafree/analysis.hpp"

#include <algorithm>

namespace dafree {
namespace {

constexpr std::uint16_t kTraversalBarrier = kExcluded | kSymlink | kReparse | kMountPoint;
constexpr std::uint16_t kUncertain = kTraversalBarrier | kAccessDenied | kPartial | kError;

auto reportable(NodeId id, const Node &node) -> bool { return id != kRoot && node.parent != kRoot; }

auto check_file(const Tree &tree, NodeId id, const EmptyOptions &options, EmptyResult &result)
    -> bool {
    const auto &node = tree.node(id);
    if ((node.flags & kUncertain) != 0)
        return false;

    const auto name = tree.name_bytes(id);
    const bool ignored =
        std::ranges::any_of(options.ignore_names, [&](const auto &entry) { return entry == name; });
    if (!ignored && options.zero_files && node.size == 0 && reportable(id, node))
        result.zero_files.push_back(id);
    return ignored;
}

struct Frame {
    NodeId directory;
    NodeId next, end;
    std::size_t first_report;
    bool empty;
};

auto frame_for(const Tree &tree, NodeId id, std::size_t first_report) -> Frame {
    const auto flags = tree.node(id).flags;
    auto [next, end] = tree.children(id);
    if ((flags & kTraversalBarrier) != 0)
        next = end;
    return {id, next, end, first_report, (flags & kUncertain) == 0};
}

} // namespace

auto find_empty(const Tree &tree, NodeId scope, const EmptyOptions &options) -> EmptyResult {
    if (scope >= tree.size())
        throw std::out_of_range("invalid empty report scope");
    for (auto id = scope; id != kRoot; id = tree.node(id).parent)
        if ((tree.node(id).flags & kTraversalBarrier) != 0)
            return {};

    EmptyResult result;
    if (!options.dirs && !options.zero_files)
        return result;
    if ((tree.node(scope).flags & kDir) == 0) {
        (void)check_file(tree, scope, options, result);
        return result;
    }

    // Walk post-order with one frame per ancestor. Each frame records where its
    // descendant reports started, so an eligible empty parent can replace them.
    std::vector<Frame> stack{frame_for(tree, scope, 0)};
    while (!stack.empty()) {
        auto &frame = stack.back();
        if (frame.next != frame.end) {
            const auto child = frame.next++;
            if ((tree.node(child).flags & kDir) != 0)
                stack.push_back(frame_for(tree, child, result.dirs.size()));
            else if (!check_file(tree, child, options, result))
                frame.empty = false;
            continue;
        }

        const bool empty = frame.empty;
        if (empty && options.dirs && reportable(frame.directory, tree.node(frame.directory))) {
            if (!options.all_levels)
                result.dirs.resize(frame.first_report);
            result.dirs.push_back(frame.directory);
        }
        stack.pop_back();
        if (!empty && !stack.empty())
            stack.back().empty = false;
    }

    std::ranges::sort(result.dirs);
    std::ranges::sort(result.zero_files);
    return result;
}

} // namespace dafree
