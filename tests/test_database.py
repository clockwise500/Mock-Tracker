"""Database, validation, CSV, subjects and backup tests (schema v2)."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from mocktest_tracker import io_csv
from mocktest_tracker.database import (
    Database,
    TestSubject,
    ValidationError,
    validate_test,
)


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def sub_id(db: Database, key: str) -> int:
    return db.category_by_key(key).id


def payload(**kw):
    base = {
        "category_id": 2,
        "test_name": "Mock 1",
        "test_date": "2026-03-01",
        "total_marks": 300,
        "obtained_marks": 210,
        "total_questions": 75,
        "correct": 50,
        "incorrect": 15,
    }
    base.update(kw)
    return base


# --------------------------------------------------------------------------- #
# Schema / seed
# --------------------------------------------------------------------------- #
def test_seed_creates_requested_tree(db):
    tree = []
    for principal in db.principals():
        kids = [
            (c.name, [s.name for s in c.subjects])
            for c in db.children(principal.id)
        ]
        tree.append((principal.name, kids))
    assert tree == [
        ("ISI", [("RSM", ["Math (Non routine)"])]),
        (
            "JEE Advanced",
            [
                ("Allen Full Mocks", ["Maths", "Physics", "Chemistry"]),
                ("VU Mocks", ["Physics"]),
            ],
        ),
        ("JEE Mains", [("Allen Full Mocks", ["Maths", "Physics", "Chemistry"])]),
    ]


def test_seed_subjects(db):
    names = [s.name for s in db.subjects()]
    assert names == ["Maths", "Physics", "Chemistry", "Math (Non routine)"]


def test_seed_is_idempotent(tmp_path):
    path = tmp_path / "a.db"
    Database(path).close()
    db2 = Database(path)
    assert len(db2.principals()) == 3
    assert len(db2.categories()) == 7
    assert len(db2.subjects()) == 4
    db2.close()


def test_principals_do_not_accept_tests(db):
    for principal in db.principals():
        assert principal.is_principal
        assert not principal.accepts_tests
        for child in db.children(principal.id):
            assert not child.is_principal
            assert child.accepts_tests


def test_schema_version_is_current(db):
    assert int(db.get_setting("schema_version")) == 2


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
        validate_test(payload(**override))
    assert any(message in e for e in exc.value.errors)


def test_validation_accepts_decimal_and_negative_marks():
    rec = validate_test(payload(total_marks=180.5, obtained_marks=-7.5))
    assert rec.total_marks == pytest.approx(180.5)
    assert rec.obtained_marks == pytest.approx(-7.5)
    assert rec.percentage == pytest.approx(-7.5 / 180.5 * 100)


def test_validation_accepts_time_and_rank_pair():
    rec = validate_test(
        payload(time_taken_min="115.5", test_time_min="180", rank="42", participants="12500")
    )
    assert rec.time_taken_min == pytest.approx(115.5)
    assert rec.test_time_min == pytest.approx(180)
    assert rec.rank_text == "42/12,500"


def test_validation_blank_optional_fields():
    rec = validate_test(
        payload(
            time_taken_min="", test_time_min="", rank="", participants="",
            percentile="", remarks="",
        )
    )
    assert rec.time_taken_min is None
    assert rec.test_time_min is None
    assert rec.rank is None
    assert rec.participants is None
    assert rec.percentile is None
    assert rec.remarks is None
    assert rec.rank_text == "—"


def test_validation_rank_without_participants():
    rec = validate_test(payload(rank="7"))
    assert rec.rank_text == "7"


def test_subject_rows_validation():
    with pytest.raises(ValidationError) as exc:
        validate_test(
            payload(
                subjects=[
                    {
                        "subject_id": 1,
                        "subject_name": "Maths",
                        "total_marks": 100,
                        "obtained_marks": 60,
                        "total_questions": 25,
                        "correct": 20,
                        "incorrect": 10,
                    }
                ]
            )
        )
    assert any("cannot exceed" in e for e in exc.value.errors)


def test_subject_rows_accepted():
    rec = validate_test(
        payload(
            subjects=[
                {
                    "subject_id": 1,
                    "subject_name": "Maths",
                    "total_marks": 100,
                    "obtained_marks": 71,
                    "total_questions": 25,
                    "correct": 20,
                    "incorrect": 3,
                },
                {
                    "subject_id": 2,
                    "subject_name": "Physics",
                    "total_marks": 100,
                    "obtained_marks": 66,
                    "total_questions": 25,
                    "correct": 18,
                    "incorrect": 2,
                },
            ]
        )
    )
    assert len(rec.subjects) == 2
    assert rec.subjects[0].unattempted == 2
    assert rec.subject == "Maths, Physics"


# --------------------------------------------------------------------------- #
# CRUD
# --------------------------------------------------------------------------- #
def test_add_and_read_test(db):
    rec = db.add_test(payload())
    assert rec.id is not None
    fetched = db.test(rec.id)
    assert fetched.test_name == "Mock 1"
    assert fetched.unattempted == 10
    assert fetched.percentage == pytest.approx(70.0)


def test_update_test(db):
    rec = db.add_test(payload())
    updated = db.update_test(rec.id, payload(obtained_marks=240, correct=60, incorrect=10))
    assert updated.obtained_marks == 240
    assert updated.percentage == pytest.approx(80.0)
    assert updated.unattempted == 5
    assert db.test_count() == 1


def test_delete_test(db):
    rec = db.add_test(payload())
    db.delete_test(rec.id)
    assert db.test(rec.id) is None
    assert db.test_count() == 0


def test_search_and_date_filters(db):
    db.add_test(payload(test_name="Algebra Drill", test_date="2026-01-05"))
    db.add_test(payload(test_name="Calculus Drill", test_date="2026-02-05"))
    assert len(db.tests(search="algebra")) == 1
    assert len(db.tests(start="2026-02-01")) == 1
    assert len(db.tests(end="2026-01-31")) == 1


def test_subtree_filtering(db):
    adv_allen = sub_id(db, "adv_allen")
    adv_vu = sub_id(db, "adv_vu")
    jee_advanced = sub_id(db, "jee_advanced")
    jee_main = sub_id(db, "jee_main")
    db.add_test(payload(category_id=adv_allen, test_name="A1"))
    db.add_test(payload(category_id=adv_vu, test_name="V1"))
    assert len(db.tests(jee_advanced)) == 2
    assert len(db.tests(jee_main)) == 0
    assert len(db.tests(adv_vu)) == 1
    leaves = {c.name for c in db.leaf_categories(jee_advanced)}
    assert leaves == {"Allen Full Mocks", "VU Mocks"}


# --------------------------------------------------------------------------- #
# Per-subject breakdown
# --------------------------------------------------------------------------- #
def test_subject_rows_persist(db):
    maths = db.subject_by_name("Maths")
    physics = db.subject_by_name("Physics")
    rec = db.add_test(
        payload(
            category_id=sub_id(db, "adv_allen"),
            subjects=[
                {
                    "subject_id": maths.id, "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 80,
                    "total_questions": 25, "correct": 21, "incorrect": 2,
                },
                {
                    "subject_id": physics.id, "subject_name": "Physics",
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


def test_update_replaces_subject_rows(db):
    maths = db.subject_by_name("Maths")
    rec = db.add_test(
        payload(
            subjects=[
                {
                    "subject_id": maths.id, "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 50,
                    "total_questions": 10, "correct": 5, "incorrect": 1,
                }
            ]
        )
    )
    db.update_test(
        rec.id,
        payload(
            subjects=[
                {
                    "subject_id": maths.id, "subject_name": "Maths",
                    "total_marks": 100, "obtained_marks": 90,
                    "total_questions": 10, "correct": 9, "incorrect": 1,
                }
            ]
        ),
    )
    assert db.test(rec.id).subjects[0].obtained_marks == 90


def test_subject_entries_attribution(db):
    maths = db.subject_by_name("Maths")
    adv_allen = sub_id(db, "adv_allen")
    main_allen = sub_id(db, "main_allen")
    row = {
        "subject_id": maths.id, "subject_name": "Maths",
        "total_marks": 100, "obtained_marks": 70,
        "total_questions": 25, "correct": 18, "incorrect": 4,
    }
    db.add_test(payload(category_id=adv_allen, test_name="Adv Mock", subjects=[row]))
    db.add_test(
        payload(
            category_id=main_allen, test_name="Main Mock", test_date="2026-04-01",
            subjects=[row],
        )
    )
    entries = db.subject_entries(maths.id)
    assert len(entries) == 2
    names = {rec.test_name for rec, _ in entries}
    assert names == {"Adv Mock", "Main Mock"}
    assert all(isinstance(entry, TestSubject) for _, entry in entries)
    counts = db.subject_entry_counts()
    assert counts[maths.id] == 2

    # date filtering on attribution
    ranged = db.subject_entries(maths.id, start="2026-04-01")
    assert [rec.test_name for rec, _ in ranged] == ["Main Mock"]


def test_subject_statistics_reusable_with_stats(db):
    from mocktest_tracker import stats

    maths = db.subject_by_name("Maths")
    row = {
        "subject_id": maths.id, "subject_name": "Maths",
        "total_marks": 100, "obtained_marks": 60,
        "total_questions": 20, "correct": 12, "incorrect": 4,
    }
    db.add_test(payload(subjects=[row]))
    db.add_test(payload(test_date="2026-05-01", subjects=[{**row, "obtained_marks": 80}]))
    entries = db.subject_entries(maths.id)
    synthetic = [
        __import__("mocktest_tracker.database", fromlist=["TestRecord"]).TestRecord(
            category_id=rec.category_id,
            test_name=rec.test_name,
            test_date=rec.test_date,
            total_marks=e.total_marks,
            obtained_marks=e.obtained_marks,
            total_questions=e.total_questions,
            correct=e.correct,
            incorrect=e.incorrect,
        )
        for rec, e in entries
    ]
    summary = stats.summarise(synthetic)
    assert summary.count == 2
    assert summary.avg_percentage == pytest.approx(70.0)


# --------------------------------------------------------------------------- #
# Categories & subjects management
# --------------------------------------------------------------------------- #
def test_create_principal_and_subcategory(db):
    principal = db.create_principal("KVPY")
    assert principal.is_principal
    math = db.subject_by_name("Maths")
    sub = db.create_subcategory("KVPY Mocks", principal.id, subject_ids=[math.id])
    assert sub.parent_id == principal.id
    assert [s.name for s in sub.subjects] == ["Maths"]
    assert "KVPY" in [p.name for p in db.principals()]


def test_duplicate_names_rejected(db):
    principal = db.create_principal("KVPY")
    with pytest.raises(ValidationError):
        db.create_principal("kvpy")
    db.create_subcategory("Series A", principal.id)
    with pytest.raises(ValidationError):
        db.create_subcategory("series a", principal.id)


def test_create_subject_and_assign(db):
    subject = db.create_subject("Biology")
    assert subject.name == "Biology"
    assert "Biology" in [s.name for s in db.subjects()]
    principal = db.category_by_key("isi")
    sub = db.create_subcategory("Bio Mocks", principal.id, subject_ids=[subject.id])
    assert sub.subject_ids == [subject.id]
    db.set_category_subjects(sub.id, [])
    assert db.category(sub.id).subjects == []


def test_rename_subject(db):
    subject = db.subject_by_name("Physics")
    db.rename_subject(subject.id, "Physics (Adv)")
    assert db.subject(subject.id).name == "Physics (Adv)"


def test_delete_category_cascades_tests(db):
    principal = db.create_principal("Temp Principal")
    cat = db.create_subcategory("Temp Sub", principal.id)
    db.add_test(payload(category_id=cat.id))
    assert db.test_count() == 1
    db.delete_category(cat.id)
    assert db.test_count() == 0


def test_builtin_category_cannot_be_deleted(db):
    with pytest.raises(ValidationError):
        db.delete_category(sub_id(db, "isi"))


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


def test_data_survives_reopen(tmp_path):
    path = tmp_path / "persist.db"
    db = Database(path)
    db.add_test(payload())
    db.close()
    db2 = Database(path)
    assert db2.test_count() == 1
    db2.close()


# --------------------------------------------------------------------------- #
# Backup / restore
# --------------------------------------------------------------------------- #
def test_backup_and_restore(db, tmp_path):
    db.add_test(payload(test_name="Keep me"))
    backup = db.backup_to(tmp_path / "bk.db")
    assert backup.exists()

    db.add_test(payload(test_name="Temp"))
    db.delete_test(db.tests(search="Keep me")[0].id)
    assert db.test_count() == 1

    db.restore_from(backup)
    assert db.test_count() == 1
    assert db.tests()[0].test_name == "Keep me"
    assert db.path.with_suffix(".pre-restore.bak").exists()

    db.close()
    reopened = Database(db.path)
    assert reopened.tests()[0].test_name == "Keep me"
    reopened.close()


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
# v1 -> v2 migration
# --------------------------------------------------------------------------- #
def _build_v1_database(path) -> None:
    """Recreate the exact v1 schema/seed so the migration path is exercised."""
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
        "'VU Physics 1','2026-01-10',100,64,25,18,5,120,88.5)"
    )
    conn.commit()
    conn.close()


def test_migrates_v1_database(tmp_path):
    path = tmp_path / "v1.db"
    _build_v1_database(path)

    db = Database(path)
    try:
        assert int(db.get_setting("schema_version")) == 2

        subjects = [s.name for s in db.subjects()]
        assert subjects == ["Maths", "Physics", "Chemistry", "Math (Non routine)"]

        names = [p.name for p in db.principals()]
        assert names == ["ISI", "JEE Advanced", "JEE Mains"]

        # the v1 leaf tests are re-homed onto the new subject-holding subcategory
        vu = db.category_by_key("adv_vu")
        assert vu is not None and vu.name == "VU Mocks"
        # the legacy Vinay Uppal subject leaves collapse into subject mappings
        assert "Physics" in [s.name for s in vu.subjects]
        moved = db.tests(vu.id)
        assert len(moved) == 1
        assert moved[0].test_name == "VU Physics 1"
        assert moved[0].rank_text == "120"

        # new columns exist and are writable
        cols = {r["name"] for r in db.conn.execute("PRAGMA table_info(tests)")}
        assert {"test_time_min", "participants"} <= cols

        db.update_test(moved[0].id, {**payload(category_id=vu.id, rank=5, participants=50,
                                                test_time_min=180) , "test_name": "VU 1"})
        assert db.test(moved[0].id).rank_text == "5/50"
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def test_csv_export_import_roundtrip(db, tmp_path):
    vu = sub_id(db, "adv_vu")
    db.add_test(payload(category_id=vu, test_name="Physics 1", test_time_min=180,
                        rank=12, participants=900))
    db.add_test(payload(category_id=sub_id(db, "main_allen"), test_name="JEE Main 1"))
    out = io_csv.export_csv(db, tmp_path / "export.csv")
    text = out.read_text(encoding="utf-8-sig")
    assert "Physics 1" in text and "category_path" in text
    assert "participants" in text.splitlines()[0]

    fresh = Database(tmp_path / "fresh.db")
    result = io_csv.import_csv(fresh, out)
    assert result.imported == 2
    assert not result.issues
    names = {t.test_name for t in fresh.tests()}
    assert names == {"Physics 1", "JEE Main 1"}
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


def test_csv_import_creates_missing_principal_and_subcategory(db, tmp_path):
    csv_file = tmp_path / "custom.csv"
    csv_file.write_text(
        "date,test_name,category,total_marks,obtained_marks,total_questions,correct,incorrect\n"
        "2026-01-01,GT1,KVPY / Series A,180,120,54,30,10\n",
        encoding="utf-8",
    )
    result = io_csv.import_csv(db, csv_file)
    assert result.imported == 1
    assert result.created_categories == ["KVPY / Series A"]
    assert "KVPY" in [p.name for p in db.principals()]
    principals = {p.name: p for p in db.principals()}
    assert "KVPY" in principals
    kids = [c.name for c in db.children(principals["KVPY"].id)]
    assert kids == ["Series A"]


def test_export_contains_derived_columns(db, tmp_path):
    db.add_test(payload())
    out = io_csv.export_csv(db, tmp_path / "x.csv")
    lines = out.read_text(encoding="utf-8-sig").splitlines()
    header = lines[0].split(",")
    row = lines[1].split(",")
    record = dict(zip(header, row))
    assert record["percentage"] == "70.00"
    assert record["unattempted"] == "10"
    assert record["accuracy"] == "76.92"
