#include "dafree/snapshot.hpp"
#include "../platform/snapshot_file.hpp"
#include "dafree/platform.hpp"
#include "snapshot_meta.hpp"

#include <zstd.h>

#include <algorithm>
#include <array>
#include <bit>
#include <chrono>
#include <cstring>
#include <limits>
#include <memory>

namespace dafree {
namespace {
using Bytes = std::vector<std::byte>;
using namespace snapshot_detail;
constexpr std::string_view magic{"DAFSNAP\0", 8};
constexpr std::size_t prefix_size = 20, checksum_size = 4, node_bytes = 56, count_bytes = 8;
constexpr std::size_t max_header = std::size_t{16} * 1024 * 1024;
constexpr std::size_t chunk_size = std::size_t{1024} * 1024;
constexpr std::size_t section_count = 5;
constexpr unsigned bits_per_byte = std::numeric_limits<unsigned char>::digits;
constexpr std::uint32_t format_version = 1, format_flags = 1;

template <class Integer> void put(Bytes &out, Integer value) {
    for (unsigned index = 0; index < sizeof(Integer); ++index)
        out.push_back(static_cast<std::byte>(value >> (index * bits_per_byte)));
}
void append(Bytes &out, std::string_view value) {
    const auto bytes = std::as_bytes(std::span(value));
    out.insert(out.end(), bytes.begin(), bytes.end());
}
void string(Bytes &out, std::string_view value) {
    if (value.size() > std::numeric_limits<std::uint32_t>::max())
        throw CapacityError();
    put(out, static_cast<std::uint32_t>(value.size()));
    append(out, value);
}

class Reader {
  public:
    explicit Reader(std::span<const std::byte> bytes) : bytes_(bytes) {}
    template <class Integer> auto get() -> Integer {
        const auto value = take(sizeof(Integer));
        Integer result = 0;
        for (unsigned index = 0; index < sizeof(Integer); ++index)
            result = static_cast<Integer>(
                result | static_cast<Integer>(
                             static_cast<std::uint64_t>(std::to_integer<unsigned>(value[index]))
                             << (index * bits_per_byte)));
        return result;
    }
    auto take(std::size_t count) -> std::span<const std::byte> {
        if (count > bytes_.size())
            throw CorruptSnapshot("truncated snapshot section");
        const auto result = bytes_.first(count);
        bytes_ = bytes_.subspan(count);
        return result;
    }
    [[nodiscard]] auto remaining() const -> std::size_t { return bytes_.size(); }
    auto text(std::size_t count) -> std::string_view {
        const auto bytes = take(count);
        // A string view reads these owned bytes through the standard char alias.
        // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)
        return {reinterpret_cast<const char *>(bytes.data()), bytes.size()};
    }
    auto string() -> std::string { return std::string(text(get<std::uint32_t>())); }

  private:
    std::span<const std::byte> bytes_;
};

auto lossy(std::string_view input) -> std::string {
    std::string output;
    for (std::size_t offset = 0; offset < input.size();) {
        const auto first = offset;
        const auto cp = detail::next_codepoint(input, offset);
        // Unicode scalar and UTF-8 surrogate boundaries are fixed wire rules.
        // NOLINTNEXTLINE(cppcoreguidelines-avoid-magic-numbers)
        if (cp >= 0x110000 || (cp >= 0xD800 && cp <= 0xDFFF))
            output += "\xef\xbf\xbd";
        else
            output.append(input.substr(first, offset - first));
    }
    return output;
}
void foreign_strings(Json &json) {
    if (json.kind == Json::Kind::String)
        json.text = lossy(json.text);
    for (auto &item : json.array)
        foreign_strings(item);
    for (auto &[key, item] : json.object) {
        (void)key;
        foreign_strings(item);
    }
}

struct ParsedHeader {
    SnapshotHeader header;
    std::span<const std::byte> compressed;
    bool foreign = false;
};

auto parse_header(std::span<const std::byte> bytes) -> ParsedHeader {
    if (bytes.size() < magic.size()) {
        if (std::ranges::equal(bytes, std::as_bytes(std::span(magic.substr(0, bytes.size())))))
            throw CorruptSnapshot("truncated snapshot magic");
        throw NotASnapshot("not a Disk Analyzer Free snapshot");
    }
    Reader input(bytes);
    if (input.text(magic.size()) != magic)
        throw NotASnapshot("not a Disk Analyzer Free snapshot");
    const auto version = input.get<std::uint32_t>();
    if (version != format_version)
        throw UnsupportedVersion("unsupported snapshot format version");
    if (input.get<std::uint32_t>() != format_flags)
        throw UnsupportedVersion("unsupported snapshot compression flags");
    const auto length = input.get<std::uint32_t>();
    if (length > max_header || input.remaining() < checksum_size ||
        length > input.remaining() - checksum_size)
        throw CorruptSnapshot("invalid snapshot header length");
    auto checksum_input = Reader(bytes.last(checksum_size));
    if (crc32c(bytes.first(bytes.size() - checksum_size)) != checksum_input.get<std::uint32_t>())
        throw CorruptSnapshot("snapshot CRC32C mismatch");
    auto json = JsonParser(input.text(length)).parse();
    const auto encoding = json.at("name_encoding").string_value();
    if (encoding != "posix-bytes" && encoding != "wtf8")
        throw UnsupportedVersion("unsupported snapshot name encoding");
    if (encoding == "posix-bytes")
        restore_posix(json);
    const bool foreign = (encoding == "wtf8") != platform::windows_paths();
    if (foreign)
        foreign_strings(json);
    SnapshotHeader header;
    header.format_version = version;
    header.app_version = json.at("app_version").string_value();
    header.created_at = json.at("created_at").integer<std::int64_t>();
    header.host = json.at("host").string_value();
    header.os = json.at("os").string_value();
    header.root_paths = strings(json.at("root_paths"));
    header.node_count = json.at("node_count").integer<std::uint32_t>();
    header.name_encoding = encoding;
    header.meta = metadata(json.at("meta"));
    header.meta.foreign_names = header.meta.foreign_names || foreign;
    if (header.node_count == 0 || header.node_count >= kNone)
        throw CorruptSnapshot("invalid snapshot node count");
    if (input.remaining() <= checksum_size)
        throw CorruptSnapshot("missing snapshot zstd frame");
    return {std::move(header), input.take(input.remaining() - checksum_size), foreign};
}

void zstd_ok(std::size_t result) {
    if (ZSTD_isError(result) != 0)
        throw CorruptSnapshot(std::string("invalid snapshot zstd frame: ") +
                              ZSTD_getErrorName(result));
}
auto decompress(std::span<const std::byte> compressed, std::size_t max_bytes) -> Bytes {
    const auto announced = ZSTD_getFrameContentSize(compressed.data(), compressed.size());
    if (announced == ZSTD_CONTENTSIZE_ERROR ||
        (announced != ZSTD_CONTENTSIZE_UNKNOWN && announced > max_bytes))
        throw CorruptSnapshot("snapshot expansion exceeds its resource limit");
    std::unique_ptr<ZSTD_DCtx, decltype(&ZSTD_freeDCtx)> context(ZSTD_createDCtx(), ZSTD_freeDCtx);
    if (!context)
        throw std::bad_alloc();
    constexpr int max_window_log = 27;
    constexpr int min_window_log = 10;
    const auto budget_log =
        static_cast<int>(std::bit_width(std::max(max_bytes, std::size_t{1}) - 1));
    const auto window_log = std::clamp(budget_log, min_window_log, max_window_log);
    zstd_ok(ZSTD_DCtx_setParameter(context.get(), ZSTD_d_windowLogMax, window_log));
    Bytes decoded;
    constexpr std::size_t initial_reserve = std::size_t{8} * 1024 * 1024;
    // The frame can advertise a large size even when no body bytes are valid.
    if (announced != ZSTD_CONTENTSIZE_UNKNOWN)
        decoded.reserve(std::min(static_cast<std::size_t>(announced), initial_reserve));
    constexpr std::size_t buffer_size = std::size_t{64} * 1024;
    std::array<std::byte, buffer_size> buffer{};
    ZSTD_inBuffer input{compressed.data(), compressed.size(), 0};
    while (true) {
        ZSTD_outBuffer output{buffer.data(), buffer.size(), 0};
        const auto before = input.pos;
        const auto remaining = ZSTD_decompressStream(context.get(), &output, &input);
        zstd_ok(remaining);
        if (output.pos > max_bytes - decoded.size())
            throw CorruptSnapshot("snapshot expansion exceeds its resource limit");
        decoded.insert(decoded.end(), buffer.begin(),
                       buffer.begin() + static_cast<std::ptrdiff_t>(output.pos));
        if (remaining == 0) {
            if (input.pos != input.size)
                throw CorruptSnapshot("trailing snapshot zstd data");
            return decoded;
        }
        if (output.pos == 0 && input.pos == before)
            throw CorruptSnapshot("truncated snapshot zstd frame");
    }
}
auto string_table(std::span<const std::byte> data) -> std::vector<std::string> {
    Reader reader(data);
    const auto count = reader.get<std::uint32_t>();
    if (count == 0 || count > reader.remaining() / sizeof(std::uint32_t))
        throw CorruptSnapshot("invalid snapshot string table count");
    std::vector<std::string> strings;
    strings.reserve(count);
    for (std::uint32_t index = 0; index < count; ++index)
        strings.push_back(reader.string());
    if (reader.remaining() != 0 || !strings.front().empty())
        throw CorruptSnapshot("invalid snapshot string table");
    return strings;
}
} // namespace

class SnapshotCodec {
  public:
    static auto encode(const Tree &tree) -> Bytes {
        if (tree.size() == 0)
            throw Error("cannot save a tree without its synthetic root");
        auto payload = body(tree);
        const auto raw_header = record(
            {{"app_version", Json::string(DAFREE_VERSION)},
             {"created_at", Json::number(std::chrono::duration_cast<std::chrono::seconds>(
                                             std::chrono::system_clock::now().time_since_epoch())
                                             .count())},
             {"host", Json::string(tree.meta_.host)},
             {"os", Json::string(tree.meta_.os)},
             {"root_paths", strings(tree.root_paths_)},
             {"node_count", Json::number(tree.size())},
             {"name_encoding", Json::string(platform::windows_paths() ? "wtf8" : "posix-bytes")},
             {"meta", metadata(tree.meta_)}});
        std::string header;
        emit(raw_header, header, platform::windows_paths());
        if (header.size() > max_header)
            throw CapacityError();
        Bytes output;
        output.reserve(prefix_size + header.size() + ZSTD_compressBound(payload.size()) +
                       checksum_size);
        append(output, magic);
        put(output, format_version);
        put(output, format_flags);
        put(output, static_cast<std::uint32_t>(header.size()));
        append(output, header);
        std::unique_ptr<ZSTD_CCtx, decltype(&ZSTD_freeCCtx)> context(ZSTD_createCCtx(),
                                                                     ZSTD_freeCCtx);
        if (!context)
            throw std::bad_alloc();
        constexpr int compression_level = 3;
        zstd_ok(ZSTD_CCtx_setParameter(context.get(), ZSTD_c_compressionLevel, compression_level));
        zstd_ok(ZSTD_CCtx_setParameter(context.get(), ZSTD_c_enableLongDistanceMatching, 1));
        const auto start = output.size(), capacity = ZSTD_compressBound(payload.size());
        output.resize(start + capacity);
        const auto compressed = std::span(output).subspan(start);
        const auto written = ZSTD_compress2(context.get(), compressed.data(), compressed.size(),
                                            payload.data(), payload.size());
        zstd_ok(written);
        output.resize(start + written);
        put(output, crc32c(output));
        return output;
    }

    static auto restore(const ParsedHeader &parsed, std::span<const std::byte> payload) -> Tree {
        Reader input(payload);
        std::array<std::span<const std::byte>, section_count> sections;
        for (auto &section : sections) {
            const auto length = input.get<std::uint64_t>();
            if (length > input.remaining())
                throw CorruptSnapshot("invalid snapshot section length");
            section = input.take(static_cast<std::size_t>(length));
        }
        if (input.remaining() != 0 ||
            sections[0].size() !=
                static_cast<std::uint64_t>(parsed.header.node_count) * node_bytes ||
            sections[1].size() !=
                static_cast<std::uint64_t>(parsed.header.node_count) * count_bytes)
            throw CorruptSnapshot("snapshot node/count lengths do not match the header");
        Tree tree;
        Reader nodes(sections[0]), counts(sections[1]);
        for (NodeId id = 0; id < parsed.header.node_count; ++id) {
            Node node;
            node.parent = nodes.get<std::uint32_t>();
            node.first_child = nodes.get<std::uint32_t>();
            node.child_count = nodes.get<std::uint32_t>();
            node.name_off = nodes.get<std::uint32_t>();
            node.name_len = nodes.get<std::uint16_t>();
            node.flags = nodes.get<std::uint16_t>();
            node.ext_id = nodes.get<std::uint32_t>();
            node.size = nodes.get<std::uint64_t>();
            node.alloc = nodes.get<std::uint64_t>();
            node.mtime = nodes.get<std::uint32_t>();
            node.btime = nodes.get<std::uint32_t>();
            node.atime = nodes.get<std::uint32_t>();
            node.owner = nodes.get<std::uint32_t>();
            tree.nodes_.push_back(node);
            tree.counts_.push_back({counts.get<std::uint32_t>(), counts.get<std::uint32_t>()});
        }
        if (sections[2].size() > std::numeric_limits<std::uint32_t>::max())
            throw CorruptSnapshot("snapshot name arena exceeds its offset range");
        Reader names(sections[2]);
        while (names.remaining() != 0) {
            const auto count = std::min(chunk_size, names.remaining());
            // Tree arenas own stable, heap-sized arrays just like NameArena::push.
            // NOLINTNEXTLINE(cppcoreguidelines-avoid-c-arrays,modernize-avoid-c-arrays)
            auto chunk = std::make_unique_for_overwrite<char[]>(chunk_size);
            const auto data = names.take(count);
            std::memcpy(chunk.get(), data.data(), count);
            tree.names_.chunks_.push_back({std::move(chunk), count});
        }
        tree.exts_.extensions_ = string_table(sections[3]);
        tree.exts_.ids_.clear();
        for (std::size_t id = 0; id < tree.exts_.extensions_.size(); ++id) {
            auto &ext = tree.exts_.extensions_[id];
            if (parsed.foreign)
                ext = lossy(ext);
            tree.exts_.ids_.emplace(ext, static_cast<std::uint32_t>(id));
        }
        tree.owners_.displays_ = string_table(sections[4]);
        tree.owners_.keys_.clear();
        tree.owners_.ids_.clear();
        tree.owners_.keys_.push_back({});
        for (std::size_t id = 1; id < tree.owners_.displays_.size(); ++id) {
            if (parsed.foreign)
                tree.owners_.displays_[id] = lossy(tree.owners_.displays_[id]);
            auto key = OwnerKey::remote("snapshot:" + std::to_string(id));
            tree.owners_.ids_.emplace(key, static_cast<std::uint32_t>(id));
            tree.owners_.keys_.push_back(std::move(key));
        }
        validate(tree);
        if (parsed.foreign) {
            NameArena converted;
            for (NodeId id = 1; id < tree.size(); ++id) {
                const auto name = lossy(tree.name_bytes(id));
                if (name.size() > std::numeric_limits<std::uint16_t>::max())
                    throw CorruptSnapshot("converted snapshot name exceeds its length limit");
                const auto [offset, length] = converted.push(name);
                tree.nodes_[id].name_off = offset;
                tree.nodes_[id].name_len = length;
            }
            tree.names_ = std::move(converted);
        }
        const auto [first, last] = tree.children(kRoot);
        if (first != kNone)
            for (auto id = first; id < last; ++id) {
                tree.roots_.push_back(id);
                tree.root_paths_.emplace_back(tree.name_bytes(id));
            }
        if (tree.root_paths_ != parsed.header.root_paths)
            throw CorruptSnapshot("snapshot root paths disagree with the node section");
        tree.meta_ = parsed.header.meta;
        tree.snapshot_ = true;
        tree.nodes_.shrink_last();
        tree.counts_.shrink_last();
        return tree;
    }

  private:
    static auto body(const Tree &tree) -> Bytes {
        Bytes out;
        const auto names_size =
            tree.names_.chunks_.empty()
                ? 0
                : (tree.names_.chunks_.size() - 1) * chunk_size + tree.names_.chunks_.back().used;
        const auto table_size = [](const std::vector<std::string> &values) -> std::uint64_t {
            if (values.size() > std::numeric_limits<std::uint32_t>::max())
                throw CapacityError();
            std::uint64_t bytes = sizeof(std::uint32_t);
            for (const auto &value : values)
                bytes += sizeof(std::uint32_t) + value.size();
            return bytes;
        };
        const auto ext_bytes = table_size(tree.exts_.extensions_);
        const auto owner_bytes = table_size(tree.owners_.displays_);
        const auto estimate = static_cast<std::uint64_t>(tree.size()) * (node_bytes + count_bytes) +
                              names_size + ext_bytes + owner_bytes +
                              section_count * sizeof(std::uint64_t);
        if (estimate > max_decoded_size)
            throw CapacityError();
        out.reserve(static_cast<std::size_t>(estimate));
        put(out, static_cast<std::uint64_t>(tree.size()) * node_bytes);
        for (const auto &node : tree.nodes_) {
            put(out, node.parent);
            put(out, node.first_child);
            put(out, node.child_count);
            put(out, node.name_off);
            put(out, node.name_len);
            put(out, node.flags);
            put(out, node.ext_id);
            put(out, node.size);
            put(out, node.alloc);
            put(out, node.mtime);
            put(out, node.btime);
            put(out, node.atime);
            put(out, node.owner);
        }
        put(out, static_cast<std::uint64_t>(tree.size()) * count_bytes);
        for (const auto counts : tree.counts_) {
            put(out, counts.files);
            put(out, counts.dirs);
        }
        put(out, static_cast<std::uint64_t>(names_size));
        for (std::size_t id = 0; id < tree.names_.chunks_.size(); ++id) {
            const auto &chunk = tree.names_.chunks_[id];
            append(out, {chunk.data.get(), chunk.used});
            if (id + 1 < tree.names_.chunks_.size())
                out.resize(out.size() + chunk_size - chunk.used, std::byte{0});
        }
        const auto table = [&](const std::vector<std::string> &values, std::uint64_t bytes) {
            put(out, bytes);
            put(out, static_cast<std::uint32_t>(values.size()));
            for (const auto &value : values)
                string(out, value);
        };
        table(tree.exts_.extensions_, ext_bytes);
        table(tree.owners_.displays_, owner_bytes);
        return out;
    }
    static void validate(const Tree &tree) {
        const auto &root = tree.node(kRoot);
        if (root.parent != kNone || (root.flags & (kDir | kSynthetic)) != (kDir | kSynthetic))
            throw CorruptSnapshot("invalid snapshot synthetic root");
        for (NodeId id = 0; id < tree.size(); ++id) {
            const auto &node = tree.node(id);
            if (node.ext_id >= tree.exts_.extensions_.size() ||
                node.owner >= tree.owners_.displays_.size())
                throw CorruptSnapshot("snapshot node references an invalid string ID");
            try {
                (void)tree.name_bytes(id);
            } catch (const std::out_of_range &) {
                throw CorruptSnapshot("invalid snapshot name range");
            }
            if (node.child_count == 0) {
                if (node.first_child != kNone)
                    throw CorruptSnapshot("invalid empty child range");
            } else if ((node.flags & kDir) == 0 || node.first_child <= id ||
                       static_cast<std::uint64_t>(node.first_child) + node.child_count >
                           tree.size())
                throw CorruptSnapshot("invalid snapshot child range");
            if (id != kRoot) {
                if (node.parent >= id)
                    throw CorruptSnapshot("invalid snapshot parent order");
                const auto &parent = tree.node(node.parent);
                if (id < parent.first_child ||
                    static_cast<std::uint64_t>(id) >=
                        static_cast<std::uint64_t>(parent.first_child) + parent.child_count)
                    throw CorruptSnapshot("snapshot node is outside its parent's children");
            }
            if (node.child_count != 0)
                for (auto child = node.first_child; child < node.first_child + node.child_count;
                     ++child)
                    if (tree.node(child).parent != id)
                        throw CorruptSnapshot("snapshot child parent mismatch");
        }
    }
};

void save_snapshot(const Tree &tree, std::string_view path, bool overwrite) {
    platform::write_snapshot_file(path, SnapshotCodec::encode(tree), overwrite);
}
auto read_snapshot_header(std::string_view path) -> SnapshotHeader {
    const auto bytes = platform::read_snapshot_file(
        path, ZSTD_compressBound(max_decoded_size) + max_header + prefix_size + checksum_size);
    return parse_header(bytes).header;
}
auto load_snapshot(std::string_view path) -> Tree {
    const auto bytes = platform::read_snapshot_file(
        path, ZSTD_compressBound(max_decoded_size) + max_header + prefix_size + checksum_size);
    return snapshot_detail::decode(bytes);
}
namespace snapshot_detail {
auto decode(std::span<const std::byte> bytes, std::size_t max_decoded_bytes) -> Tree {
    const auto parsed = parse_header(bytes);
    const auto decoded =
        decompress(parsed.compressed, std::min(max_decoded_bytes, max_decoded_size));
    return SnapshotCodec::restore(parsed, decoded);
}
} // namespace snapshot_detail
} // namespace dafree
