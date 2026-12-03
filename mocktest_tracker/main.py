"""Application entry point.

Run with:  python -m mocktest_tracker      (module form)
or:        python run.py                   (script form)
"""

from __future__ import annotations

import os
import sys
import traceback


def _enable_high_dpi() -> None:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    if sys.platform.startswith("win"):
        # Crisp text on Windows scaling factors >100%
        os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")


def main() -> int:
    _enable_high_dpi()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import config
    from .database import Database
    from .ui.app_state import AppState
    from .ui.main_window import MainWindow

    QApplication.setAttribute(Qt.AA_DontUseNativeMenuBar, False)
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_ID)
    app.setOrganizationName(config.ORG_NAME)
    app.setApplicationDisplayName(config.APP_NAME)
    app.setApplicationVersion(config.APP_VERSION)

    icon_file = config.icon_path()
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))

    try:
        db = Database()
    except Exception as exc:  # pragma: no cover - startup guard
        QMessageBox.critical(
            None,
            f"{config.APP_NAME} could not start",
            f"The database could not be opened.\n\n{exc}\n\n"
            f"Location: {config.database_path()}",
        )
        return 1

    theme = db.get_setting("theme", "light") or "light"
    state = AppState(db=db, theme=theme)

    window = MainWindow(state)
    window.show()
    exit_code = app.exec()
    db.close()
    return 0 if exit_code is None else exit_code


if __name__ == "__main__":
    raise SystemExit(main())
