"""Reusable, theme-aware widgets used across every screen."""

from __future__ import annotations

from datetime import date
from typing import Callable, Iterable, Sequence

from PySide6.QtCore import QDate, QEasingCurve, QPoint, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import stats
from . import icons
from .theme import Palette


# --------------------------------------------------------------------------- #
# Layout helpers
# --------------------------------------------------------------------------- #
def hbox(*widgets, spacing: int = 10, margins=(0, 0, 0, 0), stretch_last=False) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for w in widgets:
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, int):
            lay.addSpacing(w)
        else:
            lay.addWidget(w)
    return lay


def vbox(*widgets, spacing: int = 10, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for w in widgets:
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, int):
            lay.addSpacing(w)
        else:
            lay.addWidget(w)
    return lay


def add_shadow(widget: QWidget, blur: int = 24, dy: int = 4, alpha: int = 22) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(15, 20, 40, alpha))
    widget.setGraphicsEffect(effect)


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #
class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, padding: int = 18, spacing: int = 12):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(spacing)


class StatCard(QFrame):
    """Compact KPI card: label, big value, optional hint and accent strip."""

    def __init__(
        self,
        label: str,
        value: str = "—",
        hint: str = "",
        icon_name: str | None = None,
        accent: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._accent = accent

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.label = QLabel(label.upper())
        self.label.setObjectName("StatLabel")
        top.addWidget(self.label)
        top.addStretch(1)
        self._icon_label = None
        if icon_name:
            self._icon_label = QLabel()
            self._icon_label.setFixedSize(24, 24)
            self._icon_label.setAlignment(Qt.AlignCenter)
            top.addWidget(self._icon_label)
            self._icon_name = icon_name
        root.addLayout(top)

        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        root.addWidget(self.value)

        self.hint = QLabel(hint)
        self.hint.setObjectName("StatHint")
        self.hint.setVisible(bool(hint))
        root.addWidget(self.hint)
        root.addStretch(1)

    def set(self, value: str, hint: str | None = None) -> None:
        self.value.setText(value)
        if hint is not None:
            self.hint.setText(hint)
            self.hint.setVisible(bool(hint))

    def apply_palette(self, p: Palette) -> None:
        if self._icon_label is not None:
            self._icon_label.setPixmap(
                icons.pixmap(self._icon_name, self._accent or p.accent, 20)
            )
        if self._accent:
            self.label.setStyleSheet(f"color: {self._accent};")


# --------------------------------------------------------------------------- #
# Page header
# --------------------------------------------------------------------------- #
class PageHeader(QWidget):
    """Title + subtitle on the left, actions on the right."""

    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._root = QHBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        self.crumb = QLabel("")
        self.crumb.setObjectName("Breadcrumb")
        self.crumb.setVisible(False)
        self.title = QLabel(title)
        self.title.setObjectName("PageTitle")
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("PageSubtitle")
        self.subtitle.setWordWrap(True)
        self.subtitle.setVisible(bool(subtitle))
        text_col.addWidget(self.crumb)
        text_col.addWidget(self.title)
        text_col.addWidget(self.subtitle)
        self._root.addLayout(text_col, 1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        self._root.addLayout(self.actions)

    def set(self, title: str, subtitle: str = "", breadcrumb: str = "") -> None:
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.subtitle.setVisible(bool(subtitle))
        self.crumb.setText(breadcrumb.upper())
        self.crumb.setVisible(bool(breadcrumb))

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget)
        return widget


def primary_button(text: str, icon_name: str | None = None) -> QPushButton:
    btn = QPushButton(text)
    btn.setObjectName("Primary")
    btn.setCursor(Qt.PointingHandCursor)
    if icon_name:
        btn.setIcon(icons.icon(icon_name, "#FFFFFF", 16))
        btn.setIconSize(QSize(16, 16))
    return btn


def secondary_button(text: str, icon_name: str | None = None, color: str | None = None) -> QPushButton:
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    if icon_name:
        btn.setIcon(icons.icon(icon_name, color or "#616A82", 16))
        btn.setIconSize(QSize(16, 16))
    return btn


def icon_button(name: str, tooltip: str = "", color: str = "#616A82", size: int = 18) -> QPushButton:
    btn = QPushButton()
    btn.setObjectName("IconButton")
    btn.setIcon(icons.icon(name, color, size))
    btn.setIconSize(QSize(size, size))
    btn.setFixedSize(30, 30)
    btn.setCursor(Qt.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


# --------------------------------------------------------------------------- #
# Empty state
# --------------------------------------------------------------------------- #
class EmptyState(QFrame):
    def __init__(
        self,
        title: str = "No data yet",
        body: str = "",
        action_text: str | None = None,
        icon_name: str = "chart",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("EmptyState")
        self.setMinimumHeight(150)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 26, 24, 26)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignCenter)

        self._icon = QLabel()
        self._icon.setAlignment(Qt.AlignCenter)
        self._icon.setFixedHeight(40)
        self._icon_name = icon_name
        lay.addWidget(self._icon)

        self.title = QLabel(title)
        self.title.setObjectName("EmptyTitle")
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)

        self.body = QLabel(body)
        self.body.setObjectName("EmptyBody")
        self.body.setAlignment(Qt.AlignCenter)
        self.body.setWordWrap(True)
        lay.addWidget(self.body)

        self.button = None
        if action_text:
            self.button = primary_button(action_text, "plus")
            lay.addWidget(self.button, 0, Qt.AlignCenter)

    def apply_palette(self, p: Palette) -> None:
        self._icon.setPixmap(icons.pixmap(self._icon_name, p.text_faint, 34, 1.4))


# --------------------------------------------------------------------------- #
# Badge / pills
# --------------------------------------------------------------------------- #
def badge(text: str, kind: str = "default") -> QLabel:
    lbl = QLabel(text)
    obj = {
        "default": "Badge",
        "success": "BadgeSuccess",
        "danger": "BadgeDanger",
        "warning": "BadgeWarning",
    }.get(kind, "Badge")
    lbl.setObjectName(obj)
    lbl.setAlignment(Qt.AlignCenter)
    return lbl


# --------------------------------------------------------------------------- #
# Data table
# --------------------------------------------------------------------------- #
class DataTable(QTableWidget):
    """Read-only, sortable table with a stable look."""

    sorted_by_user = Signal(str, bool)

    def __init__(self, columns: Sequence[tuple[str, str]], parent: QWidget | None = None):
        super().__init__(parent)
        self._columns = list(columns)
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels([c[0] for c in columns])
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSortingEnabled(False)
        self.verticalHeader().setDefaultSectionSize(38)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setStretchLastSection(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        for i, (_, width) in enumerate(columns):
            if width <= 0:
                self.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                self.setColumnWidth(i, width)

    def set_rows(self, rows: Iterable[dict], numeric_columns: Sequence[int] = ()) -> None:
        """rows: dicts with 'cells' (list of str) and optional 'data' payload."""
        self.setSortingEnabled(False)
        self.setRowCount(0)
        rows = list(rows)
        self.setRowCount(len(rows))
        numeric = set(numeric_columns)
        for r, row in enumerate(rows):
            cells = row["cells"]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                if c in numeric:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                item.setData(Qt.UserRole, row.get("data"))
                self.setItem(r, c, item)


# --------------------------------------------------------------------------- #
# Toast notifications
# --------------------------------------------------------------------------- #
class Toast(QFrame):
    """Small transient message anchored to the bottom-right of its parent."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(14, 10, 14, 10)
        self._lay.setSpacing(10)
        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        self._text = QLabel("")
        self._text.setWordWrap(True)
        self._lay.addWidget(self._icon)
        self._lay.addWidget(self._text)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, kind: str = "success", palette: Palette | None = None, ms: int = 3200) -> None:
        color = {
            "success": "#0E9F6E",
            "error": "#DC2F45",
            "info": "#2563EB",
            "warning": "#B7791F",
        }.get(kind, "#2563EB")
        icon_name = {"success": "check-circle", "error": "alert", "warning": "alert"}.get(kind, "info")
        self._icon.setPixmap(icons.pixmap(icon_name, color, 18))
        self._text.setText(text)
        self._text.setStyleSheet(f"color: {color}; font-weight: 600;")
        self._text.setMaximumWidth(420)
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def _position(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        self.adjustSize()
        x = max(16, parent.width() - self.width() - 24)
        y = max(16, parent.height() - self.height() - 24)
        self.move(x, y)

    def resizeEvent(self, event):  # noqa: D401
        super().resizeEvent(event)
        if self.isVisible():
            self._position()


# --------------------------------------------------------------------------- #
# Sparkline (used on the overview)
# --------------------------------------------------------------------------- #
class Sparkline(QWidget):
    """Minimal line chart drawn with QPainter — no matplotlib dependency."""

    def __init__(self, values: Sequence[float] = (), color: str = "#4F46E5", parent=None):
        super().__init__(parent)
        self._values = list(values)
        self._color = color
        self.setMinimumHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_values(self, values: Sequence[float], color: str | None = None) -> None:
        self._values = list(values)
        if color:
            self._color = color
        self.update()

    def paintEvent(self, event):  # noqa: N802
        if len(self._values) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(2, 6, -2, -6)
        lo, hi = min(self._values), max(self._values)
        span = (hi - lo) or 1.0
        points = []
        n = len(self._values)
        for i, v in enumerate(self._values):
            x = rect.left() + rect.width() * i / (n - 1)
            y = rect.bottom() - rect.height() * (v - lo) / span
            points.append((x, y))

        path = QPainterPath()
        path.moveTo(*points[0])
        for pt in points[1:]:
            path.lineTo(*pt)

        fill = QPainterPath(path)
        fill.lineTo(points[-1][0], rect.bottom())
        fill.lineTo(points[0][0], rect.bottom())
        fill.closeSubpath()

        grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        c = QColor(self._color)
        grad.setColorAt(0, QColor(c.red(), c.green(), c.blue(), 70))
        grad.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
        painter.fillPath(fill, QBrush(grad))

        pen = QPen(QColor(self._color), 2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(QPoint(int(points[-1][0]), int(points[-1][1])), 3, 3)
        painter.end()


# --------------------------------------------------------------------------- #
# Divider + section header
# --------------------------------------------------------------------------- #
def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFixedHeight(1)
    return line


def section_title(text: str, right_widget: QWidget | None = None) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lbl = QLabel(text)
    lbl.setObjectName("SectionTitle")
    lay.addWidget(lbl)
    lay.addStretch(1)
    if right_widget:
        lay.addWidget(right_widget)
    return w


# --------------------------------------------------------------------------- #
# Small date helpers for Qt widgets
# --------------------------------------------------------------------------- #
def qdate(iso: str | None) -> QDate:
    if iso:
        d = QDate.fromString(iso, "yyyy-MM-dd")
        if d.isValid():
            return d
    return QDate.currentDate()


def fmt_number(value: float | None, decimals: int = 1, suffix: str = "") -> str:
    if value is None:
        return "—"
    if decimals == 0:
        return f"{value:,.0f}{suffix}"
    return f"{value:,.{decimals}f}{suffix}"


def fmt_pct(value: float | None, decimals: int = 1) -> str:
    return fmt_number(value, decimals, "%")


def fmt_delta(value: float | None) -> str:
    if value is None:
        return "—"
    sign = "+" if value >= 0 else ""
    return f"{sign}{value:.1f} pts"
