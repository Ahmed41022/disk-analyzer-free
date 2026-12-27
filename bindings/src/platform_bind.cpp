#include "bindings.hpp"
#include "dafree/move.hpp"

#include <mutex>
#include <nanobind/stl/optional.h>
#include <nanobind/stl/vector.h>

namespace dafree::bindings {
namespace {
struct PlatformNamespace {};
auto volume_enumeration_mutex() -> std::mutex & {
    static std::mutex mutex;
    return mutex;
}
} // namespace

void bind_platform(nb::module_ &module) {
    nb::class_<platform::PathCapture>(module, "PathCapture", "Anchored read-only path metadata.")
        .def_ro("root", &platform::PathCapture::root)
        .def_ro("entry", &platform::PathCapture::entry)
        .def_prop_ro("path",
                     [](const platform::PathCapture &value) { return decode_native(value.path); })
        .def_ro("crossed_mount", &platform::PathCapture::crossed_mount);
    nb::class_<platform::RemoveIdentity>(module, "RemoveIdentity", "Identity from an action plan.")
        .def(nb::init<EntryKind, std::uint64_t, std::uint64_t, std::uint64_t, std::uint64_t,
                      std::optional<std::int64_t>>(),
             nb::arg("kind"), nb::arg("dev"), nb::arg("ino_lo"), nb::arg("ino_hi"), nb::arg("size"),
             nb::arg("mtime"));
    nb::class_<platform::RemoveReport>(module, "RemoveReport", "Outcome of an anchored removal.")
        .def_ro("removed_files", &platform::RemoveReport::removed_files)
        .def_ro("removed_dirs", &platform::RemoveReport::removed_dirs)
        .def_ro("bytes", &platform::RemoveReport::bytes)
        .def_ro("failures", &platform::RemoveReport::failures)
        .def_prop_ro("skipped_mounts",
                     [](const platform::RemoveReport &report) {
                         return decode_strings(report.skipped_mounts);
                     })
        .def_prop_ro("partial_removals",
                     [](const platform::RemoveReport &report) {
                         return decode_strings(report.partial_removals);
                     })
        .def_ro("complete", &platform::RemoveReport::complete)
        .def_ro("trash_unavailable", &platform::RemoveReport::trash_unavailable);
    nb::class_<platform::MoveReport, platform::RemoveReport>(module, "MoveReport",
                                                             "Outcome of an anchored move.")
        .def_ro("conflict", &platform::MoveReport::conflict)
        .def_ro("destination_written", &platform::MoveReport::destination_written);
    nb::class_<PlatformNamespace>(module, "platform", "Native platform services.")
        .def_static(
            "capture_path_nofollow",
            [](const nb::str &root, const nb::str &relative) {
                const auto base = encode_native(root);
                const auto leaf = encode_native(relative);
                nb::gil_scoped_release release;
                return platform::capture_path_nofollow({.root = base, .relative = leaf});
            },
            nb::arg("root"), nb::arg("relative"),
            "Read root and relative leaf metadata without following any path links.")
        .def_static(
            "delete_nofollow",
            // NOLINTBEGIN(bugprone-easily-swappable-parameters)
            [](const nb::str &root, const nb::str &relative, const platform::RemoveIdentity &anchor,
               const platform::RemoveIdentity &entry, bool dry_run, bool trash, const nb::str &home,
               const nb::str &data_home) {
                // NOLINTEND(bugprone-easily-swappable-parameters)
                const auto base = encode_native(root);
                const auto leaf = encode_native(relative);
                const auto home_path = encode_native(home);
                const auto data_path = encode_native(data_home);
                const platform::PathCaptureRequest request{.root = base, .relative = leaf};
                const platform::RemoveOptions options{
                    .root = anchor, .entry = entry, .dry_run = dry_run};
                nb::gil_scoped_release release;
                if (trash)
                    return platform::trash_tree_nofollow(
                        request, options, {.home = home_path, .data_home = data_path});
                return platform::remove_tree_nofollow(request, options);
            },
            nb::arg("root"), nb::arg("relative"), nb::arg("anchor"), nb::arg("entry"),
            nb::arg("dry_run"), nb::arg("trash"), nb::arg("home"), nb::arg("data_home"),
            "Revalidate a planned path and act without following links.")
        .def_static(
            "move_nofollow",
            // NOLINTBEGIN(bugprone-easily-swappable-parameters)
            [](const nb::str &root, const nb::str &relative, const platform::RemoveIdentity &anchor,
               const platform::RemoveIdentity &entry, const nb::str &target,
               const platform::RemoveIdentity &target_identity, bool dry_run, bool overwrite,
               bool verify) {
                // NOLINTEND(bugprone-easily-swappable-parameters)
                const auto base = encode_native(root);
                const auto leaf = encode_native(relative);
                const auto destination = encode_native(target);
                const platform::PathCaptureRequest request{.root = base, .relative = leaf};
                const platform::MoveTarget path{.directory = destination,
                                                .identity = target_identity};
                const platform::MoveOptions options{
                    .source = {anchor, entry, dry_run}, .overwrite = overwrite, .verify = verify};
                nb::gil_scoped_release release;
                return platform::move_tree_nofollow(request, path, options);
            },
            nb::arg("root"), nb::arg("relative"), nb::arg("anchor"), nb::arg("entry"),
            nb::arg("target"), nb::arg("target_identity"), nb::arg("dry_run"), nb::arg("overwrite"),
            nb::arg("verify"), "Move a confirmed entry through no-follow filesystem handles.")
        .def_static(
            "volumes",
            [] {
                // Some host mount-table APIs use process-global scratch storage.
                std::lock_guard lock(volume_enumeration_mutex());
                return platform::list_volumes();
            },
            nb::call_guard<nb::gil_scoped_release>(),
            "List mounted volumes using the native platform implementation.")
        .def_static("is_elevated", &platform::is_elevated, nb::call_guard<nb::gil_scoped_release>(),
                    "Return whether the current process is elevated.")
        .def_static(
            "peak_rss",
            []() -> std::optional<std::uint64_t> {
#ifdef _WIN32
                return platform::peak_rss();
#else
                return std::nullopt;
#endif
            },
            nb::call_guard<nb::gil_scoped_release>(),
            "Return the process peak working set in bytes, or None when unavailable.")
        .def_static(
            "relaunch_elevated",
            [](const std::vector<nb::str> &args, const std::optional<nb::str> &executable) {
                const auto native = encode_strings(args);
                const auto program = executable ? encode_native(*executable) : std::string();
                nb::gil_scoped_release release;
                platform::relaunch_elevated(native, program);
            },
            nb::arg("args"), nb::arg("executable") = nb::none(),
            "Relaunch the current or given executable with elevation and explicit arguments.")
        .def_static(
            "owner_of",
            [](const nb::str &path) -> std::optional<nb::str> {
                const auto native = encode_native(path);
                std::optional<std::pair<OwnerKey, std::string>> owner;
                {
                    nb::gil_scoped_release release;
                    try {
                        owner = platform::owner_of(native);
                    } catch (const IoError &) {
                        return std::nullopt;
                    }
                }
                return owner ? std::optional(decode_native(owner->second)) : std::nullopt;
            },
            nb::arg("path"), "Return the file owner's account name when available.")
        .def_static(
            "show_properties",
            [](const nb::str &path) {
                const auto native = encode_native(path);
                nb::gil_scoped_release release;
                return platform::show_properties(native);
            },
            nb::arg("path"), "Open a native Windows property sheet when available.");
}
} // namespace dafree::bindings
