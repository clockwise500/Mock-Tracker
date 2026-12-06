"""Overall overview dashboard across every exam category."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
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
from ...database import TestRecord
from .. import icons
from ..app_state import AppState
from ..charts import ChartCard, draw_category_comparison, draw_score_progression
from ..theme import Palette
from ..widgets import (
    Card,
    EmptyState,
    PageHeader,
    Sparkline,
    StatCard,
    badge,
    divider,
    fmt_delta,
    fmt_number,
    fmt_pct,
    icon_button,
    primary_button,
    secondary_button,
)


class DashboardPage(QWidget):
    """The landing screen: combined activity, recent tests and insights."""

    def __init__(self, state: AppState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.p = state.palette
        self.period = "all"
        self._build()
        self.state.signals.data_changed.connect(self.refresh)
        self.state.signals.category_changed.connect(self.refresh)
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

        self.header = PageHeader(
            "Overview",
            "Every test you log, in one place — your own categories and subjects.",
        )
        self.add_btn = primary_button("Add test", "plus")
        self.header.add_action(self.add_btn)
        self.refresh_btn = icon_button("refresh", "Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        self.header.add_action(self.refresh_btn)
        self.root.addWidget(self.header)

        # ----------------------------------------------------------- hero row
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.period_combo = QComboBox()
        for label, key in (
            ("All time", "all"),
            ("Last 30 days", "30d"),
            ("Last 90 days", "90d"),
            ("Last 6 months", "6m"),
            ("This year", "ytd"),
        ):
            self.period_combo.addItem(label, key)
        self.period_combo.setFixedWidth(150)
        self.period_combo.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.period_combo)
        bar.addStretch(1)
        self.streak_label = QLabel("")
        self.streak_label.setObjectName("Faint")
        bar.addWidget(self.streak_label)
        self.root.addLayout(bar)

        # ------------------------------------------------------------ KPI row
        self.kpi_host = QWidget()
        kpi = QGridLayout(self.kpi_host)
        kpi.setContentsMargins(0, 0, 0, 0)
        kpi.setHorizontalSpacing(14)
        kpi.setVerticalSpacing(14)
        self.kpi_cards: list[StatCard] = []
        for i, (label, icon_name) in enumerate(
            [
                ("Tests taken", "activity"),
                ("Average %", "target"),
                ("Best %", "trophy"),
                ("Accuracy", "check-circle"),
                ("Active categories", "layers"),
            ]
        ):
            card = StatCard(label, "—", "", icon_name=icon_name)
            self.kpi_cards.append(card)
            kpi.addWidget(card, 0, i)
            kpi.setColumnStretch(i, 1)
        self.root.addWidget(self.kpi_host)

        # ------------------------------------------------------------ body grid
        body = QGridLayout()
        body.setHorizontalSpacing(16)
        body.setVerticalSpacing(16)

        # score progression across everything
        self.chart_all = ChartCard(
            "Overall score progression",
            draw_score_progression,
            subtitle="All categories combined, shown as percentage so tests stay comparable",
            icon_name="trending-up",
            height=3.1,
        )
        body.addWidget(self.chart_all, 0, 0, 1, 2)

        # insight card
        self.insight_card = Card()
        self.insight_card.setMinimumHeight(150)
        ic = self.insight_card.body
        head = QHBoxLayout()
        ic_icon = QLabel()
        ic_icon.setPixmap(icons.pixmap("sparkle", self.p.accent, 18))
        head.addWidget(ic_icon)
        t = QLabel("Insight")
        t.setObjectName("SectionTitle")
        head.addWidget(t)
        head.addStretch(1)
        ic.addLayout(head)
        self.insight_text = QLabel("Add a few tests and insights will appear here.")
        self.insight_text.setWordWrap(True)
        self.insight_text.setObjectName("Muted")
        ic.addWidget(self.insight_text)
        ic.addStretch(1)
        body.addWidget(self.insight_card, 1, 0)

        # recent activity
        self.recent_card = Card()
        rc = self.recent_card.body
        rh = QHBoxLayout()
        rt = QLabel("Recent activity")
        rt.setObjectName("SectionTitle")
        rh.addWidget(rt)
        rh.addStretch(1)
        self.view_all = QLabel("Open a category →")
        self.view_all.setObjectName("Faint")
        rh.addWidget(self.view_all)
        rc.addLayout(rh)
        self.recent_rows = QVBoxLayout()
        self.recent_rows.setSpacing(2)
        rc.addLayout(self.recent_rows)
        rc.addStretch(1)
        body.addWidget(self.recent_card, 1, 1)

        # category comparison
        self.chart_compare = ChartCard(
            "Category comparison",
            draw_category_comparison,
            subtitle="Average percentage per exam section",
            icon_name="scale",
            height=2.5,
            controls=False,
        )
        body.addWidget(self.chart_compare, 2, 0, 1, 2)
        body.setColumnStretch(0, 1)
        body.setColumnStretch(1, 1)
        self.root.addLayout(body)

        # ----------------------------------------------------------- empty
        self.empty = EmptyState(
            "Set up your first category",
            "Create a principal category or subcategory in the sidebar, choose the "
            "subjects it logs, then record your first test — this page will come alive.",
            "Log your first test",
            icon_name="dashboard",
        )
        self.empty.button.clicked.connect(self.add_test)
        self.root.addWidget(self.empty)
        self.root.addStretch(1)

        self._apply_palette(self.p)

    def _apply_palette(self, p: Palette) -> None:
        self.p = p
        for c in self.kpi_cards:
            c.apply_palette(p)
        self.chart_all.set_palette(p)
        self.chart_compare.set_palette(p)
        self.empty.apply_palette(p)

    def set_palette(self, p: Palette) -> None:
        self._apply_palette(p)

    # --------------------------------------------------------------- refresh
    def refresh(self, *_) -> None:
        p = self.state.palette
        if p is not self.p:
            self._apply_palette(p)
        db = self.state.db
        start, end = stats.preset_range(self.period_combo.currentData() or "all")
        all_recs = db.all_tests()
        recs = stats.filter_by_range(all_recs, start, end)
        summary = stats.summarise(recs)

        has_data = bool(all_recs)
        self.empty.setVisible(not has_data)
        self.kpi_host.setVisible(has_data)
        for w in (self.chart_all, self.insight_card, self.recent_card, self.chart_compare):
            w.setVisible(has_data)
        if not has_data:
            self.streak_label.setText("")
            return

        # KPIs
        active = len(
            {r.category_id for r in recs}
        )
        self.kpi_cards[0].set(str(summary.count), f"{len(all_recs)} lifetime")
        self.kpi_cards[1].set(fmt_pct(summary.avg_percentage), "average across tests")
        best = summary.best
        self.kpi_cards[2].set(
            fmt_pct(best.percentage) if best else "—",
            (best.test_name if best else ""),
        )
        self.kpi_cards[3].set(fmt_pct(summary.avg_accuracy), "of attempted questions")
        self.kpi_cards[4].set(str(active), "with tests in this period")

        # Streak: consecutive days with a test, counting backwards from latest
        self.streak_label.setText(self._streak_text(all_recs))

        ordered = sorted(recs, key=lambda r: (r.test_date, r.id or 0))
        self.chart_all.set_data(ordered)
        self._fill_comparison(recs)
        self._fill_recent(all_recs)
        self._fill_insight(summary, recs)

    def _streak_text(self, recs: Sequence[TestRecord]) -> str:
        if not recs:
            return ""
        days = sorted({r.test_date for r in recs}, reverse=True)
        streak = 1
        prev = date.fromisoformat(days[0])
        for iso in days[1:]:
            d = date.fromisoformat(iso)
            if (prev - d).days <= 7:
                streak += 1
                prev = d
            else:
                break
        return f"Last test {days[0]}"

    def _fill_comparison(self, recs: Sequence[TestRecord]) -> None:
        db = self.state.db
        groups: dict[str, list[float]] = {}
        cache: dict[int, str] = {}
        for r in recs:
            if r.category_id not in cache:
                cat = db.category(r.category_id)
                label = cat.name if cat else "Other"
                parent = db.category(cat.parent_id) if cat and cat.parent_id else None
                cache[r.category_id] = f"{parent.name} · {cat.name}" if parent else label
            groups.setdefault(cache[r.category_id], []).append(r.percentage)
        if len(groups) < 2:
            self.chart_compare.set_data([], groups={})
            self.chart_compare.setVisible(False)
        else:
            self.chart_compare.setVisible(True)
            self.chart_compare.set_data(recs, groups=groups)

    def _fill_recent(self, recs: Sequence[TestRecord]) -> None:
        while self.recent_rows.count():
            item = self.recent_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        db = self.state.db
        latest = sorted(recs, key=lambda r: (r.test_date, r.id or 0), reverse=True)[:5]
        if not latest:
            lbl = QLabel("No tests yet.")
            lbl.setObjectName("Faint")
            self.recent_rows.addWidget(lbl)
            return
        for r in latest:
            cat = db.category(r.category_id)
            parent = db.category(cat.parent_id) if cat and cat.parent_id else None
            cat_label = f"{parent.name} · {cat.name}" if parent else (cat.name if cat else "—")
            row = QFrame()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 7, 0, 7)
            lay.setSpacing(10)
            dot = QLabel()
            dot.setPixmap(icons.pixmap("file", self.p.text_faint, 15))
            lay.addWidget(dot)
            col = QVBoxLayout()
            col.setSpacing(0)
            name = QLabel(r.test_name)
            name.setStyleSheet("font-weight: 600;")
            name.setMaximumWidth(240)
            meta = QLabel(f"{cat_label} · {r.test_date}")
            meta.setObjectName("Faint")
            col.addWidget(name)
            col.addWidget(meta)
            lay.addLayout(col, 1)
            pct = QLabel(f"{r.percentage:.1f}%")
            pct.setStyleSheet(f"color: {self.p.accent}; font-weight: 700;")
            lay.addWidget(pct)
            self.recent_rows.addWidget(row)
            line = divider()
            self.recent_rows.addWidget(line)

    def _fill_insight(self, summary: stats.Summary, recs: Sequence[TestRecord]) -> None:
        if summary.empty:
            self.insight_text.setText("Add a few tests and insights will appear here.")
            return
        parts = []
        if summary.trend_delta is not None:
            direction = "improving" if summary.trend_delta > 2 else (
                "declining" if summary.trend_delta < -2 else "holding steady"
            )
            parts.append(
                f"You are <b>{direction}</b>: your recent average is "
                f"<b>{fmt_delta(summary.trend_delta)}</b> versus the previous stretch."
            )
        if summary.avg_accuracy is not None:
            acc_phrase = "strong" if summary.avg_accuracy >= 75 else (
                "moderate" if summary.avg_accuracy >= 55 else "worth improving"
            )
            parts.append(f"Average accuracy is <b>{summary.avg_accuracy:.1f}%</b> ({acc_phrase}).")
        if summary.avg_unattempted is not None and summary.avg_unattempted > 0:
            parts.append(
                f"You leave about <b>{summary.avg_unattempted:.0f}</b> questions unattempted per test."
            )
        if len(parts) >= 2:
            strength = max(recs, key=lambda r: r.percentage)
            parts.append(
                f"Strongest result: <b>{strength.test_name}</b> at {strength.percentage:.1f}%."
            )
        self.insight_text.setText("<br><br>".join(parts) if parts else "Keep adding tests for insights.")

    def add_test(self) -> None:
        from ..dialogs import TestDialog

        dlg = TestDialog(self.state.db, self.state.palette, parent=self)
        if dlg.exec() and dlg.saved:
            self.state.notify("Test added")
            self.state.notify_data_changed()
