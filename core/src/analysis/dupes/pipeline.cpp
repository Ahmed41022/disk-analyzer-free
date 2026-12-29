#include "pipeline.hpp"

#include "../../thread_pool.hpp"
#include "../../view/view_internal.hpp"
#include "dafree/analysis.hpp"
#include "dafree/platform.hpp"
#include "dafree/scan.hpp"
#include "hashers.hpp"

#include <atomic>
#include <condition_variable>
#include <functional>
#include <thread>
#include <tuple>

namespace dafree {
namespace {

constexpr std::size_t kChunk = 1u << 20u;
constexpr unsigned kDefaultWorkers = 8;
constexpr std::uint16_t kBarrier =
    kSymlink | kReparse | kCloudPlaceholder | kAccessDenied | kExcluded | kError;

struct Work {
    CancelToken cancel;
    std::atomic<DupStage> stage{DupStage::Collect};
    std::atomic<std::uint64_t> processed{0}, total{0}, files_hashed{0}, bytes_read{0};

    void begin(DupStage phase, std::size_t entries) {
        processed.store(0, std::memory_order_relaxed);
        total.store(entries, std::memory_order_relaxed);
        stage.store(phase, std::memory_order_release);
    }

    [[nodiscard]] auto progress() const -> DupProgress {
        return {stage.load(std::memory_order_acquire), processed.load(std::memory_order_relaxed),
                total.load(std::memory_order_relaxed), files_hashed.load(std::memory_order_relaxed),
                bytes_read.load(std::memory_order_relaxed)};
    }

    void check() const {
        if (cancel.cancelled())
            throw Cancelled("duplicate search cancelled");
    }

    template <class Prepare, class Process>
    void run(std::size_t count, unsigned workers, Prepare prepare, Process process) {
        if (count == 0)
            return;
        std::atomic<std::size_t> next{0};
        const auto run_worker = [&] {
            auto scratch = prepare();
            for (auto i = next.fetch_add(1, std::memory_order_relaxed);
                 i < count && !cancel.cancelled();
                 i = next.fetch_add(1, std::memory_order_relaxed)) {
                process(i, scratch);
                processed.fetch_add(1, std::memory_order_relaxed);
            }
        };
        if (workers == 1 || count == 1)
            run_worker();
        else {
            auto &pool = detail::ThreadPool::analysis();
            pool.run(std::min({count, pool.size(), static_cast<std::size_t>(workers)}), run_worker);
        }
        check();
    }
};

struct Candidate {
    NodeId id = kNone;
    ContentInfo info;
    std::optional<IssueKind> issue;
};

struct Hashed {
    Candidate file;
    ContentHash digest{};
    bool full = false;
};

struct HashScratch {
    explicit HashScratch(HashAlgo algorithm) : hasher(algorithm) {}
    detail::ContentHasher hasher;
    std::vector<std::byte> buffer = std::vector<std::byte>(kChunk);
};

struct VerifyScratch {
    std::vector<std::byte> left = std::vector<std::byte>(kChunk);
    std::vector<std::byte> right = std::vector<std::byte>(kChunk);
};

// Carry the affected node through the comparison so a disappearing representative
// can be replaced without discarding a whole otherwise-valid hash cluster.
struct FailedRead {
    NodeId id;
    IssueKind issue;
};

auto file_key(const ContentInfo &info) noexcept {
    return std::tie(info.dev, info.ino_hi, info.ino_lo);
}

auto compare_mtime(std::uint32_t recorded, std::int64_t expected) noexcept -> bool {
    if (recorded == 0)
        return true; // Scanner uses zero for an unknown or non-positive timestamp.
    constexpr auto last = std::numeric_limits<std::uint32_t>::max();
    return static_cast<std::int64_t>(recorded) == std::clamp<std::int64_t>(expected, 0, last);
}

template <class Item, class Key, class Group>
void visit_groups(std::span<Item> items, Key key, Group visit) {
    for (std::size_t begin = 0; begin < items.size();) {
        auto end = begin + 1;
        while (end < items.size() && key(items[begin]) == key(items[end]))
            ++end;
        visit(items.subspan(begin, end - begin));
        begin = end;
    }
}

template <class Item, class Key> void retain_shared(std::vector<Item> &items, Key key) {
    std::ranges::sort(items, {}, key);
    std::size_t output = 0;
    visit_groups(std::span(items), key, [&](std::span<Item> group) {
        if (group.size() > 1)
            for (auto &item : group) {
                if (&items[output] != &item)
                    items[output] = std::move(item);
                ++output;
            }
    });
    items.resize(output);
}

auto uses_owner(const FilterSpec &spec) -> bool {
    return spec.kind == FilterSpec::Kind::Owner || std::ranges::any_of(spec.children, uses_owner);
}

class Selection {
  public:
    Selection(const DupOptions &options, Work &work)
        : options_(options), work_(work),
          barrier_(options.include_hidden ? kBarrier
                                          : static_cast<std::uint16_t>(kBarrier | kHidden)) {
        if (options.filter) {
            filter_ = std::make_unique<detail::FilterProgram>(*options.filter);
            scratch_.emplace();
        }
    }

    void collect(const Tree &tree, NodeId scope) {
        if (scope >= tree.size())
            throw std::out_of_range("invalid duplicate search scope");
        if (options_.max_size && *options_.max_size < options_.min_size)
            throw std::invalid_argument("maximum duplicate size is below the minimum");
        if (options_.filter && tree.meta().options.owner == OwnerMode::Off &&
            uses_owner(*options_.filter))
            throw Unsupported("duplicate owner filters require an owner-enabled scan");

        for (auto id = scope; id != kRoot; id = tree.node(id).parent)
            if (blocked(tree, id))
                return;
        if (options_.candidates) {
            collect_candidates(tree, scope, *options_.candidates);
            return;
        }

        std::vector<std::pair<NodeId, NodeId>> ranges{{scope, scope + 1}};
        while (!ranges.empty()) {
            work_.check();
            auto &[first, end] = ranges.back();
            if (first == end) {
                ranges.pop_back();
                continue;
            }
            const auto id = first++;
            const auto &node = tree.node(id);
            if (blocked(tree, id))
                continue;
            if ((node.flags & kDir) != 0)
                ranges.push_back(tree.children(id));
            else
                consider_file(tree, id);
        }
    }

    void resolve(TreeHandle &tree, FsBackend *backend, bool snapshot) {
        if (pending_.empty())
            return;
        if (!backend || snapshot)
            throw Unsupported("duplicate owner filter requires resolved owner metadata");
        // Match Find's batch size to bound owner work between cancellation checks.
        constexpr std::size_t batch_size = 256;
        const std::span<const NodeId> pending(pending_);
        for (std::size_t start = 0; start < pending.size(); start += batch_size) {
            work_.check();
            const auto batch = pending.subspan(start, std::min(batch_size, pending.size() - start));
            resolve_owners(tree, batch, *backend);
            tree.read([&](const Tree &value) {
                for (const auto id : batch) {
                    work_.check();
                    if (filter_->matches(value, id, *scratch_, false) == detail::FilterMatch::Yes)
                        files_.push_back(id);
                }
            });
        }
        pending_.clear();
    }

    auto take() -> std::vector<NodeId> {
        if (!pending_.empty())
            throw Unsupported("duplicate owner filter requires a live scan backend");
        return std::move(files_);
    }

  private:
    // The user chose the scan targets, so a hidden target is still searched. Windows marks
    // the root folder of every drive as hidden.
    [[nodiscard]] auto blocked(const Tree &tree, NodeId id) const -> bool {
        const auto &node = tree.node(id);
        const auto barrier = id != kRoot && node.parent == kRoot
                                 ? static_cast<std::uint16_t>(barrier_ & ~kHidden)
                                 : barrier_;
        return (node.flags & barrier) != 0;
    }

    void collect_candidates(const Tree &tree, NodeId scope, std::vector<NodeId> ids) {
        std::sort(ids.begin(), ids.end());
        ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
        for (const auto id : ids) {
            work_.check();
            if (id >= tree.size())
                throw std::out_of_range("invalid duplicate candidate");
            if ((tree.node(id).flags & kDir) != 0)
                continue;
            for (auto ancestor = id; !blocked(tree, ancestor);
                 ancestor = tree.node(ancestor).parent) {
                if (ancestor == scope) {
                    consider_file(tree, id);
                    break;
                }
                if (ancestor == kRoot)
                    break;
            }
        }
    }

    void consider_file(const Tree &tree, NodeId id) {
        const auto size = tree.node(id).size;
        if (size < options_.min_size || (options_.max_size && size > *options_.max_size))
            return;
        const auto match =
            scratch_ ? filter_->matches(tree, id, *scratch_, true) : detail::FilterMatch::Yes;
        if (match == detail::FilterMatch::Yes)
            files_.push_back(id);
        else if (match == detail::FilterMatch::PendingOwner)
            pending_.push_back(id);
    }

    const DupOptions &options_;
    Work &work_;
    std::uint16_t barrier_;
    std::unique_ptr<detail::FilterProgram> filter_;
    std::optional<detail::FilterProgram::Scratch> scratch_;
    std::vector<NodeId> files_, pending_;
};

class Search {
  public:
    Search(const Tree &tree, DupOptions options, ContentReader &reader, Work &work, bool weak_hash)
        : tree_(tree), options_(std::move(options)), reader_(reader), work_(work),
          rotational_(std::ranges::any_of(
              tree.meta().volumes,
              [](const VolumeInfo &volume) { return volume.is_rotational.value_or(false); })),
          workers_(rotational_
                       ? 1u
                       : (options_.io_threads == 0 ? kDefaultWorkers : options_.io_threads)),
          weak_hash_(weak_hash) {}

    auto run(std::vector<NodeId> selected) -> DupReport {
        try {
            auto candidates = inspect(selected);
            std::vector<NodeId>().swap(selected);
            collapse_links(candidates);
            work_.check();
            retain_shared(candidates, [&](const Candidate &file) { return size_key(file); });
            work_.check();

            std::vector<Hashed> hashes;
            hashes.reserve(candidates.size());
            for (const auto &file : candidates)
                hashes.push_back({file});
            std::vector<Candidate>().swap(candidates);

            hash_stage(hashes, false);
            retain_shared(hashes, [&](const Hashed &file) { return hash_key(file); });
            work_.check();
            hash_stage(hashes, true);
            std::ranges::sort(hashes, {}, [&](const Hashed &file) { return hash_key(file); });
            finish_groups(hashes);
            work_.check();
        } catch (const Cancelled &) {
            report_.groups.clear();
            report_.hardlink_groups.clear();
            report_.wasted_bytes = 0;
            report_.cancelled = true;
        }
        report_.files_hashed = work_.files_hashed.load(std::memory_order_relaxed);
        report_.bytes_read = work_.bytes_read.load(std::memory_order_relaxed);
        std::ranges::sort(report_.skipped);
        return std::move(report_);
    }

  private:
    [[nodiscard]] auto size_key(const Candidate &file) const noexcept
        -> std::pair<std::uint64_t, std::uint64_t> {
        return std::pair{file.info.size, options_.same_volume_only ? file.info.dev : 0};
    }

    [[nodiscard]] auto hash_key(const Hashed &file) const noexcept
        -> std::pair<std::pair<std::uint64_t, std::uint64_t>, const ContentHash &> {
        return {size_key(file.file), file.digest};
    }

    auto inspect(std::span<const NodeId> selected) -> std::vector<Candidate> {
        std::vector<Candidate> candidates;
        candidates.reserve(selected.size());
        for (const auto id : selected)
            candidates.push_back({id, {}, std::nullopt});
        work_.begin(DupStage::Collect, candidates.size());
        work_.run(
            candidates.size(), workers_, [] { return false; },
            [&](std::size_t i, bool) {
                auto &file = candidates[i];
                const auto &node = tree_.node(file.id);
                try {
                    file.info = reader_.inspect(tree_.path_bytes(file.id));
                    if (file.info.size != node.size || !compare_mtime(node.mtime, file.info.mtime))
                        file.issue = IssueKind::Changed;
                } catch (const IoError &error) {
                    file.issue = error.kind();
                }
            });
        std::erase_if(candidates, [&](const Candidate &file) { return skipped(file); });
        return candidates;
    }

    auto skipped(const Candidate &file) -> bool {
        if (!file.issue)
            return false;
        report_.skipped.emplace_back(file.id, *file.issue);
        return true;
    }

    void collapse_links(std::vector<Candidate> &candidates) {
        // Only multi-link files need identity sorting, and the rest never lose their slot.
        const auto boundary =
            std::partition(candidates.begin(), candidates.end(), [](const Candidate &file) {
                return file.info.links > 1 && (file.info.ino_lo != 0 || file.info.ino_hi != 0);
            });
        const auto link_count = static_cast<std::size_t>(boundary - candidates.begin());
        auto linked = std::span(candidates).first(link_count);
        std::ranges::sort(linked, {}, [](const Candidate &file) {
            return std::tuple{file_key(file.info), file.id};
        });
        std::size_t output = 0;
        visit_groups(
            linked, [](const Candidate &file) { return file_key(file.info); },
            [&](std::span<Candidate> links) {
                work_.check();
                if (links.size() > 1) {
                    std::vector<NodeId> ids;
                    ids.reserve(links.size());
                    for (const auto &file : links)
                        ids.push_back(file.id);
                    report_.hardlink_groups.push_back(std::move(ids));
                }
                if (&candidates[output] != &links.front())
                    candidates[output] = links.front();
                ++output;
            });
        candidates.erase(candidates.begin() + static_cast<std::ptrdiff_t>(output), boundary);
        std::ranges::sort(report_.hardlink_groups);
    }

    auto checked_open(const Candidate &file) -> std::unique_ptr<ContentFile> {
        auto handle = reader_.open(tree_.path_bytes(file.id));
        unchanged(file, *handle);
        return handle;
    }

    void unchanged(const Candidate &file, const ContentFile &open) const {
        if (!detail::same_content_info(file.info, open.info()))
            throw FailedRead{file.id, IssueKind::Changed};
    }

    void read_exact(const Candidate &file, ContentFile &handle, std::uint64_t offset,
                    std::span<std::byte> dest) {
        while (!dest.empty()) {
            work_.check();
            const auto count = handle.read(offset, dest);
            if (count == 0 || count > dest.size())
                throw FailedRead{file.id, IssueKind::Changed};
            work_.bytes_read.fetch_add(count, std::memory_order_relaxed);
            work_.check();
            offset += count;
            dest = dest.subspan(count);
        }
    }

    struct ReadRange {
        std::uint64_t offset, length;
    };

    void stream(const Candidate &file, ContentFile &handle, ReadRange range, HashScratch &scratch) {
        auto [offset, remaining] = range;
        while (remaining != 0) {
            const auto count = static_cast<std::size_t>(std::min<std::uint64_t>(kChunk, remaining));
            auto bytes = std::span(scratch.buffer).first(count);
            read_exact(file, handle, offset, bytes);
            scratch.hasher.update(bytes);
            offset += count;
            remaining -= count;
        }
    }

    void digest(Hashed &file, HashScratch &scratch, bool full) {
        auto handle = checked_open(file.file);
        scratch.hasher.reset();
        const auto length = file.file.info.size;
        const auto sample = static_cast<std::uint64_t>(options_.partial_bytes);
        if (full)
            stream(file.file, *handle, {0, length}, scratch);
        else {
            stream(file.file, *handle, {0, sample}, scratch);
            stream(file.file, *handle, {length - sample, sample}, scratch);
            std::array<std::byte, sizeof(length)> little_endian{};
            constexpr auto bits_per_byte = std::numeric_limits<unsigned char>::digits;
            auto encoded_length = length;
            for (auto &byte : little_endian) {
                byte = static_cast<std::byte>(encoded_length);
                encoded_length >>= bits_per_byte;
            }
            scratch.hasher.update(little_endian);
        }
        unchanged(file.file, *handle);
        file.digest = weak_hash_ ? ContentHash{} : scratch.hasher.finish();
        file.full = full;
        if (full)
            work_.files_hashed.fetch_add(1, std::memory_order_relaxed);
    }

    void hash_stage(std::vector<Hashed> &hashes, bool full) {
        if (rotational_)
            std::ranges::sort(hashes, {},
                              [](const Hashed &item) { return file_key(item.file.info); });
        work_.begin(full ? DupStage::Hash : DupStage::Sample, hashes.size());
        work_.run(
            hashes.size(), workers_, [&] { return HashScratch(options_.algo); },
            [&](std::size_t i, HashScratch &scratch) {
                auto &hashed = hashes[i];
                if (hashed.full)
                    return;
                const auto sample = static_cast<std::uint64_t>(options_.partial_bytes);
                const bool whole = full || sample == 0 || hashed.file.info.size <= 2u * sample;
                try {
                    digest(hashed, scratch, whole);
                } catch (const FailedRead &error) {
                    hashed.file.issue = error.issue;
                } catch (const IoError &error) {
                    hashed.file.issue = error.kind();
                }
            });
        std::erase_if(hashes, [&](const Hashed &item) { return skipped(item.file); });
    }

    template <class Function> auto verify_io(const Candidate &file, Function function) {
        try {
            return function();
        } catch (const IoError &error) {
            throw FailedRead{file.id, error.kind()};
        }
    }

    auto equal_contents(const Candidate &left, const Candidate &right, VerifyScratch &scratch)
        -> bool {
        auto lhs = verify_io(left, [&] { return checked_open(left); });
        auto rhs = verify_io(right, [&] { return checked_open(right); });
        bool equal = true;
        for (std::uint64_t offset = 0; equal && offset < left.info.size;) {
            const auto count =
                static_cast<std::size_t>(std::min<std::uint64_t>(kChunk, left.info.size - offset));
            const auto a = std::span(scratch.left).first(count);
            const auto b = std::span(scratch.right).first(count);
            verify_io(left, [&] { read_exact(left, *lhs, offset, a); });
            verify_io(right, [&] { read_exact(right, *rhs, offset, b); });
            equal = std::ranges::equal(a, b);
            offset += count;
        }
        verify_io(left, [&] { unchanged(left, *lhs); });
        verify_io(right, [&] { unchanged(right, *rhs); });
        return equal;
    }

    void verify(std::span<const Hashed> items, VerifyScratch &scratch) {
        std::vector<std::vector<const Hashed *>> partitions;
        for (const auto &item : items) {
            work_.check();
            bool classified = false;
            for (auto &partition : partitions) {
                while (!partition.empty()) {
                    try {
                        if (equal_contents(partition.front()->file, item.file, scratch)) {
                            partition.push_back(&item);
                            classified = true;
                        }
                        break;
                    } catch (const FailedRead &failure) {
                        report_.skipped.emplace_back(failure.id, failure.issue);
                        if (failure.id == item.file.id) {
                            classified = true;
                            break;
                        }
                        partition.erase(partition.begin());
                    }
                }
                if (classified)
                    break;
            }
            if (!classified)
                partitions.push_back({&item});
            work_.processed.fetch_add(1, std::memory_order_relaxed);
        }
        for (const auto &partition : partitions)
            if (partition.size() > 1) {
                std::vector<NodeId> ids;
                ids.reserve(partition.size());
                for (const auto *item : partition)
                    ids.push_back(item->file.id);
                add_group(*partition.front(), std::move(ids));
            }
    }

    void add_group(const Hashed &item, std::vector<NodeId> files) {
        const auto bytes = item.file.info.size;
        const auto extra = static_cast<std::uint64_t>(files.size() - 1);
        const auto remaining = std::numeric_limits<std::uint64_t>::max() - report_.wasted_bytes;
        report_.wasted_bytes += bytes > remaining / extra ? remaining : bytes * extra;
        std::ranges::sort(files);
        report_.groups.push_back({bytes, item.digest, std::move(files)});
    }

    void finish_groups(std::vector<Hashed> &hashes) {
        std::optional<VerifyScratch> scratch;
        if (options_.verify_bytes) {
            work_.begin(DupStage::Verify, hashes.size());
            scratch.emplace();
        }
        visit_groups(
            std::span(hashes), [&](const Hashed &file) { return hash_key(file); },
            [&](std::span<const Hashed> group) {
                work_.check();
                if (group.size() < 2) {
                    if (scratch)
                        work_.processed.fetch_add(group.size(), std::memory_order_relaxed);
                    return;
                }
                if (scratch)
                    verify(group, *scratch);
                else {
                    std::vector<NodeId> ids;
                    ids.reserve(group.size());
                    for (const auto &item : group)
                        ids.push_back(item.file.id);
                    add_group(group.front(), std::move(ids));
                }
            });
        std::ranges::sort(report_.groups, [](const DupGroup &left, const DupGroup &right) {
            return left.size != right.size ? left.size > right.size : left.files < right.files;
        });
    }

    // The search is scoped to the job, whose inputs outlive it.
    // NOLINTNEXTLINE(cppcoreguidelines-avoid-const-or-ref-data-members)
    const Tree &tree_;
    DupOptions options_;
    // NOLINTNEXTLINE(cppcoreguidelines-avoid-const-or-ref-data-members)
    ContentReader &reader_;
    // NOLINTNEXTLINE(cppcoreguidelines-avoid-const-or-ref-data-members)
    Work &work_;
    bool rotational_;
    unsigned workers_;
    bool weak_hash_;
    DupReport report_;
};

void require_content_source(const Tree &tree, const std::shared_ptr<ContentReader> &reader) {
    if (!reader &&
        (tree.is_snapshot() || tree.meta().foreign_names || tree.meta().mode == ScanModeUsed::Sftp))
        throw Unsupported(
            "duplicate search requires an explicit content reader for a saved or remote scan");
}

auto search_tree(const Tree &tree, std::vector<NodeId> selected, DupOptions options,
                 const std::shared_ptr<ContentReader> &reader, Work &work) -> DupReport {
    LocalReader local;
    auto &source = reader ? *reader : local;
    return Search(tree, std::move(options), source, work, false).run(std::move(selected));
}
} // namespace

struct DupJob::State {
    explicit State(std::function<DupReport(Work &)> function)
        : worker([this, function = std::move(function)] {
              try {
                  report = function(work);
              } catch (const Cancelled &) {
                  report.cancelled = true;
              } catch (...) {
                  error = std::current_exception();
              }
              {
                  const std::lock_guard lock(mutex);
                  work.stage.store(DupStage::Done, std::memory_order_release);
                  done = true;
              }
              ready.notify_all();
          }) {}

    ~State() {
        work.cancel.cancel();
        worker.join();
    }
    State(const State &) = delete;
    auto operator=(const State &) -> State & = delete;
    State(State &&) = delete;
    auto operator=(State &&) -> State & = delete;

    Work work;
    std::mutex mutex;
    std::condition_variable ready;
    DupReport report;
    std::exception_ptr error;
    bool done = false, taken = false;
    std::thread worker;
};

DupJob::DupJob(std::unique_ptr<State> state) : state_(std::move(state)) {}
DupJob::~DupJob() = default;
DupJob::DupJob(DupJob &&) noexcept = default;
auto DupJob::operator=(DupJob &&) noexcept -> DupJob & = default;

auto DupJob::progress() const -> DupProgress { return state_->work.progress(); }

auto DupJob::wait(std::chrono::milliseconds timeout) -> bool {
    std::unique_lock lock(state_->mutex);
    return state_->ready.wait_for(lock, timeout, [&] { return state_->done; });
}

auto DupJob::take_result() -> DupReport {
    std::unique_lock lock(state_->mutex);
    state_->ready.wait(lock, [&] { return state_->done; });
    if (std::exchange(state_->taken, true))
        throw std::logic_error("duplicate report was already consumed");
    if (state_->error)
        std::rethrow_exception(state_->error);
    return std::move(state_->report);
}

void DupJob::cancel() { state_->work.cancel.cancel(); }

auto start_find_duplicates(std::shared_ptr<const Tree> tree, NodeId scope, DupOptions options,
                           std::shared_ptr<ContentReader> reader) -> DupJob {
    if (!tree)
        throw std::invalid_argument("duplicate search requires a tree");
    return DupJob(std::make_unique<DupJob::State>([tree = std::move(tree), scope,
                                                   options = std::move(options),
                                                   reader = std::move(reader)](Work &work) mutable {
        require_content_source(*tree, reader);
        Selection selection(options, work);
        selection.collect(*tree, scope);
        return search_tree(*tree, selection.take(), std::move(options), reader, work);
    }));
}

auto start_find_duplicates(std::shared_ptr<TreeHandle> tree, NodeId scope, DupOptions options,
                           std::shared_ptr<ContentReader> reader,
                           std::shared_ptr<FsBackend> backend) -> DupJob {
    if (!tree)
        throw std::invalid_argument("duplicate search requires a tree handle");
    return DupJob(std::make_unique<DupJob::State>(
        [tree = std::move(tree), scope, options = std::move(options), reader = std::move(reader),
         backend = std::move(backend)](Work &work) mutable {
            Selection selection(options, work);
            const auto snapshot = tree->read([&](const Tree &value) {
                require_content_source(value, reader);
                selection.collect(value, scope);
                return value.is_snapshot();
            });
            selection.resolve(*tree, backend.get(), snapshot);
            return tree->read([&](const Tree &value) {
                return search_tree(value, selection.take(), std::move(options), reader, work);
            });
        }));
}

auto detail::find_duplicates_with_weak_hash(const Tree &tree, NodeId scope, DupOptions options,
                                            ContentReader &reader) -> DupReport {
    Work work;
    Selection selection(options, work);
    selection.collect(tree, scope);
    return Search(tree, std::move(options), reader, work, true).run(selection.take());
}
} // namespace dafree
