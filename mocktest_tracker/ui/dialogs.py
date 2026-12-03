"""Add / edit / view-test dialogs."""

from __future__ import annotations

from datetime import date
from typing import Any

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..database import Category, Database, TestRecord, ValidationError, validate_test
from ..stats import accuracy, attempt_rate
from . import icons
from .theme import Palette
from .widgets import badge, divider, primary_button, secondary_button


class NumberField(QDoubleSpinBox):
    def __init__(self, *, minimum=-1e6, maximum=1e6, decimals=2, suffix="", default=0.0):
        super().__init__()
        self.setDecimals(decimals)
        self.setRange(minimum, maximum)
        self.setSingleStep(1.0 if decimals == 0 else 0.5)
        self.setValue(default)
        if suffix:
            self.setSuffix(f" {suffix}")
        self.setKeyboardTracking(False)


class IntField(QSpinBox):
    def __init__(self, *, minimum=0, maximum=100000, default=0):
        super().__init__()
        self.setRange(minimum, maximum)
        self.setValue(default)
        self.setKeyboardTracking(False)


class TestDialog(QDialog):
    """Create or edit a single test record."""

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
        self._category_map: dict[int, Category] = {}
        self._parents: dict[int, int | None] = {}

        self.setWindowTitle("Edit test" if self.is_edit else "Add test")
        self.setModal(True)
        self.setMinimumWidth(620)
        self.setStyleSheet(_dialog_style(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(14)

        # ------------------------------------------------------------ header
        head = QHBoxLayout()
        head.setSpacing(12)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(icons.pixmap("file", palette.accent, 22))
        head.addWidget(icon_lbl)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Edit test record" if self.is_edit else "Record a new test")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        sub = QLabel("Fields marked * are required. Unattempted is calculated automatically.")
        sub.setStyleSheet(f"color: {palette.text_muted}; font-size: 12px;")
        titles.addWidget(title)
        titles.addWidget(sub)
        head.addLayout(titles, 1)
        root.addLayout(head)
        root.addWidget(divider())

        # ------------------------------------------------------------- body
        body = QHBoxLayout()
        body.setSpacing(22)

        left = QFormLayout()
        left.setSpacing(9)
        left.setLabelAlignment(Qt.AlignLeft)
        left.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        left.setFormAlignment(Qt.AlignTop)

        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(250)
        self.subject_combo = QComboBox()
        self.subject_combo.setMinimumWidth(250)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. JEE Main 2026 Mock #4")
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd MMM yyyy")
        self.date_edit.setDate(QDate.currentDate())

        left.addRow(self._label("Category *"), self.category_combo)
        left.addRow(self._label("Subject"), self.subject_combo)
        left.addRow(self._label("Test name / number *"), self.name_edit)
        left.addRow(self._label("Date *"), self.date_edit)

        left.addRow(self._spacer(), self._spacer(h=6))

        self.total_marks = NumberField(minimum=0.01, maximum=100000, decimals=2)
        self.obtained_marks = NumberField(minimum=-100000, maximum=100000, decimals=2)
        left.addRow(self._label("Total marks *"), self.total_marks)
        left.addRow(self._label("Obtained marks *"), self.obtained_marks)

        right = QFormLayout()
        right.setSpacing(9)
        right.setLabelAlignment(Qt.AlignLeft)
        right.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        right.setFormAlignment(Qt.AlignTop)

        self.total_q = IntField(maximum=100000)
        self.correct = IntField(maximum=100000)
        self.incorrect = IntField(maximum=100000)
        self.unattempted = QLineEdit("0")
        self.unattempted.setReadOnly(True)
        self.unattempted.setFocusPolicy(Qt.NoFocus)

        right.addRow(self._label("Total questions *"), self.total_q)
        right.addRow(self._label("Correct *"), self.correct)
        right.addRow(self._label("Incorrect *"), self.incorrect)
        right.addRow(self._label("Unattempted"), self.unattempted)

        right.addRow(self._spacer(), self._spacer(h=6))

        self.time_taken = NumberField(minimum=0, maximum=100000, decimals=0, default=0)
        self.time_taken.setSpecialValueText("—")
        self.rank = IntField(minimum=0, maximum=1000000)
        self.percentile = NumberField(minimum=0, maximum=100, decimals=2, default=0)
        self.percentile.setSpecialValueText("—")

        right.addRow(self._label("Time taken (min)"), self.time_taken)
        right.addRow(self._label("Rank"), self.rank)
        right.addRow(self._label("Percentile"), self.percentile)

        body.addLayout(left, 1)
        body.addLayout(right, 1)
        root.addLayout(body)

        # -------------------------------------------------------- live preview
        self.preview = QFrame()
        self.preview.setObjectName("PreviewBox")
        pv = QHBoxLayout(self.preview)
        pv.setContentsMargins(14, 10, 14, 10)
        pv.setSpacing(18)
        self.preview_labels: dict[str, QLabel] = {}
        for key, label in (
            ("unattempted", "Unattempted"),
            ("percent", "Percentage"),
            ("accuracy", "Accuracy"),
            ("attempt", "Attempt rate"),
        ):
            col = QVBoxLayout()
            col.setSpacing(1)
            cap = QLabel(label.upper())
            cap.setObjectName("PreviewCap")
            val = QLabel("—")
            val.setObjectName("PreviewVal")
            col.addWidget(cap)
            col.addWidget(val)
            pv.addLayout(col)
            self.preview_labels[key] = val
        pv.addStretch(1)
        root.addWidget(self.preview)

        # --------------------------------------------------------------- notes
        notes_row = QVBoxLayout()
        notes_row.setSpacing(5)
        notes_row.addWidget(self._label("Remarks / observations"))
        self.remarks = QPlainTextEdit()
        self.remarks.setPlaceholderText("What went well, what to fix before the next test…")
        self.remarks.setFixedHeight(68)
        notes_row.addWidget(self.remarks)
        root.addLayout(notes_row)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        # ------------------------------------------------------------ buttons
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_btn = secondary_button("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = primary_button("Save test", "check")
        self.save_btn.clicked.connect(self._save)
        self.save_btn.setDefault(True)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.save_btn)
        root.addLayout(buttons)

        # ------------------------------------------------------------- wiring
        self._load_categories()
        if default_category_id:
            self._select_category(default_category_id)
        self.category_combo.currentIndexChanged.connect(self._on_category_changed)
        self._on_category_changed()

        for w in (self.total_q, self.correct, self.incorrect):
            w.valueChanged.connect(self._update_preview)
        for w in (self.total_marks, self.obtained_marks):
            w.valueChanged.connect(self._update_preview)

        if self.is_edit and record:
            self._populate(record)
        self._update_preview()
        self.name_edit.setFocus()

    # ------------------------------------------------------------------ utils
    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {self.p.text_muted}; font-size: 12.5px; font-weight: 600;")
        return lbl

    def _spacer(self, h: int = 1) -> QWidget:
        w = QWidget()
        w.setFixedHeight(h)
        return w

    def _load_categories(self) -> None:
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self._category_map.clear()
        for root in self.db.category_tree():
            self._add_category_items(root, depth=0)
        self.category_combo.blockSignals(False)

    def _add_category_items(self, cat: Category, depth: int) -> None:
        if cat.archived or cat.id is None:
            return
        if cat.children:
            # parents are selectable only if they are actual leaf-like containers
            if cat.category_type == "full":
                label = f"{cat.name}"
            else:
                label = f"{cat.name}"
            self.category_combo.addItem(label, cat.id)
            self._category_map[cat.id] = cat
            self._parents[cat.id] = cat.parent_id
            for child in cat.children:
                self._add_category_items(child, depth + 1)
        else:
            self.category_combo.addItem(cat.name, cat.id)
            self._category_map[cat.id] = cat
            self._parents[cat.id] = cat.parent_id

    def _select_category(self, category_id: int) -> None:
        idx = self.category_combo.findData(category_id)
        if idx >= 0:
            self.category_combo.setCurrentIndex(idx)

    def _on_category_changed(self) -> None:
        cat = self._category_map.get(self.category_combo.currentData())
        if cat is None:
            return
        subjects: list[str] = []
        if cat.category_type == "mixed" and cat.children:
            subjects = [c.name for c in cat.children if not c.children]
        # A leaf under a subject-wise parent: offer siblings as subject choices
        parent = self.db.category(cat.parent_id) if cat.parent_id else None
        if parent and parent.category_type in ("subject", "mixed"):
            subjects = [c.name for c in parent.children if not c.children]
            if cat.name not in subjects:
                subjects.insert(0, cat.name)

        current = self.subject_combo.currentText()
        self.subject_combo.blockSignals(True)
        self.subject_combo.clear()
        self.subject_combo.addItems(subjects)
        self.subject_combo.blockSignals(False)
        self.subject_combo.setEnabled(bool(subjects))
        if current:
            idx = self.subject_combo.findText(current)
            if idx >= 0:
                self.subject_combo.setCurrentIndex(idx)
        elif subjects and cat.name in subjects:
            self.subject_combo.setCurrentText(cat.name)

    def _populate(self, rec: TestRecord) -> None:
        self._select_category(rec.category_id)
        self._on_category_changed()
        if rec.subject:
            idx = self.subject_combo.findText(rec.subject)
            if idx >= 0:
                self.subject_combo.setCurrentIndex(idx)
        self.name_edit.setText(rec.test_name)
        d = QDate.fromString(rec.test_date, "yyyy-MM-dd")
        if d.isValid():
            self.date_edit.setDate(d)
        self.total_marks.setValue(rec.total_marks)
        self.obtained_marks.setValue(rec.obtained_marks)
        self.total_q.setValue(rec.total_questions)
        self.correct.setValue(rec.correct)
        self.incorrect.setValue(rec.incorrect)
        self.time_taken.setValue(rec.time_taken_min or 0)
        self.rank.setValue(rec.rank or 0)
        self.percentile.setValue(rec.percentile or 0)
        self.remarks.setPlainText(rec.remarks or "")

    def _update_preview(self) -> None:
        total = self.total_q.value()
        correct = self.correct.value()
        incorrect = self.incorrect.value()
        unattempted = total - correct - incorrect
        self.unattempted.setText(str(max(0, unattempted)))
        if unattempted < 0:
            self.unattempted.setStyleSheet(f"color: {self.p.danger}; font-weight: 700;")
            self.unattempted.setText(f"{unattempted} (over)")
        else:
            self.unattempted.setStyleSheet("")

        marks = self.total_marks.value()
        obtained = self.obtained_marks.value()
        pct = (obtained / marks * 100) if marks > 0 else None
        attempted = correct + incorrect
        acc = (correct / attempted * 100) if attempted > 0 else None
        rate = (attempted / total * 100) if total > 0 else None

        self.preview_labels["unattempted"].setText(str(max(0, unattempted)))
        self.preview_labels["percent"].setText("—" if pct is None else f"{pct:.1f}%")
        self.preview_labels["accuracy"].setText("—" if acc is None else f"{acc:.1f}%")
        self.preview_labels["attempt"].setText("—" if rate is None else f"{rate:.1f}%")
        for lbl in self.preview_labels.values():
            lbl.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {self.p.text};")

    # ------------------------------------------------------------------- save
    def _payload(self) -> dict[str, Any]:
        cat_id = self.category_combo.currentData()
        category = self._category_map.get(cat_id)
        subject = self.subject_combo.currentText().strip() if self.subject_combo.isEnabled() else None
        if category and not category.children and subject == category.name:
            subject = None
        return {
            "category_id": cat_id,
            "subject": subject or None,
            "test_name": self.name_edit.text(),
            "test_date": self.date_edit.date().toString("yyyy-MM-dd"),
            "total_marks": self.total_marks.value(),
            "obtained_marks": self.obtained_marks.value(),
            "total_questions": self.total_q.value(),
            "correct": self.correct.value(),
            "incorrect": self.incorrect.value(),
            "time_taken_min": self.time_taken.value() or None,
            "rank": self.rank.value() or None,
            "percentile": self.percentile.value() if self.percentile.value() > 0 else None,
            "remarks": self.remarks.toPlainText().strip() or None,
        }

    def _show_errors(self, messages: list[str]) -> None:
        self.error_label.setText("\n".join(f"• {m}" for m in messages))
        self.error_label.setVisible(True)

    def _save(self) -> None:
        self.error_label.setVisible(False)
        payload = self._payload()
        try:
            validate_test(payload)
            if self.is_edit and self.record and self.record.id:
                self.saved = self.db.update_test(self.record.id, payload)
            else:
                self.saved = self.db.add_test(payload)
        except ValidationError as exc:
            self._show_errors(exc.errors)
            return
        except Exception as exc:  # pragma: no cover - defensive
            self._show_errors([f"Could not save the test: {exc}"])
            return
        self.accept()

    saved: TestRecord | None = None


def _dialog_style(p: Palette) -> str:
    return f"""
    QDialog {{ background: {p.surface}; }}
    QFrame#PreviewBox {{
        background: {p.bg_alt};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}
    QLabel#PreviewCap {{
        color: {p.text_faint};
        font-size: 9.5px;
        font-weight: 700;
        letter-spacing: 0.7px;
    }}
    QLabel#PreviewVal {{
        color: {p.text};
        font-size: 15px;
        font-weight: 700;
    }}
    QLabel#ErrorText {{
        background: {p.danger_soft};
        color: {p.danger};
        border: 1px solid {p.danger};
        border-radius: 8px;
        padding: 9px 12px;
        font-size: 12.5px;
    }}
    QDoubleSpinBox, QSpinBox, QLineEdit, QDateEdit, QPlainTextEdit, QComboBox {{
        background: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 6px 9px;
        min-height: 20px;
    }}
    QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus, QDateEdit:focus,
    QPlainTextEdit:focus, QComboBox:focus {{
        border: 1px solid {p.accent};
    }}
    """


class TestDetailDialog(QDialog):
    """Read-only, nicely formatted view of a single record."""

    def __init__(self, rec: TestRecord, category_name: str, palette: Palette, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Test details")
        self.setMinimumWidth(520)
        self.setStyleSheet(_dialog_style(palette))
        p = palette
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
        if rec.subject:
            meta.addWidget(badge(rec.subject))
        meta.addWidget(badge(rec.test_date, "success"))
        meta.addStretch(1)
        root.addLayout(meta)
        root.addWidget(divider())

        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(12)
        rows = [
            ("Marks", f"{rec.obtained_marks:g} / {rec.total_marks:g}"),
            ("Percentage", f"{rec.percentage:.2f}%"),
            ("Total questions", str(rec.total_questions)),
            ("Correct", str(rec.correct)),
            ("Incorrect", str(rec.incorrect)),
            ("Unattempted", str(rec.unattempted)),
            ("Accuracy", "—" if accuracy(rec) is None else f"{accuracy(rec):.2f}%"),
            ("Attempt rate", f"{attempt_rate(rec):.1f}%"),
            ("Time taken", "—" if not rec.time_taken_min else f"{rec.time_taken_min:g} min"),
            ("Rank", "—" if not rec.rank else f"#{rec.rank}"),
            ("Percentile", "—" if rec.percentile is None else f"{rec.percentile:g}"),
            ("Recorded", (rec.created_at or "")[:16]),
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

        if rec.remarks:
            root.addWidget(divider())
            head = QLabel("REMARKS")
            head.setStyleSheet(
                f"color: {p.text_faint}; font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
            )
            root.addWidget(head)
            body_lbl = QLabel(rec.remarks)
            body_lbl.setWordWrap(True)
            body_lbl.setStyleSheet(f"color: {p.text_muted}; font-size: 13px;")
            root.addWidget(body_lbl)

        root.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        close = primary_button("Close")
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        root.addLayout(btns)


class NewCategoryDialog(QDialog):
    """Create a new JEE Advanced category (full mocks / subject-wise / mixed)."""

    def __init__(self, db: Database, palette: Palette, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.p = palette
        self.created: Category | None = None
        self.setWindowTitle("New category")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setStyleSheet(_dialog_style(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(14)

        title = QLabel("New JEE Advanced category")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        root.addWidget(title)
        sub = QLabel(
            "Add a category for any teacher, coaching institute or test series. "
            "It appears in the sidebar immediately."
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
        self.name_edit.setPlaceholderText("e.g. Sri Chaitanya Grand Tests")
        form.addRow(self._label("Category name *"), self.name_edit)

        self.type_combo = QComboBox()
        self.type_combo.addItem("Full mocks only", "full")
        self.type_combo.addItem("Subject-wise tests", "subject")
        self.type_combo.addItem("Mixture of both", "mixed")
        self.type_combo.currentIndexChanged.connect(self._on_type)
        form.addRow(self._label("Contents"), self.type_combo)

        self.subject_edit = QLineEdit()
        self.subject_edit.setPlaceholderText("Physics, Mathematics, Chemistry…")
        form.addRow(self._label("Initial subjects"), self.subject_edit)

        self.hint = QLabel("")
        self.hint.setObjectName("Faint")
        self.hint.setWordWrap(True)
        form.addRow(QLabel(""), self.hint)
        root.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = secondary_button("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        create = primary_button("Create category", "plus")
        create.clicked.connect(self._create)
        create.setDefault(True)
        buttons.addWidget(create)
        root.addLayout(buttons)

        self._on_type()
        self.name_edit.setFocus()

    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {self.p.text_muted}; font-size: 12.5px; font-weight: 600;")
        return lbl

    def _on_type(self) -> None:
        kind = self.type_combo.currentData()
        needs_subjects = kind in ("subject", "mixed")
        self.subject_edit.setEnabled(needs_subjects)
        if kind == "full":
            self.subject_edit.clear()
            self.hint.setText("Full-length mocks with a single score — no subject split.")
        elif kind == "subject":
            self.hint.setText(
                "Separate statistics per subject. Comma-separate subjects, "
                "e.g. “Physics, Mathematics”. You can add more later."
            )
        else:
            self.hint.setText(
                "Holds both full mocks and subject tests. Comma-separate the subjects "
                "you want tracked separately."
            )

    def _create(self) -> None:
        self.error_label.setVisible(False)
        advanced = self.db.category_by_key("jee_advanced")
        if advanced is None:
            self.error_label.setText("JEE Advanced category is missing.")
            self.error_label.setVisible(True)
            return
        subjects = [s.strip() for s in self.subject_edit.text().split(",") if s.strip()]
        try:
            self.created = self.db.create_category(
                self.name_edit.text(),
                advanced.id,
                self.type_combo.currentData(),
                extra_subjects=subjects,
            )
        except ValidationError as exc:
            self.error_label.setText("\n".join(f"• {e}" for e in exc.errors))
            self.error_label.setVisible(True)
            return
        self.accept()
