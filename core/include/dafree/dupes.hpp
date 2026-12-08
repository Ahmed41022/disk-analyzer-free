#pragma once

#include "dafree/model.hpp"
#include "dafree/view.hpp"

#include <array>
#include <chrono>
#include <memory>

namespace dafree {

/// Hash choices for partial and full content passes.
enum class HashAlgo : std::uint8_t { Blake3, Xxh3_128, Sha256 };
/// A fixed-size digest shared across the three supported algorithms.
inline constexpr std::size_t kContentHashSize = 32;
using ContentHash = std::array<std::uint8_t, kContentHashSize>;

/// Content and scope restrictions for an asynchronous duplicate scan.
struct DupOptions {
    static constexpr std::uint64_t default_min_size = 1'048'576;
    static constexpr std::uint32_t default_partial_bytes = 16'384;
    std::uint64_t min_size = default_min_size;
    std::optional<std::uint64_t> max_size;
    HashAlgo algo = HashAlgo::Blake3;
    std::uint32_t partial_bytes = default_partial_bytes;
    bool include_hidden = false, same_volume_only = false, verify_bytes = false;
    unsigned io_threads = 0;
    std::optional<FilterSpec> filter;
    /// Limit content I/O to these in-scope node IDs when supplied.
    std::optional<std::vector<NodeId>> candidates;
};

/// One content group of distinct files. XXH3 occupies the first 16 hash bytes.
struct DupGroup {
    std::uint64_t size = 0;
    ContentHash hash{};
    std::vector<NodeId> files;
};

/// Duplicate and hard-link groups plus the total amount of physical input read.
struct DupReport {
    std::vector<DupGroup> groups;
    std::vector<std::vector<NodeId>> hardlink_groups;
    std::uint64_t wasted_bytes = 0, files_hashed = 0, bytes_read = 0;
    std::vector<std::pair<NodeId, IssueKind>> skipped;
    bool cancelled = false;
};

/// Job phases reported while files are inspected, sampled, hashed, and optionally verified.
enum class DupStage : std::uint8_t { Collect, Sample, Hash, Verify, Done };

/// Non-blocking progress counters. Processed counts entries in the current phase.
struct DupProgress {
    DupStage stage = DupStage::Collect;
    std::uint64_t processed = 0, total = 0, files_hashed = 0, bytes_read = 0;
};

/// Read-only metadata. An all-zero file index indicates an unavailable hard-link identity.
struct ContentInfo {
    std::uint64_t size = 0, dev = 0, ino_lo = 0, ino_hi = 0;
    std::int64_t mtime = 0;
    std::uint32_t fraction = 0, links = 0;
};

/// One open regular file. A handle is used by one worker.
struct ContentFile {
    ContentFile() = default;
    virtual ~ContentFile() = default;
    ContentFile(const ContentFile &) = delete;
    auto operator=(const ContentFile &) -> ContentFile & = delete;
    ContentFile(ContentFile &&) = delete;
    auto operator=(ContentFile &&) -> ContentFile & = delete;
    /// Refresh metadata from this handle, rather than resolving its pathname again.
    [[nodiscard]] virtual auto info() const -> ContentInfo = 0;
    /// Read up to the requested bytes and return the number read.
    virtual auto read(std::uint64_t offset, std::span<std::byte> bytes) -> std::size_t = 0;
};

/// Read-only content access for local files and in-memory test fixtures.
/// Implementations must allow calls for different files from independent threads.
struct ContentReader {
    ContentReader() = default;
    virtual ~ContentReader() = default;
    ContentReader(const ContentReader &) = delete;
    auto operator=(const ContentReader &) -> ContentReader & = delete;
    ContentReader(ContentReader &&) = delete;
    auto operator=(ContentReader &&) -> ContentReader & = delete;
    /// Inspect regular-file metadata without opening file contents.
    virtual auto inspect(std::string_view path) -> ContentInfo = 0;
    /// Open a regular file without following a final link.
    virtual auto open(std::string_view path) -> std::unique_ptr<ContentFile> = 0;
};

/// Read regular files via the host's native path and metadata APIs.
class LocalReader final : public ContentReader {
  public:
    auto inspect(std::string_view path) -> ContentInfo override;
    auto open(std::string_view path) -> std::unique_ptr<ContentFile> override;
};

/// Move-only native duplicate search. Destruction requests cancellation and joins the job.
class DupJob {
  public:
    ~DupJob();
    DupJob(DupJob &&) noexcept;
    auto operator=(DupJob &&) noexcept -> DupJob &;
    DupJob(const DupJob &) = delete;
    auto operator=(const DupJob &) -> DupJob & = delete;
    /// Read the current phase and byte counts.
    [[nodiscard]] auto progress() const -> DupProgress;
    /// Wait for at most the supplied timeout. Return true if the job is complete.
    [[nodiscard]] auto wait(std::chrono::milliseconds timeout) -> bool;
    /// Wait for completion and consume the report once. Native errors are rethrown.
    auto take_result() -> DupReport;
    /// Request cancellation. A cancelled report does not expose incomplete groups.
    void cancel();

  private:
    struct State;
    explicit DupJob(std::unique_ptr<State> state);
    friend auto start_find_duplicates(std::shared_ptr<const Tree>, NodeId, DupOptions,
                                      std::shared_ptr<ContentReader>) -> DupJob;
    friend auto start_find_duplicates(std::shared_ptr<TreeHandle>, NodeId, DupOptions,
                                      std::shared_ptr<ContentReader>, std::shared_ptr<FsBackend>)
        -> DupJob;
    std::unique_ptr<State> state_;
};

/// Launch a scoped search over an immutable tree.
auto start_find_duplicates(std::shared_ptr<const Tree> tree, NodeId scope, DupOptions options,
                           std::shared_ptr<ContentReader> reader = {}) -> DupJob;

/// Launch a scoped search with optional lazy owner resolution through the scan backend.
auto start_find_duplicates(std::shared_ptr<TreeHandle> tree, NodeId scope, DupOptions options,
                           std::shared_ptr<ContentReader> reader = {},
                           std::shared_ptr<FsBackend> backend = {}) -> DupJob;

/// Hash a regular file's complete contents. Fail if it changes while being read.
auto hash_file(std::string_view path, HashAlgo algo) -> ContentHash;

} // namespace dafree
