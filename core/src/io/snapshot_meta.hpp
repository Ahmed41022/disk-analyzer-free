#pragma once

#include "snapshot_json.hpp"

#include <initializer_list>
#include <utility>

namespace dafree::snapshot_detail {
inline auto record(std::initializer_list<std::pair<const std::string, Json>> fields) -> Json {
    auto value = Json::record();
    value.object.insert(fields);
    return value;
}
inline auto strings(const std::vector<std::string> &values) -> Json {
    auto list = Json::list();
    for (const auto &value : values)
        list.array.push_back(Json::string(value));
    return list;
}
inline auto strings(const Json &value) -> std::vector<std::string> {
    std::vector<std::string> result;
    for (const auto &item : value.items())
        result.push_back(item.string_value());
    return result;
}
template <class Enum> inline auto number(Enum value) -> Json {
    return Json::number(static_cast<unsigned>(value));
}
template <class Enum> inline auto enumeration(const Json &value, unsigned max_value) -> Enum {
    const auto parsed = value.integer<unsigned>();
    if (parsed > max_value)
        throw CorruptSnapshot("invalid snapshot metadata enum");
    return static_cast<Enum>(parsed);
}

inline auto metadata(const ScanMeta &meta) -> Json {
    const auto &opts = meta.options;
    auto options = record({{"targets", strings(opts.targets)},
                           {"mode", number(opts.mode)},
                           {"threads", Json::number(opts.threads)},
                           {"follow_symlinks", Json::boolean(opts.follow_symlinks)},
                           {"cross_filesystems", Json::boolean(opts.cross_filesystems)},
                           {"exclude", record({{"paths", strings(opts.exclude.paths)},
                                               {"globs", strings(opts.exclude.globs)},
                                               {"hidden", Json::boolean(opts.exclude.hidden)},
                                               {"system", Json::boolean(opts.exclude.system)}})},
                           {"owner", number(opts.owner)},
                           {"hardlinks", number(opts.hardlinks)},
                           {"include_ads", Json::boolean(opts.include_ads)},
                           {"show_ntfs_metafiles", Json::boolean(opts.show_ntfs_metafiles)},
                           {"progress_interval_ms", Json::number(opts.progress_interval_ms)}});
    auto volumes = Json::list();
    for (const auto &vol : meta.volumes)
        volumes.array.push_back(record(
            {{"mount", Json::string(vol.mount)},
             {"fs_type", Json::string(vol.fs_type)},
             {"label", Json::string(vol.label)},
             {"serial", Json::number(vol.serial)},
             {"total", Json::number(vol.total)},
             {"free", Json::number(vol.free)},
             {"cluster_size", Json::number(vol.cluster_size)},
             {"is_network", Json::boolean(vol.is_network)},
             {"is_removable", Json::boolean(vol.is_removable)},
             {"supports_mft", Json::boolean(vol.supports_mft)},
             {"is_rotational", vol.is_rotational ? Json::boolean(*vol.is_rotational) : Json{}}}));
    auto counts = Json::list(), first = Json::list();
    for (const auto count : meta.issues.counts)
        counts.array.push_back(Json::number(count));
    for (const auto &issue : meta.issues.first)
        first.array.push_back(record({{"path", Json::string(issue.path)},
                                      {"kind", number(issue.kind)},
                                      {"message", Json::string(issue.message)}}));
    return record({{"started_at", Json::number(meta.started_at)},
                   {"finished_at", Json::number(meta.finished_at)},
                   {"mode", number(meta.mode)},
                   {"options", std::move(options)},
                   {"host", Json::string(meta.host)},
                   {"os", Json::string(meta.os)},
                   {"app_version", Json::string(meta.app_version)},
                   {"volumes", std::move(volumes)},
                   {"issues", record({{"counts", std::move(counts)},
                                      {"first", std::move(first)},
                                      {"total", Json::number(meta.issues.total)},
                                      {"overflow", Json::number(meta.issues.overflow)}})},
                   {"cancelled", Json::boolean(meta.cancelled)},
                   {"foreign_names", Json::boolean(meta.foreign_names)}});
}

inline auto metadata(const Json &json) -> ScanMeta {
    ScanMeta meta;
    meta.started_at = json.at("started_at").integer<std::int64_t>();
    meta.finished_at = json.at("finished_at").integer<std::int64_t>();
    meta.mode =
        enumeration<ScanModeUsed>(json.at("mode"), static_cast<unsigned>(ScanModeUsed::Sftp));
    const auto &opts = json.at("options");
    auto &options = meta.options;
    options.targets = strings(opts.at("targets"));
    options.mode = enumeration<ScanMode>(opts.at("mode"), static_cast<unsigned>(ScanMode::Mft));
    options.threads = opts.at("threads").integer<unsigned>();
    options.follow_symlinks = opts.at("follow_symlinks").bool_value();
    options.cross_filesystems = opts.at("cross_filesystems").bool_value();
    const auto &excludes = opts.at("exclude");
    options.exclude.paths = strings(excludes.at("paths"));
    options.exclude.globs = strings(excludes.at("globs"));
    options.exclude.hidden = excludes.at("hidden").bool_value();
    options.exclude.system = excludes.at("system").bool_value();
    options.owner =
        enumeration<OwnerMode>(opts.at("owner"), static_cast<unsigned>(OwnerMode::Eager));
    options.hardlinks = enumeration<HardlinkMode>(opts.at("hardlinks"),
                                                  static_cast<unsigned>(HardlinkMode::CountAll));
    options.include_ads = opts.at("include_ads").bool_value();
    options.show_ntfs_metafiles = opts.at("show_ntfs_metafiles").bool_value();
    options.progress_interval_ms = opts.at("progress_interval_ms").integer<std::uint32_t>();
    meta.host = json.at("host").string_value();
    meta.os = json.at("os").string_value();
    meta.app_version = json.at("app_version").string_value();
    for (const auto &value : json.at("volumes").items()) {
        VolumeInfo vol;
        vol.mount = value.at("mount").string_value();
        vol.fs_type = value.at("fs_type").string_value();
        vol.label = value.at("label").string_value();
        vol.serial = value.at("serial").integer<std::uint64_t>();
        vol.total = value.at("total").integer<std::uint64_t>();
        vol.free = value.at("free").integer<std::uint64_t>();
        vol.cluster_size = value.at("cluster_size").integer<std::uint32_t>();
        vol.is_network = value.at("is_network").bool_value();
        vol.is_removable = value.at("is_removable").bool_value();
        vol.supports_mft = value.at("supports_mft").bool_value();
        if (value.at("is_rotational").kind != Json::Kind::Null)
            vol.is_rotational = value.at("is_rotational").bool_value();
        meta.volumes.push_back(std::move(vol));
    }
    const auto &issues = json.at("issues");
    const auto &counts = issues.at("counts").items();
    if (counts.size() != meta.issues.counts.size())
        throw CorruptSnapshot("invalid issue counts");
    for (std::size_t i = 0; i < counts.size(); ++i)
        meta.issues.counts[i] = counts[i].integer<std::uint64_t>();
    for (const auto &issue : issues.at("first").items())
        meta.issues.first.push_back(
            {issue.at("path").string_value(),
             enumeration<IssueKind>(issue.at("kind"), static_cast<unsigned>(IssueKind::Other)),
             issue.at("message").string_value()});
    if (meta.issues.first.size() > detail::kRetainedIssueLimit)
        throw CorruptSnapshot("too many retained snapshot issues");
    meta.issues.total = issues.at("total").integer<std::uint64_t>();
    meta.issues.overflow = issues.at("overflow").integer<std::uint64_t>();
    meta.cancelled = json.at("cancelled").bool_value();
    if (json.object.contains("foreign_names"))
        meta.foreign_names = json.at("foreign_names").bool_value();
    return meta;
}
} // namespace dafree::snapshot_detail
