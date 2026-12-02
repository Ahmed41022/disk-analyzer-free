#include "dafree/analysis.hpp"

#include <doctest/doctest.h>

#include <array>

namespace {

using dafree::NodeId;
using dafree::TreeBuilder;

constexpr NodeId root = 1;
constexpr NodeId outer = 2;
constexpr NodeId blocked = 3;
constexpr NodeId zero_file = 4;
constexpr NodeId alias = 6;
constexpr NodeId metadata_only = 7;
constexpr NodeId inner = 8;

auto sample() -> dafree::Tree {
    TreeBuilder builder({"/scan"});
    const std::array<TreeBuilder::NewNode, 6> children{{
        {"outer", dafree::kDir, 0, 0, 0, 0, 0, {}},
        {"blocked", dafree::kDir, 0, 0, 0, 0, 0, {}},
        {"zero.txt", 0, 0, 0, 0, 0, 0, {}},
        {"data.txt", 0, 5, 8, 0, 0, 0, {}},
        {"alias", dafree::kDir | dafree::kSymlink, 0, 0, 0, 0, 0, {}},
        {"metadata", dafree::kDir, 0, 0, 0, 0, 0, {}},
    }};
    builder.add_children(root, children);
    const TreeBuilder::NewNode nested{"inner", dafree::kDir, 0, 0, 0, 0, 0, {}};
    const TreeBuilder::NewNode uncertain{"partial", dafree::kDir | dafree::kPartial, 0, 0, 0, 0, 0,
                                         {}};
    const TreeBuilder::NewNode aliased{"zero.txt", 0, 0, 0, 0, 0, 0, {}};
    const TreeBuilder::NewNode ignored{".DS_Store", 0, 100, 512, 0, 0, 0, {}};
    builder.add_children(outer, std::span(&nested, 1));
    builder.add_children(blocked, std::span(&uncertain, 1));
    builder.add_children(alias, std::span(&aliased, 1));
    builder.add_children(metadata_only, std::span(&ignored, 1));
    return std::move(builder).finish({});
}

} // namespace

TEST_CASE("topmost_only") {
    const auto tree = sample();
    const auto result = dafree::find_empty(tree, dafree::kRoot, {});
    CHECK(result.dirs == std::vector<NodeId>{outer, metadata_only});
    CHECK(dafree::find_empty(tree, inner, {}).dirs == std::vector<NodeId>{inner});
}

TEST_CASE("all_levels") {
    const auto tree = sample();
    dafree::EmptyOptions options;
    options.all_levels = true;
    CHECK(dafree::find_empty(tree, root, options).dirs ==
          std::vector<NodeId>{outer, metadata_only, inner});
    TreeBuilder empty_root_builder({"/empty"});
    const auto empty_root = std::move(empty_root_builder).finish({});
    CHECK(dafree::find_empty(empty_root, dafree::kRoot, options).dirs.empty());
}

TEST_CASE("partial_dir_not_empty") {
    const auto tree = sample();
    CHECK(dafree::find_empty(tree, blocked, {}).dirs.empty());
    CHECK(dafree::find_empty(tree, alias, {}).dirs.empty());
    CHECK(dafree::find_empty(tree, alias, {}).zero_files.empty());
    CHECK_THROWS_AS(dafree::find_empty(tree, dafree::kNone, {}), std::out_of_range);

    for (const auto flag :
         {dafree::kAccessDenied, dafree::kPartial, dafree::kExcluded, dafree::kSymlink,
          dafree::kReparse, dafree::kMountPoint, dafree::kError}) {
        CAPTURE(flag);
        TreeBuilder builder({"/scan"});
        const TreeBuilder::NewNode parent{"parent", dafree::kDir, 0, 0, 0, 0, 0, {}};
        builder.add_children(root, std::span(&parent, 1));
        const TreeBuilder::NewNode child{
            "uncertain", static_cast<std::uint16_t>(dafree::kDir | flag), 0, 0, 0, 0, 0, {}};
        builder.add_children(outer, std::span(&child, 1));
        const auto flagged_tree = std::move(builder).finish({});
        CHECK(dafree::find_empty(flagged_tree, outer, {}).dirs.empty());
    }
}

TEST_CASE("ds_store_only_is_empty") {
    const auto tree = sample();
    CHECK(dafree::find_empty(tree, metadata_only, {}).dirs == std::vector<NodeId>{metadata_only});
    dafree::EmptyOptions options;
    options.ignore_names.clear();
    CHECK(dafree::find_empty(tree, metadata_only, options).dirs.empty());
}

TEST_CASE("zero_byte_files_listed") {
    const auto tree = sample();
    const auto result = dafree::find_empty(tree, root, {});
    CHECK(result.zero_files == std::vector<NodeId>{zero_file});
    CHECK(dafree::find_empty(tree, zero_file, {}).zero_files == std::vector<NodeId>{zero_file});
    dafree::EmptyOptions options;
    options.zero_files = false;
    CHECK(dafree::find_empty(tree, root, options).zero_files.empty());
    options.zero_files = true;
    options.dirs = false;
    CHECK(dafree::find_empty(tree, root, options).dirs.empty());
}
