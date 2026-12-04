"""Matplotlib charts embedded in Qt, themed to match the application palette.

Every chart is built from real stored records; when there is no data the
:class:`ChartCard` shows an explanation instead of fake curves.
"""

from __future__ import annotations

from typing import Callable, Sequence

import matplotlib

matplotlib.use("QtAgg")

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import stats  # noqa: E402
from ..database import TestRecord  # noqa: E402
from . import icons  # noqa: E402
from .theme import Palette  # noqa: E402
from .widgets import EmptyState  # noqa: E402

matplotlib.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"],
        "axes.unicode_minus": False,
    }
)


class ChartFigure(FigureCanvasQTAgg):
    """A matplotlib canvas that redraws cleanly inside Qt layouts."""

    def __init__(self, palette: Palette, height: float = 3.0):
        self.fig = Figure(figsize=(6, height), dpi=100)
        super().__init__(self.fig)
        self.setMinimumHeight(int(height * 100))
        self.palette_ref = palette
        self.setStyleSheet("background: transparent;")
        try:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        except Exception:
            pass

    # ------------------------------------------------------------------ style
    def _style(self, ax, p: Palette, *, grid_axis: str = "y") -> None:
        ax.set_facecolor(p.chart_bg)
        self.fig.patch.set_facecolor(p.chart_bg)
        for spine in ("top", "right", "left", "bottom"):
            ax.spines[spine].set_visible(spine in ("bottom",))
            ax.spines[spine].set_color(p.border)
            ax.spines[spine].set_linewidth(1.0)
        ax.tick_params(colors=p.text_muted, labelsize=8.5, length=0, pad=6)
        ax.grid(True, axis=grid_axis, color=p.grid, linewidth=1.0, alpha=0.9)
        ax.set_axisbelow(True)
        ax.title.set_color(p.text)
        ax.xaxis.label.set_color(p.text_muted)
        ax.yaxis.label.set_color(p.text_muted)

    def reset(self, p: Palette) -> None:
        self.palette_ref = p
        self.fig.clear()
        self.fig.patch.set_facecolor(p.chart_bg)

    def finish(self) -> None:
        try:
            self.fig.tight_layout(pad=1.4)
        except Exception:
            pass
        self.draw_idle()


# --------------------------------------------------------------------------- #
# Individual chart renderers
# --------------------------------------------------------------------------- #
def draw_score_progression(
    fig: ChartFigure,
    p: Palette,
    records: Sequence[TestRecord],
    *,
    use_percentage: bool = True,
    show_moving_avg: bool = True,
) -> None:
    fig.reset(p)
    ax = fig.fig.add_subplot(111)
    ordered = sorted(records, key=lambda r: (r.test_date, r.id or 0))
    labels = stats.x_labels(ordered)
    values = [r.percentage if use_percentage else r.obtained_marks for r in ordered]
    x = list(range(len(ordered)))

    ax.plot(
        x,
        values,
        color=p.accent,
        linewidth=2.2,
        marker="o",
        markersize=5.5,
        markerfacecolor=p.chart_bg,
        markeredgewidth=2,
        markeredgecolor=p.accent,
        label="Percentage" if use_percentage else "Marks",
        zorder=4,
    )
    if show_moving_avg and len(values) >= 3:
        ma = stats.moving_average(values, 3)
        ax.plot(
            x,
            ma,
            color=p.success,
            linewidth=1.8,
            linestyle="--",
            label="3-test moving avg",
            zorder=3,
        )
    if len(values) >= 2:
        ax.fill_between(x, values, min(values) if min(values) > 0 else 0,
                        color=p.accent, alpha=0.07, zorder=2)
        # highlight best
        best_idx = max(range(len(values)), key=lambda i: values[i])
        ax.annotate(
            f"{values[best_idx]:.1f}",
            (x[best_idx], values[best_idx]),
            textcoords="offset points",
            xytext=(0, 10),
            ha="center",
            fontsize=8.5,
            color=p.text_muted,
            fontweight="bold",
        )

    fig._style(ax, p)
    ax.set_xticks(x)
    step = max(1, len(x) // 8)
    ax.set_xticklabels([labels[i] if i % step == 0 or i == len(x) - 1 else "" for i in x],
                       rotation=0)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    if use_percentage:
        ax.set_ylim(bottom=min(0, min(values) - 4) if values else 0,
                    top=min(105, max(values) + 8) if values else 100)
        ax.set_ylabel("Percentage (%)", fontsize=8.5)
    else:
        ax.set_ylabel("Marks", fontsize=8.5)
    if len(values) > 1:
        leg = ax.legend(
            loc="lower right",
            frameon=False,
            fontsize=8,
            labelcolor=p.text_muted,
        )
        for text in leg.get_texts():
            text.set_color(p.text_muted)
    fig.finish()


_QCOLORS = None


def draw_question_breakdown(fig: ChartFigure, p: Palette, records: Sequence[TestRecord]) -> None:
    fig.reset(p)
    ax = fig.fig.add_subplot(111)
    ordered = sorted(records, key=lambda r: (r.test_date, r.id or 0))
    labels = stats.x_labels(ordered, "index")
    x = list(range(len(ordered)))
    correct = [r.correct for r in ordered]
    incorrect = [r.incorrect for r in ordered]
    unattr = [r.unattempted for r in ordered]
    width = 0.62
    b1 = ax.bar(x, correct, width, color=p.success, label="Correct", zorder=3)
    b2 = ax.bar(x, incorrect, width, bottom=correct, color=p.danger,
                label="Incorrect", zorder=3)
    bottom2 = [c + i for c, i in zip(correct, incorrect)]
    b3 = ax.bar(x, unattr, width, bottom=bottom2, color=p.border,
                label="Unattempted", zorder=3)

    fig._style(ax, p)
    ax.set_xticks(x)
    step = max(1, len(x) // 9)
    ax.set_xticklabels([labels[i] if i % step == 0 or i == len(x) - 1 else "" for i in x])
    ax.set_ylabel("Questions", fontsize=8.5)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    leg = ax.legend(loc="upper right", frameon=False, fontsize=8, ncol=3)
    for text in leg.get_texts():
        text.set_color(p.text_muted)
    fig.finish()


def draw_accuracy(fig: ChartFigure, p: Palette, records: Sequence[TestRecord],
                  show_attempt_rate: bool = False) -> None:
    fig.reset(p)
    ax = fig.fig.add_subplot(111)
    ordered = sorted(records, key=lambda r: (r.test_date, r.id or 0))
    labels = stats.x_labels(ordered)
    x = list(range(len(ordered)))
    acc = [stats.accuracy(r) for r in ordered]
    points = [(i, v) for i, v in zip(x, acc) if v is not None]
    if points:
        ax.plot([q[0] for q in points], [q[1] for q in points],
                color=p.info, linewidth=2.2, marker="o", markersize=5,
                markerfacecolor=p.chart_bg, markeredgewidth=2,
                markeredgecolor=p.info, label="Accuracy")
    if show_attempt_rate:
        rates = [stats.attempt_rate(r) for r in ordered]
        ax.plot(x, rates, color=p.warning, linewidth=1.6, linestyle=":",
                label="Attempt rate", zorder=2)

    fig._style(ax, p)
    ax.set_xticks(x)
    step = max(1, len(x) // 8)
    ax.set_xticklabels([labels[i] if i % step == 0 or i == len(x) - 1 else "" for i in x])
    ax.set_ylabel("Percent (%)", fontsize=8.5)
    ax.set_ylim(0, 105)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    if points:
        leg = ax.legend(loc="lower right", frameon=False, fontsize=8)
        for t in leg.get_texts():
            t.set_color(p.text_muted)
    fig.finish()


def draw_average_trend(fig: ChartFigure, p: Palette, records: Sequence[TestRecord]) -> None:
    fig.reset(p)
    ax = fig.fig.add_subplot(111)
    ordered = sorted(records, key=lambda r: (r.test_date, r.id or 0))
    labels = stats.x_labels(ordered)
    x = list(range(len(ordered)))
    values = [r.percentage for r in ordered]
    cum = stats.cumulative_average(values)
    ax.plot(x, values, color=p.border, linewidth=1.4, marker="o", markersize=3.5,
            label="Test %", zorder=2)
    ax.plot(x, cum, color=p.accent, linewidth=2.4, label="Running average", zorder=3)
    ax.fill_between(x, cum, 0, color=p.accent, alpha=0.08, zorder=1)

    fig._style(ax, p)
    ax.set_xticks(x)
    step = max(1, len(x) // 8)
    ax.set_xticklabels([labels[i] if i % step == 0 or i == len(x) - 1 else "" for i in x])
    ax.set_ylabel("Percentage (%)", fontsize=8.5)
    ax.set_ylim(0, max(100, max(values) + 5) if values else 100)
    leg = ax.legend(loc="lower right", frameon=False, fontsize=8)
    for t in leg.get_texts():
        t.set_color(p.text_muted)
    fig.finish()


def draw_category_comparison(
    fig: ChartFigure,
    p: Palette,
    groups: dict[str, list[float]],
    *,
    title_hint: str = "Average percentage",
) -> None:
    fig.reset(p)
    ax = fig.fig.add_subplot(111)
    names = list(groups.keys())
    means = [stats.mean(v) or 0 for v in groups.values()]
    counts = [len(v) for v in groups.values()]
    palette_cycle = [p.accent, p.success, p.info, p.warning, p.danger, "#A855F7", "#0EA5E9", "#F472B6"]
    colors = [palette_cycle[i % len(palette_cycle)] for i in range(len(names))]
    bars = ax.bar(range(len(names)), means, width=0.55, color=colors, zorder=3)
    for i, (bar, m, c) in enumerate(zip(bars, means, counts)):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.5,
            f"{m:.1f}%\n({c})",
            ha="center",
            va="bottom",
            fontsize=8.5,
            color=p.text_muted,
            fontweight="bold",
        )

    fig._style(ax, p)
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, fontsize=8.5, color=p.text_muted)
    ax.set_ylabel(title_hint, fontsize=8.5)
    ax.set_ylim(0, max(105, max(means) + 18) if means else 100)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    fig.finish()


# --------------------------------------------------------------------------- #
# Chart card with title, optional control and empty state
# --------------------------------------------------------------------------- #
class ChartCard(QFrame):
    """Card wrapper: header + stacked (chart | empty state)."""

    def __init__(
        self,
        title: str,
        renderer: Callable,
        *,
        subtitle: str = "",
        icon_name: str = "chart",
        height: float = 3.0,
        empty_title: str = "Nothing to plot yet",
        empty_body: str = "Add a test and this chart will start drawing itself.",
        controls: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("Card")
        self._title_text = title
        self._subtitle_text = subtitle
        self._renderer = renderer
        self._icon_name = icon_name
        self._empty_title = empty_title
        self._empty_body = empty_body

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 14, 12)
        root.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(8)
        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self._title = QLabel(title)
        self._title.setObjectName("SectionTitle")
        self._sub = QLabel(subtitle)
        self._sub.setObjectName("Faint")
        self._sub.setVisible(bool(subtitle))
        titles.addWidget(self._title)
        titles.addWidget(self._sub)
        header.addWidget(self._icon)
        header.addLayout(titles)
        header.addStretch(1)

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Percentage", "Marks"])
        self.mode_combo.setFixedWidth(112)
        self.mode_combo.setVisible(controls)
        header.addWidget(self.mode_combo)
        root.addLayout(header)

        self.stack = QStackedWidget()
        self.chart = ChartFigure(self._palette_proxy(), height=height)
        self.empty = EmptyState(empty_title, empty_body, icon_name=icon_name)
        self.stack.addWidget(self.chart)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self._data: list[TestRecord] = []
        self._extra: dict = {}
        self.mode_combo.currentIndexChanged.connect(lambda *_: self.refresh())
        self.empty.apply_palette(self._palette_proxy())

    # ------------------------------------------------------------------ utils
    def _palette_proxy(self) -> Palette:
        from .theme import LIGHT

        return getattr(self, "palette_ref", LIGHT)

    def set_palette(self, p: Palette) -> None:
        self.palette_ref = p
        self.empty.apply_palette(p)
        self._icon.setPixmap(icons.pixmap(self._icon_name, p.accent, 17))
        self.refresh()

    def set_data(self, records: Sequence[TestRecord], **extra) -> None:
        self._data = list(records)
        self._extra.update(extra)
        self.refresh()

    def refresh(self) -> None:
        p = self._palette_proxy()
        self._icon.setPixmap(icons.pixmap(self._icon_name, p.accent, 17))
        groups = self._extra.get("groups") or {}
        # comparison charts carry their data in ``groups``, not in records
        has_data = bool(self._data)
        if self._renderer is draw_category_comparison:
            has_data = len(groups) >= 2
        if not has_data:
            self.stack.setCurrentIndex(1)
            return
        self.stack.setCurrentIndex(0)
        try:
            if self._renderer is draw_score_progression:
                draw_score_progression(
                    self.chart, p, self._data,
                    use_percentage=self.mode_combo.currentIndex() == 0,
                    show_moving_avg=True,
                )
            elif self._renderer is draw_category_comparison:
                self._renderer(self.chart, p, self._extra.get("groups", {}))
            else:
                self._renderer(self.chart, p, self._data)
        except Exception as exc:  # pragma: no cover - keep UI alive
            self._title.setText(f"{self._title_text} — chart error: {exc}")
