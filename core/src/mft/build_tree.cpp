#include "dafree/mft.hpp"
#include "dafree/model.hpp"
#include "dafree/scan.hpp"

#include "../scan/glob.hpp"
#include "index.hpp"

#include <algorithm>
#include <array>
#include <limits>
#include <optional>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace dafree {
namespace {

constexpr unsigned kFileReferenceRecordBits = 48;
constexpr std::uint32_t kNtfsReparsePointAttribute = 0x400;
// Offline, recall on open and recall on data access.
constexpr std::uint32_t kNtfsRecallAttributes = 0x1000 | 0x40000 | 0x400000;
constexpr std::uint64_t reference_mask = UINT64_C(0x0000ffffffffffff);
constexpr std::uint64_t kRootRecord = 5;
constexpr char32_t kInvalidUtf8ByteBase = 0x110000;
constexpr std::string_view kWindowsExtendedUncPrefix = "//?/UNC/";
constexpr std::string_view kWindowsExtendedPathPrefix = "//?/";

auto saturated(std::uint64_t left, std::uint64_t right) -> std::uint64_t {
    const auto maximum = std::numeric_limits<std::uint64_t>::max();
    return right > maximum - left ? maximum : left + right;
}

auto folded(std::string_view text) -> std::string {
    std::string result;
    result.reserve(text.size());
    for (std::size_t position = 0; position < text.size();) {
        const auto value = detail::next_codepoint(text, position);
        if (value >= kInvalidUtf8ByteBase)
            result.push_back(static_cast<char>(value - kInvalidUtf8ByteBase));
        else
            mft_detail::append_utf8(result, detail::fold_codepoint(value));
    }
    return result;
}

// The path join interface specifies parent first and child name second.
// NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
auto joined(std::string_view parent, std::string_view name) -> std::string {
    std::string result(parent);
    if (!result.empty() && result.back() != '/' && result.back() != '\\') {
#ifdef _WIN32
        result.push_back('\\');
#else
        result.push_back('/');
#endif
    }
    result.append(name);
    return result;
}

struct NormalPath {
    std::string text;
    bool absolute = false;
};

auto normalize(std::string_view input) -> NormalPath {
    if (input.find('\0') != std::string_view::npos)
        throw ScanError(ScanError::Code::InvalidTarget, "MFT paths cannot contain NUL");
    std::string path(input);
    std::replace(path.begin(), path.end(), '\\', '/');
    if (path.starts_with(kWindowsExtendedUncPrefix))
        path = "//" + path.substr(kWindowsExtendedUncPrefix.size());
    else if (path.starts_with(kWindowsExtendedPathPrefix))
        path.erase(0, kWindowsExtendedPathPrefix.size());
    std::size_t start = 0;
    std::string prefix;
    if (path.size() >= 3 && path[1] == ':' && path[2] == '/') {
        prefix = path.substr(0, 3);
        start = 3;
    } else if (path.starts_with('/')) {
        prefix = "/";
        start = 1;
    }
    std::vector<std::string_view> components;
    while (start < path.size()) {
        const auto slash = path.find('/', start);
        const auto end = slash == std::string::npos ? path.size() : slash;
        const auto component = std::string_view(path).substr(start, end - start);
        if (component == "..") {
            if (components.empty())
                throw ScanError(ScanError::Code::InvalidTarget, "MFT path escapes its root");
            components.pop_back();
        } else if (!component.empty() && component != ".")
            components.push_back(component);
        start = end == path.size() ? end : end + 1;
    }
    const bool absolute = !prefix.empty();
    for (const auto component : components) {
        if (!prefix.empty() && !prefix.ends_with('/'))
            prefix.push_back('/');
        prefix.append(component);
    }
    return {std::move(prefix), absolute};
}

auto under(std::string_view path, std::string_view parent) -> std::optional<std::size_t> {
    if (!path.starts_with(parent))
        return std::nullopt;
    if (path.size() == parent.size() || parent.ends_with('/') || path[parent.size()] == '/')
        return parent.size();
    return std::nullopt;
}

class Reporter {
  public:
    Reporter(ScanMeta &meta, IssueSink &sink, std::string_view root)
        : meta_(meta), sink_(sink), root_(root) {}

    void emit(std::uint64_t record, IssueKind kind, std::string message) {
        ScanIssue issue{joined(root_, "$MFT:" + std::to_string(record)), kind, std::move(message)};
        auto &summary = meta_.issues;
        summary.total = saturated(summary.total, 1);
        auto &count = summary.counts.at(static_cast<std::size_t>(kind));
        count = saturated(count, 1);
        if (summary.first.size() < detail::kRetainedIssueLimit)
            summary.first.push_back(issue);
        else
            summary.overflow = saturated(summary.overflow, 1);
        if (sink_)
            sink_(std::move(issue));
    }

  private:
    // ScanMeta is borrowed for the scan lifetime.
    // NOLINTNEXTLINE(cppcoreguidelines-avoid-const-or-ref-data-members)
    ScanMeta &meta_;
    // The caller-owned sink outlives synchronous reporting.
    // NOLINTNEXTLINE(cppcoreguidelines-avoid-const-or-ref-data-members)
    IssueSink &sink_;
    std::string root_;
};

/// One record number in ascending order; conflicting copies leave no usable record.
struct Slot {
    std::uint64_t number;
    const mft_detail::IndexedRecord *record;
};

auto ordered_slots(const mft_detail::IndexData &index) -> std::vector<Slot> {
    constexpr unsigned kRadixDigitBits = std::numeric_limits<unsigned char>::digits;
    constexpr unsigned kRadixValueBits = std::numeric_limits<std::uint64_t>::digits;
    constexpr std::size_t kRadixBucketCount = std::size_t{1} << kRadixDigitBits;
    constexpr std::uint64_t kRadixDigitMask = kRadixBucketCount - 1;
    std::size_t total = 0;
    for (const auto &batch : index.batches)
        for (const auto &block : batch.records.blocks())
            total += block.size();
    std::vector<Slot> slots;
    slots.reserve(total);
    std::uint64_t used_bits = 0;
    for (const auto &batch : index.batches)
        for (const auto &block : batch.records.blocks())
            for (const auto &record : block) {
                slots.push_back({record.number, &record});
                used_bits |= record.number;
            }
    std::vector<Slot> scratch(slots.size());
    for (unsigned shift = 0; shift < kRadixValueBits && (used_bits >> shift) != 0;
         shift += kRadixDigitBits) {
        std::array<std::size_t, kRadixBucketCount> counts{};
        for (const auto &slot : slots)
            ++counts.at(static_cast<std::size_t>((slot.number >> shift) & kRadixDigitMask));
        std::size_t offset = 0;
        for (auto &count : counts) {
            const auto size = count;
            count = offset;
            offset += size;
        }
        for (const auto &slot : slots)
            scratch[counts.at(
                static_cast<std::size_t>((slot.number >> shift) & kRadixDigitMask))++] = slot;
        slots.swap(scratch);
    }
    std::size_t output = 0;
    for (const auto &slot : slots) {
        if (output != 0 && slots[output - 1].number == slot.number)
            slots[output - 1].record = nullptr;
        else
            slots[output++] = slot;
    }
    slots.resize(output);
    return slots;
}

using mft_detail::ReparseKind;
using EntityId = std::uint32_t;
constexpr EntityId no_entity = std::numeric_limits<EntityId>::max();

/// Find the uncommon details of a record by its number.
class ExtraLookup {
  public:
    explicit ExtraLookup(const mft_detail::IndexData &index) {
        for (const auto &batch : index.batches)
            for (const auto &extra : batch.extras)
                sorted_.push_back(&extra);
        std::ranges::sort(sorted_, {}, &mft_detail::RecordExtra::number);
    }

    [[nodiscard]] auto of(const mft_detail::IndexedRecord &record) const
        -> const mft_detail::RecordExtra & {
        static const mft_detail::RecordExtra none;
        if (!record.has_extra)
            return none;
        return **std::ranges::lower_bound(sorted_, record.number, {},
                                          &mft_detail::RecordExtra::number);
    }

  private:
    std::vector<const mft_detail::RecordExtra *> sorted_;
};

/// All files and folders. Only a few have extension records, so those are kept apart.
class Entities {
  public:
    explicit Entities(const mft_detail::IndexData &index) : extras_(index) {}

    void reserve(std::size_t count) { bases_.reserve(count); }
    [[nodiscard]] auto size() const -> std::size_t { return bases_.size(); }
    void add(const mft_detail::IndexedRecord *record) { bases_.push_back(record); }
    void extend(EntityId id, const mft_detail::IndexedRecord *record) {
        extensions_[id].push_back(record);
    }

    [[nodiscard]] auto base(EntityId id) const -> const mft_detail::IndexedRecord & {
        return *bases_[id];
    }
    [[nodiscard]] auto extra(const mft_detail::IndexedRecord &record) const
        -> const mft_detail::RecordExtra & {
        return extras_.of(record);
    }
    [[nodiscard]] auto directory(EntityId id) const -> bool { return bases_[id]->directory; }
    [[nodiscard]] auto reparse(EntityId id) const -> bool {
        return reparse_[id] != ReparseKind::None;
    }
    [[nodiscard]] auto reparse_kind(EntityId id) const -> ReparseKind { return reparse_[id]; }

    /// Visit the base record first and then the extensions by record number.
    template <class Visit> void each_record(EntityId id, const Visit &visit) const {
        visit(*bases_[id]);
        if (extensions_.empty())
            return;
        if (const auto found = extensions_.find(id); found != extensions_.end())
            for (const auto *record : found->second)
                visit(*record);
    }

    [[nodiscard]] auto standard(EntityId id) const -> const mft_detail::IndexedRecord * {
        const mft_detail::IndexedRecord *result = nullptr;
        each_record(id, [&](const auto &record) {
            if (!result && record.has_standard)
                result = &record;
        });
        return result;
    }

    void find_reparse_points() {
        reparse_.resize(bases_.size());
        for (EntityId id = 0; id < bases_.size(); ++id) {
            const auto *const information = standard(id);
            auto kind = information != nullptr &&
                                (information->attributes & kNtfsReparsePointAttribute) != 0
                            ? ReparseKind::Unknown
                            : ReparseKind::None;
            each_record(id, [&](const auto &record) {
                if (kind == ReparseKind::None || kind == ReparseKind::Unknown)
                    kind = std::max(kind, record.reparse);
            });
            // Items of a cloud provider are ordinary once they are on this computer.
            if (kind == ReparseKind::Cloud &&
                (information == nullptr || (information->attributes & kNtfsRecallAttributes) == 0))
                kind = ReparseKind::None;
            reparse_[id] = kind;
        }
    }

  private:
    std::vector<const mft_detail::IndexedRecord *> bases_;
    std::unordered_map<EntityId, std::vector<const mft_detail::IndexedRecord *>> extensions_;
    std::vector<ReparseKind> reparse_;
    ExtraLookup extras_;
};

struct Sizes {
    std::uint64_t size = 0, alloc = 0;
};

/// Add the ordinary contents once and, on request, each differently named stream once.
auto sizes_of(const Entities &entities, EntityId id, bool include_ads) -> Sizes {
    Sizes result;
    bool contents_seen = false;
    std::optional<std::unordered_set<std::string>> named_seen;
    entities.each_record(id, [&](const mft_detail::IndexedRecord &record) {
        if (record.has_contents && !contents_seen) {
            contents_seen = true;
            result.size = saturated(result.size, record.size);
            result.alloc = saturated(result.alloc, record.alloc);
        }
        if (!include_ads)
            return;
        for (const auto &stream : entities.extra(record).streams) {
            if (!named_seen)
                named_seen.emplace();
            if (!named_seen->insert(folded(stream.name)).second)
                continue;
            result.size = saturated(result.size, stream.size);
            result.alloc = saturated(result.alloc, stream.alloc);
        }
    });
    return result;
}

/// One folder entry. Its parent is known from its position in Graph::edges.
struct Edge {
    const char *text = nullptr;
    EntityId child = no_entity;
    std::uint16_t length = 0;
    bool metafile = false, blocked = false;

    [[nodiscard]] auto name() const -> std::string_view { return {text, length}; }
};

/// Find entities by record number, directly while numbers are about as dense as on a volume.
class NumberMap {
  public:
    NumberMap(std::uint64_t largest, std::size_t count) {
        constexpr std::uint64_t slack = 65'536, sparseness = 8;
        if (largest < slack + count * sparseness)
            direct_.assign(static_cast<std::size_t>(largest) + 1, no_entity);
        else
            sparse_.reserve(count);
    }

    void add(std::uint64_t number, EntityId entity) {
        if (direct_.empty())
            sparse_.emplace(number, entity);
        else
            direct_[static_cast<std::size_t>(number)] = entity;
    }

    [[nodiscard]] auto find(std::uint64_t number) const -> EntityId {
        if (direct_.empty()) {
            const auto found = sparse_.find(number);
            return found == sparse_.end() ? no_entity : found->second;
        }
        return number < direct_.size() ? direct_[static_cast<std::size_t>(number)] : no_entity;
    }

  private:
    std::vector<EntityId> direct_;
    std::unordered_map<std::uint64_t, EntityId> sparse_;
};

struct Graph {
    explicit Graph(const mft_detail::IndexData &index) : entities(index) {}

    Entities entities;
    std::vector<std::uint32_t> offsets;
    std::vector<Edge> edges;
    EntityId root = no_entity;
};

struct NameKey {
    std::uint64_t parent;
    std::string_view name;
    auto operator==(const NameKey &) const -> bool = default;
};

struct NameHash {
    auto operator()(const NameKey &value) const -> std::size_t {
        return std::hash<std::uint64_t>{}(value.parent) ^
               (std::hash<std::string_view>{}(value.name) << 1);
    }
};

/// Collect one entity's distinct names without the DOS aliases of long names.
class NameFilter {
  public:
    auto select(const Entities &entities, EntityId id) -> std::span<const mft_detail::IndexedName> {
        names_.clear();
        entities.each_record(id, [&](const auto &record) {
            if (record.has_name)
                names_.push_back(record.name());
            const auto more = entities.extra(record).names;
            names_.insert(names_.end(), more.begin(), more.end());
        });
        if (names_.size() < 2)
            return names_;
        // Nearly every file has one or two names. Sets keep crafted volumes linear.
        constexpr std::size_t few = 16;
        if (names_.size() > few) {
            select_many();
            return names_;
        }
        kept_.clear();
        for (const auto &name : names_) {
            const auto same_parent = [&](const auto &other) { return other.parent == name.parent; };
            const bool alias =
                name.name_space == 2 && std::ranges::any_of(names_, [&](const auto &other) {
                    return mft_detail::long_name(other) && same_parent(other);
                });
            const bool repeated = std::ranges::any_of(kept_, [&](const auto &other) {
                return same_parent(other) && other.name() == name.name();
            });
            if (!alias && !repeated)
                kept_.push_back(name);
        }
        return kept_;
    }

  private:
    void select_many() {
        std::unordered_set<std::uint64_t> long_parents;
        for (const auto &name : names_)
            if (mft_detail::long_name(name))
                long_parents.insert(name.parent);
        std::unordered_set<NameKey, NameHash> seen;
        std::erase_if(names_, [&](const auto &name) {
            return (name.name_space == 2 && long_parents.contains(name.parent)) ||
                   !seen.insert({name.parent, name.name()}).second;
        });
    }

    std::vector<mft_detail::IndexedName> names_, kept_;
};

auto make_graph(const mft_detail::IndexData &index, Reporter &reporter) -> Graph {
    Graph graph(index);
    const auto slots = ordered_slots(index);
    if (slots.size() >= no_entity)
        throw ScanError(ScanError::Code::InvalidTarget, "MFT has too many records");
    graph.entities.reserve(slots.size());
    NumberMap by_number(slots.empty() ? 0 : slots.back().number, slots.size());
    for (const auto &[number, record] : slots) {
        if (!record || record->malformed) {
            reporter.emit(number, IssueKind::Other,
                          record ? "malformed MFT record" : "conflicting MFT record number");
            continue;
        }
        if (!record->extension) {
            by_number.add(number, static_cast<EntityId>(graph.entities.size()));
            graph.entities.add(record);
        }
    }
    for (const auto &[number, record] : slots) {
        if (!record || record->malformed || !record->extension)
            continue;
        const auto reference = graph.entities.extra(*record).base_record;
        const auto base = by_number.find(reference & reference_mask);
        if (base == no_entity ||
            graph.entities.base(base).sequence != reference >> kFileReferenceRecordBits) {
            reporter.emit(number, IssueKind::Orphaned, "MFT extension base is absent or stale");
            continue;
        }
        graph.entities.extend(base, record);
    }
    graph.root = by_number.find(kRootRecord);
    if (graph.root == no_entity || !graph.entities.directory(graph.root))
        throw ScanError(ScanError::Code::InvalidTarget, "MFT directory record 5 is unavailable");
    graph.entities.find_reparse_points();
    struct Entry {
        Edge edge;
        EntityId parent;
    };
    std::vector<Entry> entries;
    entries.reserve(graph.entities.size());
    std::vector<bool> reported(graph.entities.size());
    NameFilter filter;
    for (EntityId child = 0; child < graph.entities.size(); ++child) {
        if (child == graph.root)
            continue;
        const auto number = graph.entities.base(child).number;
        for (const auto &item : filter.select(graph.entities, child)) {
            const auto name = item.name();
            if (name.empty() || name == "." || name == ".." ||
                name.find_first_of("/\\") != std::string_view::npos ||
                name.find('\0') != std::string_view::npos) {
                reporter.emit(number, IssueKind::InvalidName, "invalid MFT entry name");
                reported[child] = true;
                continue;
            }
            const auto parent = by_number.find(item.parent & reference_mask);
            if (parent == no_entity || !graph.entities.directory(parent) ||
                graph.entities.base(parent).sequence != item.parent >> kFileReferenceRecordBits) {
                reporter.emit(number, IssueKind::Orphaned, "MFT parent is absent or stale");
                reported[child] = true;
                continue;
            }
            const bool metafile =
                number < 16 || (parent == graph.root && folded(name) == "$extend");
            entries.push_back({{item.text, child, item.length, metafile, false}, parent});
        }
    }
    if (entries.size() >= no_entity)
        throw ScanError(ScanError::Code::InvalidTarget, "MFT has too many names");
    // Two counting-sort passes group direct children without record-number-sized arrays.
    graph.offsets.resize(graph.entities.size() + 1);
    for (const auto &entry : entries)
        ++graph.offsets[entry.parent + 1];
    for (std::size_t position = 1; position < graph.offsets.size(); ++position)
        graph.offsets[position] += graph.offsets[position - 1];
    auto cursor = graph.offsets;
    graph.edges.resize(entries.size());
    for (const auto &entry : entries)
        graph.edges[cursor[entry.parent]++] = entry.edge;
    std::vector<Entry>().swap(entries);

    std::vector<bool> reachable(graph.entities.size()), directories(graph.entities.size());
    std::vector<EntityId> queue{graph.root};
    reachable[graph.root] = directories[graph.root] = true;
    for (std::size_t position = 0; position < queue.size(); ++position) {
        const auto parent = queue[position];
        for (auto offset = graph.offsets[parent]; offset < graph.offsets[parent + 1]; ++offset) {
            const auto &edge = graph.edges[offset];
            reachable[edge.child] = true;
            if (graph.entities.directory(edge.child) && !directories[edge.child]) {
                directories[edge.child] = true;
                queue.push_back(edge.child);
            }
        }
    }
    for (EntityId id = 0; id < graph.entities.size(); ++id)
        if (!reachable[id] && !reported[id])
            reporter.emit(graph.entities.base(id).number, IssueKind::Orphaned,
                          "MFT record is not reachable from the volume root");
    // Structural reachability is separate from traversal: skipping a reparse point
    // intentionally must not turn its indexed descendants into alleged orphans.
    std::fill(directories.begin(), directories.end(), false);
    directories[graph.root] = true;
    queue.resize(1);
    for (std::size_t position = 0; position < queue.size(); ++position) {
        const auto parent = queue[position];
        if (graph.entities.reparse(parent))
            continue;
        for (auto offset = graph.offsets[parent]; offset < graph.offsets[parent + 1]; ++offset) {
            auto &edge = graph.edges[offset];
            if (!graph.entities.directory(edge.child))
                continue;
            if (directories[edge.child]) {
                edge.blocked = true;
                reporter.emit(graph.entities.base(edge.child).number, IssueKind::SymlinkLoop,
                              "MFT directory was already visited");
            } else {
                directories[edge.child] = true;
                queue.push_back(edge.child);
            }
        }
    }
    return graph;
}

struct Selection {
    EntityId entity;
    std::string path;
    bool metafile = false;
};

auto select(const Graph &graph, std::string_view root, std::optional<std::string_view> subtree)
    -> Selection {
    const auto normalized_root = normalize(root);
    if (!normalized_root.absolute)
        throw ScanError(ScanError::Code::InvalidTarget, "MFT volume root must be absolute");
    Selection selected{graph.root, std::string(root), false};
    if (!subtree)
        return selected;
    auto relative = normalize(subtree.value());
    if (relative.absolute) {
        const auto key_root = folded(normalized_root.text);
        const auto key_path = folded(relative.text);
        const auto start = under(key_path, key_root);
        if (!start)
            throw ScanError(ScanError::Code::InvalidTarget,
                            "MFT subtree is outside the volume root");
        relative.text = key_path.substr(start.value());
    }
    std::size_t position = 0;
    while (position < relative.text.size()) {
        if (relative.text[position] == '/') {
            ++position;
            continue;
        }
        const auto slash = relative.text.find('/', position);
        const auto end = slash == std::string::npos ? relative.text.size() : slash;
        const auto component =
            folded(std::string_view(relative.text).substr(position, end - position));
        const Edge *match = nullptr;
        if (!graph.entities.reparse(selected.entity))
            for (auto offset = graph.offsets[selected.entity];
                 offset < graph.offsets[selected.entity + 1]; ++offset) {
                const auto &edge = graph.edges[offset];
                if (!edge.blocked && folded(edge.name()) == component) {
                    match = &edge;
                    break;
                }
            }
        if (!match)
            throw ScanError(ScanError::Code::InvalidTarget, "MFT subtree was not found");
        selected.entity = match->child;
        selected.path = joined(selected.path, match->name());
        selected.metafile = selected.metafile || match->metafile;
        position = end;
    }
    return selected;
}

class Exclusions {
  public:
    Exclusions(const ExcludeRules &rules, std::string_view root)
        : hidden_(rules.hidden), system_(rules.system) {
        if (rules.paths.empty() && rules.globs.empty())
            return;
        ExcludeRules translated;
        const auto key_root = folded(normalize(root).text);
        for (const auto &path : rules.paths) {
            NormalPath normalized;
            try {
                normalized = normalize(path);
            } catch (const ScanError &error) {
                throw ExcludeError(path, error.what());
            }
            if (!normalized.absolute)
                throw ExcludeError(path, "excluded paths must be absolute");
            const auto key = folded(normalized.text);
            if (under(key_root, key))
                translated.paths.push_back(anchor());
            else if (const auto offset = under(key, key_root)) {
                auto relative = key.substr(offset.value());
                if (!relative.empty() && relative.front() != '/')
                    relative.insert(relative.begin(), '/');
                translated.paths.push_back(anchor() + relative);
            }
        }
        for (const auto &glob : rules.globs)
            translated.globs.push_back(folded(glob));
        compiled_ = CompiledExcludes::compile(translated, anchor());
    }

    [[nodiscard]] auto needs_paths() const -> bool { return compiled_.has_value(); }

    [[nodiscard]] auto excluded(std::string_view relative, std::string_view name,
                                std::uint16_t flags) const -> bool {
        if ((hidden_ && (flags & kHidden) != 0) || (system_ && (flags & kSystem) != 0))
            return true;
        if (!compiled_)
            return false;
        RawEntry entry;
        entry.kind = (flags & kDir) != 0 ? EntryKind::Dir : EntryKind::File;
        return compiled_->excluded(folded(relative), folded(name), entry);
    }

  private:
    static auto anchor() -> std::string {
#ifdef _WIN32
        return "C:/mft";
#else
        return "/mft";
#endif
    }

    bool hidden_, system_;
    std::optional<CompiledExcludes> compiled_;
};

// FILE_ATTRIBUTE bit values are the NTFS on-disk contract.
// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers)
auto flags_of(const Entities &entities, EntityId id, bool metafile) -> std::uint16_t {
    unsigned flags = entities.directory(id) ? kDir : 0;
    const auto *const standard = entities.standard(id);
    const auto attributes = standard ? standard->attributes : 0;
    if (attributes & 0x2)
        flags |= kHidden;
    if (attributes & 0x4)
        flags |= kSystem;
    if (attributes & 0x200)
        flags |= kSparse;
    if (attributes & 0x800)
        flags |= kCompressed;
    if (attributes & (0x1000 | 0x40000 | 0x400000))
        flags |= kCloudPlaceholder;
    // Match the directory enumeration, where only junctions remain folders.
    switch (entities.reparse_kind(id)) {
    case ReparseKind::None:
        break;
    case ReparseKind::Unknown:
    case ReparseKind::MountPoint:
        flags |= kReparse;
        break;
    case ReparseKind::Symlink:
        flags = (flags & ~unsigned{kDir}) | kSymlink;
        break;
    case ReparseKind::Cloud:
        flags = (flags & ~unsigned{kDir}) | kCloudPlaceholder;
        break;
    case ReparseKind::Other:
        flags = (flags & ~unsigned{kDir}) | kReparse;
        break;
    }
    if (metafile)
        flags |= kHidden | kSystem;
    return static_cast<std::uint16_t>(flags);
}
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers)

auto node_for(const Entities &entities, EntityId id, std::string_view name, std::uint16_t flags,
              bool include_ads) -> TreeBuilder::NewNode {
    const auto sizes = sizes_of(entities, id, include_ads);
    const auto *const standard = entities.standard(id);
    return {name,
            flags,
            sizes.size,
            sizes.alloc,
            standard ? standard->modified : 0,
            standard ? standard->created : 0,
            standard ? standard->accessed : 0,
            std::nullopt};
}

/// Copy selected parts of one volume into a tree. Hard links are detected across all of them.
class Population {
  public:
    Population(const Graph &graph, const ScanOptions &options, TreeBuilder &builder,
               MftAppended &totals)
        : graph_(graph), options_(options), builder_(builder), totals_(totals),
          seen_files_(graph.entities.size()), seen_dirs_(graph.entities.size()) {}

    [[nodiscard]] auto root(const Selection &selected) const -> TreeBuilder::NewNode {
        const auto &entities = graph_.entities;
        return node_for(entities, selected.entity, selected.path,
                        flags_of(entities, selected.entity, selected.metafile),
                        options_.include_ads);
    }

    void add(const Selection &selected, NodeId root) {
        const auto &entities = graph_.entities;
        const Exclusions exclusions(options_.exclude, selected.path);
        std::vector<Pending> queue;
        // Only path rules need each folder's path, so ordinary scans do not store them.
        std::vector<std::string> paths;
        if (entities.directory(selected.entity)) {
            seen_dirs_[selected.entity] = true;
            if (!entities.reparse(selected.entity)) {
                queue.push_back({selected.entity, root, selected.metafile});
                if (exclusions.needs_paths())
                    paths.emplace_back();
            }
        } else
            seen_files_[selected.entity] = true;
        for (std::size_t position = 0; position < queue.size(); ++position) {
            // Copy because appending child directories may reallocate the queue.
            const auto parent = queue[position];
            std::vector<TreeBuilder::NewNode> children;
            struct Child {
                std::size_t offset;
                EntityId entity;
                std::string relative;
                bool metafile;
            };
            std::vector<Child> directories;
            for (auto offset = graph_.offsets[parent.entity];
                 offset < graph_.offsets[parent.entity + 1]; ++offset) {
                const auto &edge = graph_.edges[offset];
                const bool directory = entities.directory(edge.child);
                if (edge.blocked)
                    continue;
                const bool metafile = parent.metafile || edge.metafile;
                if (metafile && !options_.show_ntfs_metafiles)
                    continue;
                auto flags = flags_of(entities, edge.child, metafile);
                std::string relative;
                if (exclusions.needs_paths()) {
                    relative = paths[position];
                    if (!relative.empty())
                        relative.push_back('/');
                    relative.append(edge.name());
                }
                if (exclusions.excluded(relative, edge.name(), flags))
                    continue;
                if (directory) {
                    if (seen_dirs_[edge.child])
                        continue;
                    seen_dirs_[edge.child] = true;
                } else {
                    if (seen_files_[edge.child] && options_.hardlinks == HardlinkMode::Dedup)
                        flags = static_cast<std::uint16_t>(flags | kHardlinkDup);
                    seen_files_[edge.child] = true;
                }
                if (directory && !entities.reparse(edge.child))
                    directories.push_back(
                        {children.size(), edge.child, std::move(relative), metafile});
                children.push_back(
                    node_for(entities, edge.child, edge.name(), flags, options_.include_ads));
                count(children.back());
            }
            const auto [first, last] = builder_.add_children(parent.node, children);
            (void)last;
            for (auto &directory : directories) {
                queue.push_back({directory.entity, first + static_cast<NodeId>(directory.offset),
                                 directory.metafile});
                if (exclusions.needs_paths())
                    paths.push_back(std::move(directory.relative));
            }
        }
    }

  private:
    struct Pending {
        EntityId entity;
        NodeId node;
        bool metafile;
    };

    void count(const TreeBuilder::NewNode &node) {
        if ((node.flags & kDir) != 0) {
            ++totals_.dirs;
            return;
        }
        ++totals_.files;
        if ((node.flags & kHardlinkDup) == 0) {
            totals_.size = saturated(totals_.size, node.size);
            totals_.alloc = saturated(totals_.alloc, node.alloc);
        }
    }

    // All of these outlive the synchronous call that uses this helper.
    // NOLINTBEGIN(cppcoreguidelines-avoid-const-or-ref-data-members)
    const Graph &graph_;
    const ScanOptions &options_;
    TreeBuilder &builder_;
    MftAppended &totals_;
    // NOLINTEND(cppcoreguidelines-avoid-const-or-ref-data-members)
    std::vector<bool> seen_files_, seen_dirs_;
};

void check_request(bool has_index, const ScanOptions &options) {
    if (options.follow_symlinks)
        throw ScanError(ScanError::Code::UnsupportedMode,
                        "MFT scanning cannot follow reparse points");
    if (!has_index)
        throw ScanError(ScanError::Code::InvalidTarget, "MFT index is empty");
}

void describe_root(Node &node, const TreeBuilder::NewNode &metadata) {
    node.flags = metadata.flags;
    node.size = metadata.size;
    node.alloc = metadata.alloc;
    node.mtime = metadata.mtime;
    node.btime = metadata.btime;
    node.atime = metadata.atime;
}

} // namespace

auto build_tree_from_mft(const MftIndex &index, std::string_view root_path,
                         std::optional<std::string_view> subtree, const ScanOptions &options,
                         IssueSink &sink) -> Tree {
    check_request(index.data_ != nullptr, options);
    ScanMeta meta;
    meta.mode = ScanModeUsed::Mft;
    meta.options = options;
    Reporter reporter(meta, sink, root_path);
    const auto graph = make_graph(*index.data_, reporter);
    const auto selected = select(graph, root_path, subtree);
    meta.options.targets = {selected.path};
    TreeBuilder builder({selected.path});
    MftAppended totals;
    Population population(graph, options, builder, totals);
    describe_root(builder.tree_.nodes_[1], population.root(selected));
    builder.tree_.nodes_[1].ext_id =
        builder.tree_.exts_.intern(selected.path, graph.entities.directory(selected.entity));
    population.add(selected, 1);
    return std::move(builder).finish(std::move(meta));
}

auto append_mft(const MftIndex &index, std::string_view root_path,
                std::span<const MftTarget> targets, const ScanOptions &options,
                TreeBuilder &builder) -> MftAppended {
    check_request(index.data_ != nullptr, options);
    ScanMeta meta;
    IssueSink sink;
    Reporter reporter(meta, sink, root_path);
    const auto graph = make_graph(*index.data_, reporter);
    std::vector<Selection> selections;
    selections.reserve(targets.size());
    for (const auto &target : targets)
        selections.push_back(select(graph, root_path, target.path));
    MftAppended totals;
    Population population(graph, options, builder, totals);
    for (std::size_t position = 0; position < targets.size(); ++position) {
        // The root keeps the name that the user asked for.
        describe_root(builder.tree_.nodes_[targets[position].root],
                      population.root(selections[position]));
        population.add(selections[position], targets[position].root);
    }
    totals.issues = std::move(meta.issues);
    return totals;
}

} // namespace dafree
