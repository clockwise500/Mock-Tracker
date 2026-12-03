"""Statistics calculations.

Everything here is pure Python and works on :class:`~mocktest_tracker.database.TestRecord`
objects, which makes it trivially unit-testable and keeps the UI dumb.

Rules implemented:
* Cross-test comparisons always use percentages, never raw marks.
* Accuracy = correct / (correct + incorrect) * 100  -> ``None`` when nothing attempted.
* Attempt rate = (correct + incorrect) / total questions * 100.
* All averages / deviations guard against empty data and divide-by-zero.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Sequence

from .database import TestRecord


# --------------------------------------------------------------------------- #
# Primitive helpers
# --------------------------------------------------------------------------- #
def safe_div(numerator: float, denominator: float) -> float | None:
    """Return None instead of raising / producing inf on zero denominators."""
    try:
        if denominator is None or denominator == 0:
            return None
        return numerator / denominator
    except (TypeError, ZeroDivisionError):
        return None


def percentage(obtained: float, total: float) -> float:
    value = safe_div(obtained, total)
    return 0.0 if value is None else value * 100.0


def accuracy(rec: TestRecord) -> float | None:
    attempted = rec.correct + rec.incorrect
    value = safe_div(rec.correct, attempted)
    return None if value is None else value * 100.0


def attempt_rate(rec: TestRecord) -> float:
    value = safe_div(rec.correct + rec.incorrect, rec.total_questions)
    return 0.0 if value is None else value * 100.0


def mean(values: Iterable[float]) -> float | None:
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def median(values: Iterable[float]) -> float | None:
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def stdev(values: Iterable[float]) -> float | None:
    """Sample standard deviation; None for < 2 samples."""
    values = [v for v in values if v is not None]
    if len(values) < 2:
        return None
    return statistics.stdev(values)


def percentile_value(values: Sequence[float], pct: float) -> float | None:
    """Linear-interpolated percentile (pct in 0..100)."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * (pct / 100.0)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[int(rank)]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def moving_average(values: Sequence[float], window: int) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        chunk = values[max(0, i - window + 1) : i + 1]
        out.append(statistics.fmean(chunk) if chunk else None)
    return out


def cumulative_average(values: Sequence[float]) -> list[float | None]:
    out: list[float | None] = []
    total = 0.0
    for i, v in enumerate(values, start=1):
        total += v
        out.append(total / i)
    return out


# --------------------------------------------------------------------------- #
# Summary dataclass
# --------------------------------------------------------------------------- #
@dataclass
class Summary:
    count: int = 0
    avg_marks: float | None = None
    avg_percentage: float | None = None
    best: TestRecord | None = None
    worst: TestRecord | None = None
    latest: TestRecord | None = None
    avg_last5: float | None = None
    avg_last10: float | None = None
    median_percentage: float | None = None
    stdev_percentage: float | None = None
    avg_accuracy: float | None = None
    avg_attempt_rate: float | None = None
    avg_correct: float | None = None
    avg_incorrect: float | None = None
    avg_unattempted: float | None = None
    total_questions: int = 0
    total_correct: int = 0
    total_incorrect: int = 0
    avg_time_min: float | None = None
    best_percentile: float | None = None
    tests: list[TestRecord] = field(default_factory=list)
    trend_delta: float | None = None  # recent vs previous window, percentage points

    @property
    def empty(self) -> bool:
        return self.count == 0


def summarise(records: Sequence[TestRecord], trend_window: int = 5) -> Summary:
    """Compute the dashboard statistics for a set of tests (any order)."""
    recs = sorted(records, key=lambda r: (r.test_date, r.id or 0))
    summary = Summary(tests=list(recs))
    if not recs:
        return summary

    summary.count = len(recs)
    pcts = [r.percentage for r in recs]
    marks = [r.obtained_marks for r in recs]

    summary.avg_marks = mean(marks)
    summary.avg_percentage = mean(pcts)
    summary.median_percentage = median(pcts)
    summary.stdev_percentage = stdev(pcts)

    best = max(recs, key=lambda r: r.percentage)
    worst = min(recs, key=lambda r: r.percentage)
    summary.best, summary.worst = best, worst
    summary.latest = recs[-1]

    summary.avg_last5 = mean([r.percentage for r in recs[-5:]])
    summary.avg_last10 = mean([r.percentage for r in recs[-10:]])
    summary.avg_accuracy = mean([accuracy(r) for r in recs])
    summary.avg_attempt_rate = mean([attempt_rate(r) for r in recs])
    summary.avg_correct = mean([r.correct for r in recs])
    summary.avg_incorrect = mean([r.incorrect for r in recs])
    summary.avg_unattempted = mean([r.unattempted for r in recs])
    summary.total_questions = sum(r.total_questions for r in recs)
    summary.total_correct = sum(r.correct for r in recs)
    summary.total_incorrect = sum(r.incorrect for r in recs)
    summary.avg_time_min = mean([r.time_taken_min for r in recs if r.time_taken_min])
    summary.best_percentile = max(
        (r.percentile for r in recs if r.percentile is not None), default=None
    )

    # Recent vs older performance (in percentage points).
    if len(pcts) >= 2 * trend_window:
        recent = statistics.fmean(pcts[-trend_window:])
        previous = statistics.fmean(pcts[-2 * trend_window : -trend_window])
        summary.trend_delta = recent - previous
    elif len(pcts) >= 2:
        half = len(pcts) // 2
        recent = statistics.fmean(pcts[half:])
        previous = statistics.fmean(pcts[:half])
        summary.trend_delta = recent - previous

    return summary


# --------------------------------------------------------------------------- #
# Series builders for charts
# --------------------------------------------------------------------------- #
def date_range(records: Sequence[TestRecord]) -> tuple[str, str]:
    if not records:
        today = date.today().isoformat()
        return today, today
    dates = sorted(r.test_date for r in records)
    return dates[0], dates[-1]


def filter_by_range(
    records: Sequence[TestRecord], start: str | None, end: str | None
) -> list[TestRecord]:
    out = []
    for r in records:
        if start and r.test_date < start:
            continue
        if end and r.test_date > end:
            continue
        out.append(r)
    return out


def preset_range(preset: str, today: date | None = None) -> tuple[str | None, str | None]:
    """Translate a UI preset into an ISO (start, end) pair. ``None`` = unbounded."""
    today = today or date.today()
    if preset in ("all", "All time"):
        return None, None
    if preset == "30d":
        return (today - timedelta(days=30)).isoformat(), today.isoformat()
    if preset == "90d":
        return (today - timedelta(days=90)).isoformat(), today.isoformat()
    if preset == "6m":
        return (today - timedelta(days=182)).isoformat(), today.isoformat()
    if preset == "12m":
        return (today - timedelta(days=365)).isoformat(), today.isoformat()
    if preset == "ytd":
        return date(today.year, 1, 1).isoformat(), today.isoformat()
    return None, None


def x_labels(records: Sequence[TestRecord], mode: str = "date") -> list[str]:
    """Chart x labels. ``date`` shows dd MMM, ``index`` shows #1, #2 ..."""
    ordered = sorted(records, key=lambda r: (r.test_date, r.id or 0))
    if mode == "index":
        return [f"#{i}" for i in range(1, len(ordered) + 1)]
    labels = []
    for r in ordered:
        try:
            labels.append(r.date_obj.strftime("%d %b %y"))
        except Exception:  # pragma: no cover - defensive
            labels.append(r.test_date)
    return labels


def group_percentages(
    records: Sequence[TestRecord], group_fn
) -> dict[str, list[float]]:
    groups: dict[str, list[float]] = {}
    for r in records:
        groups.setdefault(group_fn(r), []).append(r.percentage)
    return groups


def improvement_label(delta: float | None) -> str:
    if delta is None:
        return "Not enough data"
    if delta > 2:
        return "Improving"
    if delta < -2:
        return "Declining"
    return "Steady"
