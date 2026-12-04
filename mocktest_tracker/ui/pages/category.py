"""Category page: dashboard cards, charts and the test history table.

One instance is reused for every category (JEE Main, ISI, each JEE Advanced
subcategory, and each custom category).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Sequence

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ... import stats
from ...database import Category, Database, TestRecord, TestSubject
from ...io_csv import export_csv
from .. import icons
from ..app_state import AppState
from ..charts import (
    ChartCard,
    draw_accuracy,
    draw_average_trend,
    draw_category_comparison,
    draw_question_breakdown,
    draw_score_progression,
)
from ..dialogs import TestDetailDialog, TestDialog
from ..theme import Palette
from ..widgets import (
    Card,
    DataTable,
    EmptyState,
    PageHeader,
    StatCard,
    badge,
    divider,
    fmt_delta,
    fmt_number,
    fmt_pct,
    icon_button,
    primary_button,
    secondary_button,
    section_title,
)

PERIODS = [
    ("All time", "all"),
    ("Last 30 days", "30d"),
    ("Last 90 days", "90d"),
    ("Last 6 months", "6m"),
    ("Last 12 months", "12m"),
    ("This year", "ytd"),
]


class CategoryPage(QWidget):
    """Full dashboard for one category subtree."""

    def __init__(self, state: AppState, category_id: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.category_id = category_id
        self.p = state.palette
        self.period = "all"
        self.show_charts = True
        self._cards: list[StatCard] = []
        self._build()
        self.state.signals.data_changed.connect(self.refresh)
        self.state.signals.category_changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        host = QWidget()
        scroll.setWidget(host)
        self.root = QVBoxLayout(host)
        self.root.setContentsMargins(30, 26, 30, 30)
        self.root.setSpacing(20)

        # ---------------------------------------------------------- header
        self.header = PageHeader("", "")
        self.add_btn = primary_button("Add test", "plus")
        self.add_btn.clicked.connect(self.add_test)
        self.header.add_action(self.add_btn)
        self.new_sub_btn = primary_button("Add subcategory", "plus")
        self.new_sub_btn.clicked.connect(self.add_subcategory)
        self.new_sub_btn.setVisible(False)
        self.header.add_action(self.new_sub_btn)
        self.export_btn = icon_button("download", "Export this category to CSV")
        self.export_btn.clicked.connect(self.export)
        self.header.add_action(self.export_btn)
        self.root.addWidget(self.header)

        # ---------------------------------------------------- filter toolbar
        self.toolbar = QWidget()
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(8)
        self.period_combo = QComboBox()
        for label, key in PERIODS:
            self.period_combo.addItem(label, key)
        self.period_combo.setFixedWidth(150)
        self.period_combo.currentIndexChanged.connect(self._on_period)
        tb.addWidget(self.period_combo)

        self.compare_combo = QComboBox()
        self.compare_combo.setVisible(False)
        self.compare_combo.setFixedWidth(210)
        self.compare_combo.currentIndexChanged.connect(lambda *_: self.refresh(from_combo=True))
        tb.addWidget(self.compare_combo)

        tb.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Faint")
        tb.addWidget(self.count_label)
        self.root.addWidget(self.toolbar)

        # ------------------------------------------------------- KPI cards
        kpi = QGridLayout()
        kpi.setHorizontalSpacing(14)
        kpi.setVerticalSpacing(14)
        specs = [
            ("Tests taken", "activity", None),
            ("Average %", "target", None),
            ("Best score", "trophy", None),
            ("Latest score", "trending-up", None),
            ("Accuracy", "check-circle", None),
            ("Consistency (σ)", "scale", None),
        ]
        for i, (label, icon_name, accent) in enumerate(specs):
            card = StatCard(label, "—", "", icon_name=icon_name, accent=accent)
            self._cards.append(card)
            kpi.addWidget(card, 0, i)
        for i in range(len(specs)):
            kpi.setColumnStretch(i, 1)
        self.root.addLayout(kpi)

        # ----------------------------------------------------- secondary KPIs
        secondary = QGridLayout()
        secondary.setHorizontalSpacing(14)
        secondary.setVerticalSpacing(14)
        specs2 = [
            ("Average marks", "calculator"),
            ("Median %", "bars"),
            ("Last 5 avg", "layers"),
            ("Last 10 avg", "layers"),
            ("Avg correct", "check"),
            ("Avg incorrect", "x"),
            ("Avg unattempted", "clock"),
            ("Attempt rate", "target"),
        ]
        self._cards2: list[StatCard] = []
        for i, (label, icon_name) in enumerate(specs2):
            card = StatCard(label, "—", "", icon_name=icon_name)
            card.setMinimumHeight(92)
            self._cards2.append(card)
            secondary.addWidget(card, i // 4, i % 4)
        for i in range(4):
            secondary.setColumnStretch(i, 1)
        self.root.addLayout(secondary)

        # ---------------------------------------------------------- charts
        self.charts_host = QWidget()
        charts_grid = QGridLayout(self.charts_host)
        charts_grid.setContentsMargins(0, 0, 0, 0)
        charts_grid.setHorizontalSpacing(16)
        charts_grid.setVerticalSpacing(16)

        self.chart_score = ChartCard(
            "Score progression",
            draw_score_progression,
            subtitle="Your marks as a percentage over time, with a 3-test moving average",
            icon_name="trending-up",
            height=3.0,
            empty_title="No score history yet",
            empty_body="Add your first test to start seeing your progress curve.",
        )
        self.chart_questions = ChartCard(
            "Correct vs Incorrect vs Unattempted",
            draw_question_breakdown,
            subtitle="How each attempt broke down",
            icon_name="bars",
            height=3.0,
            controls=False,
            empty_title="No question data yet",
            empty_body="Once you record a test, each attempt appears here.",
        )
        self.chart_accuracy = ChartCard(
            "Accuracy progression",
            draw_accuracy,
            subtitle="Correct ÷ attempted questions",
            icon_name="target",
            height=2.8,
            controls=False,
            empty_title="No accuracy data yet",
            empty_body="Accuracy needs at least one attempted question.",
        )
        self.chart_average = ChartCard(
            "Average performance",
            draw_average_trend,
            subtitle="Running average of your percentage score",
            icon_name="activity",
            height=2.8,
            controls=False,
            empty_title="No trend yet",
            empty_body="Add two or more tests to see your running average.",
        )
        charts_grid.addWidget(self.chart_score, 0, 0)
        charts_grid.addWidget(self.chart_questions, 0, 1)
        charts_grid.addWidget(self.chart_accuracy, 1, 0)
        charts_grid.addWidget(self.chart_average, 1, 1)
        charts_grid.setColumnStretch(0, 1)
        charts_grid.setColumnStretch(1, 1)
        self.root.addWidget(self.charts_host)

        # ------------------------------------------------------- comparison
        self.comparison_card = ChartCard(
            "Category comparison",
            draw_category_comparison,
            subtitle="Average percentage by subject / series (normalised, never raw marks)",
            icon_name="scale",
            height=2.6,
            controls=False,
            empty_title="Nothing to compare",
            empty_body="Comparison appears once more than one category has tests.",
        )
        self.root.addWidget(self.comparison_card)

        # ------------------------------------------------------------ table
        table_card = QFrame()
        table_card.setObjectName("Card")
        tlay = QVBoxLayout(table_card)
        tlay.setContentsMargins(18, 16, 18, 14)
        tlay.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(8)
        t_title = QLabel("Test history")
        t_title.setObjectName("SectionTitle")
        head.addWidget(t_title)
        head.addStretch(1)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search tests…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(210)
        self.search.addAction(icons.icon("search", self.p.text_faint, 15), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(lambda *_: self._fill_table())
        head.addWidget(self.search)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Newest first", "date_desc")
        self.sort_combo.addItem("Oldest first", "date_asc")
        self.sort_combo.addItem("Highest %", "pct_desc")
        self.sort_combo.addItem("Lowest %", "pct_asc")
        self.sort_combo.addItem("Highest marks", "marks_desc")
        self.sort_combo.addItem("Name (A-Z)", "name_asc")
        self.sort_combo.setFixedWidth(140)
        self.sort_combo.currentIndexChanged.connect(lambda *_: self._fill_table())
        head.addWidget(self.sort_combo)
        tlay.addLayout(head)

        self.table = DataTable(
            [
                ("Date", 100),
                ("Test", 0),
                ("Category / Subject", 170),
                ("Marks", 92),
                ("Max", 72),
                ("%", 72),
                ("Correct", 76),
                ("Incorrect", 82),
                ("Unattempted", 96),
                ("", 44),
            ]
        )
        self.table.setMinimumHeight(300)
        self.table.doubleClicked.connect(lambda idx: self.view_selected())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        tlay.addWidget(self.table)

        self.table_empty = EmptyState(
            "No tests recorded here yet",
            "Use “Add test” to record your first attempt in this category.",
            "Add test",
            icon_name="file",
        )
        self.table_empty.button.clicked.connect(self.add_test)
        self.table_empty.setVisible(False)
        tlay.addWidget(self.table_empty)

        self.table_footer = QLabel("")
        self.table_footer.setObjectName("Faint")
        tlay.addWidget(self.table_footer)
        self.root.addWidget(table_card)

        # ------------------------------------------------- page-level empty
        self.page_empty = EmptyState(
            "This category is empty",
            "Add a test to unlock statistics and charts.",
            "Add test",
            icon_name="chart",
        )
        self.page_empty.button.clicked.connect(self.add_test)
        self.page_empty.setVisible(False)
        self.root.addWidget(self.page_empty)
        self.root.addStretch(1)

        self._apply_palette(self.p)

    # -------------------------------------------------------------- palette
    def _apply_palette(self, p: Palette) -> None:
        self.p = p
        for card in self._cards + self._cards2:
            card.apply_palette(p)
        for chart in (
            self.chart_score,
            self.chart_questions,
            self.chart_accuracy,
            self.chart_average,
            self.comparison_card,
        ):
            chart.set_palette(p)
        self.page_empty.apply_palette(p)
        self.table_empty.apply_palette(p)

    def set_palette(self, p: Palette) -> None:
        self._apply_palette(p)

    # ------------------------------------------------------------------ data
    def category(self) -> Category | None:
        return self.state.db.category(self.category_id)

    def _records(self) -> list[TestRecord]:
        db = self.state.db
        recs = db.tests(self.category_id, include_children=True)
        start, end = stats.preset_range(self.period)
        return stats.filter_by_range(recs, start, end)

    def _all_records(self) -> list[TestRecord]:
        return self.state.db.tests(self.category_id, include_children=True)

    # --------------------------------------------------------------- refresh
    def refresh(self, *_, from_combo: bool = False) -> None:
        cat = self.category()
        if cat is None:
            return
        p = self.state.palette
        if p is not self.p:
            self._apply_palette(p)

        # header / breadcrumb
        path = self._breadcrumb(cat)
        cat_children = self.state.db.children(cat.id)
        leaves = self.state.db.leaf_categories(cat.id) if cat_children else [cat]
        sub = self._subtitle(cat, leaves)
        self.header.set(cat.name, sub, path)
        # principals group subcategories; only subcategories accept tests
        self.add_btn.setVisible(cat.accepts_tests)
        self.new_sub_btn.setVisible(cat.is_principal)

        recs = self._records()
        summary = stats.summarise(recs)

        self._update_kpis(summary)
        self._fill_charts(recs)
        self._fill_comparison(recs)
        self._fill_table()

        self.count_label.setText(
            f"{len(recs)} test{'s' if len(recs) != 1 else ''} "
            f"{'in this period' if self.period != 'all' else 'recorded'}"
        )
        has_any = bool(self._all_records())
        empty = not has_any
        self.page_empty.setVisible(empty)
        self.charts_host.setVisible(not empty)
        self.comparison_card.setVisible(not empty)

    def _breadcrumb(self, cat: Category) -> str:
        parts = []
        current = cat
        seen = set()
        while current and current.id not in seen:
            seen.add(current.id)
            parts.append(current.name)
            current = self.state.db.category(current.parent_id) if current.parent_id else None
        return " / ".join(reversed(parts))

    def _subtitle(self, cat: Category, leaves: Sequence[Category]) -> str:
        db = self.state.db
        counts = db.category_test_counts()
        total = sum(counts.get(l.id, 0) for l in leaves)
        if self.state.db.children(cat.id):
            kids = ", ".join(l.name for l in leaves[:6])
            more = "" if len(leaves) <= 6 else f" +{len(leaves) - 6} more"
            return f"{len(leaves)} sub-categor{'y' if len(leaves) == 1 else 'ies'} ({kids}{more}) · {total} tests"
        return f"{total} test{'s' if total != 1 else ''} recorded"

    def _update_kpis(self, s: stats.Summary) -> None:
        if s.empty:
            for c in self._cards + self._cards2:
                c.set("—", "")
            return
        c = self._cards
        c[0].set(str(s.count), f"{s.total_questions:,} questions seen")
        c[1].set(fmt_pct(s.avg_percentage), f"across {s.count} tests")
        best = s.best
        c[2].set(
            fmt_pct(best.percentage) if best else "—",
            f"{best.obtained_marks:g}/{best.total_marks:g} · {best.test_date}" if best else "",
        )
        latest = s.latest
        trend = fmt_delta(s.trend_delta)
        c[3].set(
            fmt_pct(latest.percentage) if latest else "—",
            f"{stats.improvement_label(s.trend_delta)} · {trend}",
        )
        c[4].set(fmt_pct(s.avg_accuracy), "of attempted questions")
        c[4].hint.setStyleSheet(
            f"color: {self.p.success if (s.trend_delta or 0) >= 0 else self.p.danger};"
        )
        c[5].set(
            f"±{s.stdev_percentage:.1f}" if s.stdev_percentage is not None else "—",
            "standard deviation of %",
        )

        c2 = self._cards2
        c2[0].set(fmt_number(s.avg_marks, 1), "average raw marks")
        c2[1].set(fmt_pct(s.median_percentage), "median percentage")
        c2[2].set(fmt_pct(s.avg_last5), "last 5 tests")
        c2[3].set(fmt_pct(s.avg_last10), "last 10 tests")
        c2[4].set(fmt_number(s.avg_correct, 1), f"of {fmt_number(s.total_questions / s.count, 0)} per test")
        c2[5].set(fmt_number(s.avg_incorrect, 1), "per test")
        c2[6].set(fmt_number(s.avg_unattempted, 1), "per test")
        c2[7].set(fmt_pct(s.avg_attempt_rate), "attempted ÷ total")

    def _fill_charts(self, recs: Sequence[TestRecord]) -> None:
        ordered = sorted(recs, key=lambda r: (r.test_date, r.id or 0))
        self.chart_score.set_data(ordered)
        self.chart_questions.set_data(ordered)
        self.chart_accuracy.set_data(ordered)
        self.chart_average.set_data(ordered)

    def _fill_comparison(self, recs: Sequence[TestRecord]) -> None:
        """Average % grouped by subcategory (one bar per series you log)."""
        cat = self.category()
        if cat is None:
            return
        db = self.state.db
        names = {c.id: c.name for c in db.subtree_categories(cat.id)}
        groups: dict[str, list[float]] = {}
        for r in recs:
            label = names.get(r.category_id) or "Other"
            groups.setdefault(label, []).append(r.percentage)
        if len(groups) < 2:
            self.comparison_card.set_data([], groups={})
            self.comparison_card.setVisible(False)
            return
        self.comparison_card.setVisible(True)
        self.comparison_card.set_data(recs, groups=groups)

    # ------------------------------------------------------------- table
    def _filtered_sorted(self) -> list[TestRecord]:
        recs = self._records()
        term = self.search.text().strip().lower()
        if term:
            recs = [
                r for r in recs
                if term in r.test_name.lower()
                or term in (r.remarks or "").lower()
                or term in (r.subject or "").lower()
            ]
        mode = self.sort_combo.currentData()
        if mode == "date_desc":
            recs.sort(key=lambda r: (r.test_date, r.id or 0), reverse=True)
        elif mode == "date_asc":
            recs.sort(key=lambda r: (r.test_date, r.id or 0))
        elif mode == "pct_desc":
            recs.sort(key=lambda r: r.percentage, reverse=True)
        elif mode == "pct_asc":
            recs.sort(key=lambda r: r.percentage)
        elif mode == "marks_desc":
            recs.sort(key=lambda r: r.obtained_marks, reverse=True)
        elif mode == "name_asc":
            recs.sort(key=lambda r: r.test_name.lower())
        return recs

    def _cat_label(self, r: TestRecord) -> str:
        db = self.state.db
        cat = db.category(r.category_id)
        if cat is None:
            return "—"
        parent = db.category(cat.parent_id) if cat.parent_id else None
        label = f"{parent.name} · {cat.name}" if parent else cat.name
        if r.subjects:
            joined = ", ".join(s.subject_name for s in r.subjects)
            short = joined if len(joined) <= 34 else joined[:31] + "…"
            return f"{label}\n{short}"
        if r.subject:
            return f"{label}\n{r.subject}"
        return label

    def _fill_table(self) -> None:
        recs = self._filtered_sorted()
        rows = []
        numeric = (3, 4, 5, 6, 7, 8)
        for r in recs:
            rows.append(
                {
                    "cells": [
                        r.test_date,
                        r.test_name,
                        self._cat_label(r),
                        f"{r.obtained_marks:g}",
                        f"{r.total_marks:g}",
                        f"{r.percentage:.1f}%",
                        str(r.correct),
                        str(r.incorrect),
                        str(r.unattempted),
                        "",
                    ],
                    "data": r.id,
                }
            )
        self.table.set_rows(rows, numeric_columns=numeric)
        # action button column
        for i, r in enumerate(recs):
            btn = icon_button("more", "Actions")
            btn.clicked.connect(lambda _=False, rid=r.id: self._row_menu(rid))
            self.table.setCellWidget(i, 9, btn)
        has_rows = bool(recs)
        self.table.setVisible(has_rows)
        self.table_empty.setVisible(not has_rows and bool(self._all_records()))
        if not self._all_records():
            self.table_empty.setVisible(False)
        self.table_footer.setText(
            f"Showing {len(recs)} test{'s' if len(recs) != 1 else ''}" if has_rows else ""
        )

    def _selected_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def _context_menu(self, pos) -> None:
        rid = self._selected_id()
        if rid:
            self._row_menu(rid, pos)

    def _row_menu(self, test_id: int | None, pos=None) -> None:
        if not test_id:
            return
        menu = QMenu(self)
        menu.addAction(
            icons.icon("eye", self.p.text_muted, 16), "View details",
            lambda: self._view(test_id),
        )
        menu.addAction(
            icons.icon("edit", self.p.text_muted, 16), "Edit",
            lambda: self._edit(test_id),
        )
        menu.addAction(
            icons.icon("copy", self.p.text_muted, 16), "Duplicate as new test",
            lambda: self._duplicate(test_id),
        )
        menu.addSeparator()
        menu.addAction(
            icons.icon("trash", self.p.danger, 16), "Delete",
            lambda: self._delete(test_id),
        )
        if pos is not None:
            menu.exec(self.table.viewport().mapToGlobal(pos))
        else:
            menu.exec(self.cursor().pos())

    # ------------------------------------------------------------- actions
    def view_selected(self) -> None:
        rid = self._selected_id()
        if rid:
            self._view(rid)

    def _view(self, test_id: int) -> None:
        rec = self.state.db.test(test_id)
        if not rec:
            return
        dlg = TestDetailDialog(rec, self._cat_label(rec), self.state.palette, self)
        dlg.exec()

    def add_test(self) -> None:
        cat = self.category()
        if cat is None:
            return
        if not cat.accepts_tests:
            # principal: pick its first subcategory so the dialog opens sensibly
            kids = self.state.db.children(cat.id)
            if not kids:
                self.add_subcategory()
                return
            self.state.notify(
                "Principal categories group subcategories — pick one to log a test.",
                "info",
            )
            return
        dlg = TestDialog(
            self.state.db,
            self.state.palette,
            default_category_id=self.category_id,
            parent=self,
        )
        if dlg.exec() and dlg.saved:
            self.state.notify("Test added")
            self.state.notify_data_changed()

    def add_subcategory(self) -> None:
        cat = self.category()
        if cat is None:
            return
        principals = [cat] if cat.is_principal else list(self.state.db.principals())
        if not principals:
            self.state.notify("Create a principal category first.", "info")
            return
        principal = principals[0]
        from ..dialogs import CategoryDialog

        dlg = CategoryDialog(
            self.state.db, self.state.palette, parent_category=principal, parent=self
        )
        if dlg.exec() and dlg.created:
            self.state.notify(f"Subcategory “{dlg.created.name}” created")
            self.state.notify_data_changed()
            self.state.navigate(f"cat:{dlg.created.id}")

    def _edit(self, test_id: int) -> None:
        rec = self.state.db.test(test_id)
        if not rec:
            return
        dlg = TestDialog(self.state.db, self.state.palette, record=rec, parent=self)
        if dlg.exec() and dlg.saved:
            self.state.notify("Test updated")
            self.state.notify_data_changed()

    def _duplicate(self, test_id: int) -> None:
        rec = self.state.db.test(test_id)
        if not rec:
            return
        clone = TestRecord(
            category_id=rec.category_id,
            subject=rec.subject,
            test_name=f"{rec.test_name} (copy)",
            test_date=date.today().isoformat(),
            total_marks=rec.total_marks,
            obtained_marks=rec.obtained_marks,
            total_questions=rec.total_questions,
            correct=rec.correct,
            incorrect=rec.incorrect,
            time_taken_min=rec.time_taken_min,
            test_time_min=rec.test_time_min,
            rank=rec.rank,
            participants=rec.participants,
            percentile=rec.percentile,
            remarks=rec.remarks,
            subjects=[
                TestSubject(
                    subject_id=s.subject_id,
                    subject_name=s.subject_name,
                    total_marks=s.total_marks,
                    obtained_marks=s.obtained_marks,
                    total_questions=s.total_questions,
                    correct=s.correct,
                    incorrect=s.incorrect,
                )
                for s in rec.subjects
            ],
        )
        clone.id = None
        dlg = TestDialog(self.state.db, self.state.palette, record=clone, parent=self)
        # present as a new record
        dlg.is_edit = False
        dlg.record = None
        dlg.setWindowTitle("Duplicate test")
        if dlg.exec() and dlg.saved:
            self.state.notify("Test duplicated")
            self.state.notify_data_changed()

    def _delete(self, test_id: int) -> None:
        rec = self.state.db.test(test_id)
        if not rec:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Delete test")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"Delete “{rec.test_name}” from {rec.test_date}?")
        box.setInformativeText("This record will be permanently removed and statistics will update.")
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.button(QMessageBox.Yes).setText("Delete")
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() == QMessageBox.Yes:
            self.state.db.delete_test(test_id)
            self.state.notify("Test deleted", "info")
            self.state.notify_data_changed()

    def export(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        cat = self.category()
        default = f"{cat.name.replace(' ', '_').lower()}_tests.csv" if cat else "tests.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export tests to CSV", default, "CSV files (*.csv)")
        if not path:
            return
        try:
            recs = self.state.db.tests(self.category_id, include_children=True)
            export_csv(self.state.db, path, recs)
            self.state.notify(f"Exported {len(recs)} tests to {path.split('/')[-1]}")
        except Exception as exc:
            self.state.notify(f"Export failed: {exc}", "error")

    # -------------------------------------------------------------- handlers
    def _on_period(self) -> None:
        self.period = self.period_combo.currentData()
        self.refresh()
