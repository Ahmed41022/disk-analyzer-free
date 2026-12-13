"""Shared plain-text preview widgets for destructive action plans."""

from __future__ import annotations

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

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


def add_plan_preview(
    layout: QVBoxLayout, plan: DeletePlan | MovePlan, settings: Settings, parent: QWidget
) -> None:
    """Display the exact eligible and blocked paths captured by a plan."""
    locale = QLocale()
    total = QLabel(
        _("{items} items, {bytes} ({files} files)").format(
            items=locale.toString(len(plan.items)),
            bytes=_format_size(plan.total_size, settings.units, settings.unit_style),
            files=locale.toString(plan.total_files),
        ),
        parent,
    )
    total.setTextFormat(Qt.TextFormat.PlainText)
    total.setWordWrap(True)
    layout.addWidget(total)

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
        heading.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(heading)
        blocked = QLabel(
            "\n".join(
                f"{_display_text(path)}\n{blocked_reason_label(reason)}"
                for path, reason in plan.blocked
            ),
            parent,
        )
        blocked.setTextFormat(Qt.TextFormat.PlainText)
        blocked.setWordWrap(True)
        blocked.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(blocked)
