from dataclasses import dataclass
from datetime import datetime

from workspace_state import build_material_current_state


@dataclass
class Material:
    parse_status: str = "not_parsed"


@dataclass
class Run:
    parse_run_id: str
    status: str
    created_at: datetime


@dataclass
class Report:
    quality_report_id: str
    parse_run_id: str
    material_id: str
    overall_score: float
    decision: str
    risk_level: str
    report_json: dict
    created_at: datetime


def dt(hour: int) -> datetime:
    return datetime(2026, 7, 13, hour, 0, 0)


def report(report_id: str, run_id: str, decision: str = "usable", hour: int = 12) -> Report:
    return Report(
        quality_report_id=report_id,
        parse_run_id=run_id,
        material_id="m1",
        overall_score=0.927,
        decision=decision,
        risk_level="medium",
        report_json={
            "risk_pages": [
                {"page": 14, "risk_type": "image_ocr", "severity": "medium"},
                {"page": 14, "risk_type": "table_review_candidate", "severity": "low"},
                {"page": 19, "risk_type": "image_ocr", "severity": "medium"},
            ]
        },
        created_at=dt(hour),
    )


def test_no_parse_runs_is_not_parsed():
    state = build_material_current_state(Material(), [], [])

    assert state["parse_status"] == "not_parsed"
    assert state["is_parsed"] is False
    assert state["latest_successful_parse_run_id"] is None
    assert state["latest_quality_score"] is None


def test_failed_parse_without_success_is_failed():
    state = build_material_current_state(
        Material(),
        [Run("r1", "failed", dt(10))],
        [],
    )

    assert state["parse_status"] == "failed"
    assert state["is_parsed"] is False


def test_successful_parse_without_quality_is_parsed_with_no_quality():
    state = build_material_current_state(
        Material(),
        [Run("r1", "extracted", dt(10))],
        [],
    )

    assert state["parse_status"] == "extracted"
    assert state["is_parsed"] is True
    assert state["latest_successful_parse_run_id"] == "r1"
    assert state["latest_quality_report_id"] is None


def test_successful_parse_with_usable_quality():
    state = build_material_current_state(
        Material(),
        [Run("r1", "extracted", dt(10))],
        [report("q1", "r1", "usable")],
    )

    assert state["latest_quality_score"] == 0.927
    assert state["latest_quality_decision"] == "usable"
    assert state["needs_review"] is False


def test_successful_parse_with_usable_with_review_quality_counts_unique_pages():
    state = build_material_current_state(
        Material(),
        [Run("r1", "extracted", dt(10))],
        [report("q1", "r1", "usable_with_review")],
    )

    assert state["latest_quality_decision"] == "usable_with_review"
    assert state["needs_review"] is True
    assert state["flagged_page_count"] == 2


def test_quality_for_older_run_is_not_used_for_newer_successful_run():
    state = build_material_current_state(
        Material(),
        [
            Run("old", "extracted", dt(10)),
            Run("new", "extracted", dt(11)),
        ],
        [report("q-old", "old", "usable_with_review")],
    )

    assert state["latest_successful_parse_run_id"] == "new"
    assert state["latest_quality_report_id"] is None
    assert state["latest_quality_score"] is None


def test_newer_failed_run_does_not_hide_existing_successful_result():
    state = build_material_current_state(
        Material(),
        [
            Run("old-success", "extracted", dt(10)),
            Run("new-failed", "failed", dt(11)),
        ],
        [report("q1", "old-success", "usable")],
    )

    assert state["latest_parse_run_id"] == "new-failed"
    assert state["latest_successful_parse_run_id"] == "old-success"
    assert state["is_parsed"] is True
    assert state["latest_quality_report_id"] == "q1"
