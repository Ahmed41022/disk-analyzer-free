#include "../src/testing/mft_records.hpp"

#include <benchmark/benchmark.h>

namespace {

void BM_MftParse1M(benchmark::State &state) {
    constexpr std::uint64_t count = 1'000'000;
    for (auto _ : state) {
        (void)_;
        const auto tree =
            dafree::testing::mft::scan_volume(count, std::thread::hardware_concurrency());
        if (tree.size() != dafree::testing::mft::expected_nodes(count) ||
            tree.meta().issues.total != 0)
            state.SkipWithError("the synthetic volume must contain every record");
    }
}

BENCHMARK(BM_MftParse1M)->UseRealTime()->Unit(benchmark::kMillisecond);

} // namespace
