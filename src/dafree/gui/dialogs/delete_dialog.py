"""Confirmation preview for native delete plans."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QLocale, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from dafree import actions, api
from dafree.actions.plan import DeleteMode, DeletePlan, PlanRegistry
from dafree.actions.protect import ProtectedPaths
from dafree.gui.dialogs.action_preview import (
    DIALOG_WIDTH,
    add_plan_preview,
    plan_heading,
    plan_size,
    preview_area,
)
from dafree.i18n import _, ngettext
from dafree.settings import Settings

_INDENT = 24


class DeleteDialog(QDialog):
    """Capture and show a single delete plan; execution belongs to the caller."""

    def __init__(
        self,
        tree: api.Tree,
        nodes: Sequence[int],
        *,
        permanent: bool = False,
        settings: Settings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Delete items"))
        self._tree, self._nodes = tree, tuple(nodes)
        self.registry = PlanRegistry()
        self._settings = settings if settings is not None else Settings()
        self._mode = DeleteMode.PERMANENT if permanent else DeleteMode.TRASH
        self.setMinimumWidth(DIALOG_WIDTH)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self.heading = plan_heading(self)
        layout.addWidget(self.heading)
        self.preview_scroll, self._preview = preview_area(self)
        layout.addWidget(self.preview_scroll)
        self._add_options(layout, permanent)
        self.buttons = QDialogButtonBox(self)
        self.cancel_button = self.buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.confirm_button = self.buttons.addButton(
            _("Delete permanently") if permanent else _("Move to Trash"),
            QDialogButtonBox.ButtonRole.DestructiveRole,
        )
        self.confirm_button.setAutoDefault(False)
        self.confirm_button.setDefault(False)
        self.confirm_button.installEventFilter(self)
        self.cancel_button.setAutoDefault(True)
        self.cancel_button.setDefault(True)
        layout.addWidget(self.buttons)
        self.buttons.rejected.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)
        self.trash_radio.toggled.connect(self._mode_changed)
        self.permanent_radio.toggled.connect(self._mode_changed)
        self.understand.toggled.connect(self._update_confirm)
        self.plan: DeletePlan | None = None
        self.dry_run = False
        self.dry_run_checkbox.toggled.connect(self._sync_dry_run)
        self._style_confirm()
        self._refresh_plan()
        self._update_confirm()
        (self.permanent_radio if permanent else self.trash_radio).setFocus()

    def _add_options(self, layout: QVBoxLayout, permanent: bool) -> None:
        self.trash_radio = QRadioButton(_("Move to Trash"), self)
        self.permanent_radio = QRadioButton(_("Delete permanently"), self)
        self.trash_radio.setChecked(not permanent)
        self.permanent_radio.setChecked(permanent)
        layout.addWidget(self.trash_radio)
        layout.addWidget(self.permanent_radio)
        self.understand = QCheckBox(_("I understand this cannot be undone"), self)
        self.understand.setVisible(permanent)
        indented = QHBoxLayout()
        indented.setContentsMargins(_INDENT, 0, 0, 0)
        indented.addWidget(self.understand)
        layout.addLayout(indented)
        self.dry_run_checkbox = QCheckBox(_("Preview only, change nothing"), self)
        layout.addWidget(self.dry_run_checkbox)

    def _sync_dry_run(self, enabled: bool) -> None:
        self.dry_run = enabled

    def _mode_changed(self, _checked: bool) -> None:
        mode = DeleteMode.PERMANENT if self.permanent_radio.isChecked() else DeleteMode.TRASH
        if mode is self._mode:
            self._update_confirm()
            return
        self._mode = mode
        self.understand.setVisible(mode is DeleteMode.PERMANENT)
        self.understand.setChecked(False)
        self.confirm_button.setText(
            _("Delete permanently") if mode is DeleteMode.PERMANENT else _("Move to Trash")
        )
        self._style_confirm()
        self._refresh_plan()

    def _style_confirm(self) -> None:
        """Warn with the colour of the button only where the files cannot come back."""
        permanent = self._mode is DeleteMode.PERMANENT
        self.confirm_button.setObjectName("danger" if permanent else "")
        style = self.confirm_button.style()
        style.unpolish(self.confirm_button)
        style.polish(self.confirm_button)

    def _refresh_plan(self) -> None:
        plan = actions.plan_delete(
            self._tree,
            self._nodes,
            self._mode,
            ProtectedPaths.system_default(),
            registry=self.registry,
        )
        self.plan = plan
        while self._preview.count():
            item = self._preview.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
        add_plan_preview(self._preview, plan, self)
        count = len(plan.items)
        self.heading.setText(
            ngettext("Delete {count} item, {size}?", "Delete {count} items, {size}?", count).format(
                count=QLocale().toString(count), size=plan_size(plan, self._settings)
            )
            if count
            else _("Nothing can be deleted")
        )
        self._update_confirm()

    def _update_confirm(self, *_args: object) -> None:
        self.confirm_button.setEnabled(
            bool(self.plan and self.plan.items)
            and (self._mode is DeleteMode.TRASH or self.understand.isChecked())
        )

    def accept(self) -> None:
        """Accept only the displayed eligible plan with permanent acknowledgement."""
        if not self.plan or not self.plan.items:
            return
        if self._mode is DeleteMode.PERMANENT and not self.understand.isChecked():
            return
        super().accept()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.confirm_button
            and self._mode is DeleteMode.PERMANENT
            and isinstance(event, QKeyEvent)
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            return True
        return super().eventFilter(watched, event)
