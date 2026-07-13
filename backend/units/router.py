from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_db
from models import Unit, CourseMaterial, ParseRun, ParseQualityReport
from workspace_state import build_material_current_state


router = APIRouter(prefix="/api/units", tags=["Units"])


def serialize_unit(unit: Unit):
    return {
        "unit_id": unit.unit_id,
        "title": unit.title,
        "course_code": unit.course_code,
        "status": unit.status,
        "created_at": unit.created_at.isoformat() if unit.created_at else None,
    }


def serialize_material(material: CourseMaterial):
    return {
        "material_id": material.material_id,
        "week_number": material.week_number,
        "material_type": material.material_type,
        "original_filename": material.original_filename,
        "logical_path": material.logical_path,
        "file_hash": material.file_hash,
        "blob_path": material.blob_path,
        "status": material.status,
        "version": material.version,
        "created_at": material.created_at.isoformat() if material.created_at else None,
        "parse_status": material.parse_status,
        "parse_error": material.parse_error,
        "parsed_at": material.parsed_at.isoformat() if material.parsed_at else None,
    }


@router.get("")
async def list_units(db: AsyncSession = Depends(get_db)):
    stmt = (
        select(Unit)
        .where(Unit.status == "active")
        .order_by(Unit.created_at.desc())
    )

    result = await db.execute(stmt)
    units = result.scalars().all()

    return {
        "ok": True,
        "units": [serialize_unit(unit) for unit in units],
    }


@router.get("/{unit_id}")
async def get_unit_detail(
    unit_id: str,
    db: AsyncSession = Depends(get_db),
):
    unit = await db.get(Unit, unit_id)

    if unit is None:
        raise HTTPException(status_code=404, detail="Unit not found")

    stmt = (
        select(CourseMaterial)
        .where(
            CourseMaterial.unit_id == unit_id,
            CourseMaterial.status == "active",
        )
        .order_by(
            CourseMaterial.week_number.asc().nulls_last(),
            CourseMaterial.created_at.asc(),
        )
    )

    result = await db.execute(stmt)
    materials = result.scalars().all()

    return {
        "ok": True,
        "unit": serialize_unit(unit),
        "materials": [serialize_material(material) for material in materials],
    }


@router.get("/{unit_id}/workspace")
async def get_unit_workspace(
    unit_id: str,
    db: AsyncSession = Depends(get_db),
):
    unit = await db.get(Unit, unit_id)

    if unit is None:
        raise HTTPException(status_code=404, detail="Unit not found")

    material_stmt = (
        select(CourseMaterial)
        .where(
            CourseMaterial.unit_id == unit_id,
            CourseMaterial.status == "active",
        )
        .order_by(
            CourseMaterial.week_number.asc().nulls_last(),
            CourseMaterial.created_at.asc(),
        )
    )
    material_result = await db.execute(material_stmt)
    materials = material_result.scalars().all()
    material_ids = [material.material_id for material in materials]

    parse_runs = []
    quality_reports = []

    if material_ids:
        runs_result = await db.execute(
            select(ParseRun)
            .where(ParseRun.material_id.in_(material_ids))
            .order_by(ParseRun.created_at.desc())
        )
        parse_runs = runs_result.scalars().all()

        reports_result = await db.execute(
            select(ParseQualityReport)
            .where(ParseQualityReport.material_id.in_(material_ids))
            .order_by(ParseQualityReport.created_at.desc())
        )
        quality_reports = reports_result.scalars().all()

    runs_by_material = {}
    for run in parse_runs:
        runs_by_material.setdefault(run.material_id, []).append(run)

    reports_by_material = {}
    for report in quality_reports:
        reports_by_material.setdefault(report.material_id, []).append(report)

    workspace_materials = []
    parsed_count = 0
    needs_review_count = 0

    for material in materials:
        current_state = build_material_current_state(
            material=material,
            parse_runs=runs_by_material.get(material.material_id, []),
            quality_reports=reports_by_material.get(material.material_id, []),
        )

        if current_state["is_parsed"]:
            parsed_count += 1

        if current_state["needs_review"]:
            needs_review_count += 1

        material_payload = serialize_material(material)
        material_payload.update({
            "parse_status": current_state["parse_status"],
            "latest_parse_run_id": current_state["latest_parse_run_id"],
            "latest_successful_parse_run_id": current_state["latest_successful_parse_run_id"],
            "latest_quality_report_id": current_state["latest_quality_report_id"],
            "latest_quality_score": current_state["latest_quality_score"],
            "latest_quality_decision": current_state["latest_quality_decision"],
            "latest_quality_risk_level": current_state["latest_quality_risk_level"],
            "latest_quality_risk_pages": current_state["latest_quality_risk_pages"],
            "flagged_page_count": current_state["flagged_page_count"],
            "needs_review": current_state["needs_review"],
            "is_parsed": current_state["is_parsed"],
            "is_processing": current_state["is_processing"],
        })

        workspace_materials.append(material_payload)

    return {
        "ok": True,
        "unit": serialize_unit(unit),
        "summary": {
            "materials": len(materials),
            "parsed": parsed_count,
            "not_parsed": len(materials) - parsed_count,
            "needs_review": needs_review_count,
        },
        "materials": workspace_materials,
    }
