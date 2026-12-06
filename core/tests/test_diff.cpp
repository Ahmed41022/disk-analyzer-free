#include "dafree/diff.hpp"

#include <array>
#include <cstdint>
#include <doctest/doctest.h>
#include <limits>
#include <random>
#include <span>
#include <string>
#include <vector>

namespace {

using dafree::diff;
using dafree::DiffOptions;
using dafree::DiffStatus;
using dafree::DiffTree;
using dafree::kDir;
using dafree::kNone;
using dafree::kRoot;
using dafree::NodeId;
using dafree::Tree;
using dafree::TreeBuilder;

auto file(std::string_view name, std::uint64_t size, std::uint64_t alloc = 0)
    -> TreeBuilder::NewNode {
    return {name, 0, size, alloc, 0, 0, 0, std::nullopt};
}

auto directory(std::string_view name) -> TreeBuilder::NewNode {
    return {name, kDir, 0, 0, 0, 0, 0, std::nullopt};
}

auto flat(std::span<const TreeBuilder::NewNode> entries, std::string os = "Linux",
          std::string root = "/scan") -> Tree {
    TreeBuilder builder({std::move(root)});
    builder.add_children(1, entries);
    dafree::ScanMeta meta;
    meta.os = std::move(os);
    return std::move(builder).finish(std::move(meta));
}

auto one_file_in_dir(std::string_view name) -> Tree {
    TreeBuilder builder({"/scan"});
    const std::array dirs{directory("folder")};
    const auto [folder, end] = builder.add_children(1, dirs);
    REQUIRE(folder + 1 == end);
    const std::array entries{file(name, 8)};
    builder.add_children(folder, entries);
    return std::move(builder).finish({});
}

auto child_named(const DiffTree &tree, NodeId parent, std::string_view name) -> NodeId {
    const auto [first, end] = tree.children(parent);
    for (auto id = first; id != end; ++id)
        if (tree.name_bytes(id) == name)
            return id;
    return kNone;
}

auto random_tree(std::uint32_t seed) -> Tree {
    std::mt19937 random(seed);
    TreeBuilder builder({"/root-a", "/root-b"});
    const std::array dirs{directory("photos"), directory("music"), directory("build")};
    constexpr std::array<std::string_view, 7> filenames{"apple", "banana", "cherry", "date",
                                                        "fig",   "grape",  "kiwi"};
    for (NodeId root = 1; root <= 2; ++root) {
        const auto [first, end] = builder.add_children(root, dirs);
        for (auto parent = first; parent != end; ++parent) {
            std::vector<TreeBuilder::NewNode> entries;
            for (const auto name : filenames) {
                if (random() % 3u != 0) {
                    const auto bytes = random() % 1000u;
                    entries.push_back(file(name, bytes, bytes * 2u));
                }
            }
            builder.add_children(parent, entries);
        }
    }
    return std::move(builder).finish({});
}

} // namespace

TEST_CASE("identical_all_unchanged") {
    const std::array old_entries{file("alpha", 80, 128), file("beta", 30, 64)};
    const std::array now_entries{file("beta", 30, 64), file("alpha", 80, 128)};
    const auto old = flat(old_entries);
    const auto now = flat(now_entries);

    DiffOptions keep_all;
    keep_all.prune_unchanged = false;
    const auto complete = diff(old, now, keep_all);
    REQUIRE(complete.size() == old.size());
    for (NodeId id = 0; id < complete.size(); ++id) {
        const auto &row = complete.node(id);
        CHECK(row.status == DiffStatus::Unchanged);
        CHECK(row.delta == 0);
        CHECK(row.old == row.now);
    }
    CHECK(diff(old, now).size() == 1);
}

TEST_CASE("child_deltas_sum_to_parent") {
    DiffOptions keep_all;
    keep_all.prune_unchanged = false;
    for (std::uint32_t seed = 0; seed < 100; ++seed) {
        CAPTURE(seed);
        const auto result = diff(random_tree(seed), random_tree(seed + 1000u), keep_all);
        for (NodeId parent = 0; parent < result.size(); ++parent) {
            const auto &row = result.node(parent);
            if ((row.now.flags & kDir) == 0)
                continue;
            const auto [first, end] = result.children(parent);
            auto sum = std::int64_t{0};
            for (auto id = first; id != end; ++id) {
                CHECK(result.node(id).parent == parent);
                sum += result.node(id).delta;
            }
            CHECK(sum == row.delta);
        }
    }
}

TEST_CASE("added_removed_detected") {
    TreeBuilder old_builder({"/shared", "/retired"});
    TreeBuilder now_builder({"/station", "/shared"});
    const std::array old_entries{file("gone", 8, 16), file("bigger", 10, 16),
                                 file("smaller", 20, 32)};
    const std::array now_entries{file("smaller", 15, 16), file("bigger", 11, 16), file("new", 0)};
    const std::array one_entry{file("payload", 32, 64)};
    old_builder.add_children(1, old_entries);
    old_builder.add_children(2, one_entry);
    now_builder.add_children(1, one_entry);
    now_builder.add_children(2, now_entries);

    // Both source trees are gone when we inspect the comparison.
    const auto result = diff(std::move(old_builder).finish({}), std::move(now_builder).finish({}));
    const auto shared = child_named(result, kRoot, "/shared");
    const auto retired = child_named(result, kRoot, "/retired");
    const auto station = child_named(result, kRoot, "/station");
    REQUIRE(shared != kNone);
    REQUIRE(retired != kNone);
    REQUIRE(station != kNone);
    const auto &removed = result.node(retired);
    const auto &added = result.node(station);
    CHECK(removed.status == DiffStatus::Removed);
    CHECK(removed.delta == -32);
    CHECK(removed.old.files == 1);
    CHECK(removed.old.alloc == 64);
    CHECK_FALSE(removed.now.present);
    CHECK(removed.child_count == 0);
    CHECK(added.status == DiffStatus::Added);
    CHECK(added.delta == 32);
    CHECK_FALSE(added.old.present);
    CHECK(added.now.files == 1);
    CHECK(added.child_count == 0);
    CHECK_FALSE(added.delta_percent().has_value());

    const auto gone = child_named(result, shared, "gone");
    const auto bigger = child_named(result, shared, "bigger");
    const auto smaller = child_named(result, shared, "smaller");
    const auto new_file = child_named(result, shared, "new");
    REQUIRE(gone != kNone);
    REQUIRE(bigger != kNone);
    REQUIRE(smaller != kNone);
    REQUIRE(new_file != kNone);
    CHECK(result.node(gone).status == DiffStatus::Removed);
    CHECK(result.node(bigger).status == DiffStatus::Grown);
    CHECK(result.node(smaller).status == DiffStatus::Shrunk);
    CHECK(result.node(new_file).status == DiffStatus::Added);
    CHECK(result.node(new_file).delta == 0);
    REQUIRE(result.node(bigger).delta_percent().has_value());
    CHECK(*result.node(bigger).delta_percent() == doctest::Approx(10.0));
}

TEST_CASE("case_insensitive_for_windows_meta") {
    const std::array old_entries{file("\xc3\x84"
                                      "lpha.bin",
                                      8),
                                 file("Beta.txt", 10)};
    const std::array now_entries{file("BETA.TXT", 12), file("\xc3\xa4"
                                                            "LPHA.BIN",
                                                            11)};

    for (const auto *os : {"Windows", "Darwin", "macOS"}) {
        CAPTURE(os);
        const auto result = diff(flat(old_entries, "Linux"), flat(now_entries, os));
        const auto root = child_named(result, kRoot, "/scan");
        REQUIRE(root != kNone);
        CHECK(result.node(root).child_count == 2);
        const auto beta = child_named(result, root, "BETA.TXT");
        REQUIRE(beta != kNone);
        CHECK(result.node(beta).status == DiffStatus::Grown);
        CHECK(result.node(beta).delta == 2);
        const auto alpha = child_named(result, root,
                                       "\xc3\xa4"
                                       "LPHA.BIN");
        REQUIRE(alpha != kNone);
        CHECK(result.node(alpha).delta == 3);
    }

    const auto case_sensitive = diff(flat(old_entries, "Windows"), flat(now_entries, "Linux"));
    CHECK(case_sensitive.node(child_named(case_sensitive, kRoot, "/scan")).child_count == 4);
    const auto roots = diff(flat(old_entries, "Windows", "/SCAN"), flat(now_entries, "Windows"));
    CHECK(roots.node(kRoot).child_count == 2);
}

TEST_CASE("diff_case_collision_preserves_exact_matches") {
    const std::array old_entries{file("A", 7), file("a", 19)};
    const std::array now_entries{file("a", 19)};
    const auto result = diff(flat(old_entries), flat(now_entries, "Windows"));
    const auto root = child_named(result, kRoot, "/scan");
    REQUIRE(root != kNone);
    REQUIRE(result.node(root).child_count == 1);
    const auto removed = child_named(result, root, "A");
    REQUIRE(removed != kNone);
    CHECK(result.node(removed).status == DiffStatus::Removed);
    CHECK(result.node(removed).delta == -7);
}

TEST_CASE("equal_size_ancestors_keep_renamed_descendants") {
    const auto old = one_file_in_dir("before");
    const auto now = one_file_in_dir("after");
    const auto result = diff(old, now);
    const auto root = child_named(result, kRoot, "/scan");
    REQUIRE(root != kNone);
    const auto folder = child_named(result, root, "folder");
    REQUIRE(folder != kNone);
    CHECK(result.node(root).status == DiffStatus::Unchanged);
    CHECK(result.node(folder).delta == 0);
    CHECK(result.node(folder).status == DiffStatus::Unchanged);
    const auto before = child_named(result, folder, "before");
    const auto after = child_named(result, folder, "after");
    REQUIRE(before != kNone);
    REQUIRE(after != kNone);
    CHECK(result.node(before).status == DiffStatus::Removed);
    CHECK(result.node(after).status == DiffStatus::Added);

    DiffOptions options;
    options.min_abs_delta = 8;
    CHECK(diff(old, now, options).size() == result.size());
    options.min_abs_delta = 9;
    CHECK(diff(old, now, options).size() == 1);
    options.min_abs_delta = 0;
    options.max_depth = std::uint16_t{1};
    CHECK(diff(old, now, options).size() == 1);
}

TEST_CASE("diff_retains_equal_size_allocation_and_type_changes") {
    TreeBuilder old_builder({"/scan"});
    const std::array old_entries{file("data", 8, 16), file("empty", 0)};
    const std::array now_entries{file("data", 8, 4), directory("empty")};
    old_builder.add_children(1, old_entries);

    const auto result = diff(std::move(old_builder).finish({}), flat(now_entries));
    const auto root = child_named(result, kRoot, "/scan");
    REQUIRE(root != kNone);
    const auto data = child_named(result, root, "data");
    const auto empty = child_named(result, root, "empty");
    REQUIRE(data != kNone);
    REQUIRE(empty != kNone);
    CHECK(result.node(data).status == DiffStatus::Unchanged);
    CHECK(result.node(data).old.alloc == 16);
    CHECK(result.node(data).now.alloc == 4);
    CHECK((result.node(empty).now.flags & kDir) != 0);
    CHECK((result.node(empty).old.flags & kDir) == 0);
    CHECK(result.node(root).old.files == 2);
    CHECK(result.node(root).now.files == 1);
}

TEST_CASE("diff_rejects_unrepresentable_signed_growth") {
    constexpr std::uint64_t bytes =
        static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max()) + 1u;
    const std::array entries{file("large", bytes)};
    const auto full = flat(entries);
    const auto empty = flat({});
    CHECK_THROWS_AS(static_cast<void>(diff(empty, full)), std::overflow_error);
    CHECK(diff(full, empty).node(kRoot).delta == std::numeric_limits<std::int64_t>::min());
}

TEST_CASE("diff_view_pages_sorts_and_preserves_filtered_ancestors") {
    TreeBuilder old_builder({"/scan"});
    TreeBuilder now_builder({"/scan"});
    const std::array dirs{directory("folder")};
    old_builder.add_children(1, dirs);
    now_builder.add_children(1, dirs);
    const std::array old_files{file("gone", 19)};
    old_builder.add_children(2, old_files);

    constexpr auto file_count = 601u;
    std::vector<std::string> names;
    std::vector<TreeBuilder::NewNode> files;
    names.reserve(file_count);
    files.reserve(file_count);
    for (std::uint32_t i = 0; i < file_count; ++i) {
        names.push_back("item" + std::to_string(i));
        files.push_back(file(names.back(), i));
    }
    now_builder.add_children(2, files);
    auto tree = std::make_shared<DiffTree>(
        diff(std::move(old_builder).finish({}), std::move(now_builder).finish({})));
    dafree::DiffView view(tree);
    REQUIRE(view.row_count() == 1);
    const auto root = view.rows(0, 1).front().id;
    CHECK(view.expand(root) == 1);
    REQUIRE(view.row_count() == 2);
    const auto folder = view.rows(1, 1).front().id;
    CHECK(view.expand(folder) == file_count + 1u);
    REQUIRE(view.row_count() == file_count + 3u);
    CHECK(view.rows(2, file_count).size() == 500);
    CHECK(view.rows(view.row_count() - 5, 20).size() == 5);
    CHECK(view.rows(view.row_count(), 1).empty());

    view.set_sort(dafree::DiffSortKey::Delta, true);
    CHECK(view.rows(2, 1).front().name == "item600");
    view.set_status_filter(DiffStatus::Removed);
    REQUIRE(view.row_count() == 3);
    const auto visible = view.rows(0, 20);
    CHECK(visible.at(0).name == "/scan");
    CHECK(visible.at(1).name == "folder");
    CHECK(visible.at(2).name == "gone");
    CHECK(visible.at(2).status == DiffStatus::Removed);
    CHECK(visible.at(2).depth == 2);
    CHECK(view.index_of(visible.at(2).id) == 2);
    CHECK(view.collapse(root) == 2);
    CHECK(view.row_count() == 1);
    CHECK(view.expand(root) == 2);
    view.set_status_filter(std::nullopt);
    CHECK(view.row_count() == file_count + 3u);
}
