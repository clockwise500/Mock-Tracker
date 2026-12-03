"""SQLite persistence layer for MockTest Tracker.

Design notes
------------
* One table ``categories`` describes the exam tree (JEE Main, JEE Advanced,
  ISI, plus user-created JEE Advanced categories and user-created subjects
  under subject-wise categories).
* One table ``tests`` stores every attempt.  Derived values (percentage,
  accuracy, ...) are never stored, they are computed in :mod:`stats` so that
  editing a record can never leave stale numbers behind.
* ``meta`` holds small key/value settings (theme, window state, ...).
"""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

from . import config

SCHEMA_VERSION = 1

CATEGORY_TYPES = ("full", "subject", "mixed")
ROOT_KEYS = ("jee_main", "jee_advanced", "isi")


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #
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
    # filled in by the repository helpers for convenience
    children: list["Category"] = field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        """Leaf categories are the ones that actually hold tests."""
        return not self.children

    @property
    def subject_name(self) -> str | None:
        """For leaf categories that live under a subject-wise parent."""
        return self.name if self.parent_id is not None else None

    @property
    def accepts_tests(self) -> bool:
        return not self.children


@dataclass
class TestRecord:
    id: int | None = None
    category_id: int = 0
    subject: str | None = None
    test_name: str = ""
    test_date: str = ""  # ISO yyyy-mm-dd
    total_marks: float = 0.0
    obtained_marks: float = 0.0
    total_questions: int = 0
    correct: int = 0
    incorrect: int = 0
    time_taken_min: float | None = None
    rank: int | None = None
    percentile: float | None = None
    remarks: str | None = None
    created_at: str = ""
    updated_at: str = ""

    # ---------------------------------------------------------------- helpers
    @property
    def unattempted(self) -> int:
        return max(0, self.total_questions - self.correct - self.incorrect)

    @property
    def percentage(self) -> float:
        if self.total_marks <= 0:
            return 0.0
        return self.obtained_marks / self.total_marks * 100.0

    @property
    def accuracy(self) -> float | None:
        attempted = self.correct + self.incorrect
        if attempted == 0:
            return None
        return self.correct / attempted * 100.0

    @property
    def attempt_rate(self) -> float:
        if self.total_questions <= 0:
            return 0.0
        return (self.correct + self.incorrect) / self.total_questions * 100.0

    @property
    def date_obj(self) -> date:
        try:
            return date.fromisoformat(self.test_date)
        except ValueError:
            return date.today()


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
class ValidationError(ValueError):
    """Raised when a test record is invalid; message is user facing."""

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


def validate_test(data: dict[str, Any]) -> TestRecord:
    """Validate a raw mapping and return a populated :class:`TestRecord`.

    Raises :class:`ValidationError` with every problem found.
    """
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
    rank = safe(_clean_int, data.get("rank"), "Rank", allow_none=True)
    percentile = safe(_clean_float, data.get("percentile"), "Percentile", allow_none=True)

    if total_marks is not None and total_marks <= 0:
        errors.append("Total marks must be greater than zero.")
    if total_q is not None and total_q < 0:
        errors.append("Total questions cannot be negative.")
    if correct is not None and correct < 0:
        errors.append("Correct questions cannot be negative.")
    if incorrect is not None and incorrect < 0:
        errors.append("Incorrect questions cannot be negative.")
    if (
        total_q is not None
        and correct is not None
        and incorrect is not None
        and correct + incorrect > total_q
    ):
        errors.append("Correct + Incorrect cannot exceed the total number of questions.")
    if percentile is not None and not (-0.01 <= percentile <= 100.01):
        errors.append("Percentile must be between 0 and 100.")
    if time_taken is not None and time_taken < 0:
        errors.append("Time taken cannot be negative.")
    if rank is not None and rank < 1:
        errors.append("Rank must be a positive whole number.")

    if errors:
        raise ValidationError(errors)

    return TestRecord(
        category_id=int(data.get("category_id") or 0),
        subject=(str(data["subject"]).strip() or None) if data.get("subject") else None,
        test_name=name,
        test_date=test_date,
        total_marks=float(total_marks),
        obtained_marks=float(obtained),
        total_questions=int(total_q),
        correct=int(correct),
        incorrect=int(incorrect),
        time_taken_min=time_taken,
        rank=rank,
        percentile=percentile,
        remarks=(str(data.get("remarks")).strip() or None) if data.get("remarks") else None,
    )


# --------------------------------------------------------------------------- #
# Repository
# --------------------------------------------------------------------------- #
MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE IF NOT EXISTS meta (
        key   TEXT PRIMARY KEY,
        value TEXT
    );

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
    """,
}

BUILTIN_CATEGORIES = [
    # (key, name, parent_key, root_key, type, sort_order)
    ("jee_main", "JEE Main", None, "jee_main", "full", 10),
    ("jee_advanced", "JEE Advanced", None, "jee_advanced", "mixed", 20),
    ("isi", "ISI", None, "isi", "full", 30),
    ("vinay", "Vinay Uppal Tests", "jee_advanced", "jee_advanced", "subject", 10),
    ("vinay_physics", "Physics", "vinay", "jee_advanced", "subject", 10),
    ("vinay_maths", "Mathematics", "vinay", "jee_advanced", "subject", 20),
    ("allen", "Allen Full Mocks", "jee_advanced", "jee_advanced", "full", 20),
]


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
        self._migrate()
        self._seed()

    # ------------------------------------------------------------------ infra
    def close(self) -> None:
        if getattr(self, "_closed", False):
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
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"
        )
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        return int(row["value"]) if row else 0

    def _migrate(self) -> None:
        version = self._current_version()
        while version < SCHEMA_VERSION:
            version += 1
            self.conn.executescript(MIGRATIONS[version])
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(version),),
            )
        self.conn.commit()

    def _seed(self) -> None:
        existing = self.conn.execute("SELECT COUNT(*) c FROM categories").fetchone()["c"]
        if existing:
            return
        ids: dict[str, int] = {}
        with self.transaction() as conn:
            for key, name, parent, root, ctype, order in BUILTIN_CATEGORIES:
                cur = conn.execute(
                    "INSERT INTO categories(key, name, parent_id, root_key, "
                    "category_type, sort_order, is_builtin, archived) "
                    "VALUES (?,?,?,?,?,?,1,0)",
                    (key, name, ids.get(parent) if parent else None, root, ctype, order),
                )
                ids[key] = int(cur.lastrowid)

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

    # ----------------------------------------------------------- categories
    def _row_to_category(self, row: sqlite3.Row) -> Category:
        return Category(
            id=row["id"],
            key=row["key"],
            name=row["name"],
            parent_id=row["parent_id"],
            root_key=row["root_key"],
            category_type=row["category_type"],
            sort_order=row["sort_order"],
            is_builtin=bool(row["is_builtin"]),
            archived=bool(row["archived"]),
        )

    def categories(self, include_archived: bool = False) -> list[Category]:
        sql = "SELECT * FROM categories"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY root_key, sort_order, id"
        rows = self.conn.execute(sql).fetchall()
        return [self._row_to_category(r) for r in rows]

    def category(self, category_id: int) -> Category | None:
        row = self.conn.execute(
            "SELECT * FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
        return self._row_to_category(row) if row else None

    def category_by_key(self, key: str) -> Category | None:
        row = self.conn.execute(
            "SELECT * FROM categories WHERE key = ?", (key,)
        ).fetchone()
        return self._row_to_category(row) if row else None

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
        return [self._row_to_category(r) for r in rows]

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
            rows = self.conn.execute(
                "SELECT id FROM categories WHERE parent_id = ?", (current,)
            ).fetchall()
            for r in rows:
                ids.append(r["id"])
                frontier.append(r["id"])
        return ids

    def subtree_categories(self, category_id: int) -> list[Category]:
        ids = self.descendant_ids(category_id)
        rows = self.conn.execute(
            f"SELECT * FROM categories WHERE id IN ({','.join('?' * len(ids))})",
            ids,
        ).fetchall()
        return [self._row_to_category(r) for r in rows]

    def leaf_categories(self, category_id: int) -> list[Category]:
        cats = self.subtree_categories(category_id)
        parents = {c.parent_id for c in cats if c.parent_id}
        return [c for c in cats if c.id not in parents]

    def create_category(
        self,
        name: str,
        parent_id: int,
        category_type: str,
        *,
        extra_subjects: Iterable[str] = (),
    ) -> Category:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Category name cannot be empty.")
        if category_type not in CATEGORY_TYPES:
            raise ValidationError("Unknown category type.")
        parent = self.category(parent_id)
        if parent is None:
            raise ValidationError("Parent category does not exist.")
        clash = self.conn.execute(
            "SELECT 1 FROM categories WHERE parent_id = ? AND lower(name) = lower(?)",
            (parent_id, name),
        ).fetchone()
        if clash:
            raise ValidationError(f"A category named “{name}” already exists here.")

        import re
        import time

        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "cat"
        key = f"custom_{slug}_{int(time.time() * 1000) % 1000000}"
        order_row = self.conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 10 o FROM categories WHERE parent_id = ?",
            (parent_id,),
        ).fetchone()
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO categories(key, name, parent_id, root_key, category_type, "
                "sort_order, is_builtin, archived) VALUES (?,?,?,?,?,?,0,0)",
                (key, name, parent_id, parent.root_key, category_type, order_row["o"]),
            )
            new_id = int(cur.lastrowid)
            if category_type in ("subject", "mixed"):
                for idx, subject in enumerate(extra_subjects, start=1):
                    subject = subject.strip()
                    if not subject:
                        continue
                    conn.execute(
                        "INSERT INTO categories(key, name, parent_id, root_key, "
                        "category_type, sort_order, is_builtin, archived) "
                        "VALUES (?,?,?,?,?,?,0,0)",
                        (
                            f"{key}_sub{idx}",
                            subject,
                            new_id,
                            parent.root_key,
                            "subject",
                            idx * 10,
                        ),
                    )
        return self.category(new_id)  # type: ignore[return-value]

    def rename_category(self, category_id: int, new_name: str) -> None:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ValidationError("Category name cannot be empty.")
        cat = self.category(category_id)
        if cat is None:
            raise ValidationError("Category does not exist.")
        clash = self.conn.execute(
            "SELECT 1 FROM categories WHERE parent_id IS ? AND lower(name) = lower(?) "
            "AND id <> ?",
            (cat.parent_id, new_name, category_id),
        ).fetchone()
        if clash:
            raise ValidationError(f"A category named “{new_name}” already exists here.")
        with self.transaction() as conn:
            conn.execute(
                "UPDATE categories SET name = ? WHERE id = ?", (new_name, category_id)
            )

    def add_subject(self, parent_id: int, name: str) -> Category:
        """Add a subject (leaf) under a subject-wise / mixed category."""
        parent = self.category(parent_id)
        if parent is None:
            raise ValidationError("Parent category does not exist.")
        name = (name or "").strip()
        if not name:
            raise ValidationError("Subject name cannot be empty.")
        import re
        import time

        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "sub"
        key = f"{parent.key}_{slug}_{int(time.time() * 1000) % 1000000}"
        order_row = self.conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 10 o FROM categories WHERE parent_id = ?",
            (parent_id,),
        ).fetchone()
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO categories(key, name, parent_id, root_key, category_type, "
                "sort_order, is_builtin, archived) VALUES (?,?,?,?,?,?,0,0)",
                (key, name, parent_id, parent.root_key, "subject", order_row["o"]),
            )
        return self.category_by_key(key)  # type: ignore[return-value]

    def delete_category(self, category_id: int) -> None:
        cat = self.category(category_id)
        if cat is None:
            return
        if cat.is_builtin:
            raise ValidationError("Built-in categories cannot be deleted.")
        with self.transaction() as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    # ---------------------------------------------------------------- tests
    def _row_to_test(self, row: sqlite3.Row) -> TestRecord:
        return TestRecord(
            id=row["id"],
            category_id=row["category_id"],
            subject=row["subject"],
            test_name=row["test_name"],
            test_date=row["test_date"],
            total_marks=row["total_marks"],
            obtained_marks=row["obtained_marks"],
            total_questions=row["total_questions"],
            correct=row["correct"],
            incorrect=row["incorrect"],
            time_taken_min=row["time_taken_min"],
            rank=row["rank"],
            percentile=row["percentile"],
            remarks=row["remarks"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def add_test(self, data: dict[str, Any] | TestRecord) -> TestRecord:
        payload = data if isinstance(data, dict) else _record_to_dict(data)
        rec = validate_test(payload)
        if self.category(rec.category_id) is None:
            raise ValidationError("Please choose a valid category for this test.")
        with self.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO tests(category_id, subject, test_name, test_date,
                    total_marks, obtained_marks, total_questions, correct, incorrect,
                    time_taken_min, rank, percentile, remarks)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rec.category_id,
                    rec.subject,
                    rec.test_name,
                    rec.test_date,
                    rec.total_marks,
                    rec.obtained_marks,
                    rec.total_questions,
                    rec.correct,
                    rec.incorrect,
                    rec.time_taken_min,
                    rec.rank,
                    rec.percentile,
                    rec.remarks,
                ),
            )
            new_id = int(cur.lastrowid)
        return self.test(new_id)  # type: ignore[return-value]

    def update_test(self, test_id: int, data: dict[str, Any] | TestRecord) -> TestRecord:
        existing = self.test(test_id)
        if existing is None:
            raise ValidationError("Test record no longer exists.")
        payload = data if isinstance(data, dict) else _record_to_dict(data)
        rec = validate_test(payload)
        if self.category(rec.category_id) is None:
            raise ValidationError("Please choose a valid category for this test.")
        with self.transaction() as conn:
            conn.execute(
                """UPDATE tests SET category_id=?, subject=?, test_name=?, test_date=?,
                    total_marks=?, obtained_marks=?, total_questions=?, correct=?,
                    incorrect=?, time_taken_min=?, rank=?, percentile=?, remarks=?,
                    updated_at=datetime('now')
                   WHERE id=?""",
                (
                    rec.category_id,
                    rec.subject,
                    rec.test_name,
                    rec.test_date,
                    rec.total_marks,
                    rec.obtained_marks,
                    rec.total_questions,
                    rec.correct,
                    rec.incorrect,
                    rec.time_taken_min,
                    rec.rank,
                    rec.percentile,
                    rec.remarks,
                    test_id,
                ),
            )
        return self.test(test_id)  # type: ignore[return-value]

    def delete_test(self, test_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM tests WHERE id = ?", (test_id,))

    def test(self, test_id: int) -> TestRecord | None:
        row = self.conn.execute("SELECT * FROM tests WHERE id = ?", (test_id,)).fetchone()
        return self._row_to_test(row) if row else None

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
        rows = self.conn.execute(sql, params).fetchall()
        return [self._row_to_test(r) for r in rows]

    def tests_for_category_ids(self, ids: Sequence[int]) -> list[TestRecord]:
        if not ids:
            return []
        rows = self.conn.execute(
            f"SELECT * FROM tests WHERE category_id IN ({','.join('?' * len(ids))}) "
            "ORDER BY test_date ASC, id ASC",
            list(ids),
        ).fetchall()
        return [self._row_to_test(r) for r in rows]

    def all_tests(self) -> list[TestRecord]:
        return self.tests()

    def test_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) c FROM tests").fetchone()["c"])

    def category_test_counts(self) -> dict[int, int]:
        rows = self.conn.execute(
            "SELECT category_id, COUNT(*) c FROM tests GROUP BY category_id"
        ).fetchall()
        return {r["category_id"]: r["c"] for r in rows}

    # -------------------------------------------------------------- backup
    def backup_to(self, target: str | Path) -> Path:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.conn.commit()
        dest = sqlite3.connect(str(target))
        try:
            self.conn.backup(dest)
            # A standalone backup must not depend on -wal/-shm sidecar files.
            dest.execute("PRAGMA journal_mode = DELETE")
            dest.commit()
        finally:
            dest.close()
        return target

    def restore_from(self, source: str | Path) -> None:
        """Replace the live database contents with ``source``.

        The restore is performed through SQLite's online backup API *into the
        open connection*, which avoids file-copy races and WAL locking problems
        (a running application keeps its connection open while restoring).
        """
        source = Path(source)
        if not source.exists():
            raise ValidationError("Backup file does not exist.")

        src = sqlite3.connect(str(source))
        try:
            tables = {
                r[0]
                for r in src.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            if not {"tests", "categories"} <= tables:
                raise ValidationError(
                    "That file is not a MockTest Tracker backup "
                    "(missing tests/categories tables)."
                )

            # Keep a safety copy of what is about to be replaced.
            safety = self.path.with_suffix(".pre-restore.bak")
            try:
                with sqlite3.connect(str(safety)) as safety_conn:
                    self.conn.backup(safety_conn)
            except sqlite3.Error:
                pass  # a failed safety copy must not block the restore

            self.conn.commit()
            src.backup(self.conn)
            self.conn.commit()
        finally:
            src.close()

    def export_snapshot(self) -> dict[str, list[dict[str, Any]]]:
        cats = [
            {
                "id": c.id,
                "key": c.key,
                "name": c.name,
                "parent_id": c.parent_id,
                "root_key": c.root_key,
                "category_type": c.category_type,
                "sort_order": c.sort_order,
                "is_builtin": int(c.is_builtin),
                "archived": int(c.archived),
            }
            for c in self.categories(include_archived=True)
        ]
        tests = [_record_to_dict(t, with_id=True) for t in self.all_tests()]
        return {"categories": cats, "tests": tests, "exported_at": datetime.now().isoformat()}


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
        "rank": rec.rank,
        "percentile": rec.percentile,
        "remarks": rec.remarks,
    }
    if with_id:
        data["id"] = rec.id
    return data
