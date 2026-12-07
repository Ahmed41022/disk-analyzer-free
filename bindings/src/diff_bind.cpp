#include "bindings.hpp"
#include "dafree/diff.hpp"

#include <nanobind/stl/optional.h>
#include <nanobind/stl/pair.h>
#include <nanobind/stl/shared_ptr.h>
#include <nanobind/stl/vector.h>

namespace dafree::bindings {

void bind_diff(nb::module_ &module) {
    nb::enum_<DiffStatus>(module, "DiffStatus")
        .value("ADDED", DiffStatus::Added)
        .value("REMOVED", DiffStatus::Removed)
        .value("GROWN", DiffStatus::Grown)
        .value("SHRUNK", DiffStatus::Shrunk)
        .value("UNCHANGED", DiffStatus::Unchanged);
    nb::enum_<DiffSortKey>(module, "DiffSortKey")
        .value("NAME", DiffSortKey::Name)
        .value("OLD_SIZE", DiffSortKey::OldSize)
        .value("NEW_SIZE", DiffSortKey::NewSize)
        .value("DELTA", DiffSortKey::Delta)
        .value("DELTA_PERCENT", DiffSortKey::DeltaPercent)
        .value("STATUS", DiffSortKey::Status);
    nb::class_<DiffRow>(module, "DiffRow", "Copied comparison row.")
        .def_ro("id", &DiffRow::id)
        .def_ro("depth", &DiffRow::depth)
        .def_ro("has_children", &DiffRow::has_children)
        .def_ro("expanded", &DiffRow::expanded)
        .def_prop_ro("name", [](const DiffRow &row) { return decode_native(row.name); })
        .def_prop_ro("old_size", [](const DiffRow &row) { return row.old.size; })
        .def_prop_ro("new_size", [](const DiffRow &row) { return row.now.size; })
        .def_ro("delta", &DiffRow::delta)
        .def_ro("delta_percent", &DiffRow::delta_percent)
        .def_ro("status", &DiffRow::status);
    nb::class_<DiffTree>(module, "DiffTree", "Immutable comparison of recorded paths.")
        .def(
            "children",
            [](const DiffTree &tree, NodeId id) {
                const auto [first, end] = tree.children(id);
                return first == kNone ? std::pair<NodeId, NodeId>{0, 0} : std::pair{first, end};
            },
            nb::arg("id"))
        .def(
            "row",
            [](const DiffTree &tree, NodeId id) -> DiffRow {
                const auto &node = tree.node(id);
                return {id,
                        0,
                        node.child_count != 0,
                        false,
                        std::string(tree.name_bytes(id)),
                        node.old,
                        node.now,
                        node.delta,
                        node.delta_percent(),
                        node.status};
            },
            nb::arg("id"));
    nb::class_<DiffView>(module, "DiffView", "Paged hierarchy of comparison rows.")
        .def(nb::init<std::shared_ptr<const DiffTree>>(), nb::arg("tree"))
        .def("row_count", &DiffView::row_count)
        .def("rows", &DiffView::rows, nb::arg("start"), nb::arg("count"))
        .def("expand", &DiffView::expand, nb::arg("id"))
        .def("collapse", &DiffView::collapse, nb::arg("id"))
        .def("set_sort", &DiffView::set_sort, nb::arg("key"), nb::arg("descending") = false)
        .def("set_status_filter", &DiffView::set_status_filter, nb::arg("status").none());
    module.def(
        "compare_trees",
        // NOLINTNEXTLINE(bugprone-easily-swappable-parameters)
        [](const BoundTree &old, const BoundTree &now, bool prune_unchanged,
           std::uint64_t minimum) {
            const DiffOptions options{
                .max_depth = {}, .prune_unchanged = prune_unchanged, .min_abs_delta = minimum};
            return old.handle->read([&](const Tree &baseline) {
                if (old.handle == now.handle)
                    return diff(baseline, baseline, options);
                return now.handle->read(
                    [&](const Tree &current) { return diff(baseline, current, options); });
            });
        },
        nb::arg("old"), nb::arg("now"), nb::arg("prune_unchanged"), nb::arg("min_abs_delta"),
        nb::call_guard<nb::gil_scoped_release>(),
        "Compare two trees without reading current file contents.");
}

} // namespace dafree::bindings
