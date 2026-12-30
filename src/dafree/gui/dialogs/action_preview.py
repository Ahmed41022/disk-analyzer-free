"""Shared plain-text preview widgets for destructive action plans."""

from __future__ import annotations

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from dafree.actions.plan import DeletePlan, MovePlan
from dafree.actions.protect import BlockReason
from dafree.gui import _display_text, _format_size
from dafree.i18n import N_, _
from dafree.settings import Settings

_PREVIEW_LIMIT = 20
_BLOCKED_LABELS = {
    BlockReason.PROTECTED_PATH: N_("Protected path"),
    BlockReason.VOLUME_ROOT: N_("Volume root"),
    BlockReason.OUTSIDE_SCAN_ROOTS: N_("Outside scan roots"),
    BlockReason.ANCESTOR_SELECTED: N_("Ancestor selected"),
    BlockReason.CHANGED_SINCE_SCAN: N_("Changed since scan"),
    BlockReason.MISSING: N_("Missing"),
    BlockReason.TRASH_UNAVAILABLE: N_("Trash unavailable"),
    BlockReason.DESTINATION_EXISTS: N_("Destination exists"),
    BlockReason.IS_MOUNT_POINT: N_("Is a mount point"),
    BlockReason.INSIDE_MOUNT_POINT: N_("Inside a mount point"),
    BlockReason.IS_SNAPSHOT: N_("Snapshot"),
}


def blocked_reason_label(reason: BlockReason) -> str:
    """Translate a blocked reason only after the active locale has been selected."""
    return _(_BLOCKED_LABELS[reason])


_HEADING_SCALE = 1.2
DIALOG_WIDTH = 460


def add_plan_preview(layout: QVBoxLayout, plan: DeletePlan | MovePlan, parent: QWidget) -> None:
    """Display the exact eligible and blocked paths captured by a plan."""
    locale = QLocale()
    if plan.items:
        files = QLabel(
            _("{caption}: {value}").format(
                caption=_("Files"), value=locale.toString(plan.total_files)
            ),
            parent,
        )
        files.setObjectName("muted")
        layout.addWidget(files)

    paths = [item.path for item in plan.items[:_PREVIEW_LIMIT]]
    remainder = len(plan.items) - len(paths)
    if remainder:
        paths.append(_("and {count} more").format(count=locale.toString(remainder)))
    if paths:
        eligible = QLabel("\n".join(_display_text(path) for path in paths), parent)
        eligible.setTextFormat(Qt.TextFormat.PlainText)
        eligible.setWordWrap(True)
        eligible.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(eligible)

    if plan.blocked:
        heading = QLabel(_("Blocked items"), parent)
        heading.setObjectName("strong")
        heading.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(heading)
        for path, reason in plan.blocked:
            for text, muted in ((_display_text(path), False), (blocked_reason_label(reason), True)):
                label = QLabel(text, parent)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                if muted:
                    label.setObjectName("muted")
                layout.addWidget(label)


def plan_heading(parent: QWidget) -> QLabel:
    """Create the line that sums up the action above everything else in the dialog."""
    heading = QLabel(parent)
    font = heading.font()
    font.setPointSizeF(font.pointSizeF() * _HEADING_SCALE)
    font.setBold(True)
    heading.setFont(font)
    heading.setTextFormat(Qt.TextFormat.PlainText)
    heading.setWordWrap(True)
    return heading


def plan_size(plan: DeletePlan | MovePlan, settings: Settings) -> str:
    """Format the total size in the units of the app."""
    return _format_size(plan.total_size, settings.units, settings.unit_style)


def preview_area(parent: QWidget) -> tuple[QScrollArea, QVBoxLayout]:
    """Create the bordered list of affected paths and the layout to fill."""
    body = QWidget(parent)
    layout = QVBoxLayout(body)
    layout.setAlignment(Qt.AlignmentFlag.AlignTop)
    area = QScrollArea(parent)
    area.setObjectName("chart")
    area.setWidgetResizable(True)
    area.setAccessibleName(_("Preview"))
    area.setMaximumHeight(300)
    area.setWidget(body)
    body.setAutoFillBackground(False)
    return area, layout
