#pragma once

#include "dafree/model.hpp"

#include <atomic>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace dafree {

enum class SortKey : std::uint8_t;
struct FilterSpec;

/// Cooperative cancellation shared with a caller running native analysis off-thread.
class CancelToken {
  public:
    /// Signal that the active operation should stop.
    void cancel() noexcept { cancelled_.store(true, std::memory_order_relaxed); }
    /// Inspect the cancellation flag without acquiring a lock.
    [[nodiscard]] auto cancelled() const noexcept -> bool {
        return cancelled_.load(std::memory_order_relaxed);
    }

  private:
    std::atomic<bool> cancelled_{false};
};

/// Ranked node IDs and the total number of matches, regardless of the requested limit.
struct FindResult {
    std::vector<NodeId> matches;
    std::size_t total = 0;
    bool truncated = false;
};

/// Match the real scope and its descendants using metadata already in the tree.
/// Order matches by descending logical size, then by ascending node ID.
auto find(const Tree &, NodeId scope, const FilterSpec &, std::optional<std::size_t> limit,
          const CancelToken &) -> FindResult;

/// Search a live handle, lazily resolving owners for possible matches through its backend.
auto find(TreeHandle &, FsBackend *, NodeId scope, const FilterSpec &,
          std::optional<std::size_t> limit, const CancelToken &) -> FindResult;

/// Select directory and file reports, with exact names to ignore in both.
struct EmptyOptions {
    bool dirs = true;
    bool zero_files = true;
    bool all_levels = false;
    std::vector<std::string> ignore_names = {".DS_Store", "Thumbs.db", "desktop.ini"};
};

/// Matching directories and zero-byte files in stable node-ID order.
struct EmptyResult {
    std::vector<NodeId> dirs;
    std::vector<NodeId> zero_files;
};

/// Inspect scan metadata only. Never report a scan root or descend through links or mounts.
auto find_empty(const Tree &, NodeId scope, const EmptyOptions &) -> EmptyResult;

/// Timestamp selected by filters and age analysis.
// Preserve the established public/native enum representation.
// NOLINTNEXTLINE(performance-enum-size)
enum class TimeField { Modified, Created, Accessed };

/// Stable extension category IDs shared by analysis and view rows.
enum class ExtCategory : std::uint8_t {
    Image,
    Video,
    Audio,
    Archive,
    Document,
    Code,
    Executable,
    DiskImage,
    System,
    Other
};

/// Candidate kind for a largest-items report.
// Preserve the established public/native enum representation.
// NOLINTNEXTLINE(performance-enum-size)
enum class TopKind { Files, Dirs };

/// Rank at most n matching nodes within scope, with stable ties.
auto top_n(const Tree &, NodeId scope, TopKind, std::size_t n, SortKey by, bool leaf_only = false)
    -> std::vector<NodeId>;

/// Counts and byte totals for an extension, or the empty extension group.
struct ExtStat {
    std::string ext;
    std::uint64_t files = 0, size = 0, alloc = 0;
    ExtCategory category = ExtCategory::Other;
};

/// Classify a normalized extension without a leading dot.
auto classify_extension(std::string_view ext) noexcept -> ExtCategory;

/// Return file totals grouped by extension, ordered by descending logical size.
auto ext_breakdown(const Tree &, NodeId scope) -> std::vector<ExtStat>;

/// Byte/count field used to rank direct-child chart slices.
enum class ChildChartField : std::uint8_t { Size, Alloc, Files };

/// One ranked direct-child slice; node kNone marks the aggregated remainder.
struct ChildChartRow {
    NodeId node = kNone;
    std::uint64_t value = 0;
    bool other = false;
};

/// Return at most top direct children and one saturated uint64 remainder row.
/// Excluded entries and hard-link duplicates are omitted; equal values use stable name/ID order.
auto child_chart_data(const Tree &, NodeId scope, ChildChartField, std::size_t top)
    -> std::vector<ChildChartRow>;

/// Age interval with an exclusive upper bound, or an unbounded final interval.
struct AgeBucket {
    std::string label;
    std::optional<std::uint64_t> max_age_secs;
};

/// Counts and byte totals for an age interval.
struct AgeStat {
    std::size_t bucket = 0;
    std::uint64_t files = 0, size = 0, alloc = 0;
};

/// Partition files by timestamp, appending a bucket for missing values.
auto age_histogram(const Tree &, NodeId scope, TimeField, std::span<const AgeBucket>,
                   std::uint32_t now) -> std::vector<AgeStat>;

} // namespace dafree
