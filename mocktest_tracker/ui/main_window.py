"""Main application window: sidebar navigation + stacked content pages."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..database import Category, ValidationError
from . import icons
from .app_state import AppState
from .dialogs import CategoryDialog, EditSubjectsDialog, TestDialog
from .pages import CategoryPage, DashboardPage, SettingsPage, SubjectPage, SubjectsOverviewPage
from .theme import stylesheet
from .widgets import Toast, divider

SIDEBAR_WIDTH = 252


class NavItem(QPushButton):
    """Sidebar entry that can host a context menu."""

    def __init__(self, text: str, *, level: int = 0):
        super().__init__(f"  {text}")
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setProperty("level", str(level))
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)


class Sidebar(QWidget):
    def __init__(self, state: AppState, main: "MainWindow"):
        super().__init__()
        self.state = state
        self.main = main
        self.setObjectName("Sidebar")
        # QWidget subclasses ignore background rules from a stylesheet without this
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setFixedWidth(SIDEBAR_WIDTH)
        self._buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 14, 12, 10)
        root.setSpacing(6)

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

        root.addWidget(divider())
        self.add_button = QPushButton("  Log a test")
        self.add_button.setObjectName("Primary")
        self.add_button.setCursor(Qt.PointingHandCursor)
        self.add_button.clicked.connect(self.main.quick_add)
        root.addWidget(self.add_button)

        self.theme_btn = QPushButton("  Theme")
        self.theme_btn.setObjectName("NavButton")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.clicked.connect(self.main.toggle_theme)
        root.addWidget(self.theme_btn)

    # ------------------------------------------------------------------ build
    def rebuild(self) -> None:
        while self.nav.count():
            item = self.nav.takeAt(0)
            w = item.widget()
            if w:
                if isinstance(w, QPushButton):
                    self._group.removeButton(w)
                w.hide()
                w.deleteLater()
        self._buttons.clear()

        self._add_nav("dashboard", "Overview", "dashboard", 0, icon="dashboard")

        self._section("MY CATEGORIES")
        for principal in self.state.db.principals():
            key = f"cat:{principal.id}"
            self._add_nav(key, principal.name, "atom", 0, icon="layers", category=principal)
            for child in self.state.db.children(principal.id):
                self._add_nav(
                    f"cat:{child.id}", child.name, "file", 1, icon="file", category=child
                )
            self._add_new_sub(principal)
        self._add_new_principal()

        self._section("SUBJECTS")
        self._add_nav("subjects", "All subjects", "grid", 0, icon="grid")
        for subject in self.state.db.subjects():
            self._add_nav(
                f"subject:{subject.id}", subject.name, "book", 1,
                icon="book", color=subject.color,
            )

        self._section("")
        self._add_nav("settings", "Settings", "settings", 0, icon="settings")
        self.nav.addStretch(1)
        self._refresh_icons(self.state.palette)

    def _section(self, title: str) -> None:
        if title:
            lbl = QLabel(title)
            lbl.setObjectName("SidebarSection")
            self.nav.addWidget(lbl)
        else:
            self.nav.addSpacing(4)

    def _add_nav(self, key: str, text: str, fallback_icon: str, level: int,
                 *, icon: str | None = None, category: Category | None = None,
                 color: str | None = None) -> NavItem:
        btn = NavItem(text, level=level)
        btn.setProperty("iconName", icon or fallback_icon)
        btn.setProperty("dotColor", color or "")
        btn.clicked.connect(lambda _=False, k=key: self.main.navigate(k))
        if category is not None:
            btn.setContextMenuHandler = None
            btn.customContextMenuRequested.connect(
                lambda pos, c=category, b=btn: self._category_menu(c, b, pos)
            )
        self._group.addButton(btn)
        self.nav.addWidget(btn)
        self._buttons[key] = btn
        return btn

    def _add_new_sub(self, principal: Category) -> None:
        btn = QPushButton("  + Add subcategory")
        btn.setObjectName("NavButton")
        btn.setProperty("level", "1")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            f"color: {self.state.palette.sidebar_muted}; font-size: 11.5px; text-align: left;"
        )
        btn.clicked.connect(lambda _=False, p=principal: self.main.new_subcategory(p.id))
        self.nav.addWidget(btn)

    def _add_new_principal(self) -> None:
        btn = QPushButton("  + New principal category")
        btn.setObjectName("NavButton")
        btn.setProperty("level", "0")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            f"color: {self.state.palette.sidebar_muted}; font-size: 11.5px; text-align: left;"
        )
        btn.clicked.connect(self.main.new_principal)
        self.nav.addWidget(btn)

    # ----------------------------------------------------------------- menus
    def _category_menu(self, category: Category, btn: QPushButton, pos: QPoint) -> None:
        p = self.state.palette
        menu = QMenu(self)
        if category.is_principal:
            menu.addAction(
                icons.icon("plus", p.text_muted, 16), "Add subcategory…",
                lambda: self.main.new_subcategory(category.id),
            )
            menu.addSeparator()
        else:
            menu.addAction(
                icons.icon("list", p.text_muted, 16), "Choose subjects logged…",
                lambda: self.main.edit_subjects(category.id),
            )
            menu.addAction(
                icons.icon("plus", p.text_muted, 16), "Log a test here…",
                lambda: self.main.quick_add_for(category.id),
            )
            menu.addSeparator()
        menu.addAction(
            icons.icon("edit", p.text_muted, 16), "Rename…",
            lambda: self.main.rename_category(category.id),
        )
        menu.addAction(
            icons.icon("trash", p.danger, 16),
            "Delete category…" if category.is_principal else "Delete subcategory…",
            lambda: self.main.delete_category(category.id),
        )
        menu.exec(btn.mapToGlobal(pos))

    # ----------------------------------------------------------------- icons
    def _refresh_icons(self, p) -> None:
        for key, btn in self._buttons.items():
            name = btn.property("iconName") or "file"
            dot = btn.property("dotColor")
            color = p.sidebar_muted
            btn.setIcon(icons.icon(name, color, 17))
            btn.setIconSize(QSize(17, 17))
        self.add_button.setIcon(icons.icon("plus", "#FFFFFF", 16))
        self.add_button.setIconSize(QSize(16, 16))
        self.theme_btn.setIcon(
            icons.icon("moon" if p.name == "light" else "sun", p.sidebar_muted, 16)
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
        if config.icon_path().exists():
            self.setWindowIcon(QIcon(str(config.icon_path())))
        self.resize(1360, 880)
        self.setMinimumSize(1060, 680)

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
        self.setStatusBar(self.status)
        self.status_label = QLabel("")
        self.status.addPermanentWidget(self.status_label)

        self.toast = Toast(central)

        self.state.signals.theme_changed.connect(self.apply_theme)
        self.state.signals.data_changed.connect(self._on_data_changed)
        self.state.signals.category_changed.connect(lambda: self._rebuild_sidebar())
        self.state.signals.toast.connect(self._show_toast)

        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.quick_add)
        QShortcut(QKeySequence("Ctrl+D"), self, activated=self.toggle_theme)

        self.apply_theme(self.state.theme, notify=False)
        self._rebuild_sidebar()
        self.navigate("dashboard")
        self._restore_geometry()

    # ---------------------------------------------------------------- theme
    def apply_theme(self, theme: str, notify: bool = True) -> None:
        p = self.state.palette
        self.setStyleSheet(stylesheet(p))
        icons.clear_cache()
        self._rebuild_sidebar()
        for page in self._pages.values():
            if hasattr(page, "set_palette"):
                page.set_palette(p)
        if notify:
            self.toast.show_message(f"{theme.capitalize()} mode enabled", "info", p, 1500)

    # ------------------------------------------------------------ navigation
    def _rebuild_sidebar(self) -> None:
        key = self._current_key
        self.sidebar.rebuild()
        self._prune_missing_pages()
        if key.startswith("cat:") and key not in self._pages:
            self.navigate("dashboard")
        else:
            self.sidebar.select(key)

    def _prune_missing_pages(self) -> None:
        for key in list(self._pages):
            if key.startswith("cat:"):
                if self.state.db.category(int(key.split(":")[1])) is None:
                    page = self._pages.pop(key)
                    self.stack.removeWidget(page)
                    page.deleteLater()
            elif key.startswith("subject:"):
                if self.state.db.subject(int(key.split(":")[1])) is None:
                    page = self._pages.pop(key)
                    self.stack.removeWidget(page)
                    page.deleteLater()

    def _on_data_changed(self) -> None:
        page = self._pages.get(self._current_key)
        if hasattr(page, "refresh"):
            page.refresh()
        self._update_status()

    def _page_for(self, key: str) -> QWidget:
        if key in self._pages:
            return self._pages[key]
        if key == "dashboard":
            page = DashboardPage(self.state)
        elif key == "settings":
            page = SettingsPage(self.state)
        elif key == "subjects":
            page = SubjectsOverviewPage(self.state)
        elif key.startswith("subject:"):
            page = SubjectPage(self.state, int(key.split(":")[1]))
        elif key.startswith("cat:"):
            page = CategoryPage(self.state, int(key.split(":")[1]))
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

    def _update_status(self) -> None:
        db = self.state.db
        self.status_label.setText(f"{db.test_count()} tests · {db.path}")

    # --------------------------------------------------------------- actions
    def quick_add(self) -> None:
        default_id = None
        if self._current_key.startswith("cat:"):
            cid = int(self._current_key.split(":")[1])
            cat = self.state.db.category(cid)
            if cat and cat.accepts_tests:
                default_id = cid
        self._open_test_dialog(default_id)

    def quick_add_for(self, category_id: int) -> None:
        self._open_test_dialog(category_id)

    def _open_test_dialog(self, category_id: int | None) -> None:
        dlg = TestDialog(
            self.state.db, self.state.palette,
            default_category_id=category_id, parent=self,
        )
        if dlg.exec() and dlg.saved:
            self.state.notify("Test saved")
            self.state.notify_data_changed()

    def new_principal(self) -> None:
        dlg = CategoryDialog(self.state.db, self.state.palette, parent=self)
        if dlg.exec() and dlg.created:
            self.state.notify(f"Category “{dlg.created.name}” created")
            self.state.notify_navigation_changed()
            self.navigate(f"cat:{dlg.created.id}")

    def new_subcategory(self, principal_id: int) -> None:
        parent = self.state.db.category(principal_id)
        if parent is None:
            return
        dlg = CategoryDialog(
            self.state.db, self.state.palette, parent_category=parent, parent=self
        )
        if dlg.exec() and dlg.created:
            self.state.notify(f"Subcategory “{dlg.created.name}” created")
            self.state.notify_navigation_changed()
            self.navigate(f"cat:{dlg.created.id}")

    def edit_subjects(self, category_id: int) -> None:
        cat = self.state.db.category(category_id)
        if cat is None:
            return
        dlg = EditSubjectsDialog(self.state.db, self.state.palette, cat, self)
        if dlg.exec() and dlg.saved:
            self.state.notify("Subjects updated")
            self.state.notify_navigation_changed()

    def rename_category(self, category_id: int) -> None:
        from PySide6.QtWidgets import QInputDialog

        cat = self.state.db.category(category_id)
        if cat is None:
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
        if cat is None:
            return
        summary = self.state.db.category_deletion_summary(category_id)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Delete principal category" if cat.is_principal else "Delete subcategory")
        box.setText(f"Delete “{cat.name}”?")
        detail = []
        if summary["subcategories"]:
            detail.append(
                f"{summary['subcategories']} subcategor"
                f"{'y' if summary['subcategories'] == 1 else 'ies'} inside it"
            )
        if summary["tests"]:
            detail.append(f"{summary['tests']} logged test{'s' if summary['tests'] != 1 else ''}")
        if detail:
            box.setInformativeText(
                "This also deletes " + " and ".join(detail) + ". This cannot be undone — "
                "consider backing up first."
            )
        else:
            box.setInformativeText("It holds no tests. This cannot be undone.")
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
                if w >= 1060 and h >= 680:
                    self.resize(w, h)
            except Exception:
                pass

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self.state.db.set_setting("window_geometry", f"{self.width()}x{self.height()}")
        except Exception:
            pass
        super().closeEvent(event)
