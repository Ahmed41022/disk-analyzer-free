"""Confirmation preview for native move plans."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dafree import actions, api
from dafree.actions.plan import MovePlan, PlanRegistry
from dafree.actions.protect import ProtectedPaths
from dafree.gui import _display_text
from dafree.gui.dialogs.action_preview import (
    DIALOG_WIDTH,
    add_plan_preview,
    plan_heading,
    plan_size,
    preview_area,
)
from dafree.i18n import _, ngettext
from dafree.settings import Settings


class MoveDialog(QDialog):
    """Capture and show a move plan; execution belongs to the caller."""

    def __init__(
        self,
        tree: api.Tree,
        nodes: Sequence[int],
        *,
        settings: Settings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Move items"))
        self._tree, self._nodes = tree, tuple(nodes)
        self.registry = PlanRegistry()
        self._settings = settings if settings is not None else Settings()
        self._protect = ProtectedPaths.system_default()
        self._destination: Path | None = None
        self.plan: MovePlan | None = None
        self.dry_run = False
        self.overwrite = False
        self.setMinimumWidth(DIALOG_WIDTH)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self.heading = plan_heading(self)
        layout.addWidget(self.heading)
        destination = QHBoxLayout()
        self.destination_label = QLabel(_("Choose an existing destination folder"), self)
        self.destination_label.setTextFormat(Qt.TextFormat.PlainText)
        self.destination_label.setWordWrap(True)
        destination.addWidget(self.destination_label, 1)
        self.browse_button = QPushButton(_("Choose destination…"), self)
        self.browse_button.setAutoDefault(False)
        self.browse_button.clicked.connect(self.choose_destination)
        destination.addWidget(self.browse_button)
        layout.addLayout(destination)
        self.preview_scroll, self._preview = preview_area(self)
        layout.addWidget(self.preview_scroll)
        self.dry_run_checkbox = QCheckBox(_("Preview only, change nothing"), self)
        self.overwrite_checkbox = QCheckBox(_("Replace files at destination"), self)
        layout.addWidget(self.overwrite_checkbox)
        layout.addWidget(self.dry_run_checkbox)
        self.buttons = QDialogButtonBox(self)
        self.cancel_button = self.buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.confirm_button = self.buttons.addButton(
            _("Move"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.confirm_button.setAutoDefault(False)
        self.confirm_button.setDefault(False)
        self.cancel_button.setDefault(True)
        layout.addWidget(self.buttons)
        self.buttons.rejected.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)
        self.dry_run_checkbox.toggled.connect(self._sync_dry_run)
        self.overwrite_checkbox.toggled.connect(self._sync_overwrite)
        self.heading.setText(_("Move items"))
        self._show_empty_preview()
        self._update_confirm()
        self.browse_button.setFocus()

    def choose_destination(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, _("Choose destination"))
        if selected:
            self.set_destination(Path(selected))

    def set_destination(self, destination: Path) -> None:
        """Set an existing destination and capture the exact plan shown to the user."""
        self._destination = destination
        self.destination_label.setText(_display_text(str(destination)))
        plan = actions.plan_move(
            self._tree, self._nodes, destination, self._protect, registry=self.registry
        )
        self.plan = plan
        self._replace_preview()
        self._update_confirm()

    def _sync_dry_run(self, enabled: bool) -> None:
        self.dry_run = enabled

    def _sync_overwrite(self, enabled: bool) -> None:
        self.overwrite = enabled

    def _show_empty_preview(self) -> None:
        label = QLabel(_("No destination selected"), self)
        label.setTextFormat(Qt.TextFormat.PlainText)
        self._preview.addWidget(label)

    def _replace_preview(self) -> None:
        while self._preview.count():
            item = self._preview.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
        plan = self.plan
        if plan is None:
            self._show_empty_preview()
            return
        add_plan_preview(self._preview, plan, self)
        count = len(plan.items)
        self.heading.setText(
            ngettext("Move {count} item, {size}?", "Move {count} items, {size}?", count).format(
                count=QLocale().toString(count), size=plan_size(plan, self._settings)
            )
            if count
            else _("Nothing can be moved")
        )

    def _update_confirm(self) -> None:
        self.confirm_button.setEnabled(bool(self.plan and self.plan.items))
