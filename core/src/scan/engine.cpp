#include "dafree/scan.hpp"
#include "fast_plan.hpp"
#include "glob.hpp"
#include "work_queue.hpp"

#include <algorithm>
#include <atomic>
#include <bit>
#include <condition_variable>
#include <deque>
#include <exception>
#include <limits>
#include <mutex>
#include <thread>
#include <tsl/robin_set.h>

namespace dafree {
namespace {

using Clock = std::chrono::steady_clock;
constexpr unsigned kNetworkThreads = 16;
constexpr std::size_t kSlowDirectoryLimit = 10;
constexpr unsigned kRotationalThreads = 2;
constexpr unsigned kMaximumParallelCpus = 16;
constexpr unsigned kThreadsPerCpu = 2;
constexpr float kIdentityLoadFactor = 0.9F;
constexpr std::size_t kLiveIssueQueueLimit = 100000;
constexpr auto kSlowAggregateThreshold = std::chrono::milliseconds(200);
constexpr auto kResultPollInterval = std::chrono::milliseconds(20);
constexpr std::string_view kExtendedUncPrefix = "//?/UNC/";
constexpr std::string_view kExtendedDrivePrefix = "//?/";
constexpr std::size_t kDrivePrefixLength = 3;
constexpr std::size_t kUncRootComponents = 2;

auto normalize_target(std::string_view input) -> std::string {
    if (input.empty() || input.find('\0') != std::string_view::npos)
        throw ScanError(ScanError::Code::InvalidTarget, "empty target or embedded NUL");
    std::string path(input);
    const bool windows = platform::windows_paths();
    if (windows) {
        std::replace(path.begin(), path.end(), '\\', '/');
        if (path.starts_with(kExtendedUncPrefix))
            path = "//" + path.substr(kExtendedUncPrefix.size());
        else if (path.starts_with(kExtendedDrivePrefix))
            path.erase(0, kExtendedDrivePrefix.size());
    }
    const bool drive = windows && path.size() >= kDrivePrefixLength &&
                       ((path[0] >= 'A' && path[0] <= 'Z') || (path[0] >= 'a' && path[0] <= 'z')) &&
                       path[1] == ':' && path[2] == '/';
    const bool unc = windows && path.starts_with("//");
    if (windows ? !(drive || unc) : !path.starts_with('/'))
        throw ScanError(ScanError::Code::InvalidTarget, "scan targets must be absolute");
    std::size_t offset = drive ? kDrivePrefixLength : (unc ? 2 : 1);
    std::string result = path.substr(0, offset);
    std::vector<std::string_view> components;
    while (offset < path.size()) {
        const auto end = path.find('/', offset);
        const auto stop = end == std::string::npos ? path.size() : end;
        const auto part = std::string_view(path).substr(offset, stop - offset);
        if (part == "..") {
            if (components.size() > (unc ? kUncRootComponents : 0u))
                components.pop_back();
        } else if (!part.empty() && part != ".")
            components.push_back(part);
        offset = stop + 1;
    }
    if (unc && components.size() < kUncRootComponents)
        throw ScanError(ScanError::Code::InvalidTarget, "UNC target requires a server and share");
    for (const auto part : components) {
        if (!result.ends_with('/'))
            result.push_back('/');
        result.append(part);
    }
    if (windows)
        std::replace(result.begin(), result.end(), '/', '\\');
    return result;
}

auto path_under(std::string_view path, std::string_view prefix) -> bool {
    std::size_t a = 0, b = 0;
    while (b < prefix.size()) {
        if (a == path.size())
            return false;
        auto left = detail::next_codepoint(path, a);
        auto right = detail::next_codepoint(prefix, b);
        if (platform::case_insensitive_paths()) {
            left = detail::fold_codepoint(left);
            right = detail::fold_codepoint(right);
        }
        if (left != right)
            return false;
    }
    const auto separator = platform::windows_paths() ? '\\' : '/';
    return a == path.size() || prefix.back() == separator || path[a] == separator;
}

auto is_directory(const RawEntry &entry) -> bool {
    return entry.kind == EntryKind::Dir || entry.kind == EntryKind::MountPoint ||
           entry.kind == EntryKind::Junction;
}

auto is_link(const RawEntry &entry) -> bool {
    return entry.kind == EntryKind::Symlink || entry.kind == EntryKind::Junction;
}

struct Identity {
    std::uint64_t dev, hi, lo;
    auto operator==(const Identity &) const -> bool = default;
};
// SplitMix64 finalizer constants and fixed lane rotations define identity hashing.
// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers)
struct IdentityHash {
    static auto mix(std::uint64_t value) noexcept -> std::uint64_t {
        value = (value ^ (value >> 30u)) * 0xBF58476D1CE4E5B9ULL;
        value = (value ^ (value >> 27u)) * 0x94D049BB133111EBULL;
        return value ^ (value >> 31u);
    }
    auto operator()(const Identity &id) const noexcept -> std::size_t {
        return static_cast<std::size_t>(mix(id.dev) ^ std::rotl(mix(id.hi), 21) ^
                                        std::rotl(mix(id.lo), 42));
    }
};
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers)
using IdentitySet = tsl::robin_set<Identity, IdentityHash>;

auto identity(const RawEntry &entry) -> Identity { return {entry.dev, entry.ino_hi, entry.ino_lo}; }
auto known_identity(const RawEntry &entry) -> bool {
    return entry.ino_hi != 0 || entry.ino_lo != 0;
}

auto flags_for(const RawEntry &entry) -> std::uint16_t {
    unsigned flags = 0;
    if (is_directory(entry))
        flags |= kDir;
    if (entry.kind == EntryKind::Symlink)
        flags |= kSymlink;
    if (entry.kind == EntryKind::Junction || entry.kind == EntryKind::OtherReparse)
        flags |= kReparse;
    if (entry.kind == EntryKind::MountPoint)
        flags |= kMountPoint;
    if (entry.hidden)
        flags |= kHidden;
    if (entry.system)
        flags |= kSystem;
    if (entry.sparse)
        flags |= kSparse;
    if (entry.compressed)
        flags |= kCompressed;
    if (entry.cloud)
        flags |= kCloudPlaceholder;
    if (entry.access_denied)
        flags |= kAccessDenied;
    return static_cast<std::uint16_t>(flags);
}

auto node_time(std::optional<std::int64_t> timestamp) -> std::uint32_t {
    if (!timestamp || *timestamp <= 0)
        return 0;
    return static_cast<std::uint32_t>(std::min<std::uint64_t>(
        static_cast<std::uint64_t>(*timestamp), std::numeric_limits<std::uint32_t>::max()));
}

void add_saturated(std::atomic<std::uint64_t> &counter, std::uint64_t amount) {
    auto old = counter.load(std::memory_order_relaxed);
    for (;;) {
        const auto limit = std::numeric_limits<std::uint64_t>::max();
        const auto next = amount > limit - old ? limit : old + amount;
        if (counter.compare_exchange_weak(old, next, std::memory_order_relaxed))
            break;
    }
}

auto unix_now() -> std::int64_t {
    return std::chrono::duration_cast<std::chrono::seconds>(
               std::chrono::system_clock::now().time_since_epoch())
        .count();
}

struct VolumePolicy {
    bool network = false, stable_file_ids = true, check_all_file_ids = false;
};

auto policy_for(const VolumeInfo &volume) -> VolumePolicy {
    // SMB directory entries can omit link counts even when their file IDs are stable.
    const auto &type = volume.fs_type;
    const bool smb = type == "cifs" || type == "smb3" || type == "smbfs";
    return {volume.is_network, volume.stable_file_ids, smb};
}

struct Prepared {
    ScanOptions options;
    std::vector<RawEntry> roots;
    std::vector<CompiledExcludes> excludes;
    std::vector<VolumeInfo> volumes;
    std::vector<VolumePolicy> policies;
    // Position in volumes for each target whose volume is known.
    std::vector<std::optional<std::size_t>> volume_of;
};

auto prepare(ScanOptions options, FsBackend &backend) -> Prepared {
    if (options.targets.empty())
        throw ScanError(ScanError::Code::EmptyTargets, "at least one scan target is required");
    if (options.mode == ScanMode::Mft && !backend.supports_local_mft())
        throw ScanError(ScanError::Code::UnsupportedMode, "MFT scanning is not available yet");
    std::vector<std::string> targets;
    for (const auto &input : options.targets) {
        auto path = normalize_target(input);
        bool duplicate = false;
        for (const auto &existing : targets) {
            const bool a = path_under(path, existing), b = path_under(existing, path);
            if (a && b) {
                duplicate = true;
                break;
            }
            if (a || b)
                throw ScanError(ScanError::Code::OverlappingTargets, "scan targets overlap");
        }
        if (!duplicate)
            targets.push_back(std::move(path));
    }
    options.targets = std::move(targets);
    Prepared prepared;
    bool network = false, rotational = false;
    for (const auto &path : options.targets) {
        prepared.roots.push_back(backend.stat_root(path));
        prepared.excludes.push_back(CompiledExcludes::compile(options.exclude, path));
        auto policy = VolumePolicy{};
        prepared.volume_of.emplace_back();
        if (auto volume = backend.volume_info(path)) {
            network = network || volume->is_network;
            rotational = rotational || volume->is_rotational.value_or(false);
            policy = policy_for(*volume);
            prepared.volume_of.back() = prepared.volumes.size();
            prepared.volumes.push_back(std::move(*volume));
        }
        prepared.policies.push_back(policy);
    }
    if (options.threads == 0) {
        const unsigned cpus = std::max(1u, std::thread::hardware_concurrency());
        options.threads =
            network ? kNetworkThreads
                    : (rotational ? kRotationalThreads
                                  : std::min(cpus, kMaximumParallelCpus) * kThreadsPerCpu);
    }
    prepared.options = std::move(options);
    return prepared;
}

} // namespace

// Partial trees whose last owner released them. Freeing millions of entries takes long enough
// to freeze a window, so the coordinator thread does it instead of the caller.
struct RetiredTrees {
    std::mutex mutex;
    std::vector<std::unique_ptr<const Tree>> trees;
};

// One engine owns worker threads and lock-ordered state; preserving that declaration
// order is intentional. The bounded, per-scan padding is independent of tree size.
// NOLINTNEXTLINE(clang-analyzer-optin.performance.Padding)
class ScanEngine {
  public:
    // Active workers and locks require one stable, noncopyable engine address.
    ScanEngine(const ScanEngine &) = delete;
    auto operator=(const ScanEngine &) -> ScanEngine & = delete;
    ScanEngine(ScanEngine &&) = delete;
    auto operator=(ScanEngine &&) -> ScanEngine & = delete;
    ScanEngine(ScanOptions options, std::shared_ptr<FsBackend> backend)
        : backend_(std::move(backend)), input_(prepare(std::move(options), *backend_)),
          builder_(input_.options.targets),
          results_(4u * static_cast<std::size_t>(input_.options.threads)),
          remaining_(input_.options.threads),
          backend_mode_(backend_->kind() == BackendKind::Sftp ? ScanModeUsed::Sftp
                                                              : ScanModeUsed::Walk),
          current_(input_.options.targets.front()), started_(Clock::now()),
          last_snapshot_(started_ - std::chrono::seconds(1)), last_progress_(started_),
          started_at_(unix_now()), identity_(platform::system_identity()),
          track_directories_(input_.options.follow_symlinks || input_.options.cross_filesystems) {
        seen_files_.max_load_factor(kIdentityLoadFactor);
        seen_directories_.max_load_factor(kIdentityLoadFactor);
        for (std::size_t index = 0; index < input_.roots.size(); ++index) {
            const auto id = static_cast<NodeId>(index + 1);
            const auto &entry = input_.roots[index];
            const auto traversal =
                inspect(entry, input_.options.targets[index], std::nullopt, input_.policies[index]);
            const auto &metadata = traversal.target ? *traversal.target : entry;
            auto &node = builder_.tree_.nodes_[id];
            node.flags = traversal.flags;
            node.size = traversal.size;
            node.alloc = traversal.alloc;
            node.mtime = node_time(metadata.mtime);
            node.btime = node_time(metadata.btime);
            node.atime = node_time(metadata.atime);
            node.ext_id = builder_.tree_.exts_.intern(builder_.tree_.name_bytes(id),
                                                      (node.flags & kDir) != 0);
            if (metadata.owner && input_.options.owner != OwnerMode::Off)
                node.owner = builder_.tree_.owners_.intern(*metadata.owner, {});
            count(node.flags, node.size, node.alloc);
            if (traversal.descend)
                root_jobs_.push_back({id, input_.options.targets[index], index, metadata.dev,
                                      traversal.follow, traversal.policy});
        }
        if (backend_->supports_local_mft() && input_.options.mode != ScanMode::Walk)
            plan_fast_scan();
        input_.roots.clear();
        input_.roots.shrink_to_fit();
        for (const auto &volume : input_.volumes) {
            if (volume.is_network)
                notices_.push_back({Notice::NetworkVolume, volume.mount});
            if (volume.is_rotational.value_or(false))
                notices_.push_back({Notice::RotationalDisk, volume.mount});
        }
        if (fast_volumes_.empty())
            queue_root_jobs();
    }

    ~ScanEngine() {
        cancel();
        join();
    }

    void start() {
        try {
            if (fast_volumes_.empty())
                start_walk_workers();
            coordinator_ = std::thread([this] { run_builder(); });
        } catch (...) {
            cancel();
            results_.close(true);
            for (auto &worker : workers_)
                if (worker.joinable())
                    worker.join();
            throw;
        }
    }

    auto progress() const -> ScanProgress {
        ScanProgress value;
        value.files = files_.load(std::memory_order_relaxed);
        value.dirs = dirs_.load(std::memory_order_relaxed);
        value.bytes = bytes_.load(std::memory_order_relaxed);
        value.alloc = alloc_.load(std::memory_order_relaxed);
        value.issues = issue_count_.load(std::memory_order_relaxed);
        value.state = phase_.load(std::memory_order_acquire);
        value.mode = backend_mode_.load();
        if (const auto estimate = estimated_records_.load(); estimate != 0)
            value.est_total = estimate;
        value.elapsed_ms =
            terminal(value.state) ? elapsed_.load(std::memory_order_relaxed) : elapsed_now();
        {
            std::lock_guard lock(progress_mutex_);
            value.current = current_;
        }
        return value;
    }

    void pause() {
        std::lock_guard lock(gate_mutex_);
        if (phase_.load() == ScanState::Running) {
            paused_ = true;
            phase_.store(ScanState::Paused);
        }
    }
    void resume() {
        {
            std::lock_guard lock(gate_mutex_);
            paused_ = false;
            if (phase_.load() == ScanState::Paused)
                phase_.store(ScanState::Running);
        }
        gate_.notify_all();
    }
    void cancel() {
        cancelled_.store(true, std::memory_order_release);
        jobs_.close(true);
        gate_.notify_all();
    }
    auto wait(std::chrono::milliseconds timeout) -> bool {
        std::unique_lock lock(done_mutex_);
        return done_.wait_for(lock, timeout, [&] { return finished_; });
    }
    auto take_result() -> ScanResult {
        {
            std::lock_guard lock(done_mutex_);
            if (!finished_)
                throw ScanError(ScanError::Code::NotFinished, "scan is not finished");
        }
        join();
        std::lock_guard lock(done_mutex_);
        if (failure_)
            std::rethrow_exception(failure_);
        if (taken_)
            throw ScanError(ScanError::Code::AlreadyTaken, "scan result was already consumed");
        if (!result_)
            throw ScanError(ScanError::Code::InvalidHandle, "scan completed without a result");
        taken_ = true;
        return std::move(*result_);
    }
    auto drain_issues(std::size_t max) -> std::vector<ScanIssue> {
        std::lock_guard lock(issue_mutex_);
        std::vector<ScanIssue> drained;
        drained.reserve(std::min(max, issues_.size()));
        while (!issues_.empty() && drained.size() < max) {
            drained.push_back(std::move(issues_.front()));
            issues_.pop_front();
        }
        return drained;
    }
    auto drain_notices() -> std::vector<Notice> {
        std::lock_guard lock(notice_mutex_);
        std::vector<Notice> drained;
        drained.reserve(notices_.size());
        while (!notices_.empty()) {
            drained.push_back(std::move(notices_.front()));
            notices_.pop_front();
        }
        return drained;
    }
    auto partial_tree() const -> std::shared_ptr<const Tree> {
        snapshot_requested_.store(true, std::memory_order_release);
        std::lock_guard lock(snapshot_mutex_);
        return snapshot_;
    }

  private:
    struct Job {
        NodeId dir;
        std::string path;
        std::size_t root;
        std::uint64_t dev;
        bool follow = false;
        VolumePolicy policy;
    };
    struct DirResult {
        Job job;
        DirListing listing;
        std::optional<ScanIssue> error;
        std::uint64_t elapsed_us = 0;
    };

    struct Traversal {
        std::optional<RawEntry> target;
        std::uint16_t flags = 0;
        std::uint64_t size = 0, alloc = 0;
        bool descend = false, follow = false;
        VolumePolicy policy;
    };

    auto inspect(const RawEntry &original, std::string_view path,
                 std::optional<std::uint64_t> parent_device, VolumePolicy policy) -> Traversal {
        Traversal value;
        unsigned flags = flags_for(original);
        const bool alias = is_link(original);
        const bool mount = original.kind == EntryKind::MountPoint;
        const bool resolve = (alias && input_.options.follow_symlinks && !original.cloud) ||
                             (mount && (!parent_device || input_.options.cross_filesystems));
        bool failed = false;
        if (resolve) {
            try {
                value.target = backend_->stat_follow(path);
                if (is_link(*value.target))
                    throw IoError(std::string(path), IssueKind::Io,
                                  "backend did not resolve link target");
                flags = flags_for(*value.target) |
                        (flags & (kSymlink | kReparse | kHidden | kSystem | kMountPoint));
            } catch (const IoError &error) {
                failed = true;
                flags |= error.kind() == IssueKind::AccessDenied ? kAccessDenied : kError;
                issue({std::string(path), error.kind(), error.what()});
            }
        }
        const auto &metadata = value.target ? *value.target : original;
        const bool directory = (flags & kDir) != 0;
        const bool unfollowed = alias && (!value.target || failed);
        if (!directory && !unfollowed) {
            value.size = metadata.size;
            value.alloc = metadata.alloc;
        }
        value.descend = directory && !unfollowed && !failed;
        value.follow = value.descend && (alias || mount);
        if (value.descend && parent_device && !input_.options.cross_filesystems &&
            (metadata.dev != *parent_device || mount)) {
            flags |= kMountPoint;
            value.descend = false;
        }
        if (!unfollowed && !failed && parent_device && metadata.dev != *parent_device) {
            if (const auto volume = backend_->volume_info(path))
                policy = policy_for(*volume);
        }
        value.policy = policy;
        if (policy.network) {
            flags |= kAllocUnreliable;
            builder_.mark(kRoot, kAllocUnreliable);
        }
        if (!policy.stable_file_ids && (value.descend || original.kind == EntryKind::File) &&
            input_.options.hardlinks == HardlinkMode::Dedup && !unstable_identity_notice_) {
            unstable_identity_notice_ = true;
            std::lock_guard lock(notice_mutex_);
            notices_.push_back({Notice::HardlinkDedupDisabled,
                                "network volume does not provide stable file identities; "
                                "counting logical bytes"});
        }
        if (value.descend && track_directories_) {
            if (policy.stable_file_ids && known_identity(metadata)) {
                if (!seen_directories_.insert(identity(metadata)).second) {
                    value.descend = false;
                    issue({std::string(path), IssueKind::SymlinkLoop,
                           "directory identity already visited"});
                }
            } else if (alias) {
                value.descend = false;
                flags |= kError;
                issue({std::string(path), IssueKind::Io,
                       "cannot follow directory without a stable identity"});
            }
        }
        if (original.kind == EntryKind::File && policy.stable_file_ids &&
            input_.options.hardlinks == HardlinkMode::Dedup &&
            (platform::windows_paths() || policy.check_all_file_ids || original.nlink > 1)) {
            if (known_identity(original)) {
                if (!seen_files_.insert(identity(original)).second)
                    flags |= kHardlinkDup;
            } else if (!unknown_identity_notice_) {
                unknown_identity_notice_ = true;
                std::lock_guard lock(notice_mutex_);
                notices_.push_back({Notice::HardlinkDedupDisabled,
                                    "file identity unavailable; counting logical bytes"});
            }
        }
        value.flags = static_cast<std::uint16_t>(flags);
        return value;
    }

    static auto terminal(ScanState state) -> bool {
        return state == ScanState::Done || state == ScanState::Cancelled ||
               state == ScanState::Failed;
    }
    auto elapsed_now() const -> std::uint64_t {
        return static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - started_).count());
    }
    void join() {
        std::lock_guard lock(join_mutex_);
        if (coordinator_.joinable())
            coordinator_.join();
        for (auto &worker : workers_)
            if (worker.joinable())
                worker.join();
    }
    void fail(std::exception_ptr failure) {
        {
            std::lock_guard lock(failure_mutex_);
            if (!failure_)
                failure_ = std::move(failure);
        }
        cancel();
    }
    void run_worker() noexcept {
        try {
            while (auto job = jobs_.pop()) {
                {
                    std::unique_lock lock(gate_mutex_);
                    gate_.wait(lock, [&] {
                        return !paused_ || cancelled_.load(std::memory_order_acquire);
                    });
                }
                if (cancelled_.load(std::memory_order_acquire))
                    break;
                DirResult result{std::move(*job), {}, {}, 0};
                const auto started = result.job.policy.network ? Clock::now() : Clock::time_point{};
                try {
                    result.listing = backend_->read_dir(result.job.path, {result.job.follow});
                } catch (const IoError &error) {
                    result.error = ScanIssue{result.job.path, error.kind(), error.what()};
                }
                if (result.job.policy.network)
                    result.elapsed_us = static_cast<std::uint64_t>(
                        std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() -
                                                                              started)
                            .count());
                if (!results_.push(std::move(result)))
                    break;
            }
        } catch (...) {
            fail(std::current_exception());
        }
        if (remaining_.fetch_sub(1, std::memory_order_acq_rel) == 1)
            results_.close();
    }
    // Scan accounting keeps flags, logical bytes, and allocated bytes in their defined roles.
    // NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
    void count(std::uint16_t flags, std::uint64_t size, std::uint64_t allocation) {
        if ((flags & kDir) != 0)
            add_saturated(dirs_, 1);
        else {
            add_saturated(files_, 1);
            if ((flags & kHardlinkDup) == 0) {
                add_saturated(bytes_, size);
                add_saturated(alloc_, allocation);
            }
        }
    }
    void issue(ScanIssue value) {
        ++issue_summary_.total;
        auto index = static_cast<std::size_t>(value.kind);
        if (index >= issue_summary_.counts.size())
            index = static_cast<std::size_t>(IssueKind::Other);
        ++issue_summary_.counts.at(index);
        if (issue_summary_.first.size() < detail::kRetainedIssueLimit)
            issue_summary_.first.push_back(value);
        issue_count_.store(issue_summary_.total, std::memory_order_relaxed);
        std::lock_guard lock(issue_mutex_);
        if (issues_.size() < kLiveIssueQueueLimit)
            issues_.push_back(std::move(value));
        else
            ++issue_summary_.overflow;
    }
    void retain_latency(std::string_view path, std::uint64_t elapsed_us) {
        const auto order = [=](const DirectoryTiming &timing) {
            return timing.elapsed_us > elapsed_us ||
                   (timing.elapsed_us == elapsed_us && timing.path < path);
        };
        auto position = std::partition_point(slowest_dirs_.begin(), slowest_dirs_.end(), order);
        if (slowest_dirs_.size() == kSlowDirectoryLimit && position == slowest_dirs_.end())
            return;
        slowest_dirs_.insert(position, {std::string(path), elapsed_us});
        if (slowest_dirs_.size() > kSlowDirectoryLimit)
            slowest_dirs_.pop_back();
    }
    void consume(DirResult result) {
        const auto &job = result.job;
        if (job.policy.network)
            retain_latency(job.path, result.elapsed_us);
        if (result.error) {
            builder_.mark(job.dir, static_cast<std::uint16_t>(
                                       kPartial | (result.error->kind == IssueKind::AccessDenied
                                                       ? kAccessDenied
                                                       : kError)));
            issue(std::move(*result.error));
            builder_.add_children(job.dir, {});
        } else {
            for (auto &value : result.listing.issues)
                issue(std::move(value));
            if (result.listing.partial)
                builder_.mark(job.dir, kPartial);
            std::vector<TreeBuilder::NewNode> nodes;
            struct Child {
                std::size_t index;
                std::string path;
                std::uint64_t dev;
                bool follow;
                VolumePolicy policy;
            };
            std::vector<Child> children;
            nodes.reserve(result.listing.entries.size());
            const auto &root = input_.options.targets[job.root];
            std::string relative = job.path.substr(root.size());
            const char native_separator = platform::windows_paths() ? '\\' : '/';
            while (!relative.empty() && relative.front() == native_separator)
                relative.erase(0, 1);
            if (!relative.empty())
                relative.push_back('/');
            const auto base = relative.size();
            for (const auto &entry : result.listing.entries) {
                if (cancelled_.load(std::memory_order_acquire)) {
                    builder_.mark(job.dir, kPartial);
                    break;
                }
                relative.resize(base);
                relative.append(entry.name);
                if (input_.excludes[job.root].excluded(relative, entry.name, entry))
                    continue;
                std::string path;
                if (is_directory(entry) || entry.dev != job.dev ||
                    (is_link(entry) && input_.options.follow_symlinks)) {
                    path = job.path;
                    const char separator = platform::windows_paths() ? '\\' : '/';
                    if (!path.ends_with(separator))
                        path.push_back(separator);
                    path.append(entry.name);
                }
                const auto traversal = inspect(
                    entry, path.empty() ? std::string_view(job.path) : std::string_view(path),
                    job.dev, job.policy);
                const auto &metadata = traversal.target ? *traversal.target : entry;
                nodes.push_back(
                    {entry.name, traversal.flags, traversal.size, traversal.alloc,
                     node_time(metadata.mtime), node_time(metadata.btime),
                     node_time(metadata.atime),
                     input_.options.owner == OwnerMode::Off ? std::nullopt : metadata.owner});
                count(traversal.flags, traversal.size, traversal.alloc);
                if (traversal.descend)
                    children.push_back({nodes.size() - 1, std::move(path), metadata.dev,
                                        traversal.follow, traversal.policy});
            }
            const auto range = builder_.add_children(job.dir, nodes);
            for (auto &child : children) {
                if (!cancelled_.load(std::memory_order_acquire) &&
                    jobs_.push({range.first + static_cast<NodeId>(child.index),
                                std::move(child.path), job.root, child.dev, child.follow,
                                child.policy}))
                    ++pending_;
            }
        }
        if (--pending_ == 0)
            jobs_.close();
        const auto now = Clock::now();
        if (now - last_progress_ >=
            std::chrono::milliseconds(input_.options.progress_interval_ms)) {
            std::lock_guard lock(progress_mutex_);
            current_ = job.path;
            last_progress_ = now;
        }
    }
    auto metadata() const -> ScanMeta {
        ScanMeta meta;
        meta.started_at = started_at_;
        meta.finished_at = unix_now();
        meta.mode = backend_mode_.load();
        meta.options = input_.options;
        meta.host = identity_.first;
        meta.os = identity_.second;
        meta.app_version = DAFREE_VERSION;
        meta.volumes = input_.volumes;
        meta.issues = issue_summary_;
        meta.cancelled = cancelled_.load(std::memory_order_acquire);
        return meta;
    }
    auto clone_tree() -> std::shared_ptr<const Tree> {
        auto copy = std::make_unique<Tree>();
        const auto &source = builder_.tree_;
        copy->roots_ = source.roots_;
        copy->root_paths_ = source.root_paths_;
        copy->exts_ = source.exts_;
        copy->owners_ = source.owners_;
        copy->meta_ = metadata();
        for (NodeId id = 0; id < source.size(); ++id) {
            auto node = source.nodes_[id];
            const auto name = source.name_bytes(id);
            const auto stored = copy->names_.push(name);
            node.name_off = stored.first;
            node.name_len = stored.second;
            copy->nodes_.push_back(node);
            copy->counts_.push_back(source.counts_[id]);
        }
        return {copy.release(), [retired = std::weak_ptr(retired_)](const Tree *tree) {
                    std::unique_ptr<const Tree> owned(tree);
                    if (const auto queue = retired.lock()) {
                        std::lock_guard lock(queue->mutex);
                        queue->trees.push_back(std::move(owned));
                    }
                }};
    }
    void free_retired_trees() {
        std::vector<std::unique_ptr<const Tree>> trees;
        {
            std::lock_guard lock(retired_->mutex);
            trees.swap(retired_->trees);
        }
    }
    void maybe_snapshot() {
        if (!snapshot_requested_.load(std::memory_order_acquire) ||
            Clock::now() - last_snapshot_ < std::chrono::seconds(1) || slow_aggregate_)
            return;
        snapshot_requested_.store(false, std::memory_order_release);
        const auto start = Clock::now();
        builder_.aggregate_partial();
        slow_aggregate_ = Clock::now() - start > kSlowAggregateThreshold;
        auto copy = clone_tree();
        {
            std::lock_guard lock(snapshot_mutex_);
            snapshot_.swap(copy);
        }
        last_snapshot_ = Clock::now();
    }
    void start_walk_workers() {
        workers_.reserve(input_.options.threads);
        for (unsigned index = 0; index < input_.options.threads; ++index)
            workers_.emplace_back([this] { run_worker(); });
    }

    void publish_tree(std::shared_ptr<Tree> tree) {
        if (input_.options.owner == OwnerMode::Eager && !tree->meta().cancelled) {
            std::vector<NodeId> ids;
            for (NodeId id = 1; id < tree->size(); ++id)
                ids.push_back(id);
            TreeHandle handle(tree);
            resolve_owners(handle, ids, *backend_);
            tree->meta_.finished_at = metadata().finished_at;
        }
        const auto counts = tree->counts(kRoot);
        ScanSummary summary{
            counts.files,  counts.dirs,    tree->node(kRoot).size, tree->node(kRoot).alloc,
            elapsed_now(), issue_summary_, tree->meta().cancelled, std::move(slowest_dirs_)};
        files_.store(summary.files);
        dirs_.store(summary.dirs);
        bytes_.store(summary.bytes);
        alloc_.store(summary.alloc);
        elapsed_.store(summary.elapsed_ms);
        {
            std::lock_guard lock(snapshot_mutex_);
            snapshot_ = tree;
        }
        result_ = ScanResult{std::move(tree), std::move(summary)};
        backend_.reset();
        input_.excludes.clear();
        phase_.store(result_->summary.cancelled ? ScanState::Cancelled : ScanState::Done,
                     std::memory_order_release);
    }

    // The fast mode reads whole volumes, so Auto uses it only for a volume or a folder directly
    // below it. An explicit request accepts any folder, but never falls back.
    void plan_fast_scan() {
        const bool explicit_mft = input_.options.mode == ScanMode::Mft;
        const bool allowed = !input_.options.follow_symlinks && !input_.options.cross_filesystems;
        std::vector<detail::FastCandidate> candidates;
        for (std::size_t index = 0; index < input_.options.targets.size(); ++index) {
            const auto &target = input_.options.targets[index];
            detail::FastCandidate candidate;
            candidate.dev = input_.roots[index].dev;
            if (const auto position = input_.volume_of[index]) {
                const auto &volume = input_.volumes[*position];
                candidate.mount = normalize_target(volume.mount);
                // Use one spelling for a volume, which is how the targets are grouped.
                for (const auto &other : candidates)
                    if (!other.mount.empty() && path_under(other.mount, candidate.mount) &&
                        path_under(candidate.mount, other.mount))
                        candidate.mount = other.mount;
                candidate.eligible = allowed && volume.supports_mft && !volume.is_network &&
                                     !is_link(input_.roots[index]) &&
                                     (explicit_mft || directly_below(target, candidate.mount));
            }
            candidates.push_back(std::move(candidate));
        }
        fast_volumes_ = detail::plan_fast_volumes(candidates);
        if (explicit_mft && fast_targets() != candidates.size())
            throw ScanError(ScanError::Code::UnsupportedMode,
                            "MFT requires local NTFS targets without link or filesystem traversal");
    }
    static auto directly_below(std::string_view target, std::string_view mount) -> bool {
        if (!path_under(target, mount) || target.size() < mount.size())
            return false;
        auto relative = target.substr(mount.size());
        const char separator = platform::windows_paths() ? '\\' : '/';
        if (relative.starts_with(separator))
            relative.remove_prefix(1);
        return relative.find(separator) == std::string_view::npos;
    }
    auto fast_targets() const -> std::size_t {
        std::size_t count = 0;
        for (const auto &volume : fast_volumes_)
            count += volume.targets.size();
        return count;
    }
    void queue_root_jobs() {
        for (auto &job : root_jobs_) {
            jobs_.push(std::move(job));
            ++pending_;
        }
        root_jobs_.clear();
        if (pending_ == 0)
            jobs_.close();
    }

    // Read the planned volumes one after another, because one of them already keeps all
    // processors busy. Targets that remain stay in root_jobs_ for the ordinary scan.
    void scan_fast_volumes() {
        backend_mode_.store(ScanModeUsed::Mft);
        std::vector<detail::FastFailure> failures;
        std::vector<bool> scanned(input_.options.targets.size());
        for (const auto &volume : fast_volumes_) {
            {
                std::lock_guard lock(progress_mutex_);
                current_ = volume.mount;
            }
            const auto nodes = builder_.tree_.size();
            try {
                if (!scan_fast_volume(volume))
                    break;
                for (const auto index : volume.targets)
                    scanned[index] = true;
            } catch (const Error &error) {
                if (input_.options.mode == ScanMode::Mft)
                    throw ScanError(ScanError::Code::UnsupportedMode, error.what());
                // Another scan would repeat entries that are already in the tree.
                if (builder_.tree_.size() != nodes)
                    throw;
                failures.push_back({volume.mount, error.what()});
            }
        }
        std::erase_if(root_jobs_, [&](const Job &job) { return scanned[job.root]; });
        const bool any_fast = std::ranges::find(scanned, true) != scanned.end();
        const bool all_fast = std::ranges::find(scanned, false) == scanned.end();
        if (!all_fast) {
            backend_mode_.store(ScanModeUsed::Walk);
            estimated_records_.store(0);
        }
        if (cancelled_.load(std::memory_order_acquire))
            return;
        std::vector<bool> planned(scanned.size());
        for (const auto &volume : fast_volumes_)
            for (const auto index : volume.targets)
                planned[index] = true;
        std::vector<std::string> others;
        for (std::size_t index = 0; index < planned.size(); ++index)
            if (!planned[index])
                others.push_back(input_.options.targets[index]);
        std::lock_guard lock(notice_mutex_);
        for (auto &text : detail::explain_normal_scan(failures, others, any_fast))
            notices_.push_back({Notice::FastModeUnavailable, std::move(text)});
    }
    // Return false when the scan was cancelled.
    auto scan_fast_volume(const detail::FastVolume &volume) -> bool {
        const auto checkpoint = [this] {
            std::unique_lock lock(gate_mutex_);
            gate_.wait(lock, [this] { return !paused_ || cancelled_.load(); });
            return !cancelled_.load();
        };
        std::vector<MftTarget> targets;
        targets.reserve(volume.targets.size());
        for (const auto index : volume.targets)
            targets.push_back({input_.options.targets[index], static_cast<NodeId>(index + 1)});
        auto added = backend_->fast_scan(
            volume.mount, targets, input_.options, checkpoint,
            [this](auto records) { estimated_records_.fetch_add(records); }, builder_);
        if (!added)
            return false;
        merge_issues(std::move(added->issues));
        add_saturated(files_, added->files);
        add_saturated(dirs_, added->dirs);
        add_saturated(bytes_, added->size);
        add_saturated(alloc_, added->alloc);
        return true;
    }
    void merge_issues(IssueSummary added) {
        for (std::size_t kind = 0; kind < added.counts.size(); ++kind)
            issue_summary_.counts.at(kind) += added.counts.at(kind);
        issue_summary_.total += added.total;
        issue_summary_.overflow += added.overflow;
        issue_count_.store(issue_summary_.total, std::memory_order_relaxed);
        std::lock_guard lock(issue_mutex_);
        for (auto &value : added.first) {
            if (issue_summary_.first.size() < detail::kRetainedIssueLimit)
                issue_summary_.first.push_back(value);
            else
                ++issue_summary_.overflow;
            if (issues_.size() < kLiveIssueQueueLimit)
                issues_.push_back(std::move(value));
        }
    }

    void complete_scan() {
        if (!fast_volumes_.empty()) {
            scan_fast_volumes();
            queue_root_jobs();
            start_walk_workers();
        }
        while (!results_.drained()) {
            if (auto result = results_.pop_for(kResultPollInterval))
                consume(std::move(*result));
            maybe_snapshot();
            free_retired_trees();
        }
        for (auto &worker : workers_)
            if (worker.joinable())
                worker.join();
        {
            std::lock_guard lock(failure_mutex_);
            if (failure_)
                std::rethrow_exception(failure_);
        }
        phase_.store(ScanState::Finalizing, std::memory_order_release);
        IdentitySet{}.swap(seen_files_);
        IdentitySet{}.swap(seen_directories_);
        if (cancelled_.load(std::memory_order_acquire)) {
            for (NodeId id = 1; id < builder_.tree_.size(); ++id)
                if ((builder_.tree_.nodes_[id].flags & kDir) != 0 && !builder_.populated_[id])
                    builder_.mark(id, kPartial);
        }
        publish_tree(std::make_shared<Tree>(std::move(builder_).finish(metadata())));
    }

    void run_builder() noexcept {
        try {
            complete_scan();
        } catch (...) {
            fail(std::current_exception());
            results_.close(true);
            for (auto &worker : workers_)
                if (worker.joinable())
                    worker.join();
            elapsed_.store(elapsed_now());
            phase_.store(ScanState::Failed, std::memory_order_release);
        }
        {
            std::lock_guard lock(done_mutex_);
            finished_ = true;
        }
        done_.notify_all();
    }

    std::shared_ptr<FsBackend> backend_;
    Prepared input_;
    TreeBuilder builder_;
    detail::WorkQueue<Job> jobs_;
    std::vector<Job> root_jobs_;
    std::vector<detail::FastVolume> fast_volumes_;
    detail::WorkQueue<DirResult> results_;
    std::vector<std::thread> workers_;
    std::thread coordinator_;
    std::atomic<unsigned> remaining_;
    std::size_t pending_ = 0;
    std::atomic<bool> cancelled_{false};
    bool paused_ = false;
    std::mutex gate_mutex_, join_mutex_, done_mutex_, failure_mutex_, issue_mutex_, notice_mutex_;
    mutable std::mutex progress_mutex_, snapshot_mutex_;
    std::condition_variable gate_, done_;
    bool finished_ = false, taken_ = false;
    std::optional<ScanResult> result_;
    std::exception_ptr failure_;
    std::deque<ScanIssue> issues_;
    std::deque<Notice> notices_;
    IssueSummary issue_summary_;
    std::vector<DirectoryTiming> slowest_dirs_;
    std::atomic<ScanState> phase_{ScanState::Running};
    std::atomic<std::uint64_t> files_{0}, dirs_{0}, bytes_{0}, alloc_{0}, issue_count_{0},
        elapsed_{0};
    std::atomic<std::uint64_t> estimated_records_{0};
    std::atomic<ScanModeUsed> backend_mode_{ScanModeUsed::Walk};
    mutable std::atomic<bool> snapshot_requested_{false};
    bool slow_aggregate_ = false;
    std::string current_;
    std::shared_ptr<const Tree> snapshot_;
    std::shared_ptr<RetiredTrees> retired_ = std::make_shared<RetiredTrees>();
    Clock::time_point started_, last_snapshot_, last_progress_;
    std::int64_t started_at_;
    std::pair<std::string, std::string> identity_;
    IdentitySet seen_files_, seen_directories_;
    bool track_directories_ = false, unknown_identity_notice_ = false,
         unstable_identity_notice_ = false;
};

ScanHandle::~ScanHandle() = default;
ScanHandle::ScanHandle(ScanHandle &&) noexcept = default;
auto ScanHandle::operator=(ScanHandle &&) noexcept -> ScanHandle & = default;
auto ScanHandle::engine() const -> ScanEngine & {
    if (!engine_)
        throw ScanError(ScanError::Code::InvalidHandle, "scan handle was moved");
    return *engine_;
}
auto ScanHandle::progress() const -> ScanProgress { return engine().progress(); }
auto ScanHandle::drain_issues(std::size_t max) -> std::vector<ScanIssue> {
    return engine().drain_issues(max);
}
auto ScanHandle::drain_notices() -> std::vector<Notice> { return engine().drain_notices(); }
void ScanHandle::pause() { engine().pause(); }
void ScanHandle::resume() { engine().resume(); }
void ScanHandle::cancel() { engine().cancel(); }
auto ScanHandle::wait(std::chrono::milliseconds timeout) -> bool { return engine().wait(timeout); }
auto ScanHandle::partial_tree() const -> std::shared_ptr<const Tree> {
    return engine().partial_tree();
}
auto ScanHandle::take_result() -> ScanResult { return engine().take_result(); }

auto start_scan(ScanOptions options, std::shared_ptr<FsBackend> backend) -> ScanHandle {
    if (!backend)
        backend = make_local_backend();
    auto engine = std::make_shared<ScanEngine>(std::move(options), std::move(backend));
    engine->start();
    return ScanHandle(std::move(engine));
}

} // namespace dafree
