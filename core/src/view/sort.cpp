#include "../thread_pool.hpp"
#include "view_internal.hpp"

#include <algorithm>
#include <atomic>
#include <bit>

namespace dafree::detail {
namespace {

/// One sibling's precomputed order. Comparing two records rarely touches the tree.
struct SortRecord {
    std::uint64_t primary = 0;
    NamePrefix name;
    NodeId id = kNone;
    bool after_dirs = false;
};

/// Order equal text the same way for every sibling that shares an extension or owner.
class TextRanks {
  public:
    template <class Text>
    TextRanks(const std::vector<NodeId> &ids, const Text &text_of) : ranks_(ids.size()) {
        std::unordered_map<std::string_view, std::uint32_t> known;
        std::vector<std::string_view> texts;
        for (std::size_t index = 0; index < ids.size(); ++index) {
            const std::string_view text = text_of(ids[index]);
            const auto [entry, added] =
                known.try_emplace(text, static_cast<std::uint32_t>(texts.size()));
            if (added)
                texts.push_back(text);
            ranks_[index] = entry->second;
        }
        std::vector<std::uint32_t> order(texts.size());
        for (std::uint32_t index = 0; index < order.size(); ++index)
            order[index] = index;
        std::sort(order.begin(), order.end(), [&](std::uint32_t left, std::uint32_t right) {
            return natural_compare(texts[left], texts[right]) < 0;
        });
        std::vector<std::uint32_t> rank(texts.size());
        for (std::size_t index = 1; index < order.size(); ++index) {
            const bool same = natural_compare(texts[order[index - 1]], texts[order[index]]) == 0;
            rank[order[index]] = rank[order[index - 1]] + (same ? 0u : 1u);
        }
        for (auto &value : ranks_)
            value = rank[value];
    }

    auto operator[](std::size_t index) const -> std::uint32_t { return ranks_[index]; }

  private:
    std::vector<std::uint32_t> ranks_;
};

auto text_ranks(const Tree &tree, const std::vector<NodeId> &ids, SortKey key)
    -> std::optional<TextRanks> {
    if (key == SortKey::Owner)
        return TextRanks(ids, [&](NodeId id) { return tree.owner_name(id).value_or(""); });
    if (key == SortKey::Ext)
        return TextRanks(ids, [&](NodeId id) { return tree.ext(id).value_or(""); });
    return std::nullopt;
}

auto number(const Tree &tree, NodeId id, SortKey key) -> std::uint64_t {
    const auto &node = tree.node(id);
    switch (key) {
    case SortKey::Size:
        return node.size;
    case SortKey::PctParent:
        return node.parent != kNone && tree.node(node.parent).size != 0 ? node.size : 0;
    case SortKey::Alloc:
        return node.alloc;
    case SortKey::Files:
        return tree.counts(id).files;
    case SortKey::Dirs:
        return tree.counts(id).dirs;
    case SortKey::Mtime:
        return node.mtime;
    case SortKey::Name:
    case SortKey::Owner:
    case SortKey::Ext:
        return 0;
    }
    throw std::invalid_argument("unknown sort key");
}

/// Create and sort the records, using the shared workers for very large folders.
template <class Record, class Less>
void sort_records(std::vector<SortRecord> &records, const Record &record, const Less &less) {
    constexpr std::size_t minimum_part = 32'768;
    const auto wanted = records.size() / minimum_part;
    // A power of two lets every merge round combine equal neighbours.
    const auto parts = wanted < 2 ? std::size_t{1}
                                  : std::bit_floor(std::min(wanted, ThreadPool::analysis().size()));
    const auto bound = [&](std::size_t part) {
        return static_cast<std::ptrdiff_t>(records.size() * part / parts);
    };
    const auto each = [](std::size_t count, const auto &work) {
        if (count == 1) {
            work(std::size_t{0});
            return;
        }
        std::atomic<std::size_t> next{0};
        ThreadPool::analysis().run(count, [&] { work(next.fetch_add(1)); });
    };
    each(parts, [&](std::size_t part) {
        const auto begin = bound(part), end = bound(part + 1);
        for (auto index = begin; index < end; ++index)
            records[static_cast<std::size_t>(index)] = record(static_cast<std::size_t>(index));
        std::sort(records.begin() + begin, records.begin() + end, less);
    });
    for (std::size_t width = 1; width < parts; width *= 2)
        each(parts / (2 * width), [&](std::size_t pair) {
            const auto first = 2 * width * pair;
            std::inplace_merge(records.begin() + bound(first),
                               records.begin() + bound(first + width),
                               records.begin() + bound(first + 2 * width), less);
        });
}

} // namespace

void sort_children(const Tree &tree, std::vector<NodeId> &ids, const ViewOptions &options) {
    const auto ranks = text_ranks(tree, ids, options.sort);
    const auto record = [&](std::size_t index) {
        const auto id = ids[index];
        const std::uint64_t primary = ranks ? (*ranks)[index] : number(tree, id, options.sort);
        return SortRecord{options.descending ? ~primary : primary, name_prefix(tree.name_bytes(id)),
                          id, options.dirs_first && (tree.node(id).flags & kDir) == 0};
    };
    // Names break ties in ascending order unless they are the selected column.
    const bool reverse_names = options.descending && options.sort == SortKey::Name;
    const auto less = [&](const SortRecord &left, const SortRecord &right) {
        if (left.after_dirs != right.after_dirs)
            return right.after_dirs;
        if (left.primary != right.primary)
            return left.primary < right.primary;
        if (left.name != right.name)
            return reverse_names ? right.name < left.name : left.name < right.name;
        const int name = natural_compare(tree.name_bytes(left.id), tree.name_bytes(right.id));
        if (name != 0)
            return reverse_names ? name > 0 : name < 0;
        return left.id < right.id;
    };
    // Check for sorted siblings first, without storing a record for each one.
    std::size_t next = 1;
    if (!ids.empty())
        for (auto previous = record(0); next < ids.size(); ++next) {
            const auto current = record(next);
            if (less(current, previous))
                break;
            previous = current;
        }
    if (next >= ids.size())
        return;
    std::vector<SortRecord> records(ids.size());
    sort_records(records, record, less);
    std::transform(records.begin(), records.end(), ids.begin(),
                   [](const SortRecord &value) { return value.id; });
}

} // namespace dafree::detail
