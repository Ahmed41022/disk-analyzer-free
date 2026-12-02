#include "bindings.hpp"
#include "dafree/analysis.hpp"
#include "dafree/view.hpp"

#include <nanobind/stl/optional.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/vector.h>

namespace dafree::bindings {

void bind_analysis(nb::module_ &module) {
    nb::class_<CancelToken>(module, "CancelToken", "Cooperative native analysis cancellation.")
        .def(nb::init<>())
        .def("cancel", &CancelToken::cancel)
        .def_prop_ro("cancelled", &CancelToken::cancelled);
    nb::class_<FindResult>(module, "FindResult", "Ranked matching IDs and the exact total.")
        .def_ro("matches", &FindResult::matches)
        .def_ro("total", &FindResult::total)
        .def_ro("truncated", &FindResult::truncated);
    nb::class_<EmptyOptions>(module, "EmptyOptions", "Choose empty folders and zero-byte files.")
        .def(nb::init<>())
        .def_rw("dirs", &EmptyOptions::dirs)
        .def_rw("zero_files", &EmptyOptions::zero_files)
        .def_rw("all_levels", &EmptyOptions::all_levels)
        .def_prop_rw(
            "ignore_names",
            [](const EmptyOptions &value) { return decode_strings(value.ignore_names); },
            [](EmptyOptions &value, const std::vector<nb::str> &names) {
                value.ignore_names = encode_strings(names);
            });
    nb::class_<EmptyResult>(module, "EmptyResult", "Matching directory and zero-byte file IDs.")
        .def_ro("dirs", &EmptyResult::dirs)
        .def_ro("zero_files", &EmptyResult::zero_files);
    module.def(
        "find_empty",
        [](const BoundTree &bound, NodeId scope, const EmptyOptions &options) {
            return bound.handle->read(
                [&](const Tree &tree) { return find_empty(tree, scope, options); });
        },
        nb::arg("tree"), nb::arg("scope"), nb::arg("options"),
        nb::call_guard<nb::gil_scoped_release>(), "Find empty folders and zero-byte files.");
    module.def(
        "find",
        [](const BoundTree &bound, NodeId scope, const FilterSpec &spec,
           std::optional<std::size_t> limit, const CancelToken &cancel) {
            return find(*bound.handle, bound.backend.get(), scope, spec, limit, cancel);
        },
        nb::arg("tree"), nb::arg("scope"), nb::arg("spec"), nb::arg("limit").none(),
        nb::arg("cancel"), nb::call_guard<nb::gil_scoped_release>(),
        "Match a tree scope and return IDs ranked by descending size.");
    nb::enum_<TopKind>(module, "TopKind")
        .value("FILES", TopKind::Files)
        .value("DIRS", TopKind::Dirs);
    nb::class_<ExtStat>(module, "ExtStat")
        .def_prop_ro("ext", [](const ExtStat &stat) { return decode_native(stat.ext); })
        .def_ro("files", &ExtStat::files)
        .def_ro("size", &ExtStat::size)
        .def_ro("alloc", &ExtStat::alloc)
        .def_ro("category", &ExtStat::category);
    nb::class_<AgeBucket>(module, "AgeBucket")
        .def(nb::init<std::string, std::optional<std::uint64_t>>(), nb::arg("label"),
             nb::arg("max_age_secs").none())
        .def_ro("label", &AgeBucket::label)
        .def_ro("max_age_secs", &AgeBucket::max_age_secs);
    nb::class_<AgeStat>(module, "AgeStat")
        .def_ro("bucket", &AgeStat::bucket)
        .def_ro("files", &AgeStat::files)
        .def_ro("size", &AgeStat::size)
        .def_ro("alloc", &AgeStat::alloc);
    nb::enum_<ChildChartField>(module, "ChildChartField")
        .value("SIZE", ChildChartField::Size)
        .value("ALLOC", ChildChartField::Alloc)
        .value("FILES", ChildChartField::Files);
    nb::class_<ChildChartRow>(module, "ChildChartRow")
        .def_ro("node", &ChildChartRow::node)
        .def_ro("value", &ChildChartRow::value)
        .def_ro("other", &ChildChartRow::other);
    module.def(
        "top_n",
        [](const BoundTree &bound, NodeId scope, TopKind kind, std::size_t n, SortKey by,
           bool leaf_only) {
            return bound.handle->read(
                [&](const Tree &tree) { return top_n(tree, scope, kind, n, by, leaf_only); });
        },
        nb::arg("tree"), nb::arg("scope"), nb::arg("kind"), nb::arg("n"), nb::arg("by"),
        nb::arg("leaf_only") = false, nb::call_guard<nb::gil_scoped_release>(),
        "Rank file or directory IDs within the selected scope.");
    module.def(
        "child_chart_data",
        [](const BoundTree &bound, NodeId scope, ChildChartField field, std::size_t top) {
            return bound.handle->read(
                [&](const Tree &tree) { return child_chart_data(tree, scope, field, top); });
        },
        nb::arg("tree"), nb::arg("scope"), nb::arg("field"), nb::arg("top"),
        nb::call_guard<nb::gil_scoped_release>(),
        "Rank direct children and aggregate the remaining chart values.");
    module.def(
        "ext_breakdown",
        [](const BoundTree &bound, NodeId scope) {
            return bound.handle->read([&](const Tree &tree) { return ext_breakdown(tree, scope); });
        },
        nb::arg("tree"), nb::arg("scope"), nb::call_guard<nb::gil_scoped_release>(),
        "Group file counts and bytes by extension.");
    module.def(
        "age_histogram",
        [](const BoundTree &bound, NodeId scope, TimeField field,
           const std::vector<AgeBucket> &buckets, std::uint32_t now) {
            return bound.handle->read(
                [&](const Tree &tree) { return age_histogram(tree, scope, field, buckets, now); });
        },
        nb::arg("tree"), nb::arg("scope"), nb::arg("field"), nb::arg("buckets"), nb::arg("now"),
        nb::call_guard<nb::gil_scoped_release>(), "Partition file counts and bytes by age.");
}

} // namespace dafree::bindings
