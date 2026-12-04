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
    subs = {s.name: s for s in db.subjects()}
    main_allen = db.category_by_key("main_allen").id
    adv_allen = db.category_by_key("adv_allen").id
    adv_vu = db.category_by_key("adv_vu").id
    isi_rsm = db.category_by_key("isi_rsm").id

    def rows(pairs):
        out = []
        for name, total, obtained, tq, correct, incorrect in pairs:
            out.append(
                {
                    "subject_id": subs[name].id,
                    "subject_name": name,
                    "total_marks": total,
                    "obtained_marks": obtained,
                    "total_questions": tq,
                    "correct": correct,
                    "incorrect": incorrect,
                }
            )
        return out

    data = [
        # (category, name, days_ago, total, obtained, tq, correct, incorrect, subjects)
        (main_allen, "JEE Main Allen Mock 1", 130, 300, 152, 75, 46, 18,
         rows([("Maths", 100, 54, 25, 17, 6), ("Physics", 100, 41, 25, 12, 8),
               ("Chemistry", 100, 57, 25, 17, 4)])),
        (main_allen, "JEE Main Allen Mock 2", 112, 300, 171, 75, 52, 15,
         rows([("Maths", 100, 62, 25, 19, 4), ("Physics", 100, 48, 25, 14, 7),
               ("Chemistry", 100, 61, 25, 19, 4)])),
        (main_allen, "JEE Main Allen Mock 3", 96, 300, 188, 75, 58, 11,
         rows([("Maths", 100, 71, 25, 21, 3), ("Physics", 100, 55, 25, 16, 5),
               ("Chemistry", 100, 62, 25, 21, 3)])),
        (adv_allen, "Allen Advanced Full Mock 1", 84, 180, 108, 54, 30, 14,
         rows([("Maths", 60, 41, 18, 12, 4), ("Physics", 60, 33, 18, 9, 5),
               ("Chemistry", 60, 34, 18, 9, 5)])),
        (adv_allen, "Allen Advanced Full Mock 2", 66, 180, 121, 54, 34, 11,
         rows([("Maths", 60, 46, 18, 14, 3), ("Physics", 60, 37, 18, 10, 4),
               ("Chemistry", 60, 38, 18, 10, 4)])),
        (adv_allen, "Allen Advanced Full Mock 3", 38, 180, 133, 54, 38, 9,
         rows([("Maths", 60, 51, 18, 16, 2), ("Physics", 60, 40, 18, 11, 4),
               ("Chemistry", 60, 42, 18, 11, 3)])),
        (adv_vu, "VU Mocks Physics #1", 60, 100, 61, 25, 16, 5,
         rows([("Physics", 100, 61, 25, 16, 5)])),
        (adv_vu, "VU Mocks Physics #2", 47, 100, 72, 25, 19, 3,
         rows([("Physics", 100, 72, 25, 19, 3)])),
        (adv_vu, "VU Mocks Physics #3", 33, 100, 81, 25, 22, 2,
         rows([("Physics", 100, 81, 25, 22, 2)])),
        (isi_rsm, "ISI RSM Mock 1", 75, 100, 41, 20, 9, 7,
         rows([("Math (Non routine)", 100, 41, 20, 9, 7)])),
        (isi_rsm, "ISI RSM Mock 2", 60, 100, 55, 20, 12, 5,
         rows([("Math (Non routine)", 100, 55, 20, 12, 5)])),
        (isi_rsm, "ISI RSM Mock 3", 45, 100, 63, 20, 14, 4,
         rows([("Math (Non routine)", 100, 63, 20, 14, 4)])),
    ]
    for i, (cat_id, name, days, total, obtained, tq, correct, incorrect, subject_rows) in enumerate(data):
        db.add_test(
            {
                "category_id": cat_id,
                "test_name": name,
                "test_date": (today - timedelta(days=days)).isoformat(),
                "total_marks": total,
                "obtained_marks": obtained,
                "total_questions": tq,
                "correct": correct,
                "incorrect": incorrect,
                "time_taken_min": 170 if tq > 30 else 145,
                "test_time_min": 180 if tq > 30 else 150,
                "rank": 20 + i * 7,
                "participants": 1200 if tq > 30 else 380,
                "percentile": min(99.4, 72.0 + i * 2.1),
                "remarks": "Focus on Physics timing" if i % 4 == 0 else None,
                "subjects": subject_rows,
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
    db_path = os.environ.get("SHOT_DB", "/tmp/shots/demo.db")
    if os.path.exists(db_path) and os.environ.get("SHOT_FRESH", "1") == "1":
        os.remove(db_path)
    db = Database(db_path)
    if db.test_count() == 0:
        seed(db)
    app = QApplication(sys.argv)
    theme = os.environ.get("SHOT_THEME", "light")
    state = AppState(db=db, theme=theme)
    app.setStyleSheet(stylesheet(state.palette))
    win = MainWindow(state)
    win.resize(1440, 940)
    win.show()

    maths = db.subject_by_name("Maths")
    physics = db.subject_by_name("Physics")
    shots = [
        ("dashboard", "dashboard"),
        ("cat:" + str(db.category_by_key("jee_advanced").id), "jee_advanced"),
        ("cat:" + str(db.category_by_key("adv_vu").id), "vu_mocks"),
        ("subjects", "subjects_overview"),
        ("subject:" + str(maths.id), "subject_maths"),
        ("subject:" + str(physics.id), "subject_physics"),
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
