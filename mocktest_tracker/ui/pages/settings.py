"""Settings: appearance, subjects, category structure, data management, about."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ... import config
from ...database import Category, ValidationError
from ...io_csv import export_csv, import_csv
from .. import icons
from ..app_state import AppState
from ..dialogs import CategoryDialog, EditSubjectsDialog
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

        self.header = PageHeader(
            "Settings", "Appearance, subjects, categories and backups."
        )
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

        # --------------------------------------------------------- subjects
        subj = Card()
        head = QHBoxLayout()
        head.addWidget(section_title("Subjects"))
        head.addStretch(1)
        add_subject = primary_button("New subject", "plus")
        add_subject.clicked.connect(self.add_subject)
        head.addWidget(add_subject)
        subj.body.addLayout(head)
        desc = QLabel(
            "Subjects are shared across every test series. Each subcategory chooses "
            "which of these it logs, and its per-subject breakdown feeds the "
            "Subjects statistics pages."
        )
        desc.setObjectName("Faint")
        desc.setWordWrap(True)
        subj.body.addWidget(desc)
        self.subject_rows = QVBoxLayout()
        self.subject_rows.setSpacing(4)
        subj.body.addLayout(self.subject_rows)
        root.addWidget(subj)

        # ------------------------------------------------------- categories
        cat_card = Card()
        chead = QHBoxLayout()
        chead.addWidget(section_title("Categories"))
        chead.addStretch(1)
        add_principal = primary_button("New principal category", "plus")
        add_principal.clicked.connect(self.add_principal)
        chead.addWidget(add_principal)
        cat_card.body.addLayout(chead)
        cdesc = QLabel(
            "Right-click any principal category in the sidebar to add subcategories. "
            "Right-click a subcategory to choose the subjects it logs."
        )
        cdesc.setObjectName("Faint")
        cdesc.setWordWrap(True)
        cat_card.body.addWidget(cdesc)
        self.cat_rows = QVBoxLayout()
        self.cat_rows.setSpacing(4)
        cat_card.body.addLayout(self.cat_rows)
        root.addWidget(cat_card)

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
        self.btn_backup = secondary_button("Back up everything", "save")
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

        data.body.addWidget(divider())
        danger_row = QHBoxLayout()
        danger_row.setSpacing(10)
        danger_text = QLabel(
            "Start over: remove every category, subject and logged test, "
            "leaving the app exactly as it was on first launch."
        )
        danger_text.setObjectName("Faint")
        danger_text.setWordWrap(True)
        danger_row.addWidget(danger_text, 1)
        self.btn_reset = secondary_button("Reset to factory", "trash", self.p.danger)
        self.btn_reset.clicked.connect(self.reset_to_factory)
        danger_row.addWidget(self.btn_reset)
        data.body.addLayout(danger_row)
        root.addWidget(data)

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
        size = os.path.getsize(db.path) / 1024 if os.path.exists(db.path) else 0
        self.data_status.setText(
            f"{db.test_count()} tests stored · database size {size:.1f} KB"
        )

        # subjects ---------------------------------------------------------
        while self.subject_rows.count():
            item = self.subject_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        counts = db.subject_entry_counts()
        for subject in db.subjects():
            row = QFrame()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 5, 0, 5)
            lay.setSpacing(10)
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {subject.color};")
            lay.addWidget(dot)
            name = QLabel(subject.name)
            name.setStyleSheet("font-weight: 600;")
            lay.addWidget(name)
            cnt = QLabel(f"{counts.get(subject.id, 0)} entries")
            cnt.setObjectName("Faint")
            lay.addWidget(cnt)
            lay.addStretch(1)
            rename = icon_button("edit", "Rename subject")
            rename.clicked.connect(lambda _=False, sid=subject.id: self.rename_subject(sid))
            lay.addWidget(rename)
            delete = icon_button("trash", "Delete subject", self.p.danger)
            delete.clicked.connect(lambda _=False, sid=subject.id: self.delete_subject(sid))
            lay.addWidget(delete)
            self.subject_rows.addWidget(row)

        # categories -------------------------------------------------------
        while self.cat_rows.count():
            item = self.cat_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for principal in db.principals():
            self.cat_rows.addWidget(self._principal_row(principal))
            for child in db.children(principal.id):
                self.cat_rows.addWidget(self._sub_row(child))

    def _principal_row(self, cat: Category) -> QWidget:
        row = QFrame()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 6, 0, 2)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("layers", self.p.accent, 16))
        lay.addWidget(ic)
        from PySide6.QtGui import QFont

        name = QLabel(cat.name)
        f = QFont()
        f.setBold(True)
        name.setFont(f)
        lay.addWidget(name)
        n = len(self.state.db.children(cat.id))
        lay.addWidget(badge(f"{n} subcategor{'y' if n == 1 else 'ies'}"))
        lay.addStretch(1)
        add = secondary_button("Add subcategory", "plus")
        add.clicked.connect(lambda _=False, cid=cat.id: self.add_subcategory(cid))
        lay.addWidget(add)
        rename = icon_button("edit", "Rename")
        rename.clicked.connect(lambda _=False, cid=cat.id: self.rename_category(cid))
        lay.addWidget(rename)
        delete = icon_button("trash", "Delete principal category", self.p.danger)
        delete.clicked.connect(lambda _=False, cid=cat.id: self.delete_category(cid))
        lay.addWidget(delete)
        return row

    def _sub_row(self, cat: Category) -> QWidget:
        row = QFrame()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(26, 4, 0, 4)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("file", self.p.text_faint, 15))
        lay.addWidget(ic)
        name = QLabel(cat.name)
        lay.addWidget(name)
        subj_names = ", ".join(s.name for s in cat.subjects) or "no subjects assigned"
        lay.addWidget(badge(subj_names, "warning" if not cat.subjects else "default"))
        count = len(self.state.db.tests(cat.id, include_children=True))
        cnt = QLabel(f"{count} tests")
        cnt.setObjectName("Faint")
        lay.addWidget(cnt)
        lay.addStretch(1)
        subs = icon_button("list", "Choose subjects logged")
        subs.clicked.connect(lambda _=False, cid=cat.id: self.edit_subjects(cid))
        lay.addWidget(subs)
        rename = icon_button("edit", "Rename")
        rename.clicked.connect(lambda _=False, cid=cat.id: self.rename_category(cid))
        lay.addWidget(rename)
        delete = icon_button("trash", "Delete subcategory", self.p.danger)
        delete.clicked.connect(lambda _=False, cid=cat.id: self.delete_category(cid))
        lay.addWidget(delete)
        return row

    # --------------------------------------------------------------- actions
    def _on_theme(self) -> None:
        theme = self.theme_combo.currentData()
        if theme != self.state.theme:
            self.state.theme = theme
            self.state.db.set_setting("theme", theme)
            self.state.signals.theme_changed.emit(theme)

    def reset_to_factory(self) -> None:
        """Wipe every category, subject and test after an explicit confirmation."""
        db = self.state.db
        cats = len(db.categories(include_archived=True))
        subs = len(db.subjects(include_archived=True))
        tests = db.test_count()
        if not (cats or subs or tests):
            self.state.notify("Nothing to reset — the app is already empty.") 
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Reset to factory")
        box.setText("Delete everything and start from scratch?")
        box.setInformativeText(
            f"This permanently removes {cats} categor{'y' if cats == 1 else 'ies'}, "
            f"{subs} subject{'s' if subs != 1 else ''} and "
            f"{tests} logged test{'s' if tests != 1 else ''}.\n\n"
            "Back up first if you might want any of it back — this cannot be undone."
        )
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.button(QMessageBox.Yes).setText("Delete everything")
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Yes:
            return
        try:
            db.wipe_catalogue()
        except Exception as exc:
            QMessageBox.critical(self, "Reset failed", f"Could not reset: {exc}")
            return
        self.state.notify("Everything reset — create your first category to begin.", "info")
        self.state.notify_data_changed()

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
            self, "Save database backup", str(config.backup_dir() / default),
            "SQLite backup (*.db)",
        )
        if not path:
            return
        try:
            self.state.db.backup_to(path)
            self.state.notify(
                f"Backup saved (tests, categories and subjects) to {os.path.basename(path)}"
            )
        except Exception as exc:
            self.state.notify(f"Backup failed: {exc}", "error")

    def restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a database backup", str(config.backup_dir()),
            "SQLite backup (*.db *.sqlite)",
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
            self.state.notify("Backup restored")
            self.state.notify_data_changed()
        except ValidationError as exc:
            QMessageBox.critical(self, "Restore failed", str(exc))
        except Exception as exc:
            QMessageBox.critical(self, "Restore failed", f"Could not restore: {exc}")

    def export_all(self) -> None:
        default = f"mocktest_all_tests_{datetime.now():%Y%m%d}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export all tests", default, "CSV files (*.csv)"
        )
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
                self, "Import cancelled",
                "Nothing was imported because some rows are invalid:\n\n"
                + "\n".join(lines) + extra,
            )
            return
        self.state.notify(f"Imported {result.imported} tests")
        self.state.notify_data_changed()

    def add_principal(self) -> None:
        dlg = CategoryDialog(self.state.db, self.state.palette, parent=self)
        if dlg.exec() and dlg.created:
            self.state.notify(f"Category “{dlg.created.name}” created")
            self.state.notify_navigation_changed()

    def add_subcategory(self, principal_id: int) -> None:
        parent = self.state.db.category(principal_id)
        if parent is None:
            return
        dlg = CategoryDialog(
            self.state.db, self.state.palette, parent_category=parent, parent=self
        )
        if dlg.exec() and dlg.created:
            self.state.notify(f"Subcategory “{dlg.created.name}” created")
            self.state.notify_navigation_changed()

    def edit_subjects(self, category_id: int) -> None:
        cat = self.state.db.category(category_id)
        if cat is None:
            return
        dlg = EditSubjectsDialog(self.state.db, self.state.palette, cat, self)
        if dlg.exec() and dlg.saved:
            self.state.notify("Subjects updated")
            self.state.notify_navigation_changed()

    def add_subject(self) -> None:
        name, ok = QInputDialog.getText(self, "New subject", "Subject name:")
        if not ok or not name.strip():
            return
        try:
            self.state.db.create_subject(name)
        except ValidationError as exc:
            QMessageBox.warning(self, "Could not add subject", "\n".join(exc.errors))
            return
        self.state.notify(f"Subject “{name.strip()}” added")
        self.state.notify_navigation_changed()

    def rename_subject(self, subject_id: int) -> None:
        subject = self.state.db.subject(subject_id)
        if not subject:
            return
        name, ok = QInputDialog.getText(
            self, "Rename subject", "New name:", text=subject.name
        )
        if not ok or not name.strip():
            return
        try:
            self.state.db.rename_subject(subject_id, name)
        except ValidationError as exc:
            QMessageBox.warning(self, "Could not rename", "\n".join(exc.errors))
            return
        self.state.notify("Subject renamed")
        self.state.notify_data_changed()

    def delete_subject(self, subject_id: int) -> None:
        subject = self.state.db.subject(subject_id)
        if not subject:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Delete subject")
        box.setText(f"Delete the subject “{subject.name}”?")
        box.setInformativeText(
            "Subjects that are already used by logged tests cannot be deleted."
        )
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.button(QMessageBox.Yes).setText("Delete")
        if box.exec() != QMessageBox.Yes:
            return
        try:
            self.state.db.delete_subject(subject_id)
        except ValidationError as exc:
            QMessageBox.warning(self, "Cannot delete", "\n".join(exc.errors))
            return
        self.state.notify("Subject deleted", "info")
        self.state.notify_data_changed()

    def rename_category(self, category_id: int) -> None:
        cat = self.state.db.category(category_id)
        if not cat:
            return
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=cat.name)
        if not ok or not name.strip():
            return
        try:
            self.state.db.rename_category(category_id, name)
        except ValidationError as exc:
            QMessageBox.warning(self, "Could not rename", "\n".join(exc.errors))
            return
        self.state.notify("Renamed")
        self.state.notify_data_changed()

    def delete_category(self, category_id: int) -> None:
        cat = self.state.db.category(category_id)
        if not cat:
            return
        summary = self.state.db.category_deletion_summary(category_id)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(
            "Delete principal category" if cat.is_principal else "Delete subcategory"
        )
        box.setText(f"Delete “{cat.name}”?")
        detail = []
        if summary["subcategories"]:
            detail.append(
                f"{summary['subcategories']} subcategor"
                f"{'y' if summary['subcategories'] == 1 else 'ies'} inside it"
            )
        if summary["tests"]:
            detail.append(f"{summary['tests']} logged test{'s' if summary['tests'] != 1 else ''}")
        box.setInformativeText(
            ("This also deletes " + " and ".join(detail) + ". ")
            if detail else ""
        )
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.button(QMessageBox.Yes).setText("Delete")
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Yes:
            return
        removed = self.state.db.delete_category(category_id)
        self.state.notify(
            f"Deleted “{cat.name}”" + (f" and {removed} test(s)" if removed else ""), "info"
        )
        self.state.notify_navigation_changed()
