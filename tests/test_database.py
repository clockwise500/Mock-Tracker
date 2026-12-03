"""Database, validation, CSV and backup tests."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from mocktest_tracker import config, io_csv
from mocktest_tracker.database import (
    BUILTIN_CATEGORIES,
    Database,
    ValidationError,
    validate_test,
)


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def payload(**kw):
    base = {
        "category_id": 1,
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
def test_seed_creates_builtin_tree(db):
    roots = db.children(None)
    names = [c.name for c in roots]
    assert names == ["JEE Main", "JEE Advanced", "ISI"]
    advanced = db.category_by_key("jee_advanced")
    kids = [c.name for c in db.children(advanced.id)]
    assert "Vinay Uppal Tests" in kids
    assert "Allen Full Mocks" in kids
    vinay = db.category_by_key("vinay")
    subjects = [c.name for c in db.children(vinay.id)]
    assert subjects == ["Physics", "Mathematics"]


def test_builtin_seed_is_idempotent(tmp_path):
    path = tmp_path / "a.db"
    Database(path).close()
    db2 = Database(path)
    assert db2.conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == len(
        BUILTIN_CATEGORIES
    )
    db2.close()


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


def test_validation_accepts_all_correct():
    rec = validate_test(payload(correct=75, incorrect=0))
    assert rec.unattempted == 0


def test_validation_blank_optional_fields():
    rec = validate_test(
        payload(time_taken_min="", rank="", percentile="", remarks="")
    )
    assert rec.time_taken_min is None
    assert rec.rank is None
    assert rec.percentile is None
    assert rec.remarks is None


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


def test_category_filtering_includes_descendants(db):
    main = db.category_by_key("jee_main")
    vinay = db.category_by_key("vinay")
    physics = db.category_by_key("vinay_physics")
    maths = db.category_by_key("vinay_maths")
    db.add_test(payload(category_id=physics.id, test_name="P1"))
    db.add_test(payload(category_id=maths.id, test_name="M1"))
    assert len(db.tests(main.id)) == 0  # JEE Main holds no Vinay tests
    assert len(db.tests(vinay.id)) == 2
    assert len(db.tests(physics.id)) == 1
    subjects = {c.name for c in db.leaf_categories(vinay.id)}
    assert subjects == {"Physics", "Mathematics"}


def test_search_and_date_filters(db):
    db.add_test(payload(test_name="Algebra Drill", test_date="2026-01-05"))
    db.add_test(payload(test_name="Calculus Drill", test_date="2026-02-05"))
    assert len(db.tests(search="algebra")) == 1
    assert len(db.tests(start="2026-02-01")) == 1
    assert len(db.tests(end="2026-01-31")) == 1


# --------------------------------------------------------------------------- #
# Categories
# --------------------------------------------------------------------------- #
def test_create_custom_category_with_subjects(db):
    advanced = db.category_by_key("jee_advanced")
    cat = db.create_category("Sri Chaitanya", advanced.id, "subject",
                             extra_subjects=["Physics", "Chemistry"])
    kids = [c.name for c in db.children(cat.id)]
    assert kids == ["Physics", "Chemistry"]
    assert cat.category_type == "subject"
    assert not cat.is_builtin


def test_duplicate_category_name_rejected(db):
    advanced = db.category_by_key("jee_advanced")
    db.create_category("Dupe", advanced.id, "full")
    with pytest.raises(ValidationError):
        db.create_category("dupe", advanced.id, "full")


def test_add_subject_and_rename(db):
    vinay = db.category_by_key("vinay")
    chem = db.add_subject(vinay.id, "Chemistry")
    assert chem.name == "Chemistry"
    db.rename_category(chem.id, "Organic Chemistry")
    assert db.category(chem.id).name == "Organic Chemistry"


def test_builtin_category_cannot_be_deleted(db):
    with pytest.raises(ValidationError):
        db.delete_category(db.category_by_key("isi").id)


def test_delete_custom_category_cascades_tests(db):
    advanced = db.category_by_key("jee_advanced")
    cat = db.create_category("Temp", advanced.id, "full")
    db.add_test(payload(category_id=cat.id))
    assert db.test_count() == 1
    db.delete_category(cat.id)
    assert db.test_count() == 0


# --------------------------------------------------------------------------- #
# Settings persistence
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
def test_backup_and_restore(db, tmp_path, monkeypatch):
    db.add_test(payload(test_name="Keep me"))
    backup = db.backup_to(tmp_path / "bk.db")
    assert backup.exists()

    # corrupt the live state by adding then deleting everything
    db.add_test(payload(test_name="Temp"))
    db.delete_test(db.tests(search="Keep me")[0].id)
    assert db.test_count() == 1

    db.restore_from(backup)
    assert db.test_count() == 1
    assert db.tests()[0].test_name == "Keep me"

    # safety copy of the pre-restore state was written
    assert db.path.with_suffix(".pre-restore.bak").exists()

    # and the restored data survives a real reopen
    db.close()
    reopened = Database(db.path)
    assert reopened.tests()[0].test_name == "Keep me"
    reopened.close()


def test_restore_rejects_non_database(db, tmp_path, monkeypatch):
    bogus = tmp_path / "bogus.db"
    conn = sqlite3.connect(bogus)
    conn.execute("CREATE TABLE other(x)")
    conn.commit()
    conn.close()
    with pytest.raises(ValidationError):
        db.restore_from(bogus)
    assert db.test_count() == 0


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def test_csv_export_import_roundtrip(db, tmp_path):
    physics = db.category_by_key("vinay_physics")
    db.add_test(payload(category_id=physics.id, test_name="Physics 1"))
    db.add_test(payload(category_id=1, test_name="JEE Main 1"))
    out = io_csv.export_csv(db, tmp_path / "export.csv")
    text = out.read_text(encoding="utf-8-sig")
    assert "Physics 1" in text and "category_path" in text

    fresh = Database(tmp_path / "fresh.db")
    result = io_csv.import_csv(fresh, out)
    assert result.imported == 2
    assert not result.issues
    names = {t.test_name for t in fresh.tests()}
    assert names == {"Physics 1", "JEE Main 1"}
    fresh.close()


def test_csv_import_reports_bad_rows(db, tmp_path):
    csv_file = tmp_path / "bad.csv"
    csv_file.write_text(
        "date,test_name,category,total_marks,obtained_marks,total_questions,correct,incorrect\n"
        "2026-01-01,Good,JEE Main,100,50,30,10,5\n"
        "not-a-date,Bad,JEE Main,100,50,30,10,5\n"
        "2026-01-02,Bad2,JEE Main,100,50,30,40,5\n",
        encoding="utf-8",
    )
    result = io_csv.import_csv(db, csv_file)
    assert result.imported == 0
    assert len(result.issues) == 2
    assert db.test_count() == 0


def test_csv_import_creates_missing_category(db, tmp_path):
    csv_file = tmp_path / "custom.csv"
    csv_file.write_text(
        "date,test_name,category,total_marks,obtained_marks,total_questions,correct,incorrect\n"
        "2026-01-01,GT1,JEE Advanced / New Series,180,120,54,30,10\n",
        encoding="utf-8",
    )
    result = io_csv.import_csv(db, csv_file)
    assert result.imported == 1
    assert result.created_categories == ["JEE Advanced / New Series"]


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
