from datetime import datetime


SUCCESSFUL_PARSE_STATUSES = {"extracted", "parsed", "complete", "completed"}
PROCESSING_PARSE_STATUSES = {"parsing", "processing", "running"}
REVIEW_DECISIONS = {"usable_with_review", "review_required", "needs_repair"}


def parse_run_created_at(run):
    return getattr(run, "created_at", None)


def quality_report_created_at(report):
    return getattr(report, "created_at", None)


def is_successful_parse_run(run) -> bool:
    return (getattr(run, "status", "") or "").lower() in SUCCESSFUL_PARSE_STATUSES


def is_processing_parse_run(run) -> bool:
    return (getattr(run, "status", "") or "").lower() in PROCESSING_PARSE_STATUSES


def latest_by_created_at(items):
    if not items:
        return None
    return sorted(items, key=lambda item: parse_run_created_at(item) or datetime.min, reverse=True)[0]


def latest_report_for_parse_run(parse_run, reports):
    if parse_run is None:
        return None

    matching_reports = [
        report
        for report in reports
        if getattr(report, "parse_run_id", None) == getattr(parse_run, "parse_run_id", None)
    ]

    if not matching_reports:
        return None

    return sorted(
        matching_reports,
        key=lambda report: quality_report_created_at(report) or datetime.min,
        reverse=True,
    )[0]


def build_material_current_state(material, parse_runs, quality_reports):
    """Derive the current workspace state from persisted backend records.

    Rules:
    - Parsed/not parsed is determined by the latest successful parse run, not by
      potentially stale CourseMaterial.parse_status.
    - Quality belongs only to the current successful parse run.
    - Older quality reports are ignored when a newer successful parse run exists.
    """

    sorted_runs = sorted(
        parse_runs,
        key=lambda run: parse_run_created_at(run) or datetime.min,
        reverse=True,
    )

    latest_parse_run = sorted_runs[0] if sorted_runs else None
    successful_runs = [run for run in sorted_runs if is_successful_parse_run(run)]
    latest_successful_parse_run = successful_runs[0] if successful_runs else None
    current_quality_report = latest_report_for_parse_run(
        latest_successful_parse_run,
        quality_reports,
    )

    if latest_successful_parse_run is not None:
        parse_status = getattr(latest_successful_parse_run, "status", "extracted")
        is_parsed = True
    elif latest_parse_run is not None:
        parse_status = getattr(latest_parse_run, "status", "failed")
        is_parsed = False
    else:
        parse_status = getattr(material, "parse_status", None) or "not_parsed"
        is_parsed = False

    decision = getattr(current_quality_report, "decision", None)
    risk_level = getattr(current_quality_report, "risk_level", None)
    report_json = getattr(current_quality_report, "report_json", None) or {}
    risk_pages = report_json.get("risk_pages", []) if isinstance(report_json, dict) else []

    return {
        "parse_status": parse_status,
        "is_parsed": is_parsed,
        "is_processing": bool(latest_parse_run and is_processing_parse_run(latest_parse_run)),
        "latest_parse_run_id": getattr(latest_parse_run, "parse_run_id", None),
        "latest_successful_parse_run_id": getattr(latest_successful_parse_run, "parse_run_id", None),
        "latest_quality_report_id": getattr(current_quality_report, "quality_report_id", None),
        "latest_quality_score": getattr(current_quality_report, "overall_score", None),
        "latest_quality_decision": decision,
        "latest_quality_risk_level": risk_level,
        "latest_quality_risk_pages": risk_pages,
        "flagged_page_count": len({
            risk.get("page", risk.get("page_number"))
            for risk in risk_pages
            if isinstance(risk, dict) and risk.get("page", risk.get("page_number")) is not None
        }),
        "needs_review": decision in REVIEW_DECISIONS,
    }
