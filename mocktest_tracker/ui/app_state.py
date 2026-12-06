"""Shared application state: database handle, theme, and a tiny signal bus."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QObject, Signal

from ..database import Database
from .theme import Palette, palette_for


class Signals(QObject):
    """Central pub/sub so every page refreshes when data changes."""

    data_changed = Signal()
    theme_changed = Signal(str)
    category_changed = Signal()
    navigate = Signal(int)  # category id to open
    toast = Signal(str, str)  # message, kind


@dataclass
class AppState:
    db: Database
    signals: Signals = field(default_factory=Signals)
    theme: str = "light"

    @property
    def palette(self) -> Palette:
        return palette_for(self.theme)

    def toggle_theme(self) -> str:
        self.theme = "dark" if self.theme == "light" else "light"
        self.db.set_setting("theme", self.theme)
        self.signals.theme_changed.emit(self.theme)
        return self.theme

    def notify_data_changed(self) -> None:
        self.signals.data_changed.emit()

    def notify_navigation_changed(self) -> None:
        self.signals.category_changed.emit()
        self.notify_data_changed()

    def notify(self, message: str, kind: str = "success") -> None:
        self.signals.toast.emit(message, kind)
