"""Unit tests for statistics calculations (verified against hand-computed values)."""

from __future__ import annotations

import math
import statistics

import pytest

from mocktest_tracker import stats
from mocktest_tracker.database import TestRecord


def rec(**kw) -> TestRecord:
    base = dict(
        id=1,
        category_id=1,
        test_name="T",
        test_date="2026-01-01",
        total_marks=100.0,
        obtained_marks=70.0,
        total_questions=30,
        correct=18,
        incorrect=7,
    )
    base.update(kw)
    return TestRecord(**base)


# --------------------------------------------------------------------------- #
# Record-level derived values
# --------------------------------------------------------------------------- #
def test_unattempted_calculation():
    r = rec(total_questions=30, correct=18, incorrect=7)
    assert r.unattempted == 5


def test_unattempted_never_negative():
    r = rec(total_questions=10, correct=8, incorrect=8)
    assert r.unattempted == 0


def test_percentage():
    r = rec(total_marks=200, obtained_marks=150)
    assert r.percentage == 75.0


def test_percentage_zero_total_is_safe():
    r = rec(total_marks=0, obtained_marks=10)
    assert r.percentage == 0.0


def test_negative_marks_supported():
    r = rec(total_marks=300, obtained_marks=-12)
    assert r.percentage == pytest.approx(-4.0)


def test_accuracy_formula():
    # 18 correct, 7 incorrect -> 18/25 = 72%
    r = rec(correct=18, incorrect=7)
    assert r.accuracy == pytest.approx(72.0)


def test_accuracy_none_when_nothing_attempted():
    r = rec(correct=0, incorrect=0)
    assert r.accuracy is None
    assert stats.accuracy(r) is None


def test_attempt_rate():
    r = rec(total_questions=30, correct=18, incorrect=7)
    assert r.attempt_rate == pytest.approx(25 / 30 * 100)


# --------------------------------------------------------------------------- #
# Summary statistics
# --------------------------------------------------------------------------- #
def make_series():
    # percentages: 50, 60, 70, 80, 90
    return [
        rec(id=1, test_date="2026-01-01", total_marks=100, obtained_marks=50, correct=10, incorrect=10, total_questions=30),
        rec(id=2, test_date="2026-01-11", total_marks=100, obtained_marks=60, correct=12, incorrect=8, total_questions=30),
        rec(id=3, test_date="2026-01-21", total_marks=100, obtained_marks=70, correct=14, incorrect=6, total_questions=30),
        rec(id=4, test_date="2026-02-01", total_marks=100, obtained_marks=80, correct=16, incorrect=4, total_questions=30),
        rec(id=5, test_date="2026-02-11", total_marks=100, obtained_marks=90, correct=18, incorrect=2, total_questions=30),
    ]


def test_summary_basic_values():
    s = stats.summarise(make_series())
    assert s.count == 5
    assert s.avg_marks == pytest.approx(70.0)
    assert s.avg_percentage == pytest.approx(70.0)
    assert s.median_percentage == pytest.approx(70.0)
    assert s.best.obtained_marks == 90
    assert s.worst.obtained_marks == 50
    assert s.latest.obtained_marks == 90
    assert s.avg_last5 == pytest.approx(70.0)


def test_summary_stdev_matches_statistics_module():
    s = stats.summarise(make_series())
    expected = statistics.stdev([50, 60, 70, 80, 90])
    assert s.stdev_percentage == pytest.approx(expected)


def test_summary_last5_last10_on_longer_series():
    recs = [
        rec(id=i, test_date=f"2026-01-{i:02d}", total_marks=100, obtained_marks=i * 10,
            correct=i, incorrect=0, total_questions=20)
        for i in range(1, 13)
    ]
    s = stats.summarise(recs)
    assert s.avg_last5 == pytest.approx(statistics.fmean([80, 90, 100, 110, 120]))
    assert s.avg_last10 == pytest.approx(statistics.fmean([r.percentage for r in recs][-10:]))


def test_summary_question_averages():
    s = stats.summarise(make_series())
    assert s.avg_correct == pytest.approx(14.0)
    assert s.avg_incorrect == pytest.approx(6.0)
    assert s.avg_unattempted == pytest.approx(10.0)


def test_summary_empty_dataset_is_safe():
    s = stats.summarise([])
    assert s.empty
    assert s.count == 0
    assert s.avg_percentage is None
    assert s.avg_accuracy is None
    assert s.stdev_percentage is None
    assert s.trend_delta is None
    assert stats.improvement_label(s.trend_delta) == "Not enough data"


def test_summary_single_test_has_no_stdev():
    s = stats.summarise([rec()])
    assert s.count == 1
    assert s.stdev_percentage is None
    assert s.avg_last5 == pytest.approx(70.0)


def test_trend_direction():
    s = stats.summarise(make_series(), trend_window=2)
    # recent two (80, 90) vs previous two (60, 70) -> +20
    assert s.trend_delta == pytest.approx(20.0)
    assert stats.improvement_label(s.trend_delta) == "Improving"

    # summarise() always orders by date, so shuffling the input must not matter
    shuffled = list(reversed(make_series()))
    s2 = stats.summarise(shuffled, trend_window=2)
    assert s2.trend_delta == pytest.approx(20.0)

    # A genuinely declining series (later dates score worse) must go negative
    decl = [
        rec(id=i, test_date=f"2026-03-{i:02d}", total_marks=100,
            obtained_marks=100 - i * 10, correct=10, incorrect=0, total_questions=30)
        for i in range(1, 6)
    ]
    s3 = stats.summarise(decl, trend_window=2)
    assert s3.trend_delta == pytest.approx(-20.0)
    assert stats.improvement_label(s3.trend_delta) == "Declining"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def test_safe_div():
    assert stats.safe_div(4, 2) == 2
    assert stats.safe_div(4, 0) is None


def test_moving_average():
    assert stats.moving_average([10, 20, 30], 3) == [10, 15, 20]
    assert stats.moving_average([], 3) == []


def test_cumulative_average():
    assert stats.cumulative_average([10, 20, 30]) == [10, 15, 20]


def test_percentile_value():
    values = [50, 60, 70, 80, 90]
    assert stats.percentile_value(values, 0) == 50
    assert stats.percentile_value(values, 100) == 90
    assert stats.percentile_value(values, 50) == 70
    assert stats.percentile_value([], 50) is None


def test_filter_by_range_and_presets():
    recs = make_series()
    assert len(stats.filter_by_range(recs, "2026-01-01", "2026-01-31")) == 3
    assert stats.preset_range("all") == (None, None)
    start, end = stats.preset_range("30d")
    assert start and end


def test_x_labels():
    recs = make_series()
    assert stats.x_labels(recs, "index")[0] == "#1"
    assert "Jan" in stats.x_labels(recs, "date")[0]
