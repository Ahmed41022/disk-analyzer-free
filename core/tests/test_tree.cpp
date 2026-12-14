#include <ostream>

#include "dafree/model.hpp"

#include <doctest/doctest.h>

#include <array>
#include <cstdint>
#include <random>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

std::uint16_t flags(dafree::NodeFlags flag) { return static_cast<std::uint16_t>(flag); }

std::string joined(std::string_view base, std::string_view name) {
#ifdef _WIN32
    constexpr char separator = '\\';
#else
    constexpr char separator = '/';
#endif
    std::string path(base);
    if (!path.empty() && path.back() != '/' && path.back() != '\\') {
        path.push_back(separator);
    }
    path.append(name);
    return path;
}

} // namespace

TEST_CASE("children_contiguous") {
    dafree::TreeBuilder builder({"/first", "/second"});

    const auto [root_first, root_last] = builder.add_children(
        1, std::array{
               dafree::TreeBuilder::NewNode{"a", flags(dafree::kDir), 0, 0, 0, 0, 0, std::nullopt},
               dafree::TreeBuilder::NewNode{"b", 0, 1, 1, 0, 0, 0, std::nullopt}});
    const auto [nested_first, nested_last] = builder.add_children(
        2, std::array{dafree::TreeBuilder::NewNode{"c", 0, 2, 2, 0, 0, 0, std::nullopt},
                      dafree::TreeBuilder::NewNode{"d", 0, 3, 3, 0, 0, 0, std::nullopt}});
    const auto tree = std::move(builder).finish({});

    CHECK(tree.roots().size() == 2);
    CHECK(tree.roots()[0] == 1);
    CHECK(tree.roots()[1] == 2);
    CHECK((tree.children(dafree::kRoot) == std::pair<dafree::NodeId, dafree::NodeId>{1, 3}));
    CHECK((tree.children(1) == std::pair<dafree::NodeId, dafree::NodeId>{root_first, root_last}));
    CHECK(
        (tree.children(2) == std::pair<dafree::NodeId, dafree::NodeId>{nested_first, nested_last}));
    CHECK(root_first == 3);
    CHECK(root_last == 5);
    CHECK(nested_first == 5);
    CHECK(nested_last == 7);
    CHECK(tree.node(3).parent == 1);
    CHECK(tree.node(4).parent == 1);
    CHECK(tree.node(5).parent == 2);
    CHECK(tree.node(6).parent == 2);
}

TEST_CASE("tree_accessors_and_invalid_ids") {
    dafree::TreeBuilder builder({"/root"});
    builder.add_children(
        1, std::array{dafree::TreeBuilder::NewNode{"file.TXT", 0, 8, 16, 0, 0, 0, std::nullopt}});
    auto tree = std::move(builder).finish({});
    CHECK(tree.name_bytes(0).empty());
    CHECK(tree.path_bytes(0).empty());
    CHECK_FALSE(tree.parent(0).has_value());
    CHECK_FALSE(tree.owner_name(2).has_value());
    CHECK_FALSE(tree.ext(1).has_value());
    REQUIRE(tree.ext(2).has_value());
    CHECK(*tree.ext(2) == "txt");
    CHECK(tree.depth(0) == 0);
    CHECK(tree.depth(1) == 0);
    CHECK(tree.depth(2) == 1);
    CHECK(tree.parent(2) == 1);
    const auto memory = tree.memory_usage();
    CHECK(memory.nodes == tree.size() * sizeof(dafree::Node));
    CHECK(memory.counts == tree.size() * sizeof(dafree::Counts));
    CHECK(memory.names > 0);
    CHECK(memory.interners > 0);
    CHECK_THROWS_AS(static_cast<void>(tree.node(tree.size())), std::out_of_range);
    CHECK_THROWS_AS(static_cast<void>(tree.counts(tree.size())), std::out_of_range);
    CHECK_THROWS_AS(static_cast<void>(tree.children(tree.size())), std::out_of_range);
    CHECK_THROWS_AS(static_cast<void>(tree.parent(tree.size())), std::out_of_range);
    CHECK_THROWS_AS(static_cast<void>(tree.depth(tree.size())), std::out_of_range);
    CHECK_THROWS_AS(dafree::TreeHandle(nullptr), std::invalid_argument);
}

TEST_CASE("parent_less_than_child_random_builds") {
    std::mt19937 random{0xDAF123u};
    for (std::uint32_t build = 0; build < 1000; ++build) {
        dafree::TreeBuilder builder({"/root" + std::to_string(build)});
        std::vector<dafree::NodeId> directories{1};
        std::uint32_t serial = 0;
        while (!directories.empty()) {
            const auto parent = directories.back();
            directories.pop_back();
            const auto count = static_cast<std::uint32_t>(random() % 4);
            std::vector<std::string> names;
            names.reserve(count);
            for (std::uint32_t index = 0; index < count; ++index) {
                names.push_back("entry-" + std::to_string(serial++));
            }
            std::vector<dafree::TreeBuilder::NewNode> entries;
            std::vector<bool> child_is_directory;
            entries.reserve(count);
            child_is_directory.reserve(count);
            for (std::uint32_t index = 0; index < count; ++index) {
                const bool is_directory = (random() & 1u) != 0 && serial < 25;
                entries.push_back({names[index],
                                   is_directory ? flags(dafree::kDir) : std::uint16_t{0}, 0, 0, 0,
                                   0, 0, std::nullopt});
                child_is_directory.push_back(is_directory);
            }
            const auto [first, last] = builder.add_children(parent, entries);
            for (auto child = first; child < last; ++child) {
                if (child_is_directory[child - first]) {
                    directories.push_back(child);
                }
            }
        }
        const auto tree = std::move(builder).finish({});
        for (dafree::NodeId parent = 0; parent < tree.size(); ++parent) {
            const auto [first, last] = tree.children(parent);
            if (tree.node(parent).child_count == 0) {
                REQUIRE(first == dafree::kNone);
                REQUIRE(last == dafree::kNone);
            } else {
                REQUIRE(last - first == tree.node(parent).child_count);
                for (auto child = first; child < last; ++child) {
                    REQUIRE(tree.node(child).parent == parent);
                }
            }
        }
        for (dafree::NodeId id = 1; id < tree.size(); ++id) {
            REQUIRE(tree.node(id).parent < id);
            const auto [first, last] = tree.children(tree.node(id).parent);
            REQUIRE(id >= first);
            REQUIRE(id < last);
        }
    }
}

TEST_CASE("path_reconstruction") {
    dafree::TreeBuilder builder({"/scan-root/"});
    const auto [directory, after_directory] =
        builder.add_children(1, std::array{dafree::TreeBuilder::NewNode{
                                    "Folder", flags(dafree::kDir), 0, 0, 0, 0, 0, std::nullopt}});
    REQUIRE(after_directory == directory + 1);
    builder.add_children(directory, std::array{dafree::TreeBuilder::NewNode{"file.txt", 0, 0, 0, 0,
                                                                            0, 0, std::nullopt}});
    const auto tree = std::move(builder).finish({});
    CHECK(tree.path_bytes(1) == "/scan-root/");
    CHECK(tree.path_bytes(directory) == joined("/scan-root/", "Folder"));
    CHECK(tree.path_bytes(directory + 1) == joined(joined("/scan-root/", "Folder"), "file.txt"));
    CHECK(tree.depth(1) == 0);
    CHECK(tree.depth(directory) == 1);
    CHECK(tree.depth(directory + 1) == 2);
}

TEST_CASE("find_path_case_rules") {
    dafree::TreeBuilder builder({"/Test/Éclair"});
    const auto [directory, last] =
        builder.add_children(1, std::array{dafree::TreeBuilder::NewNode{
                                    "Folder", flags(dafree::kDir), 0, 0, 0, 0, 0, std::nullopt}});
    REQUIRE(last == directory + 1);
    builder.add_children(directory, std::array{dafree::TreeBuilder::NewNode{
                                        "Straße.txt", 0, 0, 0, 0, 0, 0, std::nullopt}});
    const auto tree = std::move(builder).finish({});
    const auto expected = directory + 1;

#if defined(_WIN32) || defined(__APPLE__)
    CHECK(tree.find_path("\\test\\éclair\\fOLDER\\sTRAße.TXT") == expected);
#else
    CHECK(tree.find_path("/Test/Éclair/Folder/Straße.txt") == expected);
    CHECK_FALSE(tree.find_path("/test/Éclair/Folder/Straße.txt"));
#endif
    CHECK(tree.find_path("\\Test\\Éclair\\Folder\\Straße.txt") == expected);
    CHECK_FALSE(tree.find_path("/Test/Éclair/Folder/missing.txt"));
}

TEST_CASE("replace_subtree_preserves_invariants") {
    std::mt19937 random{0xA81C54u};
    for (std::uint32_t iteration = 0; iteration < 100; ++iteration) {
        const auto scan_root = "/scan-" + std::to_string(iteration);
        const auto selected_path = joined(scan_root, "refresh");
        dafree::TreeBuilder old_builder({scan_root, "/untouched"});
        const auto [root_children, root_end] = old_builder.add_children(
            1, std::array{dafree::TreeBuilder::NewNode{"refresh", flags(dafree::kDir), 0, 0, 11, 12,
                                                       13, std::nullopt},
                          dafree::TreeBuilder::NewNode{"outside.txt", 0, 10, 21, 22, 23, 24,
                                                       std::nullopt}});
        REQUIRE(root_end == root_children + 2);
        const auto target = root_children;
        const auto outside = root_children + 1;
        const auto [old_children, old_end] = old_builder.add_children(
            target,
            std::array{
                dafree::TreeBuilder::NewNode{"shared.TXT", 0, 1, 2, 31, 32, 33, std::nullopt},
                dafree::TreeBuilder::NewNode{"gone.bin", 0, 2, 3, 41, 42, 43, std::nullopt},
                dafree::TreeBuilder::NewNode{"nested", flags(dafree::kDir), 0, 0, 51, 52, 53,
                                             std::nullopt}});
        REQUIRE(old_end == old_children + 3);
        const auto old_shared = old_children;
        const auto old_gone = old_children + 1;
        const auto old_nested = old_children + 2;
        const auto [old_nested_first, old_nested_last] = old_builder.add_children(
            old_nested, std::array{dafree::TreeBuilder::NewNode{"child.dat", 0, 3, 4, 61, 62, 63,
                                                                std::nullopt}});
        REQUIRE(old_nested_last == old_nested_first + 1);
        auto old_tree = std::move(old_builder).finish({});
        old_tree.set_owner(outside, dafree::OwnerKey::remote("outside-identity"), "Out owner");

        dafree::TreeBuilder fresh_builder({selected_path});
        const dafree::NodeId fresh_root = 1;
        const auto shared_size = static_cast<std::uint64_t>(random() % 100 + 1);
        std::vector<std::string> extra_names;
        const auto extra_count = static_cast<std::uint32_t>(random() % 5);
        extra_names.reserve(extra_count);
        std::vector<dafree::TreeBuilder::NewNode> entries{
            {"shared.TXT", flags(dafree::kHidden), shared_size, 7, 111, 112, 113, std::nullopt},
            {"new.bin", 0, 4, 5, 121, 122, 123, std::nullopt},
            {"nested", flags(dafree::kDir), 0, 0, 131, 132, 133, std::nullopt},
            {"hardlink.dat", flags(dafree::kHardlinkDup), 99, 99, 141, 142, 143, std::nullopt}};
        std::uint64_t extra_size = 0;
        for (std::uint32_t extra = 0; extra < extra_count; ++extra) {
            extra_names.push_back("extra-" + std::to_string(extra) + ".log");
            const auto bytes = static_cast<std::uint64_t>(random() % 20 + 1);
            extra_size += bytes;
            entries.push_back({extra_names.back(), 0, bytes, bytes, 161, 162, 163, std::nullopt});
        }
        const auto fresh_children = fresh_builder.add_children(fresh_root, entries).first;
        const auto fresh_nested = fresh_children + 2;
        const auto fresh_nested_child =
            fresh_builder
                .add_children(fresh_nested, std::array{dafree::TreeBuilder::NewNode{
                                                "child.dat", 0, 5, 6, 151, 152, 153, std::nullopt}})
                .first;
        auto fresh_tree = std::move(fresh_builder).finish({});
        fresh_tree.set_owner(fresh_children, dafree::OwnerKey::remote("fresh-identity"),
                             "Fresh owner");

        const std::array restore{dafree::kRoot, dafree::NodeId{1}, old_tree.roots()[1],
                                 target,        old_shared,        old_gone,
                                 old_nested,    old_nested_first,  outside};
        auto result = old_tree.replace_subtree(target, fresh_tree, fresh_root, restore);
        const auto &rebuilt = result.tree;
        std::unordered_map<dafree::NodeId, dafree::NodeId> remapped;
        for (const auto &[before, after] : result.restored_ids) {
            remapped.emplace(before, after);
        }

        CHECK(old_tree.node(old_shared).size == 1);
        CHECK(old_tree.find_path(joined(selected_path, "gone.bin")) == old_gone);
        CHECK(rebuilt.path_bytes(remapped.at(dafree::kRoot)).empty());
        CHECK(rebuilt.path_bytes(remapped.at(old_tree.roots()[1])) == "/untouched");
        CHECK(rebuilt.path_bytes(remapped.at(target)) == selected_path);
        CHECK(rebuilt.path_bytes(remapped.at(old_shared)) == joined(selected_path, "shared.TXT"));
        CHECK_FALSE(remapped.contains(old_gone));
        CHECK(rebuilt.path_bytes(remapped.at(old_nested_first)) ==
              joined(joined(selected_path, "nested"), "child.dat"));
        CHECK(rebuilt.path_bytes(remapped.at(outside)) == joined(scan_root, "outside.txt"));
        CHECK(rebuilt.node(remapped.at(old_shared)).size == shared_size);
        CHECK((rebuilt.node(remapped.at(old_shared)).flags & dafree::kHidden) != 0);
        CHECK(rebuilt.node(remapped.at(old_shared)).mtime == 111);
        CHECK(rebuilt.ext(remapped.at(old_shared)) == "txt");
        CHECK(rebuilt.owner_name(remapped.at(old_shared)) == "Fresh owner");
        CHECK(rebuilt.owner_name(remapped.at(outside)) == "Out owner");
        CHECK(rebuilt.node(remapped.at(old_nested)).mtime == 131);
        CHECK(rebuilt.node(remapped.at(target)).size == shared_size + 9 + extra_size);
        CHECK(rebuilt.counts(remapped.at(target)).files == 4 + extra_count);
        CHECK(rebuilt.counts(remapped.at(target)).dirs == 1);
        CHECK(rebuilt.node(remapped.at(dafree::NodeId{1})).size == shared_size + 19 + extra_size);
        CHECK(rebuilt.roots().size() == 2);

        for (dafree::NodeId id = 0; id < rebuilt.size(); ++id) {
            const auto [first, last] = rebuilt.children(id);
            const auto &parent = rebuilt.node(id);
            if (parent.child_count == 0) {
                CHECK(first == dafree::kNone);
                CHECK(last == dafree::kNone);
                continue;
            }
            CHECK(last - first == parent.child_count);
            for (auto child = first; child < last; ++child) {
                CHECK(rebuilt.node(child).parent == id);
                CHECK(child > id);
            }
        }
        const auto refreshed_nested_child =
            rebuilt.find_path(joined(joined(selected_path, "nested"), "child.dat"));
        REQUIRE(refreshed_nested_child.has_value());
        CHECK(rebuilt.node(*refreshed_nested_child).parent == remapped.at(old_nested));
        CHECK(fresh_tree.path_bytes(fresh_nested_child) ==
              joined(joined(selected_path, "nested"), "child.dat"));
    }

    dafree::TreeBuilder old_builder({"/selected"});
    const auto file =
        old_builder
            .add_children(
                1, std::array{dafree::TreeBuilder::NewNode{"file", 0, 1, 1, 0, 0, 0, std::nullopt}})
            .first;
    const auto old_tree = std::move(old_builder).finish({});
    dafree::TreeBuilder fresh_builder({"/different"});
    const dafree::NodeId fresh_root = 1;
    const auto fresh_tree = std::move(fresh_builder).finish({});
    CHECK_THROWS_AS(
        static_cast<void>(old_tree.replace_subtree(dafree::kRoot, fresh_tree, fresh_root)),
        std::out_of_range);
    CHECK_THROWS_AS(static_cast<void>(old_tree.replace_subtree(file, fresh_tree, fresh_root)),
                    std::invalid_argument);
    CHECK_THROWS_AS(static_cast<void>(old_tree.replace_subtree(1, fresh_tree, fresh_root)),
                    std::invalid_argument);

    dafree::TreeBuilder incomplete_builder({"/selected"});
    incomplete_builder.mark(1, flags(dafree::kPartial));
    const auto incomplete = std::move(incomplete_builder).finish({});
    dafree::TreeBuilder complete_builder({"/selected"});
    const auto complete = std::move(complete_builder).finish({});
    CHECK_THROWS_AS(static_cast<void>(complete.replace_subtree(1, incomplete, 1)),
                    std::invalid_argument);
}

TEST_CASE("add_children_twice_throws") {
    dafree::TreeBuilder builder({"/root"});
    CHECK_THROWS_AS(builder.add_children(dafree::kRoot, {}), dafree::AlreadyPopulated);

    const auto [directory, last] = builder.add_children(
        1, std::array{dafree::TreeBuilder::NewNode{"directory", flags(dafree::kDir), 0, 0, 0, 0, 0,
                                                   std::nullopt}});
    REQUIRE(last == directory + 1);
    builder.add_children(directory, {});
    CHECK_THROWS_AS(builder.add_children(directory, {}), dafree::AlreadyPopulated);
}
