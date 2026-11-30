#include "dafree/snapshot.hpp"

#include <benchmark/benchmark.h>

#include <filesystem>
#include <random>
#include <string>
#include <vector>

namespace {
void BM_SaveLoad1M(benchmark::State &state) {
    constexpr std::uint32_t count = 999'998; // Include the target and synthetic root.
    dafree::TreeBuilder builder({"/snapshot-bench"});
    std::vector<std::string> names;
    std::vector<dafree::TreeBuilder::NewNode> nodes;
    names.reserve(count);
    nodes.reserve(count);
    for (std::uint32_t index = 0; index < count; ++index) {
        names.push_back("entry-" + std::to_string(index) + ".bin");
        const auto size = (static_cast<std::uint64_t>(index) * 48'271u) % 100'003u;
        nodes.push_back({names.back(), 0, size, size, index, index, index, {}});
    }
    builder.add_children(1, nodes);
    auto tree = std::move(builder).finish({});
    nodes.clear();
    names.clear();
    std::random_device random;
    const auto directory =
        std::filesystem::temp_directory_path() /
        ("dafree-snapshot-bench-" + std::to_string(random()) + "-" + std::to_string(random()));
    if (!std::filesystem::create_directory(directory)) {
        state.SkipWithError("could not create benchmark-owned temporary directory");
        return;
    }
    const auto path = directory / "bench.dafsnap";
    const auto encoded_path = path.u8string();
    const std::string filename(reinterpret_cast<const char *>(encoded_path.data()),
                               encoded_path.size());
    dafree::save_snapshot(tree, filename);
    const bool load = state.range(0) != 0;
    for (auto _ : state) {
        (void)_;
        if (load) {
            const auto loaded = dafree::load_snapshot(filename);
            benchmark::DoNotOptimize(loaded.size());
        } else
            dafree::save_snapshot(tree, filename);
    }
    state.counters["file_bytes"] = static_cast<double>(std::filesystem::file_size(path));
    std::filesystem::remove(path);
    std::filesystem::remove(directory);
}
} // namespace
BENCHMARK(BM_SaveLoad1M)
    ->ArgName("load")
    ->Arg(0)
    ->Arg(1)
    ->UseRealTime()
    ->Unit(benchmark::kMillisecond);
