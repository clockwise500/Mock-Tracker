"""Add / edit / view-test / category dialogs.

Notable fixes in v2
-------------------
* Time, test time, rank, participants and percentile are plain ``QLineEdit``
  fields with validators.  (v1 used ``QDoubleSpinBox`` + ``setSpecialValueText``
  which made the field reject typing entirely.)
* The calendar popup gets an explicit stylesheet so selected/adjacent-month
  dates are legible in both themes.
* Tests log a per-subject breakdown for exactly the subjects the chosen
  subcategory declares.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Sequence

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..database import (
    Category,
    Database,
    Subject,
    TestRecord,
    TestSubject,
    ValidationError,
    validate_test,
)
from ..stats import accuracy, attempt_rate
from . import icons
from .theme import Palette
from .widgets import badge, divider, primary_button, secondary_button


# --------------------------------------------------------------------------- #
# Input helpers
# --------------------------------------------------------------------------- #
class OptNumberEdit(QLineEdit):
    """Optional numeric text field — blank means "not recorded"."""

    def __init__(self, *, decimals: bool = True, placeholder: str = "—", maximum: float = 1e9):
        super().__init__()
        self._decimals = decimals
        self.setPlaceholderText(placeholder)
        if decimals:
            validator = QDoubleValidator(-1e9, maximum, 2, self)
            validator.setNotation(QDoubleValidator.StandardNotation)
            self.setValidator(validator)
        else:
            self.setValidator(QIntValidator(0, int(maximum), self))
        self.setAlignment(Qt.AlignLeft)

    def value(self) -> float | None:
        text = self.text().strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None

    def int_value(self) -> int | None:
        v = self.value()
        return None if v is None else int(v)

    def set_value(self, value: float | None) -> None:
        if value is None:
            self.clear()
        elif self._decimals:
            self.setText(f"{value:g}")
        else:
            self.setText(str(int(value)))


class RequiredNumberEdit(OptNumberEdit):
    def __init__(self, *, decimals: bool = True, placeholder: str = "0", default: str = "0"):
        super().__init__(decimals=decimals, placeholder=placeholder)
        self.setText(default)


# --------------------------------------------------------------------------- #
# Subject breakdown editor
# --------------------------------------------------------------------------- #
class SubjectBreakdown(QWidget):
    """One editable row per subject the subcategory logs."""

    COLUMNS = ("Subject", "Max marks", "Obtained", "Questions", "Correct", "Incorrect", "Unattempted")

    def __init__(self, palette: Palette, parent: QWidget | None = None):
        super().__init__(parent)
        self.p = palette
        self._rows: list[dict[str, Any]] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        head = QHBoxLayout()
        title = QLabel("Subject breakdown")
        title.setStyleSheet("font-weight: 650; font-size: 13px;")
        head.addWidget(title)
        head.addStretch(1)
        self.hint = QLabel("")
        self.hint.setStyleSheet(f"color: {palette.text_muted}; font-size: 11.5px;")
        head.addWidget(self.hint)
        root.addLayout(head)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.NoFrame)
        self.table.verticalHeader().setDefaultSectionSize(36)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, len(self.COLUMNS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.table.setMinimumHeight(80)
        root.addWidget(self.table)

        self.empty = QLabel(
            "This subcategory has no subjects assigned. Add some in Settings → "
            "Subjects so you can log a per-subject breakdown."
        )
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color: {palette.text_muted}; font-size: 12px;")
        self.empty.setVisible(False)
        root.addWidget(self.empty)

    def set_subjects(self, subjects: Sequence[Subject], existing: Sequence[TestSubject] = ()) -> None:
        existing_by_id = {s.subject_id: s for s in existing}
        self._rows = []
        self.table.setRowCount(len(subjects))
        for r, subject in enumerate(subjects):
            prior = existing_by_id.get(subject.id)
            name_item = QTableWidgetItem(subject.name)
            name_item.setFlags(Qt.ItemIsEnabled)
            name_item.setForeground(Qt.black)
            self.table.setItem(r, 0, name_item)

            edits: dict[str, QLineEdit] = {}
            specs = [
                ("total_marks", True),
                ("obtained_marks", True),
                ("total_questions", False),
                ("correct", False),
                ("incorrect", False),
            ]
            for c, (key, dec) in enumerate(specs, start=1):
                edit = OptNumberEdit(decimals=dec)
                if prior:
                    edit.set_value(getattr(prior, key))
                edit.textChanged.connect(lambda *_, rr=r: self._update_row(rr))
                self.table.setCellWidget(r, c, edit)
                edits[key] = edit

            unattr = QTableWidgetItem("0")
            unattr.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(r, 6, unattr)

            self._rows.append({"subject": subject, "edits": edits, "unattempted": unattr})
        self.table.setVisible(bool(subjects))
        self.empty.setVisible(not subjects)
        self.hint.setText(f"{len(subjects)} subject(s) mapped to this subcategory")
        for r in range(len(subjects)):
            self._update_row(r)

    def _update_row(self, r: int) -> None:
        if r >= len(self._rows):
            return
        row = self._rows[r]
        try:
            total = float(row["edits"]["total_questions"].text() or 0)
            correct = float(row["edits"]["correct"].text() or 0)
            incorrect = float(row["edits"]["incorrect"].text() or 0)
        except ValueError:
            total = correct = incorrect = 0
        value = max(0, int(total - correct - incorrect))
        row["unattempted"].setText(str(value))
        p = self.p
        over = (total - correct - incorrect) < 0
        row["unattempted"].setForeground(
            Qt.red if over else Qt.black
        )

    def payload(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in self._rows:
            subject: Subject = row["subject"]
            edits = row["edits"]
            values = {k: e.value() for k, e in edits.items()}
            # skip rows the user left completely blank
            if all(v is None for v in values.values()):
                continue
            out.append(
                {
                    "subject_id": subject.id,
                    "subject_name": subject.name,
                    "total_marks": values["total_marks"] or 0,
                    "obtained_marks": values["obtained_marks"] or 0,
                    "total_questions": int(values["total_questions"] or 0),
                    "correct": int(values["correct"] or 0),
                    "incorrect": int(values["incorrect"] or 0),
                }
            )
        return out

    def totals(self) -> dict[str, float]:
        total = obtained = 0.0
        tq = correct = incorrect = 0.0
        for row in self._rows:
            e = row["edits"]
            total += e["total_marks"].value() or 0
            obtained += e["obtained_marks"].value() or 0
            tq += e["total_questions"].value() or 0
            correct += e["correct"].value() or 0
            incorrect += e["incorrect"].value() or 0
        return {"total_marks": total, "obtained_marks": obtained,
                "total_questions": tq, "correct": correct, "incorrect": incorrect}


# --------------------------------------------------------------------------- #
# Main add / edit dialog
# --------------------------------------------------------------------------- #
class TestDialog(QDialog):
    def __init__(
        self,
        db: Database,
        palette: Palette,
        *,
        default_category_id: int | None = None,
        record: TestRecord | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.p = palette
        self.record = record
        self.is_edit = record is not None
        self.saved: TestRecord | None = None
        self._cat_map: dict[int, Category] = {}

        self.setWindowTitle("Edit test" if self.is_edit else "Log a test")
        self.setModal(True)
        self.resize(980, 760)
        self.setStyleSheet(_dialog_style(palette))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # scrollable body ---------------------------------------------------
        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)
        host = QWidget()
        scroll.setWidget(host)
        root = QVBoxLayout(host)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)

        # header
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap("file", palette.accent, 22))
        head.addWidget(ic)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel("Edit test record" if self.is_edit else "Log a test")
        t.setStyleSheet("font-size: 18px; font-weight: 700;")
        s = QLabel("Fields marked * are required. Unattempted is calculated automatically.")
        s.setStyleSheet(f"color: {palette.text_muted}; font-size: 12px;")
        titles.addWidget(t)
        titles.addWidget(s)
        head.addLayout(titles, 1)
        root.addLayout(head)
        root.addWidget(divider())

        # ------------------------------------------------------- core fields
        top = QHBoxLayout()
        top.setSpacing(24)

        left = QFormLayout()
        left.setSpacing(9)
        left.setLabelAlignment(Qt.AlignLeft)
        left.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(240)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Full Length Mock 4")
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd MMM yyyy")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setMinimumWidth(150)

        left.addRow(self._label("Subcategory *"), self.category_combo)
        left.addRow(self._label("Test name / number *"), self.name_edit)
        left.addRow(self._label("Date *"), self.date_edit)

        right = QFormLayout()
        right.setSpacing(9)
        right.setLabelAlignment(Qt.AlignLeft)
        right.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.total_marks = RequiredNumberEdit()
        self.obtained_marks = RequiredNumberEdit()
        self.total_q = RequiredNumberEdit(decimals=False)
        self.correct = RequiredNumberEdit(decimals=False)
        self.incorrect = RequiredNumberEdit(decimals=False)
        self.unattempted = QLineEdit("0")
        self.unattempted.setReadOnly(True)
        self.unattempted.setFocusPolicy(Qt.NoFocus)
        self.unattempted.setObjectName("ReadOnly")

        right.addRow(self._label("Total marks *"), self.total_marks)
        right.addRow(self._label("Obtained marks *"), self.obtained_marks)

        right2 = QFormLayout()
        right2.setSpacing(9)
        right2.setLabelAlignment(Qt.AlignLeft)
        right2.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        right2.addRow(self._label("Total questions *"), self.total_q)
        right2.addRow(self._label("Correct *"), self.correct)
        right2.addRow(self._label("Incorrect *"), self.incorrect)
        right2.addRow(self._label("Unattempted"), self.unattempted)

        top.addLayout(left, 1)
        top.addLayout(right, 1)
        top.addLayout(right2, 1)
        root.addLayout(top)

        self.copy_btn = secondary_button("Copy totals from subject breakdown", "copy")
        self.copy_btn.clicked.connect(self._copy_subject_totals)
        row_copy = QHBoxLayout()
        row_copy.addWidget(self.copy_btn)
        row_copy.addStretch(1)
        root.addLayout(row_copy)

        # ------------------------------------------------- subject breakdown
        self.breakdown = SubjectBreakdown(palette)
        root.addWidget(self.breakdown)

        # ------------------------------------------------------------- meta
        root.addWidget(divider())
        meta = QGridLayout()
        meta.setHorizontalSpacing(18)
        meta.setVerticalSpacing(9)

        self.time_taken = OptNumberEdit(decimals=False, placeholder="e.g. 165")
        self.test_time = OptNumberEdit(decimals=False, placeholder="e.g. 180")
        self.rank = OptNumberEdit(decimals=False, placeholder="e.g. 42")
        self.participants = OptNumberEdit(decimals=False, placeholder="e.g. 12500")
        self.percentile = OptNumberEdit(decimals=True, placeholder="e.g. 98.62", maximum=100)

        meta.addWidget(self._label("Time taken (min)"), 0, 0)
        meta.addWidget(self.time_taken, 1, 0)
        meta.addWidget(self._label("Test time (min)"), 0, 1)
        meta.addWidget(self.test_time, 1, 1)
        meta.addWidget(self._label("Percentile"), 0, 2)
        meta.addWidget(self.percentile, 1, 2)

        rank_row = QHBoxLayout()
        rank_row.setSpacing(4)
        rank_row.addWidget(self.rank, 1)
        slash = QLabel("/")
        slash.setStyleSheet(f"color: {palette.text_muted}; font-weight: 700; font-size: 15px;")
        rank_row.addWidget(slash)
        rank_row.addWidget(self.participants, 1)
        rank_box = QWidget()
        rank_box.setLayout(rank_row)
        meta.addWidget(self._label("Rank / total appeared"), 0, 3)
        meta.addWidget(rank_box, 1, 3)
        for c in range(4):
            meta.setColumnStretch(c, 1)
        root.addLayout(meta)

        # -------------------------------------------------------------- notes
        notes = QVBoxLayout()
        notes.setSpacing(5)
        notes.addWidget(self._label("Remarks / observations"))
        self.remarks = QPlainTextEdit()
        self.remarks.setPlaceholderText("What went well, what to fix before the next test…")
        self.remarks.setFixedHeight(64)
        notes.addWidget(self.remarks)
        root.addLayout(notes)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        # ------------------------------------------------------------ footer
        footer = QWidget()
        froot = QHBoxLayout(footer)
        froot.setContentsMargins(24, 10, 24, 14)
        froot.setSpacing(8)
        self.preview_label = QLabel("")
        self.preview_label.setStyleSheet(f"color: {palette.text_muted}; font-size: 12px;")
        froot.addWidget(self.preview_label)
        froot.addStretch(1)
        cancel = secondary_button("Cancel")
        cancel.clicked.connect(self.reject)
        froot.addWidget(cancel)
        save = primary_button("Save test", "check")
        save.clicked.connect(self._save)
        save.setDefault(True)
        froot.addWidget(save)
        outer.addWidget(footer)

        # ------------------------------------------------------------- wiring
        self._load_categories()
        if default_category_id:
            self._select_category(default_category_id)
        self.category_combo.currentIndexChanged.connect(self._on_category_changed)
        self._on_category_changed()

        for w in (self.total_q, self.correct, self.incorrect):
            w.textChanged.connect(self._update_preview)
        for w in (self.total_marks, self.obtained_marks):
            w.textChanged.connect(self._update_preview)

        if self.is_edit and record:
            self._populate(record)
        self._update_preview()
        self.name_edit.setFocus()

    # ------------------------------------------------------------------ utils
    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {self.p.text_muted}; font-size: 12.5px; font-weight: 600;")
        return lbl

    def _load_categories(self) -> None:
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self._cat_map.clear()
        for principal in self.db.principals():
            children = self.db.children(principal.id)
            if children:
                self.category_combo.addItem(f"──  {principal.name}  ──", None)
                idx = self.category_combo.count() - 1
                self.category_combo.model().item(idx).setEnabled(False)
                for child in children:
                    self.category_combo.addItem(f"   {principal.name}  ›  {child.name}", child.id)
                    self._cat_map[child.id] = child
            else:
                self.category_combo.addItem(principal.name, principal.id)
                self._cat_map[principal.id] = principal
        self.category_combo.blockSignals(False)

    def _select_category(self, category_id: int) -> None:
        idx = self.category_combo.findData(category_id)
        if idx >= 0:
            self.category_combo.setCurrentIndex(idx)

    def _on_category_changed(self) -> None:
        cid = self.category_combo.currentData()
        cat = self._cat_map.get(cid) if cid else None
        subjects = list(cat.subjects) if cat else []
        existing = self.record.subjects if (self.is_edit and self.record) else ()
        if cat and self.record and cid == self.record.category_id:
            mapped_ids = {s.id for s in subjects}
            for entry in existing:
                if entry.subject_id not in mapped_ids:
                    subject = self.db.subject(entry.subject_id)
                    if subject:
                        subjects.append(subject)
        self.breakdown.set_subjects(subjects, existing or ())
        if len(subjects) == 1:
            self.breakdown.hint.setText("Leave the breakdown blank to use the overall totals.")
        elif len(subjects) > 1:
            self.breakdown.hint.setText("Fill in each covered subject to include it in statistics.")

    def _populate(self, rec: TestRecord) -> None:
        self._select_category(rec.category_id)
        self.name_edit.setText(rec.test_name)
        d = QDate.fromString(rec.test_date, "yyyy-MM-dd")
        if d.isValid():
            self.date_edit.setDate(d)
        self.total_marks.set_value(rec.total_marks)
        self.obtained_marks.set_value(rec.obtained_marks)
        self.total_q.set_value(rec.total_questions)
        self.correct.set_value(rec.correct)
        self.incorrect.set_value(rec.incorrect)
        self.time_taken.set_value(rec.time_taken_min)
        self.test_time.set_value(rec.test_time_min)
        self.rank.set_value(rec.rank)
        self.participants.set_value(rec.participants)
        self.percentile.set_value(rec.percentile)
        self.remarks.setPlainText(rec.remarks or "")

    def _copy_subject_totals(self) -> None:
        t = self.breakdown.totals()
        if t["total_marks"] <= 0 and t["total_questions"] <= 0:
            self.state_error("Fill the subject breakdown first, then copy the totals.")
            return
        self.total_marks.set_value(t["total_marks"])
        self.obtained_marks.set_value(t["obtained_marks"])
        self.total_q.set_value(int(t["total_questions"]))
        self.correct.set_value(int(t["correct"]))
        self.incorrect.set_value(int(t["incorrect"]))
        self.error_label.setVisible(False)

    def state_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _update_preview(self) -> None:
        total = self.total_q.int_value() or 0
        correct = self.correct.int_value() or 0
        incorrect = self.incorrect.int_value() or 0
        unattempted = total - correct - incorrect
        self.unattempted.setText(str(max(0, unattempted)))
        marks = self.total_marks.value() or 0
        obtained = self.obtained_marks.value() or 0
        pct = (obtained / marks * 100) if marks > 0 else None
        attempted = correct + incorrect
        acc = (correct / attempted * 100) if attempted > 0 else None
        bits = []
        bits.append(f"Percentage {'—' if pct is None else f'{pct:.1f}%'}")
        bits.append(f"Accuracy {'—' if acc is None else f'{acc:.1f}%'}")
        bits.append(f"Unattempted {max(0, unattempted)}")
        if unattempted < 0:
            bits.append("⚠ more attempted than total questions")
        self.preview_label.setText("   ·   ".join(bits))

    # ------------------------------------------------------------------- save
    def _payload(self) -> dict[str, Any]:
        return {
            "category_id": self.category_combo.currentData(),
            "subject": self.record.subject if self.record else None,
            "test_name": self.name_edit.text(),
            "test_date": self.date_edit.date().toString("yyyy-MM-dd"),
            "total_marks": self.total_marks.text().strip(),
            "obtained_marks": self.obtained_marks.text().strip(),
            "total_questions": self.total_q.text().strip(),
            "correct": self.correct.text().strip(),
            "incorrect": self.incorrect.text().strip(),
            "time_taken_min": self.time_taken.text().strip() or None,
            "test_time_min": self.test_time.text().strip() or None,
            "rank": self.rank.text().strip() or None,
            "participants": self.participants.text().strip() or None,
            "percentile": self.percentile.text().strip() or None,
            "remarks": self.remarks.toPlainText().strip() or None,
            "subjects": self.breakdown.payload(),
        }

    def _save(self) -> None:
        self.error_label.setVisible(False)
        payload = self._payload()
        if not payload["category_id"]:
            self.state_error("Please choose a subcategory.")
            return
        try:
            validate_test(payload)
            if self.is_edit and self.record and self.record.id:
                self.saved = self.db.update_test(self.record.id, payload)
            else:
                self.saved = self.db.add_test(payload)
        except ValidationError as exc:
            self.state_error("\n".join(f"• {e}" for e in exc.errors))
            return
        except Exception as exc:  # pragma: no cover
            self.state_error(f"Could not save the test: {exc}")
            return
        self.accept()


# --------------------------------------------------------------------------- #
# Read-only detail view
# --------------------------------------------------------------------------- #
class TestDetailDialog(QDialog):
    def __init__(self, rec: TestRecord, category_name: str, palette: Palette, parent=None):
        super().__init__(parent)
        p = palette
        self.setWindowTitle("Test details")
        self.setMinimumWidth(620)
        self.setStyleSheet(_dialog_style(palette))
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(14)

        title = QLabel(rec.test_name)
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        title.setWordWrap(True)
        root.addWidget(title)

        meta = QHBoxLayout()
        meta.setSpacing(8)
        meta.addWidget(badge(category_name))
        meta.addWidget(badge(rec.test_date, "success"))
        if rec.rank:
            meta.addWidget(badge(f"Rank {rec.rank_text}"))
        meta.addStretch(1)
        root.addLayout(meta)
        root.addWidget(divider())

        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(12)
        rows = [
            ("Marks", f"{rec.obtained_marks:g} / {rec.total_marks:g}"),
            ("Percentage", f"{rec.percentage:.2f}%"),
            ("Questions", str(rec.total_questions)),
            ("Correct", str(rec.correct)),
            ("Incorrect", str(rec.incorrect)),
            ("Unattempted", str(rec.unattempted)),
            ("Accuracy", "—" if accuracy(rec) is None else f"{accuracy(rec):.2f}%"),
            ("Attempt rate", f"{attempt_rate(rec):.1f}%"),
            ("Time taken", "—" if not rec.time_taken_min else f"{rec.time_taken_min:g} min"),
            ("Test time", "—" if not rec.test_time_min else f"{rec.test_time_min:g} min"),
            ("Rank", rec.rank_text),
            ("Percentile", "—" if rec.percentile is None else f"{rec.percentile:g}"),
        ]
        for i, (k, v) in enumerate(rows):
            k_lbl = QLabel(k.upper())
            k_lbl.setStyleSheet(
                f"color: {p.text_faint}; font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
            )
            v_lbl = QLabel(v)
            v_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
            grid.addWidget(k_lbl, (i // 3) * 2, i % 3)
            grid.addWidget(v_lbl, (i // 3) * 2 + 1, i % 3)
        root.addLayout(grid)

        if rec.subjects:
            root.addWidget(divider())
            cap = QLabel("SUBJECT BREAKDOWN")
            cap.setStyleSheet(
                f"color: {p.text_faint}; font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
            )
            root.addWidget(cap)
            for s in rec.subjects:
                row = QHBoxLayout()
                dot = QLabel("●")
                dot.setStyleSheet(f"color: {p.accent};")
                row.addWidget(dot)
                nm = QLabel(s.subject_name)
                nm.setStyleSheet("font-weight: 600;")
                nm.setMinimumWidth(160)
                row.addWidget(nm)
                det = QLabel(
                    f"{s.obtained_marks:g}/{s.total_marks:g} · "
                    f"{s.percentage:.1f}% · C{s.correct} I{s.incorrect} U{s.unattempted}"
                )
                det.setStyleSheet(f"color: {p.text_muted}; font-size: 12.5px;")
                row.addWidget(det)
                row.addStretch(1)
                root.addLayout(row)

        if rec.remarks:
            root.addWidget(divider())
            cap = QLabel("REMARKS")
            cap.setStyleSheet(
                f"color: {p.text_faint}; font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
            )
            root.addWidget(cap)
            body = QLabel(rec.remarks)
            body.setWordWrap(True)
            body.setStyleSheet(f"color: {p.text_muted}; font-size: 13px;")
            root.addWidget(body)

        root.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        close = primary_button("Close")
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        root.addLayout(btns)


# --------------------------------------------------------------------------- #
# Category creation dialogs
# --------------------------------------------------------------------------- #
class CategoryDialog(QDialog):
    """Create a principal category or a subcategory under one."""

    def __init__(
        self,
        db: Database,
        palette: Palette,
        *,
        parent_category: Category | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.p = palette
        self.parent_category = parent_category
        self.created: Category | None = None
        self._subject_checks: list[tuple[Subject, QCheckBox, QCheckBox]] = []

        is_sub = parent_category is not None
        self.setWindowTitle("New subcategory" if is_sub else "New principal category")
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setStyleSheet(_dialog_style(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(14)

        title = QLabel(
            f"New subcategory in “{parent_category.name}”" if is_sub else "New principal category"
        )
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        title.setWordWrap(True)
        root.addWidget(title)
        sub = QLabel(
            "Pick which subjects this subcategory logs — you'll enter a per-subject "
            "breakdown each time you log a test here."
            if is_sub
            else "A principal category groups subcategories (e.g. your own exam track)."
        )
        sub.setObjectName("Faint")
        sub.setWordWrap(True)
        root.addWidget(sub)
        root.addWidget(divider())

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(
            "e.g. Full Length Mocks" if is_sub else "e.g. Practice Papers"
        )
        form.addRow(self._label("Name *"), self.name_edit)
        root.addLayout(form)

        if is_sub:
            cap = QLabel("SUBJECTS LOGGED HERE")
            cap.setStyleSheet(
                f"color: {palette.text_faint}; font-size: 10px; font-weight: 700; "
                "letter-spacing: 0.6px;"
            )
            root.addWidget(cap)
            grid = QGridLayout()
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(6)
            for i, subject in enumerate(db.subjects()):
                chk = QCheckBox(subject.name)
                grid.addWidget(chk, i // 2, i % 2)
                self._subject_checks.append((subject, chk, None))
            root.addLayout(grid)
            new_subject_row = QHBoxLayout()
            self.new_subject_edit = QLineEdit()
            self.new_subject_edit.setPlaceholderText("Add a new subject, e.g. Biology")
            new_subject_row.addWidget(self.new_subject_edit, 1)
            add_btn = secondary_button("Add subject", "plus")
            add_btn.clicked.connect(self._add_subject_inline)
            new_subject_row.addWidget(add_btn)
            root.addLayout(new_subject_row)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = secondary_button("Cancel")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        create = primary_button("Create", "plus")
        create.clicked.connect(self._create)
        create.setDefault(True)
        btns.addWidget(create)
        root.addLayout(btns)

        self.name_edit.setFocus()

    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {self.p.text_muted}; font-size: 12.5px; font-weight: 600;")
        return lbl

    def _add_subject_inline(self) -> None:
        name = self.new_subject_edit.text().strip()
        if not name:
            return
        try:
            subject = self.db.create_subject(name)
        except ValidationError as exc:
            self.error_label.setText("\n".join(exc.errors))
            self.error_label.setVisible(True)
            return
        from PySide6.QtWidgets import QGridLayout as _G

        # append a checkbox after the last one (2-column grid)
        grid = self._subject_checks[0][1].parentWidget().layout() if self._subject_checks else None
        chk = QCheckBox(subject.name)
        chk.setChecked(True)
        if grid is not None and isinstance(grid, _G):
            i = len(self._subject_checks)
            grid.addWidget(chk, i // 2, i % 2)
        self._subject_checks.append((subject, chk, None))
        self.new_subject_edit.clear()

    def _create(self) -> None:
        self.error_label.setVisible(False)
        try:
            if self.parent_category is None:
                self.created = self.db.create_principal(self.name_edit.text())
            else:
                ids = [s.id for s, chk, _ in self._subject_checks if chk.isChecked()]
                if not ids:
                    self.error_label.setText("• Select at least one subject to log here.")
                    self.error_label.setVisible(True)
                    return
                self.created = self.db.create_subcategory(
                    self.name_edit.text(), self.parent_category.id, subject_ids=ids
                )
        except ValidationError as exc:
            self.error_label.setText("\n".join(f"• {e}" for e in exc.errors))
            self.error_label.setVisible(True)
            return
        self.accept()


class EditSubjectsDialog(QDialog):
    """Choose which subjects a subcategory logs."""

    def __init__(self, db: Database, palette: Palette, category: Category, parent=None):
        super().__init__(parent)
        self.db = db
        self.p = palette
        self.category = category
        self.saved = False
        self.setWindowTitle("Subjects logged")
        self.setMinimumWidth(460)
        self.setStyleSheet(_dialog_style(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(12)
        title = QLabel(f"Subjects logged by “{category.name}”")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        title.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(divider())

        self._checks: list[tuple[Subject, QCheckBox]] = []
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(8)
        current = set(category.subject_ids)
        for i, subject in enumerate(db.subjects()):
            chk = QCheckBox(subject.name)
            chk.setChecked(subject.id in current)
            grid.addWidget(chk, i // 2, i % 2)
            self._checks.append((subject, chk))
        root.addLayout(grid)

        row = QHBoxLayout()
        self.new_edit = QLineEdit()
        self.new_edit.setPlaceholderText("New subject name…")
        row.addWidget(self.new_edit, 1)
        add = secondary_button("Add subject", "plus")
        add.clicked.connect(self._add)
        row.addWidget(add)
        root.addLayout(row)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = secondary_button("Cancel")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        save = primary_button("Save", "check")
        save.clicked.connect(self._save)
        btns.addWidget(save)
        root.addLayout(btns)

    def _add(self) -> None:
        name = self.new_edit.text().strip()
        if not name:
            return
        try:
            subject = self.db.create_subject(name)
        except ValidationError:
            return
        chk = QCheckBox(subject.name)
        chk.setChecked(True)
        grid = self._checks[0][1].parentWidget().layout() if self._checks else None
        if grid is not None and isinstance(grid, QGridLayout):
            i = len(self._checks)
            grid.addWidget(chk, i // 2, i % 2)
        self._checks.append((subject, chk))
        self.new_edit.clear()

    def _save(self) -> None:
        ids = [s.id for s, chk in self._checks if chk.isChecked()]
        self.db.set_category_subjects(self.category.id, ids)
        self.saved = True
        self.accept()


def _dialog_style(p: Palette) -> str:
    return f"""
    QDialog {{ background: {p.surface}; }}
    QLineEdit, QPlainTextEdit, QDateEdit, QComboBox {{
        background: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 6px 9px;
        min-height: 20px;
        color: {p.text};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QDateEdit:focus, QComboBox:focus {{
        border: 1px solid {p.accent};
    }}
    QLineEdit#ReadOnly {{
        background: {p.bg_alt};
        color: {p.text_muted};
    }}
    QLabel#ErrorText {{
        background: {p.danger_soft};
        color: {p.danger};
        border: 1px solid {p.danger};
        border-radius: 8px;
        padding: 9px 12px;
        font-size: 12.5px;
    }}
    QTableWidget {{
        background: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 9px;
        gridline-color: transparent;
    }}
    QTableWidget::item {{
        padding: 4px 8px;
        color: {p.text};
    }}
    QHeaderView::section {{
        background: {p.bg_alt};
        color: {p.text_muted};
        border: none;
        border-bottom: 1px solid {p.border};
        padding: 6px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    QTableWidget QLineEdit {{
        border: 1px solid transparent;
        background: transparent;
        padding: 2px 6px;
        min-height: 16px;
    }}
    QTableWidget QLineEdit:focus {{
        border: 1px solid {p.accent};
        background: {p.surface};
    }}
    QCalendarWidget QWidget {{
        background: {p.surface};
        color: {p.text};
        alternate-background-color: {p.surface};
    }}
    QCalendarWidget QAbstractItemView:enabled {{
        background: {p.surface};
        color: {p.text};
        selection-background-color: {p.accent};
        selection-color: #FFFFFF;
        outline: none;
    }}
    QCalendarWidget QAbstractItemView:disabled {{
        color: {p.text_faint};
    }}
    QCalendarWidget QToolButton {{
        color: {p.text};
        background: transparent;
        border: none;
        padding: 4px 8px;
        font-weight: 600;
    }}
    QCalendarWidget QToolButton:hover {{
        background: {p.accent_soft};
        border-radius: 6px;
    }}
    QCalendarWidget QMenu {{
        background: {p.surface};
        color: {p.text};
    }}
    QCalendarWidget QSpinBox {{
        background: {p.surface};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 6px;
    }}
    QCalendarWidget QWidget#qt_calendar_navigationbar {{
        background: {p.bg_alt};
        border-bottom: 1px solid {p.border};
    }}
    """
