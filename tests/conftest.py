"""Shared pytest fixtures.

A brand-new database is intentionally **empty** (no principal categories, no
subcategories, no subjects) — the user builds their own. Tests therefore create
the structure they need through the public API instead of relying on seed data.
"""

from __future__ import annotations

import pytest

from mocktest_tracker.database import Database


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def build_tree(db: Database) -> dict[str, int]:
    """Create a representative structure and return ids by lookup name.

    Mirrors a typical user setup: three principals, four subcategories, four
    subjects, with each subcategory declaring which subjects it logs.
    """
    maths = db.create_subject("Maths")
    physics = db.create_subject("Physics")
    chemistry = db.create_subject("Chemistry")
    nonroutine = db.create_subject("Math (Non routine)")

    isi = db.create_principal("ISI")
    isi_rsm = db.create_subcategory("RSM", isi.id, subject_ids=[nonroutine.id])

    advanced = db.create_principal("JEE Advanced")
    adv_allen = db.create_subcategory(
        "Allen Full Mocks", advanced.id,
        subject_ids=[maths.id, physics.id, chemistry.id],
    )
    adv_vu = db.create_subcategory("VU Mocks", advanced.id, subject_ids=[physics.id])

    mains = db.create_principal("JEE Mains")
    main_allen = db.create_subcategory(
        "Allen Full Mocks", mains.id,
        subject_ids=[maths.id, physics.id, chemistry.id],
    )

    return {
        "maths": maths.id,
        "physics": physics.id,
        "chemistry": chemistry.id,
        "nonroutine": nonroutine.id,
        "isi": isi.id,
        "isi_rsm": isi_rsm.id,
        "jee_advanced": advanced.id,
        "adv_allen": adv_allen.id,
        "adv_vu": adv_vu.id,
        "jee_main": mains.id,
        "main_allen": main_allen.id,
    }


@pytest.fixture()
def tree(db) -> dict[str, int]:
    return build_tree(db)


def make_payload(category_id: int, **overrides):
    base = {
        "category_id": category_id,
        "test_name": "Mock 1",
        "test_date": "2026-03-01",
        "total_marks": 300,
        "obtained_marks": 210,
        "total_questions": 75,
        "correct": 50,
        "incorrect": 15,
    }
    base.update(overrides)
    return base
