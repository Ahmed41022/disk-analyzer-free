#include "bindings.hpp"
#include "dafree/export.hpp"
#include "dafree/snapshot.hpp"

#include <array>
#include <ostream>
#include <streambuf>
#include <system_error>

#include <nanobind/stl/optional.h>
#include <nanobind/stl/shared_ptr.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/vector.h>

namespace dafree::bindings {
namespace {

template <class Function> auto snapshot_io(Function operation) {
    try {
        nb::gil_scoped_release release;
        return operation();
    } catch (const std::system_error &error) {
        PyErr_SetString(PyExc_OSError, error.what());
        throw nb::python_error();
    }
}

// Bridge native output to a Python binary stream without retaining a whole report.
class PythonOutput : public std::streambuf {
  public:
    explicit PythonOutput(nb::object write) : write_(std::move(write)) { reset(); }

  private:
    auto sync() -> int override {
        if (pbase() == pptr())
            return 0;
        nb::gil_scoped_acquire acquire;
        const char *next = pbase();
        while (next < pptr()) {
            const auto size = static_cast<std::size_t>(pptr() - next);
            const auto written = nb::cast<std::size_t>(write_(nb::bytes(next, size)));
            if (written == 0 || written > size)
                throw Error("invalid byte count from report stream");
            // The callback count was checked against the remaining owned buffer.
            // NOLINTNEXTLINE(cppcoreguidelines-pro-bounds-pointer-arithmetic)
            next += written;
        }
        reset();
        return 0;
    }

    auto overflow(int_type value) -> int_type override {
        sync();
        if (!traits_type::eq_int_type(value, traits_type::eof())) {
            *pptr() = traits_type::to_char_type(value);
            pbump(1);
        }
        return traits_type::not_eof(value);
    }

    void reset() {
        // streambuf borrows the half-open range of this owned, fixed-size array.
        // NOLINTNEXTLINE(cppcoreguidelines-pro-bounds-pointer-arithmetic)
        setp(buffer_.data(), buffer_.data() + buffer_.size());
    }

    nb::object write_;
    static constexpr std::size_t buffer_bytes = std::size_t{64} * 1024;
    std::array<char, buffer_bytes> buffer_{};
};

} // namespace

void bind_io(nb::module_ &module) {
    nb::class_<SnapshotHeader>(module, "SnapshotHeader", nb::is_final(),
                               "Validated snapshot header without decompressed tree storage.")
        .def_ro("format_version", &SnapshotHeader::format_version)
        .def_ro("app_version", &SnapshotHeader::app_version)
        .def_ro("created_at", &SnapshotHeader::created_at)
        .def_prop_ro("host", [](const SnapshotHeader &value) { return decode_native(value.host); })
        .def_ro("os", &SnapshotHeader::os)
        .def_prop_ro("root_paths",
                     [](const SnapshotHeader &value) { return decode_strings(value.root_paths); })
        .def_ro("node_count", &SnapshotHeader::node_count)
        .def_ro("name_encoding", &SnapshotHeader::name_encoding)
        .def_ro("meta", &SnapshotHeader::meta);
    module.def(
        "save_snapshot",
        [](const BoundTree &tree, const nb::str &filename, bool overwrite) {
            const auto path = encode_native(filename);
            snapshot_io([&] {
                tree.handle->read(
                    [&](const Tree &value) { save_snapshot(value, path, overwrite); });
            });
        },
        nb::arg("tree"), nb::arg("path"), nb::kw_only(), nb::arg("overwrite") = true,
        "Atomically save a coherent native tree snapshot.");
    module.def(
        "load_snapshot",
        [](const nb::str &filename) {
            const auto path = encode_native(filename);
            return snapshot_io([&] {
                return std::make_shared<BoundTree>(std::make_shared<Tree>(load_snapshot(path)),
                                                   make_local_backend());
            });
        },
        nb::arg("path"), "Load a validated snapshot-backed native tree.");
    module.def(
        "read_snapshot_header",
        [](const nb::str &filename) {
            const auto path = encode_native(filename);
            return snapshot_io([&] { return read_snapshot_header(path); });
        },
        nb::arg("path"), "Validate a snapshot checksum and inspect its header.");
    module.def(
        "write_json",
        [](const BoundTree &tree, const std::vector<NodeId> &scopes,
           nb::typed<nb::callable, std::size_t(nb::bytes)> write,
           std::optional<std::uint16_t> depth, bool include_files, bool ndjson, bool include_owner,
           bool pretty) {
            PythonOutput buffer(std::move(write));
            std::ostream stream(&buffer);
            stream.exceptions(std::ios::badbit | std::ios::failbit);
            nb::gil_scoped_release release;
            write_json(*tree.handle, *tree.backend, scopes, stream,
                       {depth, include_files, ndjson, include_owner, pretty});
            stream.flush();
        },
        nb::arg("tree"), nb::arg("scopes"), nb::arg("write"), nb::arg("depth"),
        nb::arg("include_files"), nb::arg("ndjson"), nb::arg("include_owner"), nb::arg("pretty"),
        "Write JSON as bounded UTF-8 chunks to a binary write callback.");
    module.def(
        "write_csv",
        [](const BoundTree &tree, const std::vector<NodeId> &scopes,
           nb::typed<nb::callable, std::size_t(nb::bytes)> write,
           std::optional<std::uint16_t> depth, bool include_files, bool excel, bool include_owner,
           char delimiter) {
            PythonOutput buffer(std::move(write));
            std::ostream stream(&buffer);
            stream.exceptions(std::ios::badbit | std::ios::failbit);
            nb::gil_scoped_release release;
            write_csv(*tree.handle, *tree.backend, scopes, stream,
                      {depth, include_files, excel, include_owner, delimiter});
            stream.flush();
        },
        nb::arg("tree"), nb::arg("scopes"), nb::arg("write"), nb::arg("depth"),
        nb::arg("include_files"), nb::arg("excel"), nb::arg("include_owner"), nb::arg("delimiter"),
        "Write CSV as bounded UTF-8 chunks to a binary write callback.");
}

} // namespace dafree::bindings
