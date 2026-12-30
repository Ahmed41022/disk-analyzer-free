"""Choose report options and write the selected export in the shared worker pool."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from dafree import api
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.widgets.controls import indent_number
from dafree.i18n import _
from dafree.report.export import ExportFormat, ExportOptions, write_export

_SUFFIXES: dict[ExportFormat, str] = {
    "csv": ".csv",
    "json": ".json",
    "html": ".html",
    "pdf": ".pdf",
}


@dataclass(frozen=True)
class _ExportJob:
    """Identify one immutable export request and its output destination."""

    tree: api.Tree
    options: ExportOptions
    path: Path


class ExportDialog(QDialog):
    """Configure a report from one completed tree and retain its result state."""

    exportFinished = Signal(bool)

    def __init__(  # noqa: PLR0915 -- assemble this dialog's fixed controls and signal wiring.
        self,
        tree: api.Tree,
        runner: TaskRunner,
        parent: QWidget | None = None,
        *,
        selected_scope: int | None = None,
        locale: str | None = None,
    ) -> None:
        super().__init__(parent)
        tree.node(0)
        if selected_scope is not None:
            tree.node(selected_scope)
        self.setWindowTitle(_("Export"))
        self.setObjectName("dialog.export")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(450)
        self._tree = tree
        self._runner = runner
        self._selected_scope = selected_scope
        self._locale = locale
        self._job: _ExportJob | None = None
        self._closed = False
        self.last_path: Path | None = None
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.format_combo = QComboBox(self)
        self.format_combo.setObjectName("export.format")
        for label, value in (("CSV", "csv"), ("JSON", "json"), ("HTML", "html"), ("PDF", "pdf")):
            self.format_combo.addItem(label, value)
        form.addRow(_("Format"), self.format_combo)

        self.scope_combo = QComboBox(self)
        self.scope_combo.setObjectName("export.scope")
        self.scope_combo.addItem(_("Whole scan"), False)
        self.scope_combo.addItem(_("Selected row"), True)
        model = self.scope_combo.model()
        if isinstance(model, QStandardItemModel):
            selected_item = model.item(1)
            if selected_item is not None:
                selected_item.setEnabled(selected_scope is not None)
        form.addRow(_("Scope"), self.scope_combo)

        self.depth_spin = QSpinBox(self)
        indent_number(self.depth_spin)
        self.depth_spin.setObjectName("export.depth")
        self.depth_spin.setRange(-1, 65535)
        self.depth_spin.setSpecialValueText(_("Default"))
        self.depth_spin.setValue(-1)
        form.addRow(_("Depth"), self.depth_spin)

        self.include_files_check = QCheckBox(_("Include files"), self)
        self.include_files_check.setObjectName("export.include-files")
        self.include_files_check.setChecked(True)
        form.addRow("", self.include_files_check)

        self.excel_check = QCheckBox(_("Excel-compatible CSV"), self)
        self.excel_check.setObjectName("export.excel")
        form.addRow("", self.excel_check)

        self.status = QLabel("", self)
        self.status.setObjectName("export.status")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.progress = QProgressBar(self)
        self.progress.setObjectName("export.progress")
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)

        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.open_button = QPushButton(_("Open file"), self)
        self.open_button.setObjectName("export.open-file")
        self.open_button.hide()
        self.open_button.clicked.connect(self._open_file)
        buttons.addWidget(self.open_button)
        buttons.addStretch(1)
        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.close_button = self.button_box.button(QDialogButtonBox.StandardButton.Close)
        self.export_button = QPushButton(_("Export"), self)
        self.export_button.setObjectName("export.start")
        self.export_button.setDefault(True)
        self.export_button.clicked.connect(self.start_export)
        self.button_box.addButton(self.export_button, QDialogButtonBox.ButtonRole.AcceptRole)
        self.button_box.rejected.connect(self.reject)
        buttons.addWidget(self.button_box)

        self.format_combo.currentIndexChanged.connect(self._controls_changed)
        self.scope_combo.currentIndexChanged.connect(self._controls_changed)
        self.depth_spin.valueChanged.connect(self._options_changed)
        self.include_files_check.toggled.connect(self._options_changed)
        self.excel_check.toggled.connect(self._options_changed)
        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)
        self._controls_changed()
        self.adjustSize()

    def _format(self) -> ExportFormat:
        value = self.format_combo.currentData()
        if value not in _SUFFIXES:
            raise ValueError("Unknown export format")
        return cast(ExportFormat, value)

    def _controls_changed(self, *_args: object) -> None:
        selected_format = self._format()
        self.depth_spin.setEnabled(selected_format != "pdf")
        self.excel_check.setEnabled(selected_format == "csv")
        if selected_format != "csv":
            self.excel_check.setChecked(False)
        self._options_changed()

    def _options_changed(self, *_args: object) -> None:
        self.open_button.hide()
        if self._job is None:
            self.status.clear()

    def _build_options(self) -> ExportOptions:
        selected = self.scope_combo.currentData() is True
        if selected and self._selected_scope is None:
            raise ValueError("No row is selected")
        export_format = self._format()
        return ExportOptions(
            format=export_format,
            scope=(self._selected_scope if self._selected_scope is not None else 0)
            if selected
            else 0,
            depth=(
                None
                if export_format == "pdf" or self.depth_spin.value() == -1
                else self.depth_spin.value()
            ),
            include_files=self.include_files_check.isChecked(),
            excel=self.excel_check.isChecked() if export_format == "csv" else False,
            locale=self._locale,
        )

    def start_export(self) -> None:
        """Choose a new path, freeze the settings, and submit the writer."""
        if self._job is not None or self._closed:
            return
        options = self._build_options()
        extension = _SUFFIXES[options.format]
        file_filter = f"{options.format.upper()} (*{extension})"
        filename, _selected = QFileDialog.getSaveFileName(
            self,
            _("Export"),
            f"disk-usage-report{extension}",
            file_filter,
            file_filter,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.casefold() != extension:
            path = path.with_name(path.name + extension)
        job = _ExportJob(self._tree, options, path)
        self._job = job
        self.last_path = None
        self._set_busy(True)
        self.open_button.hide()
        self.status.setText(_("Exporting…"))

        def run() -> None:
            write_export(job.path, job.tree, job.options)

        self._runner.submit(run, task_id=job)

    def _set_busy(self, busy: bool) -> None:
        self.format_combo.setEnabled(not busy)
        self.scope_combo.setEnabled(not busy)
        self.depth_spin.setEnabled(not busy and self._format() != "pdf")
        self.include_files_check.setEnabled(not busy)
        self.excel_check.setEnabled(not busy and self._format() == "csv")
        self.export_button.setEnabled(not busy)
        self.close_button.setEnabled(not busy)
        self.progress.setVisible(busy)

    def _finished(self, task: object, result: object) -> None:
        if task is not self._job:
            return
        job, self._job = self._job, None
        if self._closed:
            return
        self._set_busy(False)
        if job is None:
            return
        self.status.setText(_("Export complete: {name}").format(name=job.path.name))
        self.last_path = job.path
        self.open_button.show()
        self.exportFinished.emit(True)

    def _failed(self, task: object, error: str) -> None:
        if task is not self._job:
            return
        self._job = None
        if self._closed:
            return
        self._set_busy(False)
        self.status.setText(_("Could not export: {error}").format(error=error))
        self.open_button.hide()
        self.exportFinished.emit(False)

    def _open_file(self) -> None:
        if (
            self.last_path is not None
            and self.open_button.isVisible()
            and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_path)))
        ):
            self.status.setText(_("Could not open the exported file."))

    def reject(self) -> None:
        if self._job is not None:
            return
        self._closed = True
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._job is not None:
            event.ignore()
            return
        self._closed = True
        super().closeEvent(event)


__all__ = ["ExportDialog"]
