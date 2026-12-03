"""Render app screens to PNG for visual verification (dev tool)."""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from mocktest_tracker.database import Database
from mocktest_tracker.ui.app_state import AppState
from mocktest_tracker.ui.main_window import MainWindow
from mocktest_tracker.ui.theme import stylesheet


def seed(db: Database) -> None:
    today = date.today()
    jee_main = db.category_by_key("jee_main")
    vinay_p = db.category_by_key("vinay_physics")
    vinay_m = db.category_by_key("vinay_maths")
    allen = db.category_by_key("allen")
    isi = db.category_by_key("isi")

    data = [
        (jee_main.id, None, "JEE Main 2026 Mock 1", 45, 300, 152, 75, 46, 18, None),
        (jee_main.id, None, "JEE Main 2026 Mock 2", 32, 300, 171, 75, 52, 15, None),
        (jee_main.id, None, "JEE Main 2026 Mock 3", 18, 300, 188, 75, 58, 11, None),
        (vinay_p.id, "Physics", "Vinay Uppal Physics #1", 60, 100, 61, 25, 16, 5, "Time pressure in mechanics"),
        (vinay_p.id, "Physics", "Vinay Uppal Physics #2", 47, 100, 72, 25, 19, 3, None),
        (vinay_p.id, "Physics", "Vinay Uppal Physics #3", 33, 100, 81, 25, 22, 2, "Optics still weak"),
        (vinay_m.id, "Mathematics", "Vinay Uppal Maths #1", 49, 100, 58, 25, 15, 7, None),
        (vinay_m.id, "Mathematics", "Vinay Uppal Maths #2", 40, 100, 66, 25, 17, 5, None),
        (vinay_m.id, "Mathematics", "Vinay Uppal Maths #3", 26, 100, 78, 25, 20, 3, None),
        (allen.id, None, "Allen Advanced Full Mock 1", 66, 180, 108, 54, 30, 14, None),
        (allen.id, None, "Allen Advanced Full Mock 2", 52, 180, 121, 54, 34, 11, None),
        (allen.id, None, "Allen Advanced Full Mock 3", 38, 180, 133, 54, 38, 9, None),
        (isi.id, None, "ISI BMath Mock 1", 75, 100, 41, 20, 9, 7, None),
        (isi.id, None, "ISI BMath Mock 2", 60, 100, 55, 20, 12, 5, None),
        (isi.id, None, "ISI BMath Mock 3", 45, 100, 63, 20, 14, 4, None),
    ]
    for cat_id, subject, name, days_ago, total, obtained, tq, correct, incorrect, remarks in data:
        db.add_test(
            {
                "category_id": cat_id,
                "subject": subject,
                "test_name": name,
                "test_date": (today - timedelta(days=days_ago)).isoformat(),
                "total_marks": total,
                "obtained_marks": obtained,
                "total_questions": tq,
                "correct": correct,
                "incorrect": incorrect,
                "time_taken_min": 180,
                "remarks": remarks,
            }
        )


def capture(win: MainWindow, name: str) -> None:
    QApplication.processEvents()
    for _ in range(3):
        QApplication.processEvents()
    pix = win.grab()
    out = os.path.join(os.environ.get("SHOT_DIR", "/tmp/shots"), f"{name}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    pix.save(out)
    print("saved", out, pix.width(), "x", pix.height())


def main() -> None:
    db = Database(os.environ.get("SHOT_DB", "/tmp/shots/demo.db"))
    if db.test_count() == 0:
        seed(db)
    app = QApplication(sys.argv)
    app.setStyleSheet(stylesheet(AppState(db=db, theme="light").palette))
    state = AppState(db=db, theme=os.environ.get("SHOT_THEME", "light"))
    win = MainWindow(state)
    win.resize(1440, 900)
    win.show()

    shots = [
        ("dashboard", "dashboard"),
        ("cat:" + str(db.category_by_key("jee_main").id), "jee_main"),
        ("cat:" + str(db.category_by_key("vinay").id), "vinay"),
        ("cat:" + str(db.category_by_key("vinay_physics").id), "physics"),
        ("settings", "settings"),
    ]
    idx = {"i": 0}

    def step() -> None:
        if idx["i"] >= len(shots):
            win.close()
            db.close()
            QApplication.quit()
            return
        key, name = shots[idx["i"]]
        win.navigate(key)
        QTimer.singleShot(700, lambda: finish(name))

    def finish(name: str) -> None:
        capture(win, name)
        idx["i"] += 1
        QTimer.singleShot(150, step)

    QTimer.singleShot(900, step)
    app.exec()


if __name__ == "__main__":
    main()
