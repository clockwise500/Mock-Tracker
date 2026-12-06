"""Render app screens to PNG for visual verification (dev tool).

Creates its own throw-away demo database with a neutral, made-up structure so
the screenshots never depend on any real user data.
"""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

# Allow running this file directly (python build_tools/screenshot.py).
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from mocktest_tracker.database import Database
from mocktest_tracker.ui.app_state import AppState
from mocktest_tracker.ui.main_window import MainWindow
from mocktest_tracker.ui.theme import stylesheet


def build_demo(db: Database) -> dict[str, int]:
    """Create a small, generic demo tree and log some tests on it."""
    today = date.today()

    maths = db.create_subject("Mathematics")
    physics = db.create_subject("Physics")
    chemistry = db.create_subject("Chemistry")
    reasoning = db.create_subject("Logical Reasoning")

    weekly = db.create_principal("Weekly Practice")
    weekly_full = db.create_subcategory(
        "Full Length Mocks", weekly.id, subject_ids=[maths.id, physics.id, chemistry.id]
    )
    weekly_quick = db.create_subcategory(
        "Quick Sectionals", weekly.id, subject_ids=[physics.id, chemistry.id]
    )

    aptitude = db.create_principal("Aptitude Track")
    aptitude_paper = db.create_subcategory(
        "Full Length Mocks", aptitude.id, subject_ids=[reasoning.id]
    )

    def rows(pairs):
        out = []
        for name, total, obtained, tq, correct, incorrect in pairs:
            out.append(
                {
                    "subject_id": {
                        "Mathematics": maths.id,
                        "Physics": physics.id,
                        "Chemistry": chemistry.id,
                        "Logical Reasoning": reasoning.id,
                    }[name],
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
        (weekly_full.id, "Full Length Mock 1", 130, 300, 152, 75, 46, 18,
         rows([("Mathematics", 100, 54, 25, 17, 6), ("Physics", 100, 41, 25, 12, 8),
               ("Chemistry", 100, 57, 25, 17, 4)])),
        (weekly_full.id, "Full Length Mock 2", 112, 300, 171, 75, 52, 15,
         rows([("Mathematics", 100, 62, 25, 19, 4), ("Physics", 100, 48, 25, 14, 7),
               ("Chemistry", 100, 61, 25, 19, 4)])),
        (weekly_full.id, "Full Length Mock 3", 96, 300, 188, 75, 58, 11,
         rows([("Mathematics", 100, 71, 25, 21, 3), ("Physics", 100, 55, 25, 16, 5),
               ("Chemistry", 100, 62, 25, 21, 3)])),
        (weekly_full.id, "Full Length Mock 4", 62, 300, 205, 75, 64, 8,
         rows([("Mathematics", 100, 78, 25, 22, 2), ("Physics", 100, 60, 25, 18, 4),
               ("Chemistry", 100, 67, 25, 22, 2)])),
        (weekly_quick.id, "Sectional Physics #1", 60, 100, 61, 25, 16, 5,
         rows([("Physics", 100, 61, 25, 16, 5)])),
        (weekly_quick.id, "Sectional Physics #2", 47, 100, 72, 25, 19, 3,
         rows([("Physics", 100, 72, 25, 19, 3)])),
        (weekly_quick.id, "Sectional Chemistry #1", 33, 100, 81, 25, 22, 2,
         rows([("Chemistry", 100, 81, 25, 22, 2)])),
        (aptitude_paper.id, "Aptitude Paper 1", 75, 100, 41, 20, 9, 7,
         rows([("Logical Reasoning", 100, 41, 20, 9, 7)])),
        (aptitude_paper.id, "Aptitude Paper 2", 60, 100, 55, 20, 12, 5,
         rows([("Logical Reasoning", 100, 55, 20, 12, 5)])),
        (aptitude_paper.id, "Aptitude Paper 3", 45, 100, 63, 20, 14, 4,
         rows([("Logical Reasoning", 100, 63, 20, 14, 4)])),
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
                "time_taken_min": 170 if tq > 30 else 45,
                "test_time_min": 180 if tq > 30 else 50,
                "rank": 20 + i * 7,
                "participants": 1200 if tq > 30 else 380,
                "percentile": min(99.4, 72.0 + i * 2.1),
                "remarks": "Watch the clock in the second half" if i % 4 == 0 else None,
                "subjects": subject_rows,
            }
        )

    return {
        "weekly_full": weekly_full.id,
        "weekly_quick": weekly_quick.id,
        "maths": maths.id,
        "physics": physics.id,
    }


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
        ids = build_demo(db)
    else:
        cats = db.categories()
        ids = {
            "weekly_full": next(c.id for c in cats if c.name == "Full Length Mocks"
                                and c.parent_id is not None),
            "weekly_quick": next(c.id for c in cats if c.name == "Quick Sectionals"),
            "maths": db.subject_by_name("Mathematics").id,
            "physics": db.subject_by_name("Physics").id,
        }
    app = QApplication(sys.argv)
    theme = os.environ.get("SHOT_THEME", "light")
    state = AppState(db=db, theme=theme)
    app.setStyleSheet(stylesheet(state.palette))
    win = MainWindow(state)
    win.resize(1440, 940)
    win.show()

    shots = [
        ("dashboard", "dashboard"),
        ("cat:" + str(ids["weekly_full"]), "category_full_length"),
        ("cat:" + str(ids["weekly_quick"]), "category_sectionals"),
        ("subjects", "subjects_overview"),
        ("subject:" + str(ids["maths"]), "subject_mathematics"),
        ("subject:" + str(ids["physics"]), "subject_physics"),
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
