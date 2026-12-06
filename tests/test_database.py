"""Database, validation, CSV, subjects and backup tests.

The app ships with **no** categories and **no** subjects, so every test builds
the structure it needs via the public API (see ``conftest.build_tree``).
"""

from __future__ import annotations

import sqlite3

import pytest

from mocktest_tracker import io_csv
from mocktest_tracker.database import (
    Database,
    SCHEMA_VERSION,
    TestSubject,
    ValidationError,
    validate_test,
)
from conftest import make_payload as payload


# --------------------------------------------------------------------------- #
# A new database is empty
# --------------------------------------------------------------------------- #
def test_new_database_is_completely_empty(db):
    assert db.principals() == []
    assert db.categories() == []
    assert db.subjects() == []
    assert db.test_count() == 0


def test_schema_version_is_current(db):
    assert int(db.get_setting("schema_version")) == SCHEMA_VERSION


def test_reopening_an_empty_database_stays_empty(tmp_path):
    path = tmp_path / "a.db"
    Database(path).close()
    again = Database(path)
    assert again.principals() == []
    assert again.subjects() == []
    again.close()


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "override,message",
    [
        ({"test_name": ""}, "Test name"),
        ({"test_date": ""}, "Date of the test"),
        ({"test_date": "2026-02-31"}, "valid date"),
        ({"total_marks": 0}, "greater than zero"),
        ({"total_marks": -5}, "greater than zero"),
        ({"total_marks": "abc"}, "must be a number"),
        ({"obtained_marks": "abc"}, "must be a number"),
        ({"total_questions": -1}, "cannot be negative"),
        ({"correct": -2}, "cannot be negative"),
        ({"incorrect": -3}, "cannot be negative"),
        ({"correct": 60, "incorrect": 20}, "cannot exceed"),
        ({"percentile": 120}, "Percentile"),
        ({"rank": 0}, "Rank must be a positive"),
        ({"participants": 0}, "Total attempted must be a positive"),
        ({"rank": 30, "participants": 20}, "cannot be greater"),
        ({"time_taken_min": -4}, "Time taken cannot be negative"),
        ({"test_time_min": -4}, "Test time cannot be negative"),
    ],
)
def test_validation_rejects_bad_input(override, message):
    with pytest.raises(ValidationError) as exc:
        validate_test(payload(1, **override))
    assert any(message in e for e in exc.value.errors)


def test_validation_accepts_decimal_and_negative_marks():
    rec = validate_test(payload(1, total_marks=180.5, obtained_marks=-7.5))
    assert rec.total_marks == pytest.approx(180.5)
    assert rec.obtained_marks == pytest.approx(-7.5)
    assert rec.percentage == pytest.approx(-7.5 / 180.5 * 100)


def test_validation_accepts_time_and_rank_pair():
    rec = validate_test(
        payload(1, time_taken_min="115.5", test_time_min="180",
                rank="42", participants="12500")
    )
    assert rec.time_taken_min == pytest.approx(115.5)
    assert rec.test_time_min == pytest.approx(180)
    assert rec.rank_text == "42/12,500"


def test_validation_blank_optional_fields():
    rec = validate_test(
        payload(1, time_taken_min="", test_time_min="", rank="", participants="",
                percentile="", remarks="")
    )
    assert rec.time_taken_min is None
    assert rec.test_time_min is None
    assert rec.rank is None
    assert rec.participants is None
    assert rec.percentile is None
    assert rec.remarks is None
    assert rec.rank_text == "—"


def test_validation_rank_without_participants():
    assert validate_test(payload(1, rank="7")).rank_text == "7"


def test_subject_rows_validation():
    with pytest.raises(ValidationError) as exc:
        validate_test(
            payload(
                1,
                subjects=[
                    {
                        "subject_id": 1, "subject_name": "Maths",
                        "total_marks": 100, "obtained_marks": 60,
                        "total_questions": 25, "correct": 20, "incorrect": 10,
                    }
                ],
            )
        )
    assert any("cannot exceed" in e for e in exc.value.errors)


def test_subject_rows_accepted():
    rec = validate_test(
        payload(
            1,
            subjects=[
                {
                    "subject_id": 1, "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 71,
                    "total_questions": 25, "correct": 20, "incorrect": 3,
                },
                {
                    "subject_id": 2, "subject_name": "Physics",
                    "total_marks": 100, "obtained_marks": 66,
                    "total_questions": 25, "correct": 18, "incorrect": 2,
                },
            ],
        )
    )
    assert len(rec.subjects) == 2
    assert rec.subjects[0].unattempted == 2
    assert rec.subject == "Maths, Physics"


# --------------------------------------------------------------------------- #
# CRUD
# --------------------------------------------------------------------------- #
def test_add_and_read_test(db, tree):
    rec = db.add_test(payload(tree["adv_allen"]))
    assert rec.id is not None
    fetched = db.test(rec.id)
    assert fetched.test_name == "Mock 1"
    assert fetched.unattempted == 10
    assert fetched.percentage == pytest.approx(70.0)


def test_update_test(db, tree):
    rec = db.add_test(payload(tree["adv_allen"]))
    updated = db.update_test(
        rec.id, payload(tree["adv_allen"], obtained_marks=240, correct=60, incorrect=10)
    )
    assert updated.obtained_marks == 240
    assert updated.percentage == pytest.approx(80.0)
    assert updated.unattempted == 5
    assert db.test_count() == 1


def test_delete_test(db, tree):
    rec = db.add_test(payload(tree["adv_allen"]))
    db.delete_test(rec.id)
    assert db.test(rec.id) is None
    assert db.test_count() == 0


def test_search_and_date_filters(db, tree):
    db.add_test(payload(tree["adv_allen"], test_name="Algebra Drill",
                        test_date="2026-01-05"))
    db.add_test(payload(tree["adv_allen"], test_name="Calculus Drill",
                        test_date="2026-02-05"))
    assert len(db.tests(search="algebra")) == 1
    assert len(db.tests(start="2026-02-01")) == 1
    assert len(db.tests(end="2026-01-31")) == 1


def test_subtree_filtering(db, tree):
    db.add_test(payload(tree["adv_allen"], test_name="A1"))
    db.add_test(payload(tree["adv_vu"], test_name="V1"))
    assert len(db.tests(tree["jee_advanced"])) == 2
    assert len(db.tests(tree["jee_main"])) == 0
    assert len(db.tests(tree["adv_vu"])) == 1
    leaves = {c.name for c in db.leaf_categories(tree["jee_advanced"])}
    assert leaves == {"Allen Full Mocks", "VU Mocks"}


# --------------------------------------------------------------------------- #
# Per-subject breakdown
# --------------------------------------------------------------------------- #
def test_subject_rows_persist(db, tree):
    rec = db.add_test(
        payload(
            tree["adv_allen"],
            subjects=[
                {
                    "subject_id": tree["maths"], "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 80,
                    "total_questions": 25, "correct": 21, "incorrect": 2,
                },
                {
                    "subject_id": tree["physics"], "subject_name": "Physics",
                    "total_marks": 100, "obtained_marks": 44,
                    "total_questions": 25, "correct": 12, "incorrect": 5,
                },
            ],
        )
    )
    fetched = db.test(rec.id)
    assert [s.subject_name for s in fetched.subjects] == ["Maths", "Physics"]
    assert fetched.subjects[0].percentage == pytest.approx(80.0)
    assert fetched.subjects[1].unattempted == 8


def test_update_replaces_subject_rows(db, tree):
    row = {
        "subject_id": tree["maths"], "subject_name": "Maths",
        "total_marks": 100, "obtained_marks": 50,
        "total_questions": 10, "correct": 5, "incorrect": 1,
    }
    rec = db.add_test(payload(tree["adv_allen"], subjects=[row]))
    db.update_test(
        rec.id,
        payload(tree["adv_allen"], subjects=[{**row, "obtained_marks": 90,
                                              "correct": 9}]),
    )
    assert db.test(rec.id).subjects[0].obtained_marks == 90


def test_subject_entries_attribution(db, tree):
    row = {
        "subject_id": tree["maths"], "subject_name": "Maths",
        "total_marks": 100, "obtained_marks": 70,
        "total_questions": 25, "correct": 18, "incorrect": 4,
    }
    db.add_test(payload(tree["adv_allen"], test_name="Adv Mock", subjects=[row]))
    db.add_test(
        payload(tree["main_allen"], test_name="Main Mock",
                test_date="2026-04-01", subjects=[row])
    )
    entries = db.subject_entries(tree["maths"])
    assert len(entries) == 2
    assert {rec.test_name for rec, _ in entries} == {"Adv Mock", "Main Mock"}
    assert all(isinstance(entry, TestSubject) for _, entry in entries)
    assert db.subject_entry_counts()[tree["maths"]] == 2

    ranged = db.subject_entries(tree["maths"], start="2026-04-01")
    assert [rec.test_name for rec, _ in ranged] == ["Main Mock"]


def test_upgrade_recovers_totals_only_mocks_for_one_mapped_subject(db, tree):
    inferred = db.add_test(payload(tree["adv_vu"], test_name="Totals only"))
    db.add_test(payload(tree["adv_allen"], test_name="Multiple subjects"))
    db.add_test(payload(tree["adv_vu"], subject="Maths", test_name="Conflicting subject"))
    explicit = db.add_test(payload(
        tree["adv_vu"], test_name="Explicit breakdown",
        subjects=[{
            "subject_id": tree["physics"], "total_marks": 100, "obtained_marks": 82,
        }],
    ))
    with db.transaction() as conn:
        conn.execute("DELETE FROM test_subjects WHERE test_id = ?", (inferred.id,))
    db.set_setting("schema_version", "2")
    db.close()

    with Database(db.path) as reopened:
        entries = {test.id: row for test, row in reopened.subject_entries(tree["physics"])}
        assert set(entries) == {inferred.id, explicit.id}
        assert entries[inferred.id].obtained_marks == inferred.obtained_marks
        assert entries[explicit.id].obtained_marks == 82
        assert reopened.subject_entry_counts() == {tree["physics"]: 2}


# --------------------------------------------------------------------------- #
# Categories & subjects: create + delete everything
# --------------------------------------------------------------------------- #
def test_create_principal_and_subcategory(db):
    principal = db.create_principal("KVPY")
    assert principal.is_principal
    assert not principal.accepts_tests
    subject = db.create_subject("Maths")
    sub = db.create_subcategory("KVPY Mocks", principal.id, subject_ids=[subject.id])
    assert sub.parent_id == principal.id
    assert sub.accepts_tests
    assert [s.name for s in sub.subjects] == ["Maths"]


def test_duplicate_names_rejected(db):
    principal = db.create_principal("KVPY")
    with pytest.raises(ValidationError):
        db.create_principal("kvpy")
    db.create_subcategory("Series A", principal.id)
    with pytest.raises(ValidationError):
        db.create_subcategory("series a", principal.id)
    db.create_subject("Biology")
    with pytest.raises(ValidationError):
        db.create_subject("biology")


def test_delete_subcategory_removes_its_tests(db, tree):
    db.add_test(payload(tree["adv_vu"]))
    assert db.test_count() == 1
    removed = db.delete_category(tree["adv_vu"])
    assert removed == 1
    assert db.test_count() == 0
    assert db.category(tree["adv_vu"]) is None
    # the sibling and the principal survive
    assert db.category(tree["adv_allen"]) is not None
    assert db.category(tree["jee_advanced"]) is not None


def test_delete_principal_removes_subcategories_and_tests(db, tree):
    db.add_test(payload(tree["adv_allen"]))
    db.add_test(payload(tree["adv_vu"]))
    db.add_test(payload(tree["main_allen"]))
    summary = db.category_deletion_summary(tree["jee_advanced"])
    assert summary == {"tests": 2, "subcategories": 2}

    removed = db.delete_category(tree["jee_advanced"])
    assert removed == 2
    assert db.category(tree["jee_advanced"]) is None
    assert db.category(tree["adv_allen"]) is None
    assert db.category(tree["adv_vu"]) is None
    assert db.test_count() == 1  # only the JEE Mains test remains
    assert [p.name for p in db.principals()] == ["ISI", "JEE Mains"]


def test_every_category_is_deletable(db, tree):
    """Nothing is protected — the whole catalogue can be emptied."""
    for principal in list(db.principals()):
        db.delete_category(principal.id)
    assert db.principals() == []
    assert db.categories() == []


def test_create_subject_and_reassign(db, tree):
    biology = db.create_subject("Biology")
    assert biology.name == "Biology"
    sub = db.create_subcategory("Bio Mocks", tree["isi"], subject_ids=[biology.id])
    assert sub.subject_ids == [biology.id]
    db.set_category_subjects(sub.id, [])
    assert db.category(sub.id).subjects == []


def test_rename_subject(db, tree):
    db.rename_subject(tree["physics"], "Physics (Advanced)")
    assert db.subject(tree["physics"]).name == "Physics (Advanced)"


def test_rename_category(db, tree):
    db.rename_category(tree["adv_vu"], "Physics Series")
    assert db.category(tree["adv_vu"]).name == "Physics Series"


def test_wipe_catalogue_resets_everything(db, tree):
    db.add_test(payload(tree["adv_allen"]))
    db.set_setting("theme", "dark")
    db.wipe_catalogue()
    assert db.principals() == []
    assert db.categories() == []
    assert db.subjects() == []
    assert db.test_count() == 0
    # preferences survive a catalogue reset
    assert db.get_setting("theme") == "dark"

    # and you can rebuild from scratch afterwards
    fresh = db.create_principal("Aptitude")
    sub = db.create_subcategory("Section A", fresh.id)
    db.add_test(payload(sub.id))
    assert db.test_count() == 1


# --------------------------------------------------------------------------- #
# Settings & persistence
# --------------------------------------------------------------------------- #
def test_settings_roundtrip(tmp_path):
    path = tmp_path / "s.db"
    db = Database(path)
    db.set_setting("theme", "dark")
    db.close()
    db2 = Database(path)
    assert db2.get_setting("theme") == "dark"
    db2.close()


def test_data_survives_reopen(tmp_path, db, tree):
    path = db.path
    db.add_test(payload(tree["adv_allen"]))
    db.close()
    reopened = Database(path)
    assert reopened.test_count() == 1
    assert [p.name for p in reopened.principals()] == [
        "ISI", "JEE Advanced", "JEE Mains",
    ]
    reopened.close()


# --------------------------------------------------------------------------- #
# Backup / restore
# --------------------------------------------------------------------------- #
def test_backup_and_restore(db, tree, tmp_path):
    db.add_test(payload(tree["adv_allen"], test_name="Keep me"))
    backup = db.backup_to(tmp_path / "bk.db")
    assert backup.exists()

    db.add_test(payload(tree["adv_allen"], test_name="Temp"))
    db.delete_test(db.tests(search="Keep me")[0].id)
    assert db.test_count() == 1

    db.restore_from(backup)
    assert db.test_count() == 1
    assert db.tests()[0].test_name == "Keep me"
    assert db.path.with_suffix(".pre-restore.bak").exists()


def test_restore_rejects_non_database(db, tmp_path):
    bogus = tmp_path / "bogus.db"
    conn = sqlite3.connect(bogus)
    conn.execute("CREATE TABLE other(x)")
    conn.commit()
    conn.close()
    with pytest.raises(ValidationError):
        db.restore_from(bogus)
    assert db.test_count() == 0


# --------------------------------------------------------------------------- #
# v1 -> v2 migration (an existing user's database is preserved)
# --------------------------------------------------------------------------- #
def _build_v1_database(path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE categories (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            key           TEXT UNIQUE NOT NULL,
            name          TEXT NOT NULL,
            parent_id     INTEGER REFERENCES categories(id) ON DELETE CASCADE,
            root_key      TEXT NOT NULL,
            category_type TEXT NOT NULL DEFAULT 'full',
            sort_order    INTEGER NOT NULL DEFAULT 0,
            is_builtin    INTEGER NOT NULL DEFAULT 0,
            archived      INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE tests (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id       INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            subject           TEXT,
            test_name         TEXT NOT NULL,
            test_date         TEXT NOT NULL,
            total_marks       REAL NOT NULL,
            obtained_marks    REAL NOT NULL,
            total_questions   INTEGER NOT NULL,
            correct           INTEGER NOT NULL,
            incorrect         INTEGER NOT NULL,
            time_taken_min    REAL,
            rank              INTEGER,
            percentile        REAL,
            remarks           TEXT,
            created_at        TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO meta(key, value) VALUES('schema_version', '1');
        INSERT INTO categories(key,name,parent_id,root_key,category_type,sort_order,is_builtin)
            VALUES('jee_main','JEE Main',NULL,'jee_main','mixed',10,1),
                  ('jee_advanced','JEE Advanced',NULL,'jee_advanced','mixed',20,1),
                  ('isi','ISI',NULL,'isi','mixed',30,1);
        INSERT INTO categories(key,name,parent_id,root_key,category_type,sort_order,is_builtin)
            VALUES('allen','Allen Full Mocks',(SELECT id FROM categories WHERE key='jee_main'),'jee_main','full',10,1),
                  ('vinay','Vinay Uppal Tests',(SELECT id FROM categories WHERE key='jee_advanced'),'jee_advanced','mixed',10,1);
        INSERT INTO categories(key,name,parent_id,root_key,category_type,sort_order,is_builtin)
            VALUES('vinay_physics','Physics',(SELECT id FROM categories WHERE key='vinay'),'jee_advanced','subject',10,1),
                  ('vinay_maths','Mathematics',(SELECT id FROM categories WHERE key='vinay'),'jee_advanced','subject',20,1),
                  ('allen_advanced','Allen Full Mocks',(SELECT id FROM categories WHERE key='jee_advanced'),'jee_advanced','full',20,1);
        """
    )
    conn.execute(
        "INSERT INTO tests(category_id, subject, test_name, test_date, total_marks, "
        "obtained_marks, total_questions, correct, incorrect, rank, percentile) "
        "VALUES((SELECT id FROM categories WHERE key='vinay_physics'),'Physics',"
        "'Legacy Physics 1','2026-01-10',100,64,25,18,5,120,88.5)"
    )
    conn.commit()
    conn.close()


def test_migrates_v1_database_preserving_records(tmp_path):
    path = tmp_path / "v1.db"
    _build_v1_database(path)

    db = Database(path)
    try:
        assert int(db.get_setting("schema_version")) == SCHEMA_VERSION
        # an upgrade keeps the user's existing tracks, their tests, and creates
        # only the subjects those tests actually used
        assert len(db.principals()) == 3
        assert [s.name for s in db.subjects()] == ["Physics"]
        assert db.test_count() == 1

        moved = db.all_tests()[0]
        assert moved.test_name == "Legacy Physics 1"
        assert moved.rank_text == "120"
        # the test now lives on a real subcategory, not on a third-level node
        parent = db.category(moved.category_id)
        assert parent is not None and parent.parent_id is not None
        assert parent.name == "Physics"
        assert moved.subjects and moved.subjects[0].subject_name == "Physics"

        cols = {r["name"] for r in db.conn.execute("PRAGMA table_info(tests)")}
        assert {"test_time_min", "participants"} <= cols
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def test_csv_export_import_roundtrip(db, tree, tmp_path):
    db.add_test(
        payload(tree["adv_vu"], test_name="Physics 1", test_time_min=180,
                rank=12, participants=900)
    )
    db.add_test(payload(tree["main_allen"], test_name="Main 1"))
    out = io_csv.export_csv(db, tmp_path / "export.csv")
    text = out.read_text(encoding="utf-8-sig")
    assert "Physics 1" in text and "category_path" in text
    assert "participants" in text.splitlines()[0]

    fresh = Database(tmp_path / "fresh.db")
    result = io_csv.import_csv(fresh, out)
    assert result.imported == 2
    assert not result.issues
    assert {t.test_name for t in fresh.tests()} == {"Physics 1", "Main 1"}
    imported = next(t for t in fresh.tests() if t.test_name == "Physics 1")
    assert imported.test_time_min == pytest.approx(180)
    assert imported.rank_text == "12/900"
    fresh.close()


def test_csv_import_reports_bad_rows(db, tmp_path):
    csv_file = tmp_path / "bad.csv"
    csv_file.write_text(
        "date,test_name,category,total_marks,obtained_marks,total_questions,correct,incorrect\n"
        "2026-01-01,Good,JEE Mains / Allen Full Mocks,100,50,30,10,5\n"
        "not-a-date,Bad,JEE Mains / Allen Full Mocks,100,50,30,10,5\n"
        "2026-01-02,Bad2,JEE Mains / Allen Full Mocks,100,50,30,40,5\n",
        encoding="utf-8",
    )
    result = io_csv.import_csv(db, csv_file)
    assert result.imported == 0
    assert len(result.issues) == 2
    assert db.test_count() == 0


def test_csv_import_creates_missing_structure(db, tmp_path):
    csv_file = tmp_path / "custom.csv"
    csv_file.write_text(
        "date,test_name,category,total_marks,obtained_marks,total_questions,correct,incorrect\n"
        "2026-01-01,GT1,KVPY / Series A,180,120,54,30,10\n",
        encoding="utf-8",
    )
    result = io_csv.import_csv(db, csv_file)
    assert result.imported == 1
    assert result.created_categories == ["KVPY / Series A"]

    principals = {p.name: p for p in db.principals()}
    assert "KVPY" in principals
    assert [c.name for c in db.children(principals["KVPY"].id)] == ["Series A"]


def test_export_contains_derived_columns(db, tree, tmp_path):
    db.add_test(payload(tree["adv_allen"]))
    out = io_csv.export_csv(db, tmp_path / "x.csv")
    lines = out.read_text(encoding="utf-8-sig").splitlines()
    record = dict(zip(lines[0].split(","), lines[1].split(",")))
    assert record["percentage"] == "70.00"
    assert record["unattempted"] == "10"
    assert record["accuracy"] == "76.92"
