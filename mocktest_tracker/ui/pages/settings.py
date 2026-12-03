"""Settings: appearance, data management, category management, about."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ... import config
from ...database import Database, ValidationError
from ...io_csv import export_csv, import_csv
from .. import icons
from ..app_state import AppState
from ..dialogs import NewCategoryDialog
from ..theme import Palette
from ..widgets import (
    Card,
    PageHeader,
    badge,
    divider,
    icon_button,
    primary_button,
    secondary_button,
    section_title,
)


class SettingsPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.p = state.palette
        self._build()
        self.state.signals.data_changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        host = QWidget()
        scroll.setWidget(host)
        root = QVBoxLayout(host)
        root.setContentsMargins(30, 26, 30, 30)
        root.setSpacing(18)

        self.header = PageHeader("Settings", "Appearance, backups and category management.")
        root.addWidget(self.header)

        # ------------------------------------------------------- appearance
        appearance = Card()
        appearance.body.addWidget(section_title("Appearance"))
        row = QHBoxLayout()
        row.setSpacing(12)
        lbl = QLabel("Theme")
        lbl.setObjectName("Muted")
        row.addWidget(lbl)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.setFixedWidth(170)
        self.theme_combo.currentIndexChanged.connect(self._on_theme)
        row.addWidget(self.theme_combo)
        row.addStretch(1)
        appearance.body.addLayout(row)
        note = QLabel("Your theme choice is saved and restored the next time you open the app.")
        note.setObjectName("Faint")
        appearance.body.addWidget(note)
        root.addWidget(appearance)

        # ------------------------------------------------------------- data
        data = Card()
        data.body.addWidget(section_title("Data & backups"))
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_lbl = QLabel(str(self.state.db.path))
        path_lbl.setObjectName("Faint")
        path_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path_lbl.setWordWrap(True)
        path_row.addWidget(path_lbl, 1)
        open_btn = icon_button("folder", "Open data folder")
        open_btn.clicked.connect(self._open_folder)
        path_row.addWidget(open_btn)
        data.body.addLayout(path_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        self.btn_backup = secondary_button("Back up database", "save")
        self.btn_backup.clicked.connect(self.backup)
        self.btn_restore = secondary_button("Restore from backup", "refresh")
        self.btn_restore.clicked.connect(self.restore)
        self.btn_export = secondary_button("Export all tests to CSV", "download")
        self.btn_export.clicked.connect(self.export_all)
        self.btn_import = secondary_button("Import tests from CSV", "upload")
        self.btn_import.clicked.connect(self.import_csv)
        grid.addWidget(self.btn_backup, 0, 0)
        grid.addWidget(self.btn_restore, 0, 1)
        grid.addWidget(self.btn_export, 1, 0)
        grid.addWidget(self.btn_import, 1, 1)
        for i in range(2):
            grid.setColumnStretch(i, 1)
        data.body.addLayout(grid)

        self.data_status = QLabel("")
        self.data_status.setObjectName("Faint")
        self.data_status.setWordWrap(True)
        data.body.addWidget(self.data_status)
        root.addWidget(data)

        # -------------------------------------------------------- categories
        cat_card = Card()
        head = QHBoxLayout()
        head.addWidget(section_title("JEE Advanced categories"))
        head.addStretch(1)
        add_cat = primary_button("New category", "plus")
        add_cat.clicked.connect(self.add_category)
        head.addWidget(add_cat)
        cat_card.body.addLayout(head)
        desc = QLabel(
            "Create a category for any teacher, coaching institute or test series. "
            "Choose whether it holds full mocks, subject-wise tests, or a mix."
        )
        desc.setObjectName("Faint")
        desc.setWordWrap(True)
        cat_card.body.addWidget(desc)
        self.cat_rows = QVBoxLayout()
        self.cat_rows.setSpacing(6)
        cat_card.body.addLayout(self.cat_rows)
        root.addWidget(cat_card)

        # ------------------------------------------------------------- about
        about = Card()
        about.body.addWidget(section_title("About"))
        about_text = QLabel(
            f"<b>MockTest Tracker</b> v{config.APP_VERSION}<br>"
            "A fully offline desktop app built with Python, PySide6, SQLite and Matplotlib.<br>"
            "Your data never leaves this computer."
        )
        about_text.setObjectName("Muted")
        about_text.setWordWrap(True)
        about.body.addWidget(about_text)
        root.addWidget(about)
        root.addStretch(1)

    def set_palette(self, p: Palette) -> None:
        self.p = p

    # --------------------------------------------------------------- refresh
    def refresh(self, *_) -> None:
        idx = 1 if self.state.theme == "dark" else 0
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.blockSignals(False)

        db = self.state.db
        tests = db.test_count()
        size = os.path.getsize(db.path) / 1024 if os.path.exists(db.path) else 0
        self.data_status.setText(f"{tests} tests stored · database size {size:.1f} KB")

        while self.cat_rows.count():
            item = self.cat_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        advanced = db.category_by_key("jee_advanced")
        if advanced:
            for child in db.children(advanced.id):
                if child.key in ("vinay", "allen"):
                    self.cat_rows.addWidget(self._category_row(child, deletable=False))
                else:
                    self.cat_rows.addWidget(self._category_row(child, deletable=True))

    def _category_row(self, cat, deletable: bool) -> QWidget:
        row = QFrame()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("folder", self.p.text_faint, 16))
        lay.addWidget(ic)
        name = QLabel(cat.name)
        name.setStyleSheet("font-weight: 600;")
        lay.addWidget(name)
        kind = {"full": "Full mocks", "subject": "Subject-wise", "mixed": "Mixed"}.get(
            cat.category_type, cat.category_type
        )
        lay.addWidget(badge(kind))
        count = len(self.state.db.tests(cat.id, include_children=True))
        cnt = QLabel(f"{count} tests")
        cnt.setObjectName("Faint")
        lay.addWidget(cnt)
        lay.addStretch(1)

        if cat.key == "vinay":
            add_subj = icon_button("plus", "Add subject")
            add_subj.clicked.connect(lambda: self.add_subject(cat.id))
            lay.addWidget(add_subj)
        if not cat.is_builtin:
            rename = icon_button("edit", "Rename category")
            rename.clicked.connect(lambda: self.rename_category(cat.id))
            lay.addWidget(rename)
        if deletable:
            delete = icon_button("trash", "Delete category", self.p.danger)
            delete.clicked.connect(lambda: self.delete_category(cat.id))
            lay.addWidget(delete)
        return row

    # --------------------------------------------------------------- actions
    def _on_theme(self) -> None:
        theme = self.theme_combo.currentData()
        if theme != self.state.theme:
            self.state.theme = theme
            self.state.db.set_setting("theme", theme)
            self.state.signals.theme_changed.emit(theme)

    def _open_folder(self) -> None:
        path = config.data_dir()
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            self.state.notify(f"Could not open folder: {exc}", "error")

    def backup(self) -> None:
        default = f"mocktest_backup_{datetime.now():%Y%m%d_%H%M}.db"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save database backup", str(config.backup_dir() / default), "SQLite backup (*.db)"
        )
        if not path:
            return
        try:
            self.state.db.backup_to(path)
            self.state.notify(f"Backup saved to {os.path.basename(path)}")
        except Exception as exc:
            self.state.notify(f"Backup failed: {exc}", "error")

    def restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a database backup", str(config.backup_dir()), "SQLite backup (*.db *.sqlite)"
        )
        if not path:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Restore database")
        box.setText("Replace all current data with this backup?")
        box.setInformativeText(
            "Your existing database is copied to a .pre-restore.bak file first, "
            "so a mistake is recoverable."
        )
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.button(QMessageBox.Yes).setText("Restore")
        if box.exec() != QMessageBox.Yes:
            return
        try:
            self.state.db.restore_from(path)
            self.state.notify("Backup restored — reloading data")
            self.state.notify_data_changed()
        except ValidationError as exc:
            QMessageBox.critical(self, "Restore failed", str(exc))
        except Exception as exc:
            QMessageBox.critical(self, "Restore failed", f"Could not restore: {exc}")

    def export_all(self) -> None:
        default = f"mocktest_all_tests_{datetime.now():%Y%m%d}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export all tests", default, "CSV files (*.csv)")
        if not path:
            return
        try:
            recs = self.state.db.all_tests()
            export_csv(self.state.db, path, recs)
            self.state.notify(f"Exported {len(recs)} tests")
        except Exception as exc:
            self.state.notify(f"Export failed: {exc}", "error")

    def import_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import tests", "", "CSV files (*.csv)")
        if not path:
            return
        try:
            result = import_csv(self.state.db, path)
        except ValidationError as exc:
            QMessageBox.warning(self, "Import failed", "\n".join(exc.errors))
            return
        if result.issues:
            lines = [f"Row {i.row}: {i.message}" for i in result.issues[:12]]
            extra = "" if len(result.issues) <= 12 else f"\n… and {len(result.issues) - 12} more"
            QMessageBox.warning(
                self,
                "Import cancelled",
                "Nothing was imported because some rows are invalid:\n\n"
                + "\n".join(lines) + extra,
            )
            return
        msg = f"Imported {result.imported} tests."
        if result.created_categories:
            msg += f" Created {len(result.created_categories)} new categor(y/ies)."
        self.state.notify(msg)
        self.state.notify_data_changed()

    def add_category(self) -> None:
        dlg = NewCategoryDialog(self.state.db, self.state.palette, parent=self)
        if dlg.exec() and dlg.created:
            self.state.notify(f"Category “{dlg.created.name}” created")
            self.state.signals.category_changed.emit()
            self.state.notify_data_changed()

    def add_subject(self, parent_id: int) -> None:
        name, ok = QInputDialog.getText(self, "Add subject", "Subject name:")
        if not ok or not name.strip():
            return
        try:
            self.state.db.add_subject(parent_id, name)
        except ValidationError as exc:
            QMessageBox.warning(self, "Could not add subject", "\n".join(exc.errors))
            return
        self.state.notify(f"Subject “{name.strip()}” added")
        self.state.signals.category_changed.emit()
        self.state.notify_data_changed()

    def rename_category(self, category_id: int) -> None:
        cat = self.state.db.category(category_id)
        if not cat:
            return
        name, ok = QInputDialog.getText(self, "Rename category", "New name:", text=cat.name)
        if not ok or not name.strip():
            return
        try:
            self.state.db.rename_category(category_id, name)
        except ValidationError as exc:
            QMessageBox.warning(self, "Could not rename", "\n".join(exc.errors))
            return
        self.state.notify("Category renamed")
        self.state.signals.category_changed.emit()
        self.state.notify_data_changed()

    def delete_category(self, category_id: int) -> None:
        cat = self.state.db.category(category_id)
        if not cat:
            return
        count = len(self.state.db.tests(category_id, include_children=True))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Delete category")
        box.setText(f"Delete “{cat.name}” and its {count} test(s)?")
        box.setInformativeText("This cannot be undone. Consider backing up first.")
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.button(QMessageBox.Yes).setText("Delete")
        if box.exec() != QMessageBox.Yes:
            return
        try:
            self.state.db.delete_category(category_id)
        except ValidationError as exc:
            QMessageBox.warning(self, "Cannot delete", "\n".join(exc.errors))
            return
        self.state.notify("Category deleted", "info")
        self.state.signals.category_changed.emit()
        self.state.notify_data_changed()
