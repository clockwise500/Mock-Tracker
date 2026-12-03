"""GUI smoke tests with pytest-qt-free manual QApplication management.

These run headless (offscreen platform) and verify that every screen builds,
that the add-test dialog validates, and that the theme switch does not crash.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mocktest_tracker.database import Database  # noqa: E402
from mocktest_tracker.ui.app_state import AppState  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def state(qapp, tmp_path):
    db = Database(tmp_path / "ui.db")
    app_state = AppState(db=db, theme="light")
    yield app_state
    db.close()


def seed(db: Database, n: int = 3):
    physics = db.category_by_key("vinay_physics")
    maths = db.category_by_key("vinay_maths")
    for i in range(n):
        db.add_test(
            {
                "category_id": physics.id if i % 2 == 0 else maths.id,
                "test_name": f"Test {i + 1}",
                "test_date": f"2026-0{i + 1}-10",
                "total_marks": 100,
                "obtained_marks": 60 + i * 5,
                "total_questions": 30,
                "correct": 18 + i,
                "incorrect": 6,
                "time_taken_min": 120,
            }
        )


def test_main_window_builds(state):
    from mocktest_tracker.ui.main_window import MainWindow

    win = MainWindow(state)
    win.show()
    assert win.stack.count() >= 1
    # every sidebar entry must open without raising
    for key in list(win.sidebar._buttons):
        win.navigate(key)
    win.close()


def test_category_page_with_data(state):
    from mocktest_tracker.ui.pages import CategoryPage

    seed(state.db)
    vinay = state.db.category_by_key("vinay")
    page = CategoryPage(state, vinay.id)
    page.refresh()
    assert page.table.rowCount() == 3
    assert page.chart_score.stack.currentIndex() == 0


def test_category_page_empty_state(state):
    from mocktest_tracker.ui.pages import CategoryPage

    isi = state.db.category_by_key("isi")
    page = CategoryPage(state, isi.id)
    page.refresh()
    assert not page.page_empty.isHidden()
    assert page.chart_score.stack.currentIndex() == 1


def test_dashboard_page_seeded(state):
    from mocktest_tracker.ui.pages import DashboardPage

    seed(state.db, 5)
    page = DashboardPage(state)
    page.refresh()
    assert page.kpi_cards[0].value.text() == "5"


def test_settings_page(state):
    from mocktest_tracker.ui.pages import SettingsPage

    seed(state.db, 1)
    page = SettingsPage(state)
    page.refresh()
    assert "tests stored" in page.data_status.text()


def test_theme_toggle(state):
    from mocktest_tracker.ui.theme import stylesheet

    assert "background" in stylesheet(state.palette).lower()
    state.toggle_theme()
    assert state.theme == "dark"
    assert state.db.get_setting("theme") == "dark"


def test_add_test_dialog_validation_and_save(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    isi = state.db.category_by_key("isi")
    dlg = TestDialog(state.db, state.palette, default_category_id=isi.id)
    # invalid: blank name and zero total marks
    dlg.name_edit.setText("")
    dlg.total_marks.setValue(0)
    dlg._save()
    assert not dlg.error_label.isHidden()
    assert state.db.test_count() == 0

    # over-attempted questions
    dlg.name_edit.setText("ISI Mock 1")
    dlg.total_marks.setValue(100)
    dlg.obtained_marks.setValue(50)
    dlg.total_q.setValue(10)
    dlg.correct.setValue(8)
    dlg.incorrect.setValue(4)
    dlg._save()
    assert "cannot exceed" in dlg.error_label.text()

    # valid
    dlg.incorrect.setValue(1)
    dlg._save()
    assert state.db.test_count() == 1
    saved = state.db.tests()[0]
    assert saved.unattempted == 1
    assert saved.percentage == 50.0


def test_duplicate_and_delete_flow(state):
    from mocktest_tracker.ui.pages import CategoryPage

    seed(state.db, 1)
    isi = state.db.category_by_key("isi")
    rec = state.db.add_test(
        {
            "category_id": isi.id,
            "test_name": "ISI A",
            "test_date": "2026-05-01",
            "total_marks": 100,
            "obtained_marks": 40,
            "total_questions": 20,
            "correct": 8,
            "incorrect": 4,
        }
    )
    page = CategoryPage(state, isi.id)
    page.refresh()
    assert page.table.rowCount() == 1
    state.db.delete_test(rec.id)
    state.notify_data_changed()
    assert page.table.rowCount() == 0


def test_new_category_dialog(state):
    from mocktest_tracker.ui.dialogs import NewCategoryDialog

    dlg = NewCategoryDialog(state.db, state.palette)
    dlg.name_edit.setText("Resonance Grand Tests")
    dlg.type_combo.setCurrentIndex(1)  # subject-wise
    dlg.subject_edit.setText("Physics, Chemistry")
    dlg._create()
    assert dlg.created is not None
    assert dlg.created.name == "Resonance Grand Tests"
    kids = [c.name for c in state.db.children(dlg.created.id)]
    assert kids == ["Physics", "Chemistry"]


def test_charts_render_with_real_data(state):
    from mocktest_tracker.ui.charts import ChartFigure
    from mocktest_tracker.ui.charts import (
        draw_accuracy,
        draw_average_trend,
        draw_question_breakdown,
        draw_score_progression,
    )

    seed(state.db, 6)
    recs = state.db.all_tests()
    fig = ChartFigure(state.palette, height=2)
    for renderer in (draw_score_progression, draw_question_breakdown,
                     draw_accuracy, draw_average_trend):
        renderer(fig, state.palette, recs)
        assert fig.fig.axes  # something was drawn
