"""Colour palettes and Qt stylesheet generation for light / dark mode."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    bg_alt: str
    surface: str
    surface_alt: str
    border: str
    text: str
    text_muted: str
    text_faint: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_text: str
    success: str
    success_soft: str
    danger: str
    danger_soft: str
    warning: str
    warning_soft: str
    info: str
    sidebar: str
    sidebar_text: str
    sidebar_muted: str
    sidebar_active: str
    grid: str
    chart_bg: str
    shadow: str


LIGHT = Palette(
    name="light",
    bg="#F5F6FA",
    bg_alt="#EEF0F6",
    surface="#FFFFFF",
    surface_alt="#F8F9FC",
    border="#E4E7EF",
    text="#1B2033",
    text_muted="#616A82",
    text_faint="#98A0B3",
    accent="#4F46E5",
    accent_hover="#4338CA",
    accent_soft="#EEF0FF",
    accent_text="#FFFFFF",
    success="#0E9F6E",
    success_soft="#E7F8F1",
    danger="#DC2F45",
    danger_soft="#FDECEF",
    warning="#B7791F",
    warning_soft="#FDF5E6",
    info="#2563EB",
    sidebar="#161C2C",
    sidebar_text="#E9EBF3",
    sidebar_muted="#8D95AC",
    sidebar_active="#262E44",
    grid="#E8EBF2",
    chart_bg="#FFFFFF",
    shadow="rgba(20, 25, 45, 0.06)",
)

DARK = Palette(
    name="dark",
    bg="#11141D",
    bg_alt="#151926",
    surface="#1A1F2E",
    surface_alt="#20263A",
    border="#2A3145",
    text="#E9EBF3",
    text_muted="#9BA4BC",
    text_faint="#6B7590",
    accent="#7C7BF5",
    accent_hover="#918FF8",
    accent_soft="#262A48",
    accent_text="#0F1220",
    success="#34D399",
    success_soft="#16302A",
    danger="#F87171",
    danger_soft="#331E24",
    warning="#FBBF24",
    warning_soft="#332914",
    info="#60A5FA",
    sidebar="#0C0F17",
    sidebar_text="#E4E7F0",
    sidebar_muted="#7C86A0",
    sidebar_active="#1E2434",
    grid="#262D40",
    chart_bg="#1A1F2E",
    shadow="rgba(0, 0, 0, 0.35)",
)


def palette_for(theme: str | None) -> Palette:
    return DARK if (theme or "").lower() == "dark" else LIGHT


def stylesheet(p: Palette) -> str:
    return f"""
* {{
    font-family: "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
    outline: none;
}}
QWidget {{
    color: {p.text};
    font-size: 13px;
}}
QMainWindow, #RootStack, #ContentArea {{
    background: {p.bg};
}}

/* ---------------------------------------------------------------- sidebar */
#Sidebar {{
    background: {p.sidebar};
    border: none;
}}
#BrandTitle {{
    color: {p.sidebar_text};
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.3px;
}}
#BrandSub {{
    color: {p.sidebar_muted};
    font-size: 11px;
    letter-spacing: 1.6px;
    font-weight: 600;
}}
#SidebarFooter {{
    color: {p.sidebar_muted};
    font-size: 11px;
}}
QPushButton#NavButton {{
    background: transparent;
    color: {p.sidebar_muted};
    border: none;
    border-radius: 8px;
    padding: 8px 10px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#NavButton:hover {{
    background: rgba(255, 255, 255, 0.06);
    color: {p.sidebar_text};
}}
QPushButton#NavButton:checked {{
    background: {p.sidebar_active};
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton#NavButton[level="2"] {{
    padding-left: 28px;
    font-size: 12.5px;
}}
QPushButton#NavButton[level="3"] {{
    padding-left: 46px;
    font-size: 12.5px;
}}
QFrame#SidebarDivider {{
    background: rgba(255, 255, 255, 0.07);
    max-height: 1px;
}}
QLabel#SidebarSection {{
    color: {p.sidebar_muted};
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 1.2px;
    padding: 6px 10px 2px 10px;
}}

/* ---------------------------------------------------------------- scroll */
QScrollArea, QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.border};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.text_faint};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none; border: none; height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent; height: 10px; margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p.border}; border-radius: 4px; min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none; border: none; width: 0px;
}}

/* ---------------------------------------------------------------- text */
QLabel#PageTitle {{
    font-size: 24px;
    font-weight: 700;
    color: {p.text};
}}
QLabel#PageSubtitle {{
    font-size: 13px;
    color: {p.text_muted};
}}
QLabel#SectionTitle {{
    font-size: 15px;
    font-weight: 650;
    color: {p.text};
}}
QLabel#Muted {{
    color: {p.text_muted};
}}
QLabel#Faint {{
    color: {p.text_faint};
    font-size: 12px;
}}
QLabel#Breadcrumb {{
    color: {p.text_faint};
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.6px;
}}

/* ---------------------------------------------------------------- cards */
QFrame#Card {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 14px;
}}
QFrame#StatCard {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 14px;
}}
QLabel#StatValue {{
    font-size: 24px;
    font-weight: 700;
    color: {p.text};
}}
QLabel#StatLabel {{
    font-size: 11.5px;
    color: {p.text_muted};
    font-weight: 600;
    letter-spacing: 0.4px;
}}
QLabel#StatHint {{
    font-size: 11.5px;
    color: {p.text_faint};
}}
QLabel#Badge {{
    background: {p.accent_soft};
    color: {p.accent};
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#BadgeSuccess {{
    background: {p.success_soft};
    color: {p.success};
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#BadgeDanger {{
    background: {p.danger_soft};
    color: {p.danger};
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#BadgeWarning {{
    background: {p.warning_soft};
    color: {p.warning};
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}}

/* ---------------------------------------------------------------- buttons */
QPushButton {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: {p.surface_alt};
    border-color: {p.text_faint};
}}
QPushButton:pressed {{
    background: {p.bg_alt};
}}
QPushButton:disabled {{
    color: {p.text_faint};
    border-color: {p.border};
    background: {p.surface_alt};
}}
QPushButton#Primary {{
    background: {p.accent};
    color: {p.accent_text};
    border: 1px solid {p.accent};
    font-weight: 600;
    padding: 8px 18px;
}}
QPushButton#Primary:hover {{
    background: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton#Danger {{
    background: transparent;
    color: {p.danger};
    border: 1px solid {p.danger};
}}
QPushButton#Danger:hover {{
    background: {p.danger_soft};
}}
QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {p.text_muted};
    padding: 6px 8px;
}}
QPushButton#Ghost:hover {{
    background: {p.surface_alt};
    color: {p.text};
}}
QPushButton#IconButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px;
}}
QPushButton#IconButton:hover {{
    background: {p.surface_alt};
}}
QPushButton#Chip {{
    background: transparent;
    border: 1px solid {p.border};
    border-radius: 14px;
    padding: 4px 12px;
    color: {p.text_muted};
    font-size: 12px;
}}
QPushButton#Chip:checked {{
    background: {p.accent_soft};
    border-color: {p.accent};
    color: {p.accent};
    font-weight: 600;
}}

/* ---------------------------------------------------------------- inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox,
QDateEdit, QTimeEdit {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 7px 10px;
    selection-background-color: {p.accent};
    selection-color: {p.accent_text};
    min-height: 20px;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover,
QDateEdit:hover, QPlainTextEdit:hover {{
    border-color: {p.text_faint};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QDateEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {p.accent};
}}
QLineEdit:read-only, QLineEdit[readOnly="true"] {{
    background: {p.bg_alt};
    color: {p.text_muted};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background: {p.bg_alt};
    color: {p.text_faint};
}}
QLineEdit[invalid="true"], QDoubleSpinBox[invalid="true"], QSpinBox[invalid="true"] {{
    border: 1px solid {p.danger};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
    outline: none;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{
    width: 16px; border: none; background: transparent;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{
    width: 16px; border: none; background: transparent;
}}
QCheckBox {{
    spacing: 8px;
    color: {p.text};
}}
QCheckBox::indicator {{
    width: 17px; height: 17px;
    border: 1px solid {p.border};
    border-radius: 5px;
    background: {p.surface};
}}
QCheckBox::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
}}

/* ---------------------------------------------------------------- tables */
QTableWidget {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 12px;
    gridline-color: transparent;
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
    alternate-background-color: {p.surface_alt};
}}
QTableWidget::item {{
    padding: 8px 10px;
    border-bottom: 1px solid {p.border};
}}
QTableWidget::item:selected {{
    background: {p.accent_soft};
    color: {p.text};
}}
QHeaderView::section {{
    background: {p.surface_alt};
    color: {p.text_muted};
    border: none;
    border-bottom: 1px solid {p.border};
    padding: 9px 10px;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.3px;
}}
QHeaderView::section:first {{
    border-top-left-radius: 12px;
}}
QHeaderView::section:last {{
    border-top-right-radius: 12px;
}}
QTableCornerButton::section {{
    background: {p.surface_alt};
    border: none;
}}

/* ---------------------------------------------------------------- misc */
QFrame#Divider {{
    background: {p.border};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QTabWidget::pane {{
    border: none;
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {p.text_muted};
    padding: 8px 14px;
    margin-right: 4px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    background: {p.accent_soft};
    color: {p.accent};
}}
QTabBar::tab:hover:!selected {{
    color: {p.text};
}}
QToolTip {{
    background: {p.text};
    color: {p.surface};
    border: none;
    border-radius: 6px;
    padding: 6px 8px;
}}
QMenu {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 26px 7px 12px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {p.accent_soft};
    color: {p.text};
}}
QMenu::separator {{
    height: 1px;
    background: {p.border};
    margin: 5px 8px;
}}
QDialog {{
    background: {p.bg};
}}
QDialogButtonBox QPushButton {{
    min-width: 88px;
}}
QStatusBar {{
    background: {p.surface};
    color: {p.text_muted};
    border-top: 1px solid {p.border};
}}
QFrame#Toast {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 10px;
}}
QFrame#EmptyState {{
    background: {p.surface};
    border: 1px dashed {p.border};
    border-radius: 14px;
}}
QLabel#EmptyTitle {{
    font-size: 15px;
    font-weight: 650;
    color: {p.text};
}}
QLabel#EmptyBody {{
    font-size: 12.5px;
    color: {p.text_muted};
}}
QCalendarWidget QWidget {{
    alternate-background-color: {p.surface_alt};
}}
QCalendarWidget QAbstractItemView:enabled {{
    background: {p.surface};
    color: {p.text};
    selection-background-color: {p.accent};
    selection-color: {p.accent_text};
}}
QCalendarWidget QToolButton {{
    color: {p.text};
    background: transparent;
    border: none;
    padding: 4px 8px;
}}
QCalendarWidget QMenu {{
    background: {p.surface};
}}
"""
