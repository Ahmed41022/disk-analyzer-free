#include "../thread_pool.hpp"
#include "../view/view_internal.hpp"
#include "common.hpp"
#include "dafree/scan.hpp"

#include <algorithm>
#include <mutex>

namespace dafree {
namespace {

constexpr std::size_t kParallelSearchThreshold = 16'384;
constexpr std::size_t kMaximumSearchWorkers = 8;

void check_cancelled(const CancelToken &cancel) {
    if (cancel.cancelled())
        throw Cancelled("search cancelled");
}

struct MatchRow {
    NodeId id;
    std::uint64_t size;
};

auto ranks_first(const MatchRow &left, const MatchRow &right) -> bool {
    return left.size == right.size ? left.id < right.id : left.size > right.size;
}

struct SearchMatches {
    std::vector<MatchRow> ranked;
    std::vector<NodeId> pending;
    std::size_t total = 0;

    void offer(MatchRow row, std::optional<std::size_t> limit) {
        if (!limit) {
            ranked.push_back(row);
        } else if (ranked.size() < *limit) {
            ranked.push_back(row);
            std::push_heap(ranked.begin(), ranked.end(), ranks_first);
        } else if (!ranked.empty() && ranks_first(row, ranked.front())) {
            std::pop_heap(ranked.begin(), ranked.end(), ranks_first);
            ranked.back() = row;
            std::push_heap(ranked.begin(), ranked.end(), ranks_first);
        }
    }
};

// A DFS over compact sibling ranges needs no stack or per-node allocation.
template <class Visit>
void visit_subtree(const Tree &tree, NodeId root, const CancelToken &cancel, const Visit &visit) {
    auto id = root;
    for (;;) {
        check_cancelled(cancel);
        if ((tree.node(id).flags & kExcluded) == 0) {
            if (id != kRoot)
                visit(id);
            const auto [first, end] = tree.children(id);
            if (first != end) {
                id = first;
                continue;
            }
        }
        while (id != root) {
            check_cancelled(cancel);
            const auto parent = tree.node(id).parent;
            if (id + 1 < tree.children(parent).second) {
                ++id;
                break;
            }
            id = parent;
        }
        if (id == root)
            return;
    }
}

class Search {
  public:
    Search(const FilterSpec &spec, std::optional<std::size_t> limit, const CancelToken &cancel)
        : program_(spec), limit_(limit), cancel_(cancel) {}

    void collect(const Tree &tree, NodeId scope, bool allow_pending) {
        check_cancelled(cancel_);
        if (scope >= tree.size())
            throw std::out_of_range("invalid search scope");
        if (!analysis_detail::visible_scope(tree, scope))
            return;

        detail::FilterProgram::Scratch scratch;
        const auto examine = [&](NodeId id) { test(tree, id, scratch, matches_, allow_pending); };
        if (tree.size() < kParallelSearchThreshold) {
            visit_subtree(tree, scope, cancel_, examine);
            return;
        }

        // Peel single-child ancestors so scanning one large target can still use workers.
        auto node = scope;
        while ((tree.node(node).flags & kExcluded) == 0) {
            check_cancelled(cancel_);
            if (node != kRoot)
                examine(node);
            const auto [first, end] = tree.children(node);
            if (first == end)
                return;
            if (end - first == 1) {
                node = first;
                continue;
            }
            collect_siblings(tree, first, end, allow_pending);
            return;
        }
    }

    void resolve(TreeHandle &handle, FsBackend &backend) {
        if (matches_.pending.empty())
            return;
        detail::FilterProgram::Scratch scratch;
        // Bound owner work between cancellation checks and do not hold a read lock while writing.
        constexpr std::size_t batch_size = 256;
        const std::span<const NodeId> pending(matches_.pending);
        for (std::size_t start = 0; start < pending.size(); start += batch_size) {
            check_cancelled(cancel_);
            const auto batch = pending.subspan(start, std::min(batch_size, pending.size() - start));
            resolve_owners(handle, batch, backend);
            handle.read([&](const Tree &tree) {
                for (const auto id : batch) {
                    check_cancelled(cancel_);
                    test(tree, id, scratch, matches_, false);
                }
            });
        }
    }

    auto result() -> FindResult {
        check_cancelled(cancel_);
        if (limit_)
            std::sort_heap(matches_.ranked.begin(), matches_.ranked.end(), ranks_first);
        else
            std::ranges::sort(matches_.ranked, ranks_first);
        check_cancelled(cancel_);
        FindResult result;
        result.total = matches_.total;
        result.truncated = matches_.ranked.size() < matches_.total;
        result.matches.reserve(matches_.ranked.size());
        for (const auto &row : matches_.ranked)
            result.matches.push_back(row.id);
        return result;
    }

  private:
    void test(const Tree &tree, NodeId id, detail::FilterProgram::Scratch &scratch,
              SearchMatches &matches, bool allow_pending) const {
        switch (program_.matches(tree, id, scratch, allow_pending)) {
        case detail::FilterMatch::Yes:
            ++matches.total;
            matches.offer({id, tree.node(id).size}, limit_);
            break;
        case detail::FilterMatch::PendingOwner:
            matches.pending.push_back(id);
            break;
        case detail::FilterMatch::No:
            break;
        }
    }

    void collect_siblings(const Tree &tree, NodeId first, NodeId end, bool allow_pending) {
        auto &pool = detail::ThreadPool::analysis();
        const auto count =
            std::min({pool.size(), kMaximumSearchWorkers, static_cast<std::size_t>(end - first)});
        struct WorkerResults {
            std::mutex mutex;
            std::vector<SearchMatches> batches;
        } workers;
        workers.batches.reserve(count);
        std::atomic<std::size_t> next(first);
        pool.run(count, [&] {
            detail::FilterProgram::Scratch scratch;
            SearchMatches local;
            for (auto index = next.fetch_add(1, std::memory_order_relaxed); index < end;
                 index = next.fetch_add(1, std::memory_order_relaxed)) {
                visit_subtree(tree, static_cast<NodeId>(index), cancel_,
                              [&](NodeId id) { test(tree, id, scratch, local, allow_pending); });
            }
            std::lock_guard lock(workers.mutex);
            workers.batches.push_back(std::move(local));
        });
        for (auto &batch : workers.batches) {
            check_cancelled(cancel_);
            matches_.total += batch.total;
            if (matches_.ranked.empty())
                matches_.ranked = std::move(batch.ranked);
            else
                for (const auto &row : batch.ranked)
                    matches_.offer(row, limit_);
            if (matches_.pending.empty())
                matches_.pending = std::move(batch.pending);
            else
                matches_.pending.insert(matches_.pending.end(), batch.pending.begin(),
                                        batch.pending.end());
        }
    }

    detail::FilterProgram program_;
    std::optional<std::size_t> limit_;
    const CancelToken &cancel_;
    SearchMatches matches_;
};

} // namespace

auto find(const Tree &tree, NodeId scope, const FilterSpec &spec, std::optional<std::size_t> limit,
          const CancelToken &cancel) -> FindResult {
    check_cancelled(cancel);
    Search search(spec, limit, cancel);
    search.collect(tree, scope, false);
    return search.result();
}

auto find(TreeHandle &handle, FsBackend *backend, NodeId scope, const FilterSpec &spec,
          std::optional<std::size_t> limit, const CancelToken &cancel) -> FindResult {
    check_cancelled(cancel);
    Search search(spec, limit, cancel);
    handle.read([&](const Tree &tree) { search.collect(tree, scope, backend != nullptr); });
    if (backend)
        search.resolve(handle, *backend);
    return search.result();
}

} // namespace dafree
