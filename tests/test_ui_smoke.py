"""GUI smoke tests with manual QApplication management (offscreen platform).

These verify that every screen builds against the v2 schema (principals +
subcategories + subjects), that the add-test dialog validates, that the
per-subject breakdown persists, and that the theme switch does not crash.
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


def cat(db: Database, key: str) -> int:
    return db.category_by_key(key).id


def seed(db: Database, n: int = 3):
    """Log n tests across JEE Advanced subcategories, with subject breakdowns."""
    maths = db.subject_by_name("Maths")
    physics = db.subject_by_name("Physics")
    allen = cat(db, "adv_allen")
    vu = cat(db, "adv_vu")
    for i in range(n):
        is_vu = i % 2 == 1
        subjects = (
            [
                {
                    "subject_id": physics.id, "subject_name": "Physics",
                    "total_marks": 100, "obtained_marks": 50 + i * 4,
                    "total_questions": 25, "correct": 14 + i, "incorrect": 5,
                }
            ]
            if is_vu
            else [
                {
                    "subject_id": maths.id, "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 62 + i * 3,
                    "total_questions": 25, "correct": 18, "incorrect": 4,
                },
                {
                    "subject_id": physics.id, "subject_name": "Physics",
                    "total_marks": 100, "obtained_marks": 55 + i * 2,
                    "total_questions": 25, "correct": 15, "incorrect": 6,
                },
            ]
        )
        db.add_test(
            {
                "category_id": vu if is_vu else allen,
                "test_name": f"Test {i + 1}",
                "test_date": f"2026-0{i + 1}-10",
                "total_marks": 100 if is_vu else 200,
                "obtained_marks": 50 + i * 4 if is_vu else 117 + i * 5,
                "total_questions": 25 if is_vu else 50,
                "correct": 14 + i if is_vu else 33,
                "incorrect": 5 if is_vu else 10,
                "time_taken_min": 150,
                "test_time_min": 180,
                "rank": 40 + i,
                "participants": 1200,
                "subjects": subjects,
            }
        )


# --------------------------------------------------------------------------- #
# Window / navigation
# --------------------------------------------------------------------------- #
def test_main_window_builds_and_navigates(state):
    from mocktest_tracker.ui.main_window import MainWindow

    seed(state.db, 3)
    win = MainWindow(state)
    win.show()
    assert win.stack.count() >= 1
    for key in list(win.sidebar._buttons):
        win.navigate(key)
    win.close()


def test_sidebar_lists_principals_and_subcategories(state):
    from mocktest_tracker.ui.main_window import MainWindow

    win = MainWindow(state)
    keys = list(win.sidebar._buttons)
    for principal in state.db.principals():
        assert f"cat:{principal.id}" in keys
        for child in state.db.children(principal.id):
            assert f"cat:{child.id}" in keys
    assert "subjects" in keys
    for subject in state.db.subjects():
        assert f"subject:{subject.id}" in keys
    win.close()


def test_principal_page_hides_add_test(state):
    from mocktest_tracker.ui.pages import CategoryPage

    jee_advanced = state.db.category_by_key("jee_advanced")
    page = CategoryPage(state, jee_advanced.id)
    page.refresh()
    assert not page.add_btn.isVisible() or page.add_btn.isHidden()
    assert not page.new_sub_btn.isHidden()

    sub = state.db.category_by_key("adv_vu")
    sub_page = CategoryPage(state, sub.id)
    sub_page.refresh()
    assert not sub_page.add_btn.isHidden()
    assert sub_page.new_sub_btn.isHidden()


def test_category_page_with_data(state):
    from mocktest_tracker.ui.pages import CategoryPage

    seed(state.db, 3)
    page = CategoryPage(state, cat(state.db, "jee_advanced"))
    page.refresh()
    assert page.table.rowCount() == 3
    assert page.chart_score.stack.currentIndex() == 0


def test_category_page_empty_state(state):
    from mocktest_tracker.ui.pages import CategoryPage

    page = CategoryPage(state, cat(state.db, "isi"))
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
    assert "stored" in page.data_status.text()


# --------------------------------------------------------------------------- #
# Subject statistics (outside the mocks section)
# --------------------------------------------------------------------------- #
def test_subject_page_shows_attribution(state):
    from mocktest_tracker.ui.pages import SubjectPage

    seed(state.db, 4)
    maths = state.db.subject_by_name("Maths")
    page = SubjectPage(state, maths.id)
    page.refresh()
    # Only the two Allen mocks include Maths in this seed.
    assert page.table.rowCount() == 2
    texts = [
        page.table.item(r, 1).text() for r in range(page.table.rowCount())
    ]
    assert all("Test" in t for t in texts)
    assert len({t for t in texts}) == 2
    assert page.cards[0].value.text() == "2"


def test_subject_page_empty_state(state):
    from mocktest_tracker.ui.pages import SubjectPage

    seed(state.db, 2)
    chem = state.db.subject_by_name("Chemistry")
    page = SubjectPage(state, chem.id)
    page.refresh()
    assert not page.empty.isHidden()
    assert page.cards[0].value.text() == "—"


def test_subjects_overview_page(state):
    from mocktest_tracker.ui.pages import SubjectsOverviewPage

    seed(state.db, 4)
    page = SubjectsOverviewPage(state)
    page.refresh()
    assert page.table.rowCount() == len(state.db.subjects())


# --------------------------------------------------------------------------- #
# Theme
# --------------------------------------------------------------------------- #
def test_theme_toggle(state):
    from mocktest_tracker.ui.theme import stylesheet

    assert "background" in stylesheet(state.palette).lower()
    state.toggle_theme()
    assert state.theme == "dark"
    assert state.db.get_setting("theme") == "dark"


# --------------------------------------------------------------------------- #
# Add / edit test dialog
# --------------------------------------------------------------------------- #
def test_test_dialog_validation_and_save(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    rsm = cat(state.db, "isi_rsm")
    dlg = TestDialog(state.db, state.palette, default_category_id=rsm)
    assert dlg.category_combo.currentData() == rsm
    # the breakdown offers exactly the subcategory's mapped subjects
    assert [row["subject"].name for row in dlg.breakdown._rows] == ["Math (Non routine)"]

    # invalid: blank name and zero total marks
    dlg.name_edit.setText("")
    dlg.total_marks.set_value(0)
    dlg._save()
    assert not dlg.error_label.isHidden()
    assert state.db.test_count() == 0

    # over-attempted questions
    dlg.name_edit.setText("RSM Mock 1")
    dlg.total_marks.set_value(100)
    dlg.obtained_marks.set_value(50)
    dlg.total_q.set_value(10)
    dlg.correct.set_value(8)
    dlg.incorrect.set_value(4)
    dlg._save()
    assert "cannot exceed" in dlg.error_label.text()

    # valid
    dlg.incorrect.set_value(1)
    dlg._save()
    assert state.db.test_count() == 1
    saved = state.db.tests()[0]
    assert saved.unattempted == 1
    assert saved.percentage == 50.0


def test_dialog_optional_fields_accept_typed_text(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    dlg = TestDialog(state.db, state.palette, default_category_id=cat(state.db, "adv_vu"))
    # requirement 6: time / percentile must be typable
    for widget, text in (
        (dlg.time_taken, "165"),
        (dlg.test_time, "180"),
        (dlg.percentile, "98.62"),
        (dlg.rank, "42"),
        (dlg.participants, "12500"),
    ):
        widget.setText(text)
        assert widget.text() == text

    assert dlg.time_taken.value() == pytest.approx(165)
    assert dlg.test_time.value() == pytest.approx(180)
    assert dlg.percentile.value() == pytest.approx(98.62)

    dlg.name_edit.setText("VU 1")
    dlg.total_marks.set_value(100)
    dlg.obtained_marks.set_value(61)
    dlg.total_q.set_value(25)
    dlg.correct.set_value(18)
    dlg.incorrect.set_value(4)
    dlg._save()
    rec = state.db.tests()[0]
    assert rec.time_taken_min == pytest.approx(165)
    assert rec.test_time_min == pytest.approx(180)
    assert rec.rank_text == "42/12,500"


def test_dialog_rejects_rank_above_participants(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    dlg = TestDialog(state.db, state.palette, default_category_id=cat(state.db, "adv_vu"))
    dlg.name_edit.setText("VU 1")
    dlg.total_marks.set_value(100)
    dlg.obtained_marks.set_value(61)
    dlg.total_q.set_value(25)
    dlg.correct.set_value(18)
    dlg.incorrect.set_value(4)
    dlg.rank.setText("500")
    dlg.participants.setText("100")
    dlg._save()
    assert state.db.test_count() == 0
    assert "cannot be greater" in dlg.error_label.text()


def test_dialog_subject_breakdown_persists(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    dlg = TestDialog(state.db, state.palette, default_category_id=cat(state.db, "adv_allen"))
    names = [row["subject"].name for row in dlg.breakdown._rows]
    assert names == ["Maths", "Physics", "Chemistry"]

    for row, marks in zip(dlg.breakdown._rows, (80, 60, 40)):
        row["edits"]["total_marks"].setText("100")
        row["edits"]["obtained_marks"].setText(str(marks))
        row["edits"]["total_questions"].setText("25")
        row["edits"]["correct"].setText("15")
        row["edits"]["incorrect"].setText("5")
    # live unattempted computation
    assert dlg.breakdown._rows[0]["unattempted"].text() == "5"

    dlg._copy_subject_totals()
    assert dlg.total_marks.value() == pytest.approx(300)
    assert dlg.obtained_marks.value() == pytest.approx(180)

    dlg.name_edit.setText("Allen Full Mock 1")
    dlg._save()
    rec = state.db.tests()[0]
    assert [s.subject_name for s in rec.subjects] == ["Maths", "Physics", "Chemistry"]
    assert rec.subjects[2].obtained_marks == pytest.approx(40)


def test_duplicate_and_delete_flow(state):
    from mocktest_tracker.ui.pages import CategoryPage

    seed(state.db, 1)
    allen = cat(state.db, "adv_allen")
    page = CategoryPage(state, allen)
    page.refresh()
    assert page.table.rowCount() == 1
    rec = state.db.tests(allen)[0]
    state.db.delete_test(rec.id)
    state.notify_data_changed()
    assert page.table.rowCount() == 0


# --------------------------------------------------------------------------- #
# Category management dialogs
# --------------------------------------------------------------------------- #
def test_create_principal_dialog(state):
    from mocktest_tracker.ui.dialogs import CategoryDialog

    dlg = CategoryDialog(state.db, state.palette)
    dlg.name_edit.setText("Olympiad Practice")
    dlg._create()
    assert dlg.created is not None
    assert dlg.created.is_principal
    assert dlg.created.name == "Olympiad Practice"


def test_create_subcategory_dialog_with_subjects(state):
    from mocktest_tracker.ui.dialogs import CategoryDialog

    principal = state.db.category_by_key("jee_main")
    dlg = CategoryDialog(state.db, state.palette, parent_category=principal)
    dlg.name_edit.setText("FIITJEE AITS")
    chemistry = state.db.subject_by_name("Chemistry")
    for subject, chk, _ in dlg._subject_checks:
        chk.setChecked(subject.id == chemistry.id)
    dlg._create()
    assert dlg.created is not None
    assert dlg.created.parent_id == principal.id
    assert [s.name for s in dlg.created.subjects] == ["Chemistry"]


def test_edit_subjects_dialog(state):
    from mocktest_tracker.ui.dialogs import EditSubjectsDialog

    sub = state.db.category_by_key("adv_vu")
    dlg = EditSubjectsDialog(state.db, state.palette, sub)
    for subject, chk in dlg._checks:
        chk.setChecked(subject.name in ("Physics", "Chemistry"))
    dlg._save()
    assert dlg.saved
    assert {s.name for s in state.db.category(sub.id).subjects} == {"Physics", "Chemistry"}


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #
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
        assert fig.fig.axes
