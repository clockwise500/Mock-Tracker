"""Main application window: sidebar navigation + stacked content pages."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..database import Category
from . import icons
from .app_state import AppState
from .dialogs import NewCategoryDialog, TestDialog
from .pages import CategoryPage, DashboardPage, SettingsPage
from .theme import Palette, stylesheet
from .widgets import Toast, divider, icon_button, primary_button

SIDEBAR_WIDTH = 246


class Sidebar(QWidget):
    """Vertical navigation built from the live category tree."""

    def __init__(self, state: AppState, main: "MainWindow"):
        super().__init__()
        self.state = state
        self.main = main
        self.setObjectName("Sidebar")
        # QWidget subclasses ignore background stylesheet rules unless this is set
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setFixedWidth(SIDEBAR_WIDTH)
        self._buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 14, 12, 10)
        root.setSpacing(6)

        # -------------------------------------------------------------- brand
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.pixmap("target", "#FFFFFF", 22))
        brand.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        t1 = QLabel("MockTest Tracker")
        t1.setObjectName("BrandTitle")
        t2 = QLabel("PREPARATION LOG")
        t2.setObjectName("BrandSub")
        titles.addWidget(t1)
        titles.addWidget(t2)
        brand.addLayout(titles)
        brand.addStretch(1)
        root.addLayout(brand)
        root.addSpacing(8)

        # --------------------------------------------------------------- nav
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_host = QWidget()
        self.nav = QVBoxLayout(nav_host)
        self.nav.setContentsMargins(0, 0, 0, 0)
        self.nav.setSpacing(2)
        scroll.setWidget(nav_host)
        root.addWidget(scroll, 1)

        # ------------------------------------------------------------- footer
        root.addWidget(divider())
        self.add_button = QPushButton("  Add a test")
        self.add_button.setObjectName("Primary")
        self.add_button.setCursor(Qt.PointingHandCursor)
        self.add_button.setIcon(icons.icon("plus", "#FFFFFF", 16))
        self.add_button.setIconSize(QSize(16, 16))
        self.add_button.clicked.connect(self.main.quick_add)
        root.addWidget(self.add_button)
        self.add_button.setVisible(False)

        foot = QHBoxLayout()
        foot.setSpacing(4)
        self.theme_btn = QPushButton("  Theme")
        self.theme_btn.setObjectName("NavButton")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.clicked.connect(self.main.toggle_theme)
        foot.addWidget(self.theme_btn, 1)
        root.addLayout(foot)

    # ------------------------------------------------------------------ build
    def rebuild(self) -> None:
        # clear
        while self.nav.count():
            item = self.nav.takeAt(0)
            w = item.widget()
            if w:
                self._group.removeButton(w)
                w.deleteLater()
        self._buttons.clear()
        p = self.state.palette

        self._add_nav("dashboard", "Overview", "dashboard", level=0)
        for root_cat in self.state.db.category_tree():
            if root_cat.archived:
                continue
            self._add_nav(f"cat:{root_cat.id}", root_cat.name, self._root_icon(root_cat), 0)
            for child in root_cat.children:
                if child.archived:
                    continue
                if child.children:
                    self._add_nav(f"cat:{child.id}", child.name, "folder", 1)
                    for leaf in child.children:
                        self._add_nav(f"cat:{leaf.id}", leaf.name, "file", 2)
                else:
                    self._add_nav(f"cat:{child.id}", child.name, "file", 1)
            if root_cat.key == "jee_advanced":
                self._add_new_category()
        self._add_nav("settings", "Settings", "settings", 0)
        self.nav.addStretch(1)
        self._refresh_icons(p)

    def _root_icon(self, cat: Category) -> str:
        return {
            "jee_main": "file",
            "jee_advanced": "atom",
            "isi": "book",
        }.get(cat.key, "folder")

    def _add_nav(self, key: str, text: str, icon_name: str, level: int) -> None:
        btn = QPushButton(f"  {text}")
        btn.setObjectName("NavButton")
        btn.setCheckable(True)
        btn.setProperty("level", str(level))
        btn.setProperty("iconName", icon_name)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setChecked(False)
        btn.clicked.connect(lambda _=False, k=key: self.main.navigate(k))
        self._group.addButton(btn)
        self.nav.addWidget(btn)
        self._buttons[key] = btn

    def _add_new_category(self) -> None:
        btn = QPushButton("  New category…")
        btn.setObjectName("NavButton")
        btn.setProperty("level", "1")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self.main.new_category)
        self.nav.addWidget(btn)

    def _refresh_icons(self, p: Palette) -> None:
        muted = p.sidebar_muted
        for key, btn in self._buttons.items():
            name = btn.property("iconName") or "file"
            btn.setIcon(icons.icon(name, muted, 17))
            btn.setIconSize(QSize(17, 17))
        self.add_button.setIcon(icons.icon("plus", "#FFFFFF", 16))
        self.theme_btn.setIcon(
            icons.icon("moon" if p.name == "light" else "sun", muted, 16)
        )
        self.theme_btn.setIconSize(QSize(16, 16))
        self.theme_btn.setText("  Dark mode" if p.name == "light" else "  Light mode")

    def select(self, key: str) -> None:
        btn = self._buttons.get(key)
        if btn:
            btn.setChecked(True)
        self.add_button.setVisible(key not in ("dashboard", "settings"))


class MainWindow(QMainWindow):
    def __init__(self, state: AppState):
        super().__init__()
        self.state = state
        self._pages: dict[str, QWidget] = {}
        self._current_key = "dashboard"
        self.setWindowTitle(f"{config.APP_NAME} — {config.APP_VERSION}")
        icon_file = config.icon_path()
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.resize(1320, 860)
        self.setMinimumSize(1040, 660)

        central = QWidget()
        central.setObjectName("RootStack")
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(central)

        self.sidebar = Sidebar(state, self)
        layout.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("ContentArea")
        layout.addWidget(self.stack, 1)

        self.status = QStatusBar()
        self.status.setSizeGripEnabled(False)
        self.setStatusBar(self.status)
        self.status_label = QLabel("")
        self.status.addPermanentWidget(self.status_label)

        self.toast = Toast(central)

        # signals
        self.state.signals.theme_changed.connect(self.apply_theme)
        self.state.signals.data_changed.connect(self.refresh_sidebar_counts)
        self.state.signals.category_changed.connect(self._rebuild_sidebar)
        self.state.signals.toast.connect(self._show_toast)
        self.state.signals.navigate.connect(lambda cid: self.navigate(f"cat:{cid}"))

        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.quick_add)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.navigate("dashboard"))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.navigate("settings"))
        QShortcut(QKeySequence("Ctrl+D"), self, activated=self.toggle_theme)

        self.apply_theme(self.state.theme)
        self._rebuild_sidebar()
        self.navigate("dashboard")
        self._restore_geometry()

    # ---------------------------------------------------------------- theme
    def apply_theme(self, theme: str) -> None:
        p = self.state.palette
        self.setStyleSheet(stylesheet(p))
        icons.clear_cache()
        self.sidebar._refresh_icons(p)
        # rebuild sidebar so icons paint in the new colours
        self._rebuild_sidebar(keep=True)
        for page in self._pages.values():
            if hasattr(page, "set_palette"):
                page.set_palette(p)
        self.toast.show_message(f"{theme.capitalize()} mode enabled", "info", p, 1600)

    # ------------------------------------------------------------- navigation
    def _rebuild_sidebar(self, keep: bool = False) -> None:
        key = self._current_key
        self.sidebar.rebuild()
        self.sidebar.select(key)
        self._prune_missing_pages()

    def _prune_missing_pages(self) -> None:
        valid = set(self.sidebar._buttons)
        for key in list(self._pages):
            if key.startswith("cat:"):
                cid = int(key.split(":")[1])
                if self.state.db.category(cid) is None:
                    page = self._pages.pop(key)
                    self.stack.removeWidget(page)
                    page.deleteLater()
        if self._current_key not in valid and self._current_key.startswith("cat:"):
            self.navigate("dashboard")

    def refresh_sidebar_counts(self) -> None:
        # counts live inside pages; refresh the visible one lazily
        page = self._pages.get(self._current_key)
        if hasattr(page, "refresh"):
            page.refresh()

    def _page_for(self, key: str) -> QWidget:
        if key in self._pages:
            return self._pages[key]
        if key == "dashboard":
            page = DashboardPage(self.state)
        elif key == "settings":
            page = SettingsPage(self.state)
        elif key.startswith("cat:"):
            cid = int(key.split(":")[1])
            page = CategoryPage(self.state, cid)
        else:
            page = DashboardPage(self.state)
        self._pages[key] = page
        self.stack.addWidget(page)
        return page

    def navigate(self, key: str) -> None:
        if isinstance(key, int):
            key = f"cat:{key}"
        page = self._page_for(key)
        self.stack.setCurrentWidget(page)
        self._current_key = key
        self.sidebar.select(key)
        if hasattr(page, "refresh"):
            page.refresh()
        self._update_status()
        p = self.state.palette
        icons_ = self.sidebar._buttons.get(key)
        if icons_:
            icons_.setIcon(icons.icon(icons_.property("iconName") or "file", "#FFFFFF", 17))

    def _update_status(self) -> None:
        db = self.state.db
        total = db.test_count()
        self.status_label.setText(f"{total} tests · database: {db.path}")

    # ---------------------------------------------------------------- actions
    def quick_add(self) -> None:
        default_id = None
        if self._current_key.startswith("cat:"):
            default_id = int(self._current_key.split(":")[1])
        dlg = TestDialog(self.state.db, self.state.palette, default_category_id=default_id, parent=self)
        if dlg.exec() and dlg.saved:
            self.state.notify("Test added")
            self.state.notify_data_changed()

    def new_category(self) -> None:
        dlg = NewCategoryDialog(self.state.db, self.state.palette, parent=self)
        if dlg.exec() and dlg.created:
            self.state.notify(f"Category “{dlg.created.name}” created")
            self.state.signals.category_changed.emit()
            self.navigate(f"cat:{dlg.created.id}")

    def toggle_theme(self) -> None:
        self.state.toggle_theme()

    def _show_toast(self, message: str, kind: str) -> None:
        self.toast.show_message(message, kind, self.state.palette)
        self._update_status()

    # ------------------------------------------------------------- geometry
    def _restore_geometry(self) -> None:
        geo = self.state.db.get_setting("window_geometry")
        if geo:
            try:
                w, h = (int(x) for x in geo.split("x"))
                if w >= 1040 and h >= 660:
                    self.resize(w, h)
            except Exception:
                pass

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self.state.db.set_setting(
                "window_geometry", f"{self.width()}x{self.height()}"
            )
        except Exception:
            pass
        super().closeEvent(event)
