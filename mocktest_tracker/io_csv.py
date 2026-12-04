"""CSV export / import with validation.

Export produces one row per test plus a readable ``category_path`` column so a
human can edit the file in Excel.  Import accepts that format and is tolerant
of common header aliases, but validates every row before touching the database.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence

from .database import Category, Database, TestRecord, ValidationError, validate_test

EXPORT_COLUMNS = [
    "date",
    "test_name",
    "category_path",
    "subject",
    "total_marks",
    "obtained_marks",
    "percentage",
    "total_questions",
    "correct",
    "incorrect",
    "unattempted",
    "accuracy",
    "time_taken_min",
    "test_time_min",
    "rank",
    "participants",
    "percentile",
    "remarks",
]

_ALIASES = {
    "date": {"date", "test date", "test_date", "exam date"},
    "test_name": {"test_name", "test name", "name", "test", "test number", "test no"},
    "category_path": {"category_path", "category", "category path", "exam", "series"},
    "subject": {"subject", "subject name"},
    "total_marks": {"total_marks", "total marks", "max marks", "maximum marks", "total"},
    "obtained_marks": {"obtained_marks", "obtained marks", "marks", "score", "marks obtained"},
    "total_questions": {"total_questions", "total questions", "questions", "no of questions"},
    "correct": {"correct", "correct questions", "correct answers", "right"},
    "incorrect": {"incorrect", "incorrect questions", "incorrect answers", "wrong"},
    "time_taken_min": {"time_taken_min", "time taken", "time", "duration", "duration min"},
    "test_time_min": {"test_time_min", "test time", "time allowed", "allowed time",
                      "total time", "paper time"},
    "rank": {"rank", "position"},
    "participants": {"participants", "total appeared", "total attempted", "appeared",
                     "out of", "total students"},
    "percentile": {"percentile"},
    "remarks": {"remarks", "notes", "comments", "observations"},
}


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #
def category_path(db: Database, category_id: int) -> str:
    """Human readable path, e.g. ``JEE Advanced / Vinay Uppal Tests / Physics``."""
    parts: list[str] = []
    seen: set[int] = set()
    current = db.category(category_id)
    while current is not None and current.id not in seen:
        seen.add(current.id)
        parts.append(current.name)
        current = db.category(current.parent_id) if current.parent_id else None
    return " / ".join(reversed(parts))


def export_csv(db: Database, target: str | Path, records: Sequence[TestRecord] | None = None) -> Path:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    records = list(records) if records is not None else db.all_tests()
    records.sort(key=lambda r: (r.test_date, r.id or 0))
    cache: dict[int, str] = {}

    with target.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(EXPORT_COLUMNS)
        for r in records:
            path = cache.setdefault(r.category_id, category_path(db, r.category_id))
            writer.writerow(
                [
                    r.test_date,
                    r.test_name,
                    path,
                    r.subject or "",
                    _num(r.total_marks),
                    _num(r.obtained_marks),
                    f"{r.percentage:.2f}",
                    r.total_questions,
                    r.correct,
                    r.incorrect,
                    r.unattempted,
                    "" if r.accuracy is None else f"{r.accuracy:.2f}",
                    "" if r.time_taken_min is None else _num(r.time_taken_min),
                    "" if r.test_time_min is None else _num(r.test_time_min),
                    "" if r.rank is None else r.rank,
                    "" if r.participants is None else r.participants,
                    "" if r.percentile is None else _num(r.percentile),
                    r.remarks or "",
                ]
            )
    return target


def _num(value: float) -> str:
    return f"{value:g}"


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #
@dataclass
class ImportIssue:
    row: int
    message: str


@dataclass
class ImportResult:
    imported: int = 0
    created_categories: list[str] = field(default_factory=list)
    issues: list[ImportIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.imported > 0 and not self.issues


def _normalise_header(name: str) -> str:
    return " ".join(name.strip().lower().replace("_", " ").split())


def _map_headers(headers: Sequence[str]) -> dict[str, int]:
    lookup: dict[str, str] = {}
    for canonical, aliases in _ALIASES.items():
        for alias in aliases:
            lookup[alias] = canonical
    mapping: dict[str, int] = {}
    for idx, header in enumerate(headers):
        canonical = lookup.get(header.strip().lower())
        if canonical is None:
            canonical = lookup.get(_normalise_header(header))
        if canonical and canonical not in mapping:
            mapping[canonical] = idx
    return mapping


def _parse_date(raw: str) -> str:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
        try:
            from datetime import datetime

            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date “{raw}”")


def _find_category(db: Database, path: str) -> Category | None:
    """Resolve ``A / B / C`` against the category tree (case-insensitive)."""
    parts = [p.strip() for p in path.split("/") if p.strip()]
    if not parts:
        return None
    parent_id: int | None = None
    node: Category | None = None
    for part in parts:
        candidates = db.children(parent_id)
        node = next((c for c in candidates if c.name.lower() == part.lower()), None)
        if node is None:
            return None
        parent_id = node.id
    return node


def _create_path(db: Database, path: str) -> Category:
    """Create missing categories along ``A / B / C`` and return the leaf.

    Level 1 is a principal category; everything below it is a subcategory.
    """
    parts = [p.strip() for p in path.split("/") if p.strip()]
    if not parts:
        raise ValidationError("Category path is empty.")
    root = next(
        (c for c in db.principals() if c.name.lower() == parts[0].lower()), None
    )
    if root is None:
        root = db.create_principal(parts[0])
    node = root
    for part in parts[1:]:
        found = next(
            (c for c in db.children(node.id) if c.name.lower() == part.lower()), None
        )
        if found is None:
            found = db.create_subcategory(part, node.id)
        node = found
    return node


def import_csv(
    db: Database,
    source: str | Path,
    *,
    auto_create_categories: bool = True,
    default_category_id: int | None = None,
) -> ImportResult:
    """Validate then import rows. Nothing is written unless all rows are valid."""
    source = Path(source)
    if not source.exists():
        raise ValidationError("That CSV file does not exist.")
    try:
        text = source.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = source.read_text(encoding="latin-1")

    reader = csv.reader(io.StringIO(text))
    try:
        headers = next(reader)
    except StopIteration:
        raise ValidationError("The CSV file is empty.") from None

    mapping = _map_headers(headers)
    required = {"date", "test_name", "total_marks", "obtained_marks", "total_questions",
                "correct", "incorrect"}
    missing = sorted(required - set(mapping))
    if missing:
        raise ValidationError(
            "CSV is missing required column(s): " + ", ".join(missing)
            + ". Export a fresh CSV from this app to see the expected format."
        )

    result = ImportResult()
    staged: list[dict[str, Any]] = []
    created_names: list[str] = []

    for line_no, row in enumerate(reader, start=2):
        if not row or not any(cell.strip() for cell in row):
            continue

        def cell(key: str) -> str:
            idx = mapping.get(key)
            if idx is None or idx >= len(row):
                return ""
            return row[idx].strip()

        try:
            raw_date = cell("date")
            if not raw_date:
                raise ValueError("Date is missing.")
            iso_date = _parse_date(raw_date)

            path = cell("category_path")
            cat_id = default_category_id
            if path:
                found = _find_category(db, path)
                if found is None:
                    if not auto_create_categories:
                        raise ValueError(f"Unknown category “{path}”.")
                    if path not in created_names:
                        created = _create_path(db, path)
                        created_names.append(path)
                    found = _find_category(db, path)
                cat_id = found.id if found else cat_id
            if not cat_id:
                raise ValueError(
                    "No category: add a 'category' column or pick a default category."
                )

            payload = {
                "category_id": cat_id,
                "subject": cell("subject") or None,
                "test_name": cell("test_name"),
                "test_date": iso_date,
                "total_marks": cell("total_marks"),
                "obtained_marks": cell("obtained_marks"),
                "total_questions": cell("total_questions"),
                "correct": cell("correct"),
                "incorrect": cell("incorrect"),
                "time_taken_min": cell("time_taken_min") or None,
                "test_time_min": cell("test_time_min") or None,
                "rank": cell("rank") or None,
                "participants": cell("participants") or None,
                "percentile": cell("percentile") or None,
                "remarks": cell("remarks") or None,
            }
            validate_test(payload)
            staged.append(payload)
        except (ValueError, ValidationError) as exc:
            message = str(exc).replace("• ", "").replace("\n", " ")
            result.issues.append(ImportIssue(line_no, message))

    if result.issues:
        return result  # do not partially import

    for payload in staged:
        db.add_test(payload)
    result.imported = len(staged)
    result.created_categories = created_names
    return result
