"""Subject-wise statistics — deliberately OUTSIDE the mock dashboards.

Each logged subject row carries its own marks/questions, so these pages can show
real per-subject performance *and* attribute every datapoint back to the mock
test it came from.
"""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ... import stats
from ...database import TestRecord, TestSubject
from .. import icons
from ..app_state import AppState
from ..charts import ChartCard, draw_category_comparison, draw_score_progression
from ..theme import Palette
from ..widgets import (
    Card,
    DataTable,
    EmptyState,
    PageHeader,
    StatCard,
    badge,
    divider,
    fmt_number,
    fmt_pct,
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


class SubjectPage(QWidget):
    """Statistics for one subject, computed from per-test subject rows."""

    def __init__(self, state: AppState, subject_id: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.subject_id = subject_id
        self.p = state.palette
        self.period = "all"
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
        self.root = QVBoxLayout(host)
        self.root.setContentsMargins(30, 26, 30, 30)
        self.root.setSpacing(20)

        self.header = PageHeader("", "")
        self.root.addWidget(self.header)

        bar = QHBoxLayout()
        self.period_combo = QComboBox()
        for label, key in PERIODS:
            self.period_combo.addItem(label, key)
        self.period_combo.setFixedWidth(150)
        self.period_combo.currentIndexChanged.connect(self._on_period)
        bar.addWidget(self.period_combo)
        bar.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Faint")
        bar.addWidget(self.count_label)
        self.root.addLayout(bar)

        kpi = QGridLayout()
        kpi.setHorizontalSpacing(14)
        kpi.setVerticalSpacing(14)
        self.cards: list[StatCard] = []
        specs = [
            ("Tests logged", "activity"),
            ("Average %", "target"),
            ("Best %", "trophy"),
            ("Latest %", "trending-up"),
            ("Accuracy", "check-circle"),
            ("Consistency (σ)", "scale"),
        ]
        for i, (label, icon_name) in enumerate(specs):
            card = StatCard(label, "—", "", icon_name=icon_name)
            self.cards.append(card)
            kpi.addWidget(card, 0, i)
            kpi.setColumnStretch(i, 1)
        self.root.addLayout(kpi)

        kpi2 = QGridLayout()
        kpi2.setHorizontalSpacing(14)
        kpi2.setVerticalSpacing(14)
        self.cards2: list[StatCard] = []
        specs2 = [
            ("Avg marks", "calculator"),
            ("Median %", "bars"),
            ("Last 5 avg", "layers"),
            ("Avg correct", "check"),
            ("Avg incorrect", "x"),
            ("Avg unattempted", "clock"),
        ]
        for i, (label, icon_name) in enumerate(specs2):
            card = StatCard(label, "—", "", icon_name=icon_name)
            card.setMinimumHeight(92)
            self.cards2.append(card)
            kpi2.addWidget(card, i // 3, i % 3)
        for i in range(3):
            kpi2.setColumnStretch(i, 1)
        self.root.addLayout(kpi2)

        charts = QGridLayout()
        charts.setHorizontalSpacing(16)
        charts.setVerticalSpacing(16)
        self.chart_trend = ChartCard(
            "Subject score progression",
            draw_score_progression,
            subtitle="This subject's percentage in every mock that included it",
            icon_name="trending-up",
            height=2.9,
        )
        self.chart_sources = ChartCard(
            "Average % by source subcategory",
            draw_category_comparison,
            subtitle="Which test series produces your best subject scores",
            icon_name="scale",
            height=2.9,
            controls=False,
        )
        charts.addWidget(self.chart_trend, 0, 0)
        charts.addWidget(self.chart_sources, 0, 1)
        charts.setColumnStretch(0, 1)
        charts.setColumnStretch(1, 1)
        self.chart_host = QWidget()
        self.chart_host.setLayout(charts)
        self.root.addWidget(self.chart_host)

        # attribution table ------------------------------------------------
        table_card = QFrame()
        table_card.setObjectName("Card")
        tlay = QVBoxLayout(table_card)
        tlay.setContentsMargins(18, 16, 18, 14)
        tlay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(section_title("Where these datapoints came from"))
        head.addStretch(1)
        self.source_hint = QLabel("")
        self.source_hint.setObjectName("Faint")
        head.addWidget(self.source_hint)
        tlay.addLayout(head)

        self.table = DataTable(
            [
                ("Date", 96),
                ("Mock test", 0),
                ("Subcategory", 160),
                ("Marks", 92),
                ("Max", 72),
                ("%", 72),
                ("Correct", 76),
                ("Incorrect", 84),
                ("Unattempted", 96),
            ]
        )
        self.table.setMinimumHeight(260)
        tlay.addWidget(self.table)
        self.root.addWidget(table_card)

        self.empty = EmptyState(
            "No data for this subject yet",
            "Assign this subject to a subcategory. For mocks covering several subjects, "
            "enter a breakdown when logging or editing the mock.",
            icon_name="book",
        )
        self.root.addWidget(self.empty)
        self.root.addStretch(1)
        self._apply_palette(self.p)

    def _apply_palette(self, p: Palette) -> None:
        self.p = p
        for c in self.cards + self.cards2:
            c.apply_palette(p)
        self.chart_trend.set_palette(p)
        self.chart_sources.set_palette(p)
        self.empty.apply_palette(p)

    def set_palette(self, p: Palette) -> None:
        self._apply_palette(p)

    # ------------------------------------------------------------------ data
    def _entries(self) -> list[tuple[TestRecord, TestSubject]]:
        start, end = stats.preset_range(self.period)
        return self.state.db.subject_entries(self.subject_id, start, end)

    def refresh(self, *_) -> None:
        p = self.state.palette
        if p is not self.p:
            self._apply_palette(p)
        subject = self.state.db.subject(self.subject_id)
        if subject is None:
            return
        entries = self._entries()
        self.header.set(
            subject.name,
            "Subject statistics across every test series that logs this subject.",
            "SUBJECTS",
        )
        self.count_label.setText(f"{len(entries)} subject entries")
        has_data = bool(entries)
        self.empty.setVisible(not has_data)
        self.chart_host.setVisible(has_data)
        self.table.setVisible(has_data)
        for c in self.cards + self.cards2:
            c.setVisible(has_data)
        if not has_data:
            return

        records = [self._as_record(t, e) for t, e in entries]
        s = stats.summarise(records)

        self.cards[0].set(str(s.count), f"in {len({t.id for t, _ in entries})} mocks")
        self.cards[1].set(fmt_pct(s.avg_percentage), "average across entries")
        self.cards[2].set(fmt_pct(s.best.percentage if s.best else None),
                          s.best.test_name if s.best else "")
        self.cards[3].set(fmt_pct(s.latest.percentage if s.latest else None),
                          s.latest.test_name if s.latest else "")
        self.cards[4].set(fmt_pct(s.avg_accuracy), "of attempted questions")
        self.cards[5].set(
            f"±{s.stdev_percentage:.1f}" if s.stdev_percentage is not None else "—",
            "standard deviation of %",
        )
        self.cards2[0].set(fmt_number(s.avg_marks, 1), "average raw marks")
        self.cards2[1].set(fmt_pct(s.median_percentage), "median percentage")
        self.cards2[2].set(fmt_pct(s.avg_last5), "last 5 entries")
        self.cards2[3].set(fmt_number(s.avg_correct, 1), "per entry")
        self.cards2[4].set(fmt_number(s.avg_incorrect, 1), "per entry")
        self.cards2[5].set(fmt_number(s.avg_unattempted, 1), "per entry")

        ordered = sorted(records, key=lambda r: (r.test_date, r.id or 0))
        self.chart_trend.set_data(ordered)
        self._fill_sources(entries)
        self._fill_table(entries)

    def _as_record(self, test: TestRecord, entry: TestSubject) -> TestRecord:
        """A lightweight record carrying the subject row's numbers."""
        return TestRecord(
            id=test.id,
            category_id=test.category_id,
            subject=entry.subject_name,
            test_name=test.test_name,
            test_date=test.test_date,
            total_marks=entry.total_marks,
            obtained_marks=entry.obtained_marks,
            total_questions=entry.total_questions,
            correct=entry.correct,
            incorrect=entry.incorrect,
        )

    def _fill_sources(self, entries: Sequence[tuple[TestRecord, TestSubject]]) -> None:
        db = self.state.db
        groups: dict[str, list[float]] = {}
        names: dict[int, str] = {}
        for test, entry in entries:
            if test.category_id not in names:
                cat = db.category(test.category_id)
                names[test.category_id] = cat.name if cat else "Other"
            groups.setdefault(names[test.category_id], []).append(entry.percentage)
        if len(groups) < 2:
            self.chart_sources.setVisible(False)
            return
        self.chart_sources.setVisible(True)
        self.chart_sources.set_data([e for _, e in entries], groups=groups)

    def _fill_table(self, entries: Sequence[tuple[TestRecord, TestSubject]]) -> None:
        db = self.state.db
        rows = []
        for test, entry in sorted(entries, key=lambda x: (x[0].test_date, x[0].id or 0), reverse=True):
            cat = db.category(test.category_id)
            rows.append(
                {
                    "cells": [
                        test.test_date,
                        test.test_name,
                        cat.name if cat else "—",
                        f"{entry.obtained_marks:g}",
                        f"{entry.total_marks:g}",
                        f"{entry.percentage:.1f}%",
                        str(entry.correct),
                        str(entry.incorrect),
                        str(entry.unattempted),
                    ]
                }
            )
        self.table.set_rows(rows, numeric_columns=(3, 4, 5, 6, 7, 8))
        self.source_hint.setText(f"{len(rows)} datapoints · newest first")

    def _on_period(self) -> None:
        self.period = self.period_combo.currentData()
        self.refresh()


class SubjectsOverviewPage(QWidget):
    """Side-by-side comparison of every subject."""

    def __init__(self, state: AppState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.p = state.palette
        self._build()
        self.state.signals.data_changed.connect(self.refresh)
        self.refresh()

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
        self.root = QVBoxLayout(host)
        self.root.setContentsMargins(30, 26, 30, 30)
        self.root.setSpacing(20)

        self.header = PageHeader(
            "Subjects",
            "Subject-wise performance across every mock. Separate from mock statistics.",
        )
        self.root.addWidget(self.header)

        self.chart = ChartCard(
            "All subjects compared",
            draw_category_comparison,
            subtitle="Average percentage per subject (normalised, never raw marks)",
            icon_name="scale",
            height=2.8,
            controls=False,
        )
        self.root.addWidget(self.chart)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self.root.addLayout(self.grid)

        self.table_card = QFrame()
        self.table_card.setObjectName("Card")
        tlay = QVBoxLayout(self.table_card)
        tlay.setContentsMargins(18, 16, 18, 14)
        tlay.setSpacing(10)
        tlay.addWidget(section_title("Subject summary"))
        self.table = DataTable(
            [
                ("Subject", 0),
                ("Entries", 90),
                ("Avg %", 90),
                ("Best %", 90),
                ("Latest %", 96),
                ("Accuracy", 96),
                ("Avg correct", 104),
                ("Logged by", 240),
            ]
        )
        self.table.setMinimumHeight(240)
        tlay.addWidget(self.table)
        self.root.addWidget(self.table_card)

        self.empty = EmptyState(
            "No subject data yet",
            "Log a test with a subject breakdown and every subject will be summarised here.",
            icon_name="book",
        )
        self.root.addWidget(self.empty)
        self.root.addStretch(1)
        self.chart.set_palette(self.p)
        self.empty.apply_palette(self.p)

    def set_palette(self, p: Palette) -> None:
        self.p = p
        self.chart.set_palette(p)
        self.empty.apply_palette(p)

    def refresh(self, *_) -> None:
        p = self.state.palette
        if p is not self.p:
            self.set_palette(p)
        

        db = self.state.db
        subjects = db.subjects()
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        groups: dict[str, list[float]] = {}
        rows = []
        any_data = False
        counts = db.subject_entry_counts()
        for i, subject in enumerate(subjects):
            entries = db.subject_entries(subject.id)
            if entries:
                any_data = True
            records = [
                TestRecord(
                    id=t.id, category_id=t.category_id, test_name=t.test_name,
                    test_date=t.test_date, total_marks=e.total_marks,
                    obtained_marks=e.obtained_marks,
                    total_questions=e.total_questions, correct=e.correct,
                    incorrect=e.incorrect,
                )
                for t, e in entries
            ]
            s = stats.summarise(records)
            if entries:
                groups[subject.name] = [e.percentage for _, e in entries]

            card = StatCard(
                subject.name,
                fmt_pct(s.avg_percentage) if entries else "—",
                f"{counts.get(subject.id, 0)} entries · best {fmt_pct(s.best.percentage) if s.best else '—'}",
                icon_name="book",
                accent=subject.color,
            )
            self.grid.addWidget(card, i // 3, i % 3)
            card.apply_palette(p)

            logged_by = sorted({
                (db.category(t.category_id).name if db.category(t.category_id) else "—")
                for t, _ in entries
            })
            rows.append(
                {
                    "cells": [
                        subject.name,
                        str(counts.get(subject.id, 0)),
                        fmt_pct(s.avg_percentage),
                        fmt_pct(s.best.percentage if s.best else None),
                        fmt_pct(s.latest.percentage if s.latest else None),
                        fmt_pct(s.avg_accuracy),
                        fmt_number(s.avg_correct, 1),
                        ", ".join(logged_by) or "—",
                    ]
                }
            )
        for c in range(3):
            self.grid.setColumnStretch(c, 1)

        self.empty.setVisible(not any_data)
        self.chart.setVisible(any_data and len(groups) >= 2)
        self.table_card.setVisible(True)
        self.table.set_rows(rows, numeric_columns=(1, 2, 3, 4, 5, 6))
        if len(groups) >= 2:
            self.chart.set_data([], groups=groups)
