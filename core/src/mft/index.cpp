#include "dafree/mft.hpp"

#include "byte_reader.hpp"
#include "index.hpp"

#include <algorithm>
#include <limits>
#include <utility>

namespace dafree::mft_detail {

// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers) -- UTF-8/WTF-8 bit and surrogate encoding.
void append_utf8(std::string &output, char32_t value) {
    if (value <= 0x7f) {
        output.push_back(static_cast<char>(value));
    } else if (value <= 0x7ff) {
        output.push_back(static_cast<char>(0xc0 | (value >> 6)));
        output.push_back(static_cast<char>(0x80 | (value & 0x3f)));
    } else if (value <= 0xffff) {
        output.push_back(static_cast<char>(0xe0 | (value >> 12)));
        output.push_back(static_cast<char>(0x80 | ((value >> 6) & 0x3f)));
        output.push_back(static_cast<char>(0x80 | (value & 0x3f)));
    } else {
        output.push_back(static_cast<char>(0xf0 | (value >> 18)));
        output.push_back(static_cast<char>(0x80 | ((value >> 12) & 0x3f)));
        output.push_back(static_cast<char>(0x80 | ((value >> 6) & 0x3f)));
        output.push_back(static_cast<char>(0x80 | (value & 0x3f)));
    }
}

} // namespace dafree::mft_detail

namespace dafree {
namespace {

/// Convert to the tree's time: zero means unknown, so earlier known times become one.
auto node_time(std::int64_t seconds) -> std::uint32_t {
    if (seconds <= 0)
        return 1;
    return static_cast<std::uint32_t>(std::min<std::uint64_t>(
        static_cast<std::uint64_t>(seconds), std::numeric_limits<std::uint32_t>::max()));
}

void append_wtf8(std::string &output, std::u16string_view input) {
    for (std::size_t index = 0; index < input.size(); ++index) {
        char32_t value = input[index];
        if (value >= 0xd800 && value <= 0xdbff && index + 1 < input.size()) {
            const char32_t next = input[index + 1];
            if (next >= 0xdc00 && next <= 0xdfff) {
                value = 0x10000 + ((value - 0xd800) << 10) + next - 0xdc00;
                ++index;
            }
        }
        mft_detail::append_utf8(output, value);
    }
}

/// Sort tags like the Windows directory enumeration in platform/windows/fileid.cpp.
auto reparse_kind(std::optional<std::uint32_t> tag) -> mft_detail::ReparseKind {
    // The cloud tags differ only in these four bits.
    constexpr std::uint32_t symlink = 0xa000000c, mount_point = 0xa0000003, cloud = 0x9000001a,
                            cloud_mask = 0xf000;
    if (!tag)
        return mft_detail::ReparseKind::Unknown;
    if (*tag == symlink)
        return mft_detail::ReparseKind::Symlink;
    if (*tag == mount_point)
        return mft_detail::ReparseKind::MountPoint;
    return (*tag & ~cloud_mask) == cloud ? mft_detail::ReparseKind::Cloud
                                         : mft_detail::ReparseKind::Other;
}

} // namespace

auto utf16_to_wtf8(std::u16string_view input) -> std::string {
    std::string output;
    output.reserve(input.size());
    append_wtf8(output, input);
    return output;
}
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers)

MftIndex::MftIndex() : data_(std::make_unique<mft_detail::IndexData>()) {}
MftIndex::~MftIndex() = default;
MftIndex::MftIndex(MftIndex &&) noexcept = default;
auto MftIndex::operator=(MftIndex &&) noexcept -> MftIndex & = default;

void MftIndex::ingest(std::uint64_t record_no, std::span<std::byte> rec, std::size_t sector) {
    const auto signature = mft_detail::ByteReader(rec).bytes(0, 4);
    if (!signature.has_value())
        return;
    const auto magic = signature.value();
    const bool file = magic[0] == std::byte{'F'} && magic[1] == std::byte{'I'} &&
                      magic[2] == std::byte{'L'} && magic[3] == std::byte{'E'};
    const bool bad = magic[0] == std::byte{'B'} && magic[1] == std::byte{'A'} &&
                     magic[2] == std::byte{'A'} && magic[3] == std::byte{'D'};
    if (!file && !bad)
        return;
    if (!data_)
        data_ = std::make_unique<mft_detail::IndexData>();
    auto &batch = data_->batches.front();
    mft_detail::IndexedRecord record;
    record.number = record_no;
    if (bad || !apply_fixups(rec, sector).has_value()) {
        record.malformed = true;
        batch.records.push_back(record);
        return;
    }
    const auto header = parse_header(rec);
    if (!header.has_value()) {
        record.malformed = true;
        batch.records.push_back(record);
        return;
    }
    if ((header.value().flags & 1) == 0)
        return;
    record.sequence = header.value().sequence;
    record.directory = (header.value().flags & 2) != 0;
    record.extension = header.value().base_record != 0;
    auto &names = data_->scratch_names;
    auto &streams = data_->scratch_streams;
    names.clear();
    streams.clear();
    const auto retain = [&](std::u16string_view text) -> std::string_view {
        auto &scratch = data_->scratch_text;
        scratch.clear();
        append_wtf8(scratch, text);
        return {batch.text.store(scratch), scratch.size()};
    };
    AttrIterator iterator(rec);
    for (;;) {
        const auto attribute = iterator.next();
        if (!attribute.has_value()) {
            record = {};
            record.number = record_no;
            record.malformed = true;
            batch.records.push_back(record);
            return;
        }
        if (!attribute.value())
            break;
        const auto &value = attribute.value().value();
        if (const auto *standard = std::get_if<StdInfo>(&value)) {
            record.has_standard = true;
            record.modified = node_time(standard->modified);
            record.created = node_time(standard->created);
            record.accessed = node_time(standard->accessed);
            record.attributes = standard->file_attributes;
        } else if (const auto *name = std::get_if<FileNameAttr>(&value)) {
            const auto text = retain(name->name);
            names.push_back({name->parent_ref, text.data(), static_cast<std::uint16_t>(text.size()),
                             name->name_space});
        } else if (const auto *data = std::get_if<DataAttr>(&value)) {
            if (data->lowest_vcn != 0)
                continue;
            if (!data->name.empty())
                streams.push_back({retain(data->name), data->size, data->alloc});
            else if (!record.has_contents) {
                record.has_contents = true;
                record.size = data->size;
                record.alloc = data->alloc;
            }
        } else if (const auto *reparse = std::get_if<ReparseMarker>(&value))
            record.reparse = reparse_kind(reparse->tag);
    }
    // Volumes with short names have an alias for most files, so drop it before storage.
    std::erase_if(names, [&](const auto &name) {
        return name.name_space == 2 && std::ranges::any_of(names, [&](const auto &other) {
                   return mft_detail::long_name(other) && other.parent == name.parent;
               });
    });
    if (!names.empty()) {
        const auto &first = names.front();
        record.has_name = true;
        record.name_parent = first.parent;
        record.name_text = first.text;
        record.name_length = first.length;
        record.name_space = first.name_space;
    }
    if (names.size() > 1 || !streams.empty() || record.extension) {
        record.has_extra = true;
        const auto more = std::span(names).subspan(std::min<std::size_t>(names.size(), 1));
        batch.extras.push_back({record_no,
                                header.value().base_record,
                                {batch.names.store(more), more.size()},
                                {batch.streams.store(streams), streams.size()}});
    }
    batch.records.push_back(record);
}

// Batches are moved individually, preserving a usable empty source index.
// NOLINTNEXTLINE(cppcoreguidelines-rvalue-reference-param-not-moved)
void MftIndex::merge(MftIndex &&other) {
    if (this == &other || !other.data_)
        return;
    if (!data_)
        data_ = std::make_unique<mft_detail::IndexData>();
    for (auto &batch : other.data_->batches)
        data_->batches.push_back(std::move(batch));
    other.data_ = std::make_unique<mft_detail::IndexData>();
}

} // namespace dafree
