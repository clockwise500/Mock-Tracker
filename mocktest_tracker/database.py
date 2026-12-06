"""SQLite persistence for MockTest Tracker 2.0.

Model
-----
* **Principal categories** (``parent_id IS NULL``) are the top level of the
  user's own tree — whatever grouping makes sense to them (a course, a school
  year, an exam family, a subject area…).  A brand-new database starts with
  **none**: the user creates every category themselves.
* **Subcategories** live under a principal and are the things that hold tests.
* **Subjects** are a first-class table; the user creates them (a new database
  ships with no subjects either).  Each subcategory declares which subjects
  it logs via ``category_subjects``.
* A test stores its *overall* numbers (used by the mock dashboards) plus one
  ``test_subjects`` row per subject it actually covered.  Subject statistics are
  computed from those rows, which is what gives full attribution back to the
  individual mock test.

Derived values (percentage, accuracy, unattempted) are never stored.
"""

from __future__ import annotations

import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

from . import config

SCHEMA_VERSION = 3

CATEGORY_TYPES = ("full", "subject", "mixed")
SUBJECT_COLORS = [
    "#4F46E5",
    "#0E9F6E",
    "#F59E0B",
    "#2563EB",
    "#DB2777",
    "#7C3AED",
    "#0891B2",
    "#65A30D",
]


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #
@dataclass
class Subject:
    id: int
    key: str
    name: str
    color: str = "#4F46E5"
    sort_order: int = 0
    archived: bool = False


@dataclass
class Category:
    id: int
    key: str
    name: str
    parent_id: int | None
    root_key: str
    category_type: str
    sort_order: int = 0
    is_builtin: bool = False
    archived: bool = False
    subject_ids: list[int] = field(default_factory=list)
    subjects: list[Subject] = field(default_factory=list)
    children: list["Category"] = field(default_factory=list)

    @property
    def is_principal(self) -> bool:
        return self.parent_id is None

    @property
    def accepts_tests(self) -> bool:
        """Only subcategories (leaf, non-principal) hold tests."""
        return self.parent_id is not None


@dataclass
class TestSubject:
    __test__ = False  # not a pytest test class despite the name

    subject_id: int
    subject_name: str = ""
    total_marks: float = 0.0
    obtained_marks: float = 0.0
    total_questions: int = 0
    correct: int = 0
    incorrect: int = 0

    @property
    def unattempted(self) -> int:
        return max(0, self.total_questions - self.correct - self.incorrect)

    @property
    def percentage(self) -> float:
        return (self.obtained_marks / self.total_marks * 100.0) if self.total_marks > 0 else 0.0

    @property
    def accuracy(self) -> float | None:
        attempted = self.correct + self.incorrect
        return (self.correct / attempted * 100.0) if attempted else None


@dataclass
class TestRecord:
    id: int | None = None
    category_id: int = 0
    subject: str | None = None
    test_name: str = ""
    test_date: str = ""
    total_marks: float = 0.0
    obtained_marks: float = 0.0
    total_questions: int = 0
    correct: int = 0
    incorrect: int = 0
    time_taken_min: float | None = None
    test_time_min: float | None = None
    rank: int | None = None
    participants: int | None = None
    percentile: float | None = None
    remarks: str | None = None
    created_at: str = ""
    updated_at: str = ""
    subjects: list[TestSubject] = field(default_factory=list)

    # ---------------------------------------------------------------- helpers
    @property
    def unattempted(self) -> int:
        return max(0, self.total_questions - self.correct - self.incorrect)

    @property
    def percentage(self) -> float:
        return (self.obtained_marks / self.total_marks * 100.0) if self.total_marks > 0 else 0.0

    @property
    def accuracy(self) -> float | None:
        attempted = self.correct + self.incorrect
        return (self.correct / attempted * 100.0) if attempted else None

    @property
    def attempt_rate(self) -> float:
        return ((self.correct + self.incorrect) / self.total_questions * 100.0) \
            if self.total_questions > 0 else 0.0

    @property
    def date_obj(self) -> date:
        try:
            return date.fromisoformat(self.test_date)
        except ValueError:
            return date.today()

    @property
    def rank_text(self) -> str:
        if self.rank and self.participants:
            return f"{self.rank:,}/{self.participants:,}"
        if self.rank:
            return f"{self.rank:,}"
        return "—"


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
class ValidationError(ValueError):
    """Raised when input is invalid; the message is user facing."""

    def __init__(self, errors: Sequence[str] | str):
        if isinstance(errors, str):
            errors = [errors]
        self.errors = list(errors)
        super().__init__("\n".join(f"• {e}" for e in self.errors))


def _clean_float(value: Any, label: str, *, allow_none: bool = False) -> float | None:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if allow_none:
            return None
        raise ValidationError(f"{label} is required.")
    if isinstance(value, bool):
        raise ValidationError(f"{label} must be a number.")
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a number.") from None


def _clean_int(value: Any, label: str, *, allow_none: bool = False) -> int | None:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if allow_none:
            return None
        raise ValidationError(f"{label} is required.")
    if isinstance(value, bool):
        raise ValidationError(f"{label} must be a whole number.")
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a whole number.") from None
    if f != int(f):
        raise ValidationError(f"{label} must be a whole number.")
    return int(f)


def _validate_subject_rows(rows: Sequence[dict[str, Any]], errors: list[str]) -> list[TestSubject]:
    out: list[TestSubject] = []
    for idx, row in enumerate(rows, start=1):
        name = str(row.get("subject_name") or row.get("name") or f"Subject {idx}")
        try:
            total_marks = float(row.get("total_marks") or 0)
            obtained = float(row.get("obtained_marks") or 0)
            total_q = int(float(row.get("total_questions") or 0))
            correct = int(float(row.get("correct") or 0))
            incorrect = int(float(row.get("incorrect") or 0))
        except (TypeError, ValueError):
            errors.append(f"{name}: marks and question counts must be numbers.")
            continue
        if total_marks < 0:
            errors.append(f"{name}: total marks cannot be negative.")
        if total_q < 0 or correct < 0 or incorrect < 0:
            errors.append(f"{name}: question counts cannot be negative.")
        if correct + incorrect > total_q:
            errors.append(f"{name}: correct + incorrect cannot exceed its total questions.")
        out.append(
            TestSubject(
                subject_id=int(row.get("subject_id") or 0),
                subject_name=name,
                total_marks=total_marks,
                obtained_marks=obtained,
                total_questions=total_q,
                correct=correct,
                incorrect=incorrect,
            )
        )
    return out


def validate_test(data: dict[str, Any]) -> TestRecord:
    """Validate a raw mapping and return a populated :class:`TestRecord`."""
    errors: list[str] = []

    def safe(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValidationError as exc:
            errors.extend(exc.errors)
            return None

    name = str(data.get("test_name") or "").strip()
    if not name:
        errors.append("Test name / number is required.")

    raw_date = str(data.get("test_date") or "").strip()
    test_date = ""
    if not raw_date:
        errors.append("Date of the test is required.")
    else:
        try:
            test_date = date.fromisoformat(raw_date).isoformat()
        except ValueError:
            errors.append("Date must be a valid date (YYYY-MM-DD).")

    total_marks = safe(_clean_float, data.get("total_marks"), "Total marks")
    obtained = safe(_clean_float, data.get("obtained_marks"), "Obtained marks")
    total_q = safe(_clean_int, data.get("total_questions"), "Total questions")
    correct = safe(_clean_int, data.get("correct"), "Correct questions")
    incorrect = safe(_clean_int, data.get("incorrect"), "Incorrect questions")

    time_taken = safe(_clean_float, data.get("time_taken_min"), "Time taken", allow_none=True)
    test_time = safe(_clean_float, data.get("test_time_min"), "Test time", allow_none=True)
    rank = safe(_clean_int, data.get("rank"), "Rank", allow_none=True)
    participants = safe(_clean_int, data.get("participants"), "Total attempted", allow_none=True)
    percentile = safe(_clean_float, data.get("percentile"), "Percentile", allow_none=True)

    if total_marks is not None and total_marks <= 0:
        errors.append("Total marks must be greater than zero.")
    if total_q is not None and total_q < 0:
        errors.append("Total questions cannot be negative.")
    if correct is not None and correct < 0:
        errors.append("Correct questions cannot be negative.")
    if incorrect is not None and incorrect < 0:
        errors.append("Incorrect questions cannot be negative.")
    if total_q is not None and correct is not None and incorrect is not None \
            and correct + incorrect > total_q:
        errors.append("Correct + Incorrect cannot exceed the total number of questions.")
    if percentile is not None and not (-0.01 <= percentile <= 100.01):
        errors.append("Percentile must be between 0 and 100.")
    if time_taken is not None and time_taken < 0:
        errors.append("Time taken cannot be negative.")
    if test_time is not None and test_time < 0:
        errors.append("Test time cannot be negative.")
    if rank is not None and rank < 1:
        errors.append("Rank must be a positive whole number.")
    if participants is not None and participants < 1:
        errors.append("Total attempted must be a positive whole number.")
    if rank is not None and participants is not None and rank > participants:
        errors.append("Rank cannot be greater than the total number who attempted.")

    subject_rows = _validate_subject_rows(data.get("subjects") or [], errors)

    if errors:
        raise ValidationError(errors)

    subjects_text = ", ".join(s.subject_name for s in subject_rows) or None
    return TestRecord(
        category_id=int(data.get("category_id") or 0),
        subject=(str(data["subject"]).strip() or None) if data.get("subject") else subjects_text,
        test_name=name,
        test_date=test_date,
        total_marks=float(total_marks),
        obtained_marks=float(obtained),
        total_questions=int(total_q),
        correct=int(correct),
        incorrect=int(incorrect),
        time_taken_min=time_taken,
        test_time_min=test_time,
        rank=rank,
        participants=participants,
        percentile=percentile,
        remarks=(str(data.get("remarks")).strip() or None) if data.get("remarks") else None,
        subjects=subject_rows,
    )


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #
def _migration_1(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS categories (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            key           TEXT UNIQUE NOT NULL,
            name          TEXT NOT NULL,
            parent_id     INTEGER REFERENCES categories(id) ON DELETE CASCADE,
            root_key      TEXT NOT NULL,
            category_type TEXT NOT NULL CHECK (category_type IN ('full','subject','mixed')),
            sort_order    INTEGER NOT NULL DEFAULT 0,
            is_builtin    INTEGER NOT NULL DEFAULT 0,
            archived      INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS tests (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id     INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            subject         TEXT,
            test_name       TEXT NOT NULL,
            test_date       TEXT NOT NULL,
            total_marks     REAL NOT NULL CHECK (total_marks > 0),
            obtained_marks  REAL NOT NULL,
            total_questions INTEGER NOT NULL CHECK (total_questions >= 0),
            correct         INTEGER NOT NULL CHECK (correct >= 0),
            incorrect       INTEGER NOT NULL CHECK (incorrect >= 0),
            time_taken_min  REAL,
            rank            INTEGER,
            percentile      REAL,
            remarks         TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
            CHECK (correct + incorrect <= total_questions)
        );
        CREATE INDEX IF NOT EXISTS idx_tests_category ON tests(category_id);
        CREATE INDEX IF NOT EXISTS idx_tests_date ON tests(test_date);
        """
    )


def _migration_2(conn: sqlite3.Connection) -> None:
    """Subjects become first-class; per-subject breakdown + richer test meta."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS subjects (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            key        TEXT UNIQUE NOT NULL,
            name       TEXT NOT NULL,
            color      TEXT NOT NULL DEFAULT '#4F46E5',
            sort_order INTEGER NOT NULL DEFAULT 0,
            archived   INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS category_subjects (
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            subject_id  INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            PRIMARY KEY (category_id, subject_id)
        );
        CREATE TABLE IF NOT EXISTS test_subjects (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            test_id         INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
            subject_id      INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            total_marks     REAL NOT NULL DEFAULT 0,
            obtained_marks  REAL NOT NULL DEFAULT 0,
            total_questions INTEGER NOT NULL DEFAULT 0,
            correct         INTEGER NOT NULL DEFAULT 0,
            incorrect       INTEGER NOT NULL DEFAULT 0,
            UNIQUE(test_id, subject_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ts_test ON test_subjects(test_id);
        CREATE INDEX IF NOT EXISTS idx_ts_subject ON test_subjects(subject_id);
        """
    )
    for column, decl in (("test_time_min", "REAL"), ("participants", "INTEGER")):
        existing = {r["name"] for r in conn.execute("PRAGMA table_info(tests)")}
        if column not in existing:
            conn.execute(f"ALTER TABLE tests ADD COLUMN {column} {decl}")

    # ---- legacy (v1) data: restructure into principals + subcategories ----
    # A brand-new database must be **completely empty**: no categories and no
    # subjects.  Only a database that already holds records is converted, so
    # nothing a user logged is ever lost.
    has_legacy_data = (
        conn.execute("SELECT COUNT(*) c FROM categories").fetchone()["c"] > 0
    )
    if not has_legacy_data:
        return

    def ensure_subject(name: str) -> int | None:
        name = (name or "").strip()
        if not name:
            return None
        row = conn.execute(
            "SELECT id FROM subjects WHERE lower(name) = lower(?)", (name,)
        ).fetchone()
        if row:
            return int(row["id"])
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "subject"
        key = f"{slug}_{int(time.time() * 1000) % 1000000}"
        total = conn.execute("SELECT COUNT(*) c FROM subjects").fetchone()["c"]
        cur = conn.execute(
            "INSERT INTO subjects(key, name, color, sort_order) VALUES(?,?,?,?)",
            (key, name, SUBJECT_COLORS[total % len(SUBJECT_COLORS)], (total + 1) * 10),
        )
        return int(cur.lastrowid)

    def ensure_subcategory(parent: sqlite3.Row, name: str) -> int:
        row = conn.execute(
            "SELECT id FROM categories WHERE parent_id = ? AND lower(name) = lower(?)",
            (parent["id"], name),
        ).fetchone()
        if row:
            return int(row["id"])
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "sub"
        key = f"{parent['key']}_{slug}_{int(time.time() * 1000) % 1000000}"
        order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 10 o FROM categories WHERE parent_id = ?",
            (parent["id"],),
        ).fetchone()["o"]
        cur = conn.execute(
            "INSERT INTO categories(key, name, parent_id, root_key, category_type, "
            "sort_order, is_builtin, archived) VALUES(?,?,?,?,?,?,1,0)",
            (key, name, parent["id"], parent["root_key"], "full", order),
        )
        return int(cur.lastrowid)

    # v1 allowed tests on any level of the tree.  v2 only allows them on a
    # subcategory, so every category that holds tests is preserved by creating
    # (or reusing) a direct child of its principal and moving the rows there.
    for root in list(conn.execute("SELECT * FROM categories WHERE parent_id IS NULL")):
        holders = conn.execute(
            "SELECT c.* FROM categories c WHERE c.root_key = ? AND EXISTS "
            "(SELECT 1 FROM tests t WHERE t.category_id = c.id) "
            "ORDER BY c.sort_order, c.id",
            (root["root_key"],),
        ).fetchall()
        targets: set[int] = set()
        for holder in holders:
            # A principal that held tests directly gets an explicit "General"
            # subcategory; anything else keeps its own name.
            name = "General" if holder["id"] == root["id"] else holder["name"]
            target = ensure_subcategory(root, name)
            if holder["id"] != target:
                conn.execute(
                    "UPDATE tests SET category_id = ? WHERE category_id = ?",
                    (target, holder["id"]),
                )
            conn.execute(
                "UPDATE categories SET category_type = 'full' WHERE id = ?", (target,)
            )
            targets.add(target)

            # subjects implied by the migrated rows keep subject stats working
            used = [
                r["subject"]
                for r in conn.execute(
                    "SELECT DISTINCT subject FROM tests WHERE category_id = ? "
                    "AND subject IS NOT NULL AND trim(subject) <> ''",
                    (target,),
                )
            ]
            for subject_name in used:
                sid = ensure_subject(subject_name)
                if sid is not None:
                    conn.execute(
                        "INSERT OR IGNORE INTO category_subjects(category_id, subject_id) "
                        "VALUES(?,?)",
                        (target, sid),
                    )

    # v2 is a strict two-level tree, so any deeper level that v1 allowed is
    # dropped — its tests were already moved onto a direct child above.
    conn.execute(
        "DELETE FROM categories WHERE parent_id IS NOT NULL AND parent_id IN "
        "(SELECT id FROM categories WHERE parent_id IS NOT NULL)"
    )

    # Backfill per-subject rows for migrated tests whose subcategory logs a
    # single subject, so subject statistics have real attribution.
    orphans = conn.execute(
        "SELECT t.* FROM tests t WHERE NOT EXISTS "
        "(SELECT 1 FROM test_subjects ts WHERE ts.test_id = t.id)"
    ).fetchall()
    for test in orphans:
        mapped = conn.execute(
            "SELECT subject_id FROM category_subjects WHERE category_id = ?",
            (test["category_id"],),
        ).fetchall()
        if len(mapped) == 1:
            conn.execute(
                "INSERT OR IGNORE INTO test_subjects(test_id, subject_id, total_marks, "
                "obtained_marks, total_questions, correct, incorrect) VALUES(?,?,?,?,?,?,?)",
                (
                    test["id"],
                    mapped[0]["subject_id"],
                    test["total_marks"],
                    test["obtained_marks"],
                    test["total_questions"],
                    test["correct"],
                    test["incorrect"],
                ),
            )


def _migration_3(conn: sqlite3.Connection) -> None:
    """Recover totals-only mocks when one mapped subject accounts for the score."""
    conn.execute(
        """INSERT INTO test_subjects(test_id, subject_id, total_marks, obtained_marks,
                                     total_questions, correct, incorrect)
           SELECT t.id, cs.subject_id, t.total_marks, t.obtained_marks,
                  t.total_questions, t.correct, t.incorrect
           FROM tests t
           JOIN (
               SELECT category_id, MIN(subject_id) AS subject_id
               FROM category_subjects GROUP BY category_id HAVING COUNT(*) = 1
           ) cs ON cs.category_id = t.category_id
           JOIN subjects s ON s.id = cs.subject_id
           WHERE NOT EXISTS (SELECT 1 FROM test_subjects ts WHERE ts.test_id = t.id)
             AND (t.subject IS NULL OR trim(t.subject) = '' OR
                  trim(t.subject) = s.name COLLATE NOCASE)"""
    )


MIGRATIONS = {1: _migration_1, 2: _migration_2, 3: _migration_3}


# --------------------------------------------------------------------------- #
# Repository
# --------------------------------------------------------------------------- #
class Database:
    """Thin, explicit wrapper around a SQLite connection."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else config.database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self._closed = False
        self._migrate()
        self._seed()

    # ------------------------------------------------------------------ infra
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.conn.commit()
        except sqlite3.Error:
            pass
        finally:
            self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def _current_version(self) -> int:
        self.conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        return int(row["value"]) if row else 0

    def _migrate(self) -> None:
        version = self._current_version()
        while version < SCHEMA_VERSION:
            version += 1
            MIGRATIONS[version](self.conn)
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(version),),
            )
        self.conn.commit()

    def _seed(self) -> None:
        """A brand-new database is intentionally created **empty**.

        There are no starter categories and no starter subjects — the user
        defines their own exam tracks and subjects on first run. (Upgrading an
        old database still maps its existing records, which is handled by the
        migrations, not here.)
        """
        return

    # --------------------------------------------------------------- meta kv
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # -------------------------------------------------------------- subjects
    def subjects(self, include_archived: bool = False) -> list[Subject]:
        sql = "SELECT * FROM subjects"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY sort_order, id"
        return [
            Subject(
                id=r["id"], key=r["key"], name=r["name"], color=r["color"],
                sort_order=r["sort_order"], archived=bool(r["archived"]),
            )
            for r in self.conn.execute(sql)
        ]

    def subject(self, subject_id: int) -> Subject | None:
        row = self.conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            return None
        return Subject(row["id"], row["key"], row["name"], row["color"],
                       row["sort_order"], bool(row["archived"]))

    def subject_by_name(self, name: str) -> Subject | None:
        row = self.conn.execute(
            "SELECT * FROM subjects WHERE lower(name) = lower(?)", (name.strip(),)
        ).fetchone()
        if not row:
            return None
        return Subject(row["id"], row["key"], row["name"], row["color"],
                       row["sort_order"], bool(row["archived"]))

    def create_subject(self, name: str, color: str | None = None) -> Subject:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Subject name cannot be empty.")
        if self.subject_by_name(name):
            raise ValidationError(f"A subject named “{name}” already exists.")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "subject"
        key = f"{slug}_{int(time.time() * 1000) % 1000000}"
        idx = len(self.subjects(include_archived=True)) + 1
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO subjects(key, name, color, sort_order) VALUES(?,?,?,?)",
                (key, name, color or SUBJECT_COLORS[(idx - 1) % len(SUBJECT_COLORS)], idx * 10),
            )
        return self.subject_by_name(name)  # type: ignore[return-value]

    def rename_subject(self, subject_id: int, new_name: str) -> None:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ValidationError("Subject name cannot be empty.")
        clash = self.conn.execute(
            "SELECT 1 FROM subjects WHERE lower(name) = lower(?) AND id <> ?",
            (new_name, subject_id),
        ).fetchone()
        if clash:
            raise ValidationError(f"A subject named “{new_name}” already exists.")
        with self.transaction() as conn:
            conn.execute("UPDATE subjects SET name = ? WHERE id = ?", (new_name, subject_id))

    def delete_subject(self, subject_id: int) -> None:
        used = self.conn.execute(
            "SELECT COUNT(*) c FROM test_subjects WHERE subject_id = ?", (subject_id,)
        ).fetchone()["c"]
        if used:
            raise ValidationError(
                f"This subject is used by {used} logged test(s). "
                "Delete or edit those records first."
            )
        with self.transaction() as conn:
            conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))

    # ----------------------------------------------------------- categories
    def _row_to_category(self, row: sqlite3.Row) -> Category:
        return Category(
            id=row["id"], key=row["key"], name=row["name"], parent_id=row["parent_id"],
            root_key=row["root_key"], category_type=row["category_type"],
            sort_order=row["sort_order"], is_builtin=bool(row["is_builtin"]),
            archived=bool(row["archived"]),
        )

    def categories(self, include_archived: bool = False) -> list[Category]:
        sql = "SELECT * FROM categories"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY sort_order, id"
        cats = [self._row_to_category(r) for r in self.conn.execute(sql)]
        self._attach_subjects(cats)
        return cats

    def _attach_subjects(self, cats: list[Category]) -> None:
        if not cats:
            return
        ids = [c.id for c in cats]
        rows = self.conn.execute(
            f"SELECT cs.category_id, s.* FROM category_subjects cs "
            f"JOIN subjects s ON s.id = cs.subject_id "
            f"WHERE cs.category_id IN ({','.join('?' * len(ids))}) "
            "ORDER BY s.sort_order",
            ids,
        ).fetchall()
        by_cat: dict[int, list[Subject]] = {}
        for r in rows:
            by_cat.setdefault(r["category_id"], []).append(
                Subject(r["id"], r["key"], r["name"], r["color"], r["sort_order"], False)
            )
        for c in cats:
            c.subjects = by_cat.get(c.id, [])
            c.subject_ids = [s.id for s in c.subjects]

    def category(self, category_id: int) -> Category | None:
        row = self.conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        if not row:
            return None
        cat = self._row_to_category(row)
        self._attach_subjects([cat])
        return cat

    def category_by_key(self, key: str) -> Category | None:
        row = self.conn.execute("SELECT * FROM categories WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        cat = self._row_to_category(row)
        self._attach_subjects([cat])
        return cat

    def principals(self) -> list[Category]:
        rows = self.conn.execute(
            "SELECT * FROM categories WHERE parent_id IS NULL AND archived = 0 "
            "ORDER BY sort_order, id"
        ).fetchall()
        cats = [self._row_to_category(r) for r in rows]
        self._attach_subjects(cats)
        return cats

    def children(self, parent_id: int | None) -> list[Category]:
        if parent_id is None:
            rows = self.conn.execute(
                "SELECT * FROM categories WHERE parent_id IS NULL AND archived = 0 "
                "ORDER BY sort_order, id"
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM categories WHERE parent_id = ? AND archived = 0 "
                "ORDER BY sort_order, id",
                (parent_id,),
            ).fetchall()
        cats = [self._row_to_category(r) for r in rows]
        self._attach_subjects(cats)
        return cats

    def category_tree(self) -> list[Category]:
        cats = self.categories()
        by_id = {c.id: c for c in cats}
        roots: list[Category] = []
        for c in cats:
            c.children = []
        for c in cats:
            if c.parent_id and c.parent_id in by_id:
                by_id[c.parent_id].children.append(c)
            else:
                roots.append(c)
        return roots

    def descendant_ids(self, category_id: int) -> list[int]:
        ids = [category_id]
        frontier = [category_id]
        while frontier:
            current = frontier.pop()
            for r in self.conn.execute("SELECT id FROM categories WHERE parent_id = ?", (current,)):
                ids.append(r["id"])
                frontier.append(r["id"])
        return ids

    def leaf_categories(self, category_id: int) -> list[Category]:
        ids = self.descendant_ids(category_id)
        rows = self.conn.execute(
            f"SELECT * FROM categories WHERE id IN ({','.join('?' * len(ids))})", ids
        ).fetchall()
        cats = [self._row_to_category(r) for r in rows]
        self._attach_subjects(cats)
        parents = {c.parent_id for c in cats if c.parent_id}
        return [c for c in cats if c.id not in parents]

    def subtree_categories(self, category_id: int) -> list[Category]:
        """Every category in this subtree, including ``category_id`` itself."""
        ids = self.descendant_ids(category_id)
        rows = self.conn.execute(
            f"SELECT * FROM categories WHERE id IN ({','.join('?' * len(ids))}) "
            "ORDER BY sort_order, id",
            ids,
        ).fetchall()
        cats = [self._row_to_category(r) for r in rows]
        self._attach_subjects(cats)
        return cats

    def create_principal(self, name: str) -> Category:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Category name cannot be empty.")
        if self.conn.execute(
            "SELECT 1 FROM categories WHERE lower(name) = lower(?) AND parent_id IS NULL", (name,)
        ).fetchone():
            raise ValidationError(f"A principal category named “{name}” already exists.")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "cat"
        key = f"{slug}_{int(time.time() * 1000) % 1000000}"
        order = self.conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 10 o FROM categories WHERE parent_id IS NULL"
        ).fetchone()["o"]
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO categories(key, name, parent_id, root_key, category_type, "
                "sort_order, is_builtin, archived) VALUES(?,?,?,?,?,?,0,0)",
                (key, name, None, key, "mixed", order),
            )
        return self.category_by_key(key)  # type: ignore[return-value]

    def create_subcategory(
        self, name: str, parent_id: int, *, subject_ids: Iterable[int] = ()
    ) -> Category:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Subcategory name cannot be empty.")
        parent = self.category(parent_id)
        if parent is None:
            raise ValidationError("Parent category does not exist.")
        if parent.parent_id is not None:
            raise ValidationError("Subcategories can only be created under a principal category.")
        if self.conn.execute(
            "SELECT 1 FROM categories WHERE parent_id = ? AND lower(name) = lower(?)",
            (parent_id, name),
        ).fetchone():
            raise ValidationError(f"A subcategory named “{name}” already exists here.")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "sub"
        key = f"{parent.key}_{slug}_{int(time.time() * 1000) % 1000000}"
        order = self.conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 10 o FROM categories WHERE parent_id = ?",
            (parent_id,),
        ).fetchone()["o"]
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO categories(key, name, parent_id, root_key, category_type, "
                "sort_order, is_builtin, archived) VALUES(?,?,?,?,?,?,0,0)",
                (key, name, parent_id, parent.root_key, "full", order),
            )
            new_id = int(cur.lastrowid)
            for sid in subject_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO category_subjects(category_id, subject_id) VALUES(?,?)",
                    (new_id, sid),
                )
        return self.category(new_id)  # type: ignore[return-value]

    def set_category_subjects(self, category_id: int, subject_ids: Iterable[int]) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM category_subjects WHERE category_id = ?", (category_id,))
            for sid in dict.fromkeys(subject_ids):
                conn.execute(
                    "INSERT OR IGNORE INTO category_subjects(category_id, subject_id) VALUES(?,?)",
                    (category_id, sid),
                )

    def rename_category(self, category_id: int, new_name: str) -> None:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ValidationError("Category name cannot be empty.")
        cat = self.category(category_id)
        if cat is None:
            raise ValidationError("Category does not exist.")
        clash = self.conn.execute(
            "SELECT 1 FROM categories WHERE parent_id IS ? AND lower(name) = lower(?) AND id <> ?",
            (cat.parent_id, new_name, category_id),
        ).fetchone()
        if clash:
            raise ValidationError(f"A category named “{new_name}” already exists here.")
        with self.transaction() as conn:
            conn.execute("UPDATE categories SET name = ? WHERE id = ?", (new_name, category_id))

    def delete_category(self, category_id: int) -> int:
        """Delete a principal or subcategory. Returns how many tests went with it.

        Nothing is protected: every category is user-created, so every category
        can be deleted. Foreign keys cascade, so deleting a principal also
        removes its subcategories, their tests and their per-subject rows.
        """
        cat = self.category(category_id)
        if cat is None:
            return 0
        removed = len(self.tests(category_id, include_children=True))
        with self.transaction() as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        return removed

    def category_deletion_summary(self, category_id: int) -> dict[str, int]:
        """What would disappear if this category were deleted (for the prompt)."""
        cat = self.category(category_id)
        if cat is None:
            return {"tests": 0, "subcategories": 0}
        return {
            "tests": len(self.tests(category_id, include_children=True)),
            "subcategories": max(0, len(self.children(category_id))),
        }

    def wipe_catalogue(self) -> None:
        """Remove every category, test and subject — a true factory reset.

        Settings/backup data is kept so the theme and window state survive.
        """
        with self.transaction() as conn:
            conn.execute("DELETE FROM tests")
            conn.execute("DELETE FROM categories")
            conn.execute("DELETE FROM subjects")

    # ---------------------------------------------------------------- tests
    def _row_to_test(self, row: sqlite3.Row) -> TestRecord:
        return TestRecord(
            id=row["id"], category_id=row["category_id"], subject=row["subject"],
            test_name=row["test_name"], test_date=row["test_date"],
            total_marks=row["total_marks"], obtained_marks=row["obtained_marks"],
            total_questions=row["total_questions"], correct=row["correct"],
            incorrect=row["incorrect"], time_taken_min=row["time_taken_min"],
            test_time_min=row["test_time_min"] if "test_time_min" in row.keys() else None,
            rank=row["rank"],
            participants=row["participants"] if "participants" in row.keys() else None,
            percentile=row["percentile"], remarks=row["remarks"],
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    def _load_test_subjects(self, tests: list[TestRecord]) -> None:
        if not tests:
            return
        ids = [t.id for t in tests if t.id]
        rows = self.conn.execute(
            f"SELECT ts.*, s.name AS sname FROM test_subjects ts "
            f"JOIN subjects s ON s.id = ts.subject_id "
            f"WHERE ts.test_id IN ({','.join('?' * len(ids))}) ORDER BY s.sort_order",
            ids,
        ).fetchall()
        by_test: dict[int, list[TestSubject]] = {}
        for r in rows:
            by_test.setdefault(r["test_id"], []).append(
                TestSubject(
                    subject_id=r["subject_id"], subject_name=r["sname"],
                    total_marks=r["total_marks"], obtained_marks=r["obtained_marks"],
                    total_questions=r["total_questions"], correct=r["correct"],
                    incorrect=r["incorrect"],
                )
            )
        for t in tests:
            t.subjects = by_test.get(t.id, [])

    def add_test(self, data: dict[str, Any] | TestRecord) -> TestRecord:
        payload = data if isinstance(data, dict) else _record_to_dict(data)
        rec = validate_test(payload)
        category = self.category(rec.category_id)
        if category is None:
            raise ValidationError("Please choose a valid subcategory for this test.")
        self._fill_single_subject(rec, category)
        with self.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO tests(category_id, subject, test_name, test_date,
                    total_marks, obtained_marks, total_questions, correct, incorrect,
                    time_taken_min, test_time_min, rank, participants, percentile, remarks)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rec.category_id, rec.subject, rec.test_name, rec.test_date,
                    rec.total_marks, rec.obtained_marks, rec.total_questions,
                    rec.correct, rec.incorrect, rec.time_taken_min, rec.test_time_min,
                    rec.rank, rec.participants, rec.percentile, rec.remarks,
                ),
            )
            new_id = int(cur.lastrowid)
            self._write_subjects(conn, new_id, rec.subjects)
        return self.test(new_id)  # type: ignore[return-value]

    @staticmethod
    def _fill_single_subject(rec: TestRecord, category: Category) -> None:
        if rec.subjects or len(category.subjects) != 1:
            return
        subject = category.subjects[0]
        if rec.subject and rec.subject.strip().lower() != subject.name.lower():
            return
        rec.subjects = [
            TestSubject(
                subject_id=subject.id, subject_name=subject.name,
                total_marks=rec.total_marks, obtained_marks=rec.obtained_marks,
                total_questions=rec.total_questions, correct=rec.correct,
                incorrect=rec.incorrect,
            )
        ]

    def _write_subjects(self, conn: sqlite3.Connection, test_id: int,
                        subjects: Sequence[TestSubject]) -> None:
        conn.execute("DELETE FROM test_subjects WHERE test_id = ?", (test_id,))
        for s in subjects:
            if not s.subject_id or (s.total_marks <= 0 and s.total_questions <= 0):
                continue
            conn.execute(
                """INSERT INTO test_subjects(test_id, subject_id, total_marks,
                    obtained_marks, total_questions, correct, incorrect)
                   VALUES(?,?,?,?,?,?,?)""",
                (test_id, s.subject_id, s.total_marks, s.obtained_marks,
                 s.total_questions, s.correct, s.incorrect),
            )

    def update_test(self, test_id: int, data: dict[str, Any] | TestRecord) -> TestRecord:
        if self.test(test_id) is None:
            raise ValidationError("Test record no longer exists.")
        payload = data if isinstance(data, dict) else _record_to_dict(data)
        rec = validate_test(payload)
        category = self.category(rec.category_id)
        if category is None:
            raise ValidationError("Please choose a valid subcategory for this test.")
        self._fill_single_subject(rec, category)
        with self.transaction() as conn:
            conn.execute(
                """UPDATE tests SET category_id=?, subject=?, test_name=?, test_date=?,
                    total_marks=?, obtained_marks=?, total_questions=?, correct=?,
                    incorrect=?, time_taken_min=?, test_time_min=?, rank=?, participants=?,
                    percentile=?, remarks=?, updated_at=datetime('now')
                   WHERE id=?""",
                (
                    rec.category_id, rec.subject, rec.test_name, rec.test_date,
                    rec.total_marks, rec.obtained_marks, rec.total_questions,
                    rec.correct, rec.incorrect, rec.time_taken_min, rec.test_time_min,
                    rec.rank, rec.participants, rec.percentile, rec.remarks, test_id,
                ),
            )
            self._write_subjects(conn, test_id, rec.subjects)
        return self.test(test_id)  # type: ignore[return-value]

    def delete_test(self, test_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM tests WHERE id = ?", (test_id,))

    def test(self, test_id: int) -> TestRecord | None:
        row = self.conn.execute("SELECT * FROM tests WHERE id = ?", (test_id,)).fetchone()
        if not row:
            return None
        rec = self._row_to_test(row)
        self._load_test_subjects([rec])
        return rec

    def tests(
        self,
        category_id: int | None = None,
        *,
        include_children: bool = True,
        start: str | None = None,
        end: str | None = None,
        search: str | None = None,
        limit: int | None = None,
    ) -> list[TestRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if category_id is not None:
            ids = self.descendant_ids(category_id) if include_children else [category_id]
            clauses.append(f"category_id IN ({','.join('?' * len(ids))})")
            params.extend(ids)
        if start:
            clauses.append("test_date >= ?")
            params.append(start)
        if end:
            clauses.append("test_date <= ?")
            params.append(end)
        if search:
            clauses.append("(lower(test_name) LIKE ? OR lower(COALESCE(remarks,'')) LIKE ?)")
            term = f"%{search.lower()}%"
            params.extend([term, term])
        sql = "SELECT * FROM tests"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY test_date ASC, id ASC"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        recs = [self._row_to_test(r) for r in self.conn.execute(sql, params)]
        self._load_test_subjects(recs)
        return recs

    def all_tests(self) -> list[TestRecord]:
        return self.tests()

    def test_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) c FROM tests").fetchone()["c"])

    def category_test_counts(self) -> dict[int, int]:
        rows = self.conn.execute("SELECT category_id, COUNT(*) c FROM tests GROUP BY category_id")
        return {r["category_id"]: r["c"] for r in rows}

    # ---------------------------------------------------- subject statistics
    def subject_entries(
        self, subject_id: int, start: str | None = None, end: str | None = None
    ) -> list[tuple[TestRecord, TestSubject]]:
        """All (test, subject-row) pairs for a subject — the attribution source."""
        clauses = ["ts.subject_id = ?"]
        params: list[Any] = [subject_id]
        if start:
            clauses.append("t.test_date >= ?")
            params.append(start)
        if end:
            clauses.append("t.test_date <= ?")
            params.append(end)
        rows = self.conn.execute(
            f"SELECT t.*, ts.id AS ts_id, ts.subject_id AS ts_subject_id, "
            f"ts.total_marks AS ts_total, ts.obtained_marks AS ts_obtained, "
            f"ts.total_questions AS ts_questions, ts.correct AS ts_correct, "
            f"ts.incorrect AS ts_incorrect, s.name AS sname "
            f"FROM test_subjects ts JOIN tests t ON t.id = ts.test_id "
            f"JOIN subjects s ON s.id = ts.subject_id "
            f"WHERE {' AND '.join(clauses)} ORDER BY t.test_date ASC, t.id ASC",
            params,
        ).fetchall()
        out: list[tuple[TestRecord, TestSubject]] = []
        for r in rows:
            rec = self._row_to_test(r)
            entry = TestSubject(
                subject_id=r["ts_subject_id"], subject_name=r["sname"],
                total_marks=r["ts_total"], obtained_marks=r["ts_obtained"],
                total_questions=r["ts_questions"], correct=r["ts_correct"],
                incorrect=r["ts_incorrect"],
            )
            rec.subjects = [entry]
            out.append((rec, entry))
        return out

    def subject_entry_counts(self) -> dict[int, int]:
        rows = self.conn.execute(
            "SELECT subject_id, COUNT(*) c FROM test_subjects GROUP BY subject_id"
        )
        return {r["subject_id"]: r["c"] for r in rows}

    # -------------------------------------------------------------- backup
    def backup_to(self, target: str | Path) -> Path:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.conn.commit()
        dest = sqlite3.connect(str(target))
        try:
            self.conn.backup(dest)
            dest.execute("PRAGMA journal_mode = DELETE")
            dest.commit()
        finally:
            dest.close()
        return target

    def restore_from(self, source: str | Path) -> None:
        """Replace live contents with ``source`` through SQLite's backup API."""
        source = Path(source)
        if not source.exists():
            raise ValidationError("Backup file does not exist.")
        src = sqlite3.connect(str(source))
        try:
            tables = {
                r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            if not {"tests", "categories"} <= tables:
                raise ValidationError(
                    "That file is not a MockTest Tracker backup "
                    "(missing tests/categories tables)."
                )
            safety = self.path.with_suffix(".pre-restore.bak")
            try:
                with sqlite3.connect(str(safety)) as safety_conn:
                    self.conn.backup(safety_conn)
            except sqlite3.Error:
                pass
            self.conn.commit()
            src.backup(self.conn)
            self._migrate()
        finally:
            src.close()


def _record_to_dict(rec: TestRecord, with_id: bool = False) -> dict[str, Any]:
    data = {
        "category_id": rec.category_id,
        "subject": rec.subject,
        "test_name": rec.test_name,
        "test_date": rec.test_date,
        "total_marks": rec.total_marks,
        "obtained_marks": rec.obtained_marks,
        "total_questions": rec.total_questions,
        "correct": rec.correct,
        "incorrect": rec.incorrect,
        "time_taken_min": rec.time_taken_min,
        "test_time_min": rec.test_time_min,
        "rank": rec.rank,
        "participants": rec.participants,
        "percentile": rec.percentile,
        "remarks": rec.remarks,
        "subjects": [
            {
                "subject_id": s.subject_id,
                "subject_name": s.subject_name,
                "total_marks": s.total_marks,
                "obtained_marks": s.obtained_marks,
                "total_questions": s.total_questions,
                "correct": s.correct,
                "incorrect": s.incorrect,
            }
            for s in rec.subjects
        ],
    }
    if with_id:
        data["id"] = rec.id
    return data
