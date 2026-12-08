#include "bindings.hpp"
#include "dafree/dupes.hpp"

#include <nanobind/stl/optional.h>
#include <nanobind/stl/pair.h>
#include <nanobind/stl/vector.h>

namespace dafree::bindings {

void bind_dupes(nb::module_ &module) {
    nb::enum_<HashAlgo>(module, "HashAlgo")
        .value("BLAKE3", HashAlgo::Blake3)
        .value("XXH3_128", HashAlgo::Xxh3_128)
        .value("SHA256", HashAlgo::Sha256);
    nb::enum_<DupStage>(module, "DupStage")
        .value("COLLECT", DupStage::Collect)
        .value("SAMPLE", DupStage::Sample)
        .value("HASH", DupStage::Hash)
        .value("VERIFY", DupStage::Verify)
        .value("DONE", DupStage::Done);
    nb::class_<DupOptions>(module, "DupOptions", nb::is_final())
        .def(nb::init<>())
        .def_rw("min_size", &DupOptions::min_size)
        .def_rw("max_size", &DupOptions::max_size)
        .def_rw("algo", &DupOptions::algo)
        .def_rw("partial_bytes", &DupOptions::partial_bytes)
        .def_rw("include_hidden", &DupOptions::include_hidden)
        .def_rw("same_volume_only", &DupOptions::same_volume_only)
        .def_rw("verify_bytes", &DupOptions::verify_bytes)
        .def_rw("io_threads", &DupOptions::io_threads)
        .def_rw("filter", &DupOptions::filter)
        .def_rw("candidates", &DupOptions::candidates);
    nb::class_<DupProgress>(module, "DupProgress", nb::is_final())
        .def_ro("stage", &DupProgress::stage)
        .def_ro("processed", &DupProgress::processed)
        .def_ro("total", &DupProgress::total)
        .def_ro("files_hashed", &DupProgress::files_hashed)
        .def_ro("bytes_read", &DupProgress::bytes_read);
    nb::class_<DupGroup>(module, "DupGroup", nb::is_final())
        .def_ro("size", &DupGroup::size)
        .def_prop_ro(
            "hash",
            [](const DupGroup &group) { return nb::bytes(group.hash.data(), group.hash.size()); })
        .def_ro("files", &DupGroup::files);
    nb::class_<DupReport>(module, "DupReport", nb::is_final())
        .def_ro("groups", &DupReport::groups)
        .def_ro("hardlink_groups", &DupReport::hardlink_groups)
        .def_ro("wasted_bytes", &DupReport::wasted_bytes)
        .def_ro("files_hashed", &DupReport::files_hashed)
        .def_ro("bytes_read", &DupReport::bytes_read)
        .def_ro("skipped", &DupReport::skipped)
        .def_ro("cancelled", &DupReport::cancelled);
    nb::class_<DupJob>(module, "DupJob", nb::is_final())
        .def("progress", &DupJob::progress, "Return a progress snapshot.")
        .def(
            "wait",
            [](DupJob &job, std::int64_t milliseconds) {
                if (milliseconds < 0)
                    throw std::invalid_argument("timeout must be non-negative");
                const nb::gil_scoped_release release;
                return job.wait(std::chrono::milliseconds(milliseconds));
            },
            nb::arg("timeout_ms"), "Wait for completion with the GIL released.")
        .def("take_result", &DupJob::take_result, nb::call_guard<nb::gil_scoped_release>(),
             "Consume a finished report once.")
        .def("cancel", &DupJob::cancel, "Request cancellation.");
    module.def(
        "start_find_duplicates",
        [](const BoundTree &tree, NodeId scope, DupOptions options) {
            return start_find_duplicates(tree.handle, scope, std::move(options), {}, tree.backend);
        },
        nb::arg("tree"), nb::arg("scope"), nb::arg("options"), "Launch a native content search.");
    module.def(
        "hash_file",
        [](const nb::str &path, HashAlgo algorithm) {
            const auto native = encode_native(path);
            ContentHash digest{};
            {
                const nb::gil_scoped_release release;
                digest = hash_file(native, algorithm);
            }
            return nb::bytes(digest.data(), digest.size());
        },
        nb::arg("path"), nb::arg("algorithm"), "Hash all bytes of a regular file.");
}

} // namespace dafree::bindings
