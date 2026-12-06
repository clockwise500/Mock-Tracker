"""GUI smoke tests (offscreen platform).

The app ships with **no** categories and **no** subjects, so every test builds
the structure it needs. ``conftest.build_tree`` supplies a representative setup.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mocktest_tracker.database import Database  # noqa: E402
from mocktest_tracker.ui.app_state import AppState  # noqa: E402
from conftest import build_tree, make_payload  # noqa: E402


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


def seed(db: Database, n: int = 3) -> dict[str, int]:
    """Build a tree then log n tests across two JEE Advanced subcategories."""
    ids = build_tree(db)
    for i in range(n):
        is_vu = i % 2 == 1
        subjects = (
            [
                {
                    "subject_id": ids["physics"], "subject_name": "Physics",
                    "total_marks": 100, "obtained_marks": 50 + i * 4,
                    "total_questions": 25, "correct": 14 + i, "incorrect": 5,
                }
            ]
            if is_vu
            else [
                {
                    "subject_id": ids["maths"], "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 62 + i * 3,
                    "total_questions": 25, "correct": 18, "incorrect": 4,
                },
                {
                    "subject_id": ids["physics"], "subject_name": "Physics",
                    "total_marks": 100, "obtained_marks": 55 + i * 2,
                    "total_questions": 25, "correct": 15, "incorrect": 6,
                },
            ]
        )
        db.add_test(
            make_payload(
                ids["adv_vu"] if is_vu else ids["adv_allen"],
                test_name=f"Test {i + 1}",
                test_date=f"2026-0{i + 1}-10",
                total_marks=100 if is_vu else 200,
                obtained_marks=50 + i * 4 if is_vu else 117 + i * 5,
                total_questions=25 if is_vu else 50,
                correct=14 + i if is_vu else 33,
                incorrect=5 if is_vu else 10,
                time_taken_min=150,
                test_time_min=180,
                rank=40 + i,
                participants=1200,
                subjects=subjects,
            )
        )
    return ids


# --------------------------------------------------------------------------- #
# First run: completely empty
# --------------------------------------------------------------------------- #
def test_fresh_install_window_builds(state):
    from mocktest_tracker.ui.main_window import MainWindow

    win = MainWindow(state)
    win.show()
    for key in list(win.sidebar._buttons):
        win.navigate(key)
    assert "dashboard" in win.sidebar._buttons
    assert not any(k.startswith("cat:") for k in win.sidebar._buttons)
    assert not any(k.startswith("subject:") for k in win.sidebar._buttons)
    win.close()


def test_fresh_install_dashboard_invites_setup(state):
    from mocktest_tracker.ui.pages import DashboardPage

    page = DashboardPage(state)
    page.refresh()
    assert not page.empty.isHidden()
    assert "category" in page.empty.body.text().lower()


def test_fresh_install_subjects_page_is_empty(state):
    from mocktest_tracker.ui.pages import SubjectsOverviewPage

    page = SubjectsOverviewPage(state)
    page.refresh()
    assert not page.empty.isHidden()
    assert page.table.rowCount() == 0


def test_fresh_install_settings_lists_nothing(state):
    from mocktest_tracker.ui.pages import SettingsPage

    page = SettingsPage(state)
    page.refresh()
    assert page.subject_rows.count() == 0
    assert page.cat_rows.count() == 0
    assert "0 tests stored" in page.data_status.text()


# --------------------------------------------------------------------------- #
# After the user builds their own structure
# --------------------------------------------------------------------------- #
def test_main_window_builds_and_navigates(state):
    from mocktest_tracker.ui.main_window import MainWindow

    ids = seed(state.db, 3)
    win = MainWindow(state)
    win.show()
    for key in list(win.sidebar._buttons):
        win.navigate(key)
    assert win.stack.count() >= 1
    win.close()


def test_sidebar_lists_user_categories(state):
    from mocktest_tracker.ui.main_window import MainWindow

    ids = seed(state.db, 1)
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

    ids = seed(state.db, 1)
    principal = CategoryPage(state, ids["jee_advanced"])
    principal.refresh()
    assert principal.add_btn.isHidden()
    assert not principal.new_sub_btn.isHidden()

    sub = CategoryPage(state, ids["adv_vu"])
    sub.refresh()
    assert not sub.add_btn.isHidden()
    assert sub.new_sub_btn.isHidden()


def test_category_page_with_data(state):
    from mocktest_tracker.ui.pages import CategoryPage

    ids = seed(state.db, 3)
    page = CategoryPage(state, ids["jee_advanced"])
    page.refresh()
    assert page.table.rowCount() == 3
    assert page.chart_score.stack.currentIndex() == 0


def test_category_page_empty_state(state):
    from mocktest_tracker.ui.pages import CategoryPage

    ids = seed(state.db, 1)
    page = CategoryPage(state, ids["isi"])
    page.refresh()
    assert not page.page_empty.isHidden()
    assert page.chart_score.stack.currentIndex() == 1


def test_dashboard_page_seeded(state):
    from mocktest_tracker.ui.pages import DashboardPage

    seed(state.db, 5)
    page = DashboardPage(state)
    page.refresh()
    assert page.kpi_cards[0].value.text() == "5"


def test_settings_page_lists_user_structure(state):
    from mocktest_tracker.ui.pages import SettingsPage

    ids = seed(state.db, 1)
    page = SettingsPage(state)
    page.refresh()
    assert "1 tests stored" in page.data_status.text()
    # 3 principals + 4 subcategories = 7 rows
    assert page.cat_rows.count() == 7
    assert page.subject_rows.count() == 4


def test_sidebar_offers_delete_on_every_category(state):
    """Both principals and subcategories expose a delete action (requirement 2)."""
    from mocktest_tracker.ui import main_window as mw

    ids = seed(state.db, 1)
    win = mw.MainWindow(state)
    sidebar = win.sidebar

    captured: list[list[str]] = []

    class FakeMenu:
        def __init__(self, *a, **k):
            self._labels = []

        def addAction(self, *args):
            # overloads: (icon, text, callable) or (text, callable)
            for a in args:
                if isinstance(a, str) and a not in ("",):
                    self._labels.append(a)
                    break
            return None

        def addSeparator(self):
            return None

        def exec(self, *a):
            captured.append(list(self._labels))
            return None

    original = mw.QMenu
    mw.QMenu = FakeMenu
    try:
        for cat_id in (ids["jee_advanced"], ids["adv_vu"]):
            cat = state.db.category(cat_id)
            btn = sidebar._buttons[f"cat:{cat.id}"]
            sidebar._category_menu(cat, btn, btn.rect().center())
    finally:
        mw.QMenu = original

    assert len(captured) == 2
    assert any("Delete category" in lbl for lbl in captured[0])
    assert any("Delete subcategory" in lbl for lbl in captured[1])
    # creation must be offered on a principal too
    assert any("Add subcategory" in lbl for lbl in captured[0])


@pytest.mark.parametrize("source", ["sidebar", "settings"])
def test_category_deletion_refreshes_navigation(state, monkeypatch, source):
    from PySide6.QtWidgets import QMessageBox

    from mocktest_tracker.ui.main_window import MainWindow

    ids = build_tree(state.db)
    win = MainWindow(state)
    sub_key = f"cat:{ids['adv_vu']}"
    principal_key = f"cat:{ids['jee_advanced']}"
    sibling_key = f"cat:{ids['adv_allen']}"
    win.navigate(sub_key)
    win.navigate("settings")
    settings = win.stack.currentWidget()
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.Yes)
    if source == "sidebar":
        win.navigate(sub_key)
        delete = win.delete_category
    else:
        delete = settings.delete_category

    try:
        delete(ids["adv_vu"])
        assert sub_key not in win.sidebar._buttons
        assert sibling_key in win.sidebar._buttons
        assert settings.cat_rows.count() == 6
        assert win.stack.currentWidget() is win._pages[
            "dashboard" if source == "sidebar" else "settings"
        ]

        delete(ids["jee_advanced"])
        assert principal_key not in win.sidebar._buttons
        assert sibling_key not in win.sidebar._buttons
        assert f"cat:{ids['isi']}" in win.sidebar._buttons
        assert settings.cat_rows.count() == 4
    finally:
        win.close()


def test_deleting_every_category_returns_to_empty(state):
    """Requirement 2 + 1: the user can delete their way back to a clean slate."""
    from mocktest_tracker.ui.main_window import MainWindow

    ids = seed(state.db, 3)
    win = MainWindow(state)
    for principal in list(state.db.principals()):
        state.db.delete_category(principal.id)
    state.notify_data_changed()
    win.sidebar.rebuild()

    assert state.db.test_count() == 0
    assert not any(k.startswith("cat:") for k in win.sidebar._buttons)
    win.close()


# --------------------------------------------------------------------------- #
# Subject statistics
# --------------------------------------------------------------------------- #
def test_subject_page_shows_attribution(state):
    from mocktest_tracker.ui.pages import SubjectPage

    ids = seed(state.db, 4)
    page = SubjectPage(state, ids["maths"])
    page.refresh()
    assert page.table.rowCount() == 2
    names = {page.table.item(r, 1).text() for r in range(page.table.rowCount())}
    assert len(names) == 2
    assert page.cards[0].value.text() == "2"


def test_subject_page_empty_state(state):
    from mocktest_tracker.ui.pages import SubjectPage

    ids = seed(state.db, 2)
    page = SubjectPage(state, ids["chemistry"])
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
# Log / edit a test
# --------------------------------------------------------------------------- #
def test_test_dialog_needs_a_category_first(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    dlg = TestDialog(state.db, state.palette)
    dlg.name_edit.setText("Impossible")
    dlg.total_marks.set_value(100)
    dlg.obtained_marks.set_value(50)
    dlg.total_q.set_value(10)
    dlg.correct.set_value(5)
    dlg.incorrect.set_value(1)
    dlg._save()
    assert dlg.saved is None
    assert state.db.test_count() == 0
    assert not dlg.error_label.isHidden()


def test_test_dialog_validation_and_save(state):
    from mocktest_tracker.ui.dialogs import TestDialog
    from mocktest_tracker.ui.pages import SubjectPage

    ids = seed(state.db, 1)
    dlg = TestDialog(state.db, state.palette, default_category_id=ids["isi_rsm"])
    assert dlg.category_combo.currentData() == ids["isi_rsm"]
    assert [row["subject"].name for row in dlg.breakdown._rows] == ["Math (Non routine)"]

    dlg.name_edit.setText("")
    dlg.total_marks.set_value(0)
    dlg._save()
    assert not dlg.error_label.isHidden()

    dlg.name_edit.setText("RSM Mock 1")
    dlg.total_marks.set_value(100)
    dlg.obtained_marks.set_value(50)
    dlg.total_q.set_value(10)
    dlg.correct.set_value(8)
    dlg.incorrect.set_value(4)
    dlg._save()
    assert "cannot exceed" in dlg.error_label.text()

    dlg.incorrect.set_value(1)
    dlg._save()
    assert dlg.saved is not None
    saved = state.db.test(dlg.saved.id)
    assert saved.unattempted == 1
    assert saved.percentage == 50.0
    page = SubjectPage(state, ids["nonroutine"])
    assert page.cards[0].value.text() == "1"
    assert page.table.item(0, 1).text() == "RSM Mock 1"

    state.db.set_category_subjects(ids["isi_rsm"], [])
    edit = TestDialog(state.db, state.palette, record=saved)
    edit.name_edit.setText("RSM Mock 1 (renamed)")
    edit._save()
    page.refresh()
    assert page.table.item(0, 1).text() == "RSM Mock 1 (renamed)"


def test_dialog_optional_fields_accept_typed_text(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    ids = seed(state.db, 1)
    dlg = TestDialog(state.db, state.palette, default_category_id=ids["adv_vu"])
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
    assert dlg.saved is not None
    rec = state.db.test(dlg.saved.id)
    assert rec.test_name == "VU 1"
    assert rec.time_taken_min == pytest.approx(165)
    assert rec.test_time_min == pytest.approx(180)
    assert rec.rank_text == "42/12,500"


def test_dialog_rejects_rank_above_participants(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    ids = seed(state.db, 1)
    dlg = TestDialog(state.db, state.palette, default_category_id=ids["adv_vu"])
    dlg.name_edit.setText("VU 1")
    dlg.total_marks.set_value(100)
    dlg.obtained_marks.set_value(61)
    dlg.total_q.set_value(25)
    dlg.correct.set_value(18)
    dlg.incorrect.set_value(4)
    dlg.rank.setText("500")
    dlg.participants.setText("100")
    dlg._save()
    assert state.db.test_count() == 1  # only the seeded one
    assert "cannot be greater" in dlg.error_label.text()


def test_dialog_subject_breakdown_persists(state):
    from mocktest_tracker.ui.dialogs import TestDialog

    ids = seed(state.db, 1)
    dlg = TestDialog(state.db, state.palette, default_category_id=ids["adv_allen"])
    names = [row["subject"].name for row in dlg.breakdown._rows]
    assert names == ["Maths", "Physics", "Chemistry"]

    for row, marks in zip(dlg.breakdown._rows, (80, 60, 40)):
        row["edits"]["total_marks"].setText("100")
        row["edits"]["obtained_marks"].setText(str(marks))
        row["edits"]["total_questions"].setText("25")
        row["edits"]["correct"].setText("15")
        row["edits"]["incorrect"].setText("5")
    assert dlg.breakdown._rows[0]["unattempted"].text() == "5"

    dlg._copy_subject_totals()
    assert dlg.total_marks.value() == pytest.approx(300)
    assert dlg.obtained_marks.value() == pytest.approx(180)

    dlg.name_edit.setText("Allen Full Mock 1")
    dlg._save()
    rec = dlg.saved
    assert [s.subject_name for s in state.db.test(rec.id).subjects] == [
        "Maths", "Physics", "Chemistry",
    ]
    assert state.db.test(rec.id).subjects[2].obtained_marks == pytest.approx(40)


def test_duplicate_and_delete_flow(state):
    from mocktest_tracker.ui.pages import CategoryPage

    ids = seed(state.db, 1)
    page = CategoryPage(state, ids["adv_allen"])
    page.refresh()
    assert page.table.rowCount() == 1
    rec = state.db.tests(ids["adv_allen"])[0]
    state.db.delete_test(rec.id)
    state.notify_data_changed()
    assert page.table.rowCount() == 0


# --------------------------------------------------------------------------- #
# Category dialogs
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

    seed(state.db, 1)  # provides the four subjects
    principal = state.db.principals()[0]
    dlg = CategoryDialog(state.db, state.palette, parent_category=principal)
    dlg.name_edit.setText("Practice Series")
    chemistry = state.db.subject_by_name("Chemistry")
    for subject, chk, _ in dlg._subject_checks:
        chk.setChecked(subject.id == chemistry.id)
    dlg._create()
    assert dlg.created is not None
    assert dlg.created.parent_id == principal.id
    assert [s.name for s in dlg.created.subjects] == ["Chemistry"]


def test_edit_subjects_dialog(state):
    from mocktest_tracker.ui.dialogs import EditSubjectsDialog

    ids = seed(state.db, 1)
    sub = state.db.category(ids["adv_vu"])
    dlg = EditSubjectsDialog(state.db, state.palette, sub)
    for subject, chk in dlg._checks:
        chk.setChecked(subject.name in ("Physics", "Chemistry"))
    dlg._save()
    assert dlg.saved
    assert {s.name for s in state.db.category(sub.id).subjects} == {
        "Physics", "Chemistry",
    }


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
