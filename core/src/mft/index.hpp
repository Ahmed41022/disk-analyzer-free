#pragma once

#include "dafree/mft.hpp"

#include <algorithm>
#include <memory>
#include <string>
#include <vector>

namespace dafree::mft_detail {

void append_utf8(std::string &output, char32_t value);

/// Append-only storage whose elements never move, even when its owner is moved.
template <class T> class BlockArena {
  public:
    /// Copy adjacent values and return where they are kept.
    auto store(std::span<const T> values) -> const T * {
        if (values.empty())
            return nullptr;
        if (capacity_ - used_ < values.size()) {
            capacity_ = std::max(kBlockBytes / sizeof(T), values.size());
            used_ = 0;
            // Stable blocks need owning dynamic arrays.
            // NOLINTNEXTLINE(cppcoreguidelines-avoid-c-arrays,modernize-avoid-c-arrays)
            blocks_.push_back(std::make_unique_for_overwrite<T[]>(capacity_));
        }
        auto *const target = std::span(blocks_.back().get(), capacity_).subspan(used_).data();
        std::copy(values.begin(), values.end(), target);
        used_ += values.size();
        return target;
    }

  private:
    static constexpr std::size_t kBlockBytes = 65'536;
    // NOLINTNEXTLINE(cppcoreguidelines-avoid-c-arrays,modernize-avoid-c-arrays)
    std::vector<std::unique_ptr<T[]>> blocks_;
    std::size_t used_ = 0, capacity_ = 0;
};

/// A name in the batch's text storage. NTFS names are at most 255 UTF-16 units.
struct IndexedName {
    std::uint64_t parent = 0;
    const char *text = nullptr;
    std::uint16_t length = 0;
    std::uint8_t name_space = 0;

    [[nodiscard]] auto name() const -> std::string_view { return {text, length}; }
};

/// A named (alternate) data stream; the ordinary contents are part of the record.
struct IndexedStream {
    std::string_view name;
    std::uint64_t size, alloc;
};

/// Details that few records have: continuations, more names and alternate streams.
struct RecordExtra {
    std::uint64_t number = 0, base_record = 0;
    std::span<const IndexedName> names;
    std::span<const IndexedStream> streams;
};

/// How an entry with a reparse attribute appears, following the directory enumeration.
enum class ReparseKind : std::uint8_t { None, Unknown, Symlink, MountPoint, Cloud, Other };

/// The common case of one record. Millions exist at once, so names are stored in place.
struct IndexedRecord {
    std::uint64_t number = 0;
    std::uint64_t size = 0, alloc = 0;
    std::uint64_t name_parent = 0;
    const char *name_text = nullptr;
    std::uint32_t modified = 0, created = 0, accessed = 0;
    std::uint32_t attributes = 0;
    std::uint16_t name_length = 0;
    std::uint16_t sequence = 0;
    std::uint8_t name_space = 0;
    bool directory : 1 = false;
    bool malformed : 1 = false;
    bool has_standard : 1 = false;
    bool has_contents : 1 = false;
    bool has_name : 1 = false;
    /// The remaining details are in a RecordExtra with the same number.
    bool has_extra : 1 = false;
    /// The record continues another record.
    bool extension : 1 = false;

    ReparseKind reparse = ReparseKind::None;

    [[nodiscard]] auto name() const -> IndexedName {
        return {name_parent, name_text, name_length, name_space};
    }
};
static_assert(sizeof(IndexedRecord) == 64);

/// Fixed blocks of records, which need no spare capacity and never move.
class RecordBlocks {
  public:
    void push_back(const IndexedRecord &record) {
        if (blocks_.empty() || blocks_.back().size() == kBlockRecords) {
            blocks_.emplace_back();
            blocks_.back().reserve(kBlockRecords);
        }
        blocks_.back().push_back(record);
    }

    [[nodiscard]] auto blocks() const -> const std::vector<std::vector<IndexedRecord>> & {
        return blocks_;
    }

  private:
    static constexpr std::size_t kBlockRecords = 4096;
    std::vector<std::vector<IndexedRecord>> blocks_;
};

/// One parser's records with the storage that their names and streams refer to.
struct IndexBatch {
    RecordBlocks records;
    std::vector<RecordExtra> extras;
    BlockArena<IndexedName> names;
    BlockArena<IndexedStream> streams;
    BlockArena<char> text;
};

struct IndexData {
    /// The first batch receives new records; merging adds complete batches.
    std::vector<IndexBatch> batches = std::vector<IndexBatch>(1);
    std::vector<IndexedName> scratch_names;
    std::vector<IndexedStream> scratch_streams;
    std::string scratch_text;
};

/// Win32 names hide a DOS alias in the same folder.
inline auto long_name(const IndexedName &name) -> bool {
    return name.name_space == 1 || name.name_space == 3;
}

} // namespace dafree::mft_detail
