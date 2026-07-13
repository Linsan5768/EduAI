import uuid
from pathlib import Path
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from db import get_db
from models import ParseRun, ParseQualityReport
from document_parser.quality_gate import (
    evaluate_parse_quality,
)
from document_parser.service import (
    renormalize_docling_artifact,
)


router = APIRouter(tags=["Parse Runs"])

def artifact_file_available(
    artifact_path: Optional[str],
) -> bool:
    if not artifact_path:
        return False

    try:
        return Path(
            artifact_path
        ).is_file()
    except OSError:
        return False


def serialize_parse_run(
    run: ParseRun,
    *,
    include_normalized_json: bool = False,
    include_artifact_paths: bool = False,
):
    payload = {
        "parse_run_id": run.parse_run_id,
        "material_id": run.material_id,
        "source_parse_run_id": (
            run.source_parse_run_id
        ),
        "extractor": run.extractor,
        "extractor_version": (
            run.extractor_version
        ),
        "status": run.status,
        "page_count": run.page_count,
        "block_count": run.block_count,
        "schema_version": run.schema_version,
        "normalizer_version": (
            run.normalizer_version
        ),
        "raw_artifact_available": (
            artifact_file_available(
                run.raw_artifact_path
            )
        ),
        "raw_artifact_sha256": (
            run.raw_artifact_sha256
        ),
        "raw_artifact_size_bytes": (
            run.raw_artifact_size_bytes
        ),
        "markdown_artifact_available": (
            artifact_file_available(
                run.markdown_artifact_path
            )
        ),
        "error": run.error,
        "created_at": (
            run.created_at.isoformat()
            if run.created_at
            else None
        ),
    }

    if include_artifact_paths:
        payload["raw_artifact_path"] = (
            run.raw_artifact_path
        )
        payload["markdown_artifact_path"] = (
            run.markdown_artifact_path
        )

    if include_normalized_json:
        payload["normalized_json"] = (
            run.normalized_json
        )

    return payload


def serialize_quality_report(report: ParseQualityReport):
    report_json = report.report_json or {}

    return {
        "quality_report_id": report.quality_report_id,
        "parse_run_id": report.parse_run_id,
        "material_id": report.material_id,
        "overall_score": report.overall_score,
        "decision": report.decision,
        "risk_level": report.risk_level,
        "scores": report.scores_json,
        "risk_reasons": report.risk_reasons_json,
        "risk_pages": report_json.get("risk_pages", []) if isinstance(report_json, dict) else [],
        "metrics": report_json.get("metrics", {}) if isinstance(report_json, dict) else {},
        "created_at": report.created_at.isoformat() if report.created_at else None,
    }


@router.get("/api/materials/{material_id}/parse-runs")
async def list_parse_runs_for_material(
    material_id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ParseRun)
        .where(ParseRun.material_id == material_id)
        .order_by(ParseRun.created_at.desc())
    )

    result = await db.execute(stmt)
    runs = result.scalars().all()

    return {
        "ok": True,
        "material_id": material_id,
        "parse_runs": [
            serialize_parse_run(run)
            for run in runs
        ],
    }


@router.get("/api/parse-runs/{parse_run_id}")
async def get_parse_run(
    parse_run_id: str,
    db: AsyncSession = Depends(get_db),
):
    parse_run = await db.get(ParseRun, parse_run_id)

    if parse_run is None:
        raise HTTPException(status_code=404, detail="Parse run not found")

    return {
        "ok": True,
        "parse_run": serialize_parse_run(
            parse_run,
            include_normalized_json=True,
            include_artifact_paths=True,
        ),
    }

@router.post(
    "/api/parse-runs/{parse_run_id}/renormalize"
)
async def renormalize_parse_run(
    parse_run_id: str,
    db: AsyncSession = Depends(get_db),
):
    source_run = await db.get(
        ParseRun,
        parse_run_id,
    )

    if source_run is None:
        raise HTTPException(
            status_code=404,
            detail="Source parse run not found",
        )

    if source_run.status != "extracted":
        raise HTTPException(
            status_code=400,
            detail=(
                "Only extracted parse runs "
                "can be renormalized"
            ),
        )

    if not source_run.raw_artifact_path:
        raise HTTPException(
            status_code=400,
            detail=(
                "Source parse run has no "
                "raw Docling artifact"
            ),
        )

    if not source_run.raw_artifact_sha256:
        raise HTTPException(
            status_code=400,
            detail=(
                "Source parse run has no "
                "raw artifact SHA-256"
            ),
        )

    new_parse_run_id = str(uuid.uuid4())

    material_id = source_run.material_id
    source_raw_artifact_path = (
        source_run.raw_artifact_path
    )
    source_raw_artifact_sha256 = (
        source_run.raw_artifact_sha256
    )
    source_markdown_artifact_path = (
        source_run.markdown_artifact_path
    )

    new_run = ParseRun(
        parse_run_id=new_parse_run_id,
        material_id=material_id,
        source_parse_run_id=(
            source_run.parse_run_id
        ),
        extractor="docling",
        extractor_version=(
            source_run.extractor_version
        ),
        status="processing",
        page_count=None,
        block_count=None,
        normalized_json=None,
        schema_version=None,
        normalizer_version=None,
        raw_artifact_path=None,
        raw_artifact_sha256=None,
        raw_artifact_size_bytes=None,
        markdown_artifact_path=None,
        error=None,
    )

    db.add(new_run)

    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()

        raise HTTPException(
            status_code=500,
            detail=(
                "Could not create replay ParseRun: "
                + str(exc)
            ),
        ) from exc

    try:
        (
            parsed_document,
            artifact_metadata,
        ) = await run_in_threadpool(
            renormalize_docling_artifact,
            material_id,
            source_raw_artifact_path,
            source_raw_artifact_sha256,
            source_markdown_artifact_path,
            new_parse_run_id,
        )

        parsed_json = (
            parsed_document.model_dump(
                mode="json"
            )
        )

        current_run = await db.get(
            ParseRun,
            new_parse_run_id,
        )

        if current_run is None:
            raise RuntimeError(
                "Replay ParseRun disappeared"
            )

        current_run.status = "extracted"
        current_run.extractor = (
            parsed_document.extractor
        )
        current_run.page_count = (
            parsed_document.page_count
        )
        current_run.block_count = (
            parsed_document.block_count
        )
        current_run.normalized_json = (
            parsed_json
        )
        current_run.schema_version = (
            parsed_document.schema_version
        )
        current_run.normalizer_version = (
            parsed_document.normalizer_version
        )
        current_run.raw_artifact_path = (
            artifact_metadata.get(
                "raw_artifact_path"
            )
        )
        current_run.raw_artifact_sha256 = (
            artifact_metadata.get(
                "raw_artifact_sha256"
            )
        )
        current_run.raw_artifact_size_bytes = (
            artifact_metadata.get(
                "raw_artifact_size_bytes"
            )
        )
        current_run.markdown_artifact_path = (
            artifact_metadata.get(
                "markdown_artifact_path"
            )
        )
        current_run.error = None

        await db.commit()

        return {
            "ok": True,
            "source_parse_run_id": (
                parse_run_id
            ),
            "parse_run": serialize_parse_run(
                current_run,
                include_normalized_json=False,
                include_artifact_paths=True,
            ),
        }

    except Exception as exc:
        await db.rollback()

        failed_run = await db.get(
            ParseRun,
            new_parse_run_id,
        )

        artifact_metadata = getattr(
            exc,
            "artifact_metadata",
            {},
        ) or {}

        failure_stage = getattr(
            exc,
            "stage",
            "unknown",
        )

        error_message = "[{}] {}".format(
            failure_stage,
            str(exc),
        )

        if failed_run is not None:
            failed_run.status = "failed"
            failed_run.error = error_message

            if artifact_metadata:
                failed_run.raw_artifact_path = (
                    artifact_metadata.get(
                        "raw_artifact_path"
                    )
                )
                failed_run.raw_artifact_sha256 = (
                    artifact_metadata.get(
                        "raw_artifact_sha256"
                    )
                )
                failed_run.raw_artifact_size_bytes = (
                    artifact_metadata.get(
                        "raw_artifact_size_bytes"
                    )
                )
                failed_run.markdown_artifact_path = (
                    artifact_metadata.get(
                        "markdown_artifact_path"
                    )
                )

        try:
            await db.commit()
        except Exception:
            await db.rollback()

        raise HTTPException(
            status_code=500,
            detail=(
                "Renormalization failed "
                f"(run {new_parse_run_id}): "
                + error_message
            ),
        ) from exc

@router.post("/api/parse-runs/{parse_run_id}/quality-check")
async def quality_check_parse_run(
    parse_run_id: str,
    db: AsyncSession = Depends(get_db),
):
    parse_run = await db.get(ParseRun, parse_run_id)

    if parse_run is None:
        raise HTTPException(status_code=404, detail="Parse run not found")

    if parse_run.status != "extracted":
        raise HTTPException(
            status_code=400,
            detail="Only extracted parse runs can be quality checked",
        )

    if not parse_run.normalized_json:
        raise HTTPException(
            status_code=400,
            detail="Parse run has no normalized_json",
        )

    report = evaluate_parse_quality(parse_run.normalized_json)

    quality_report = ParseQualityReport(
        quality_report_id=str(uuid.uuid4()),
        parse_run_id=parse_run.parse_run_id,
        material_id=parse_run.material_id,
        overall_score=report["overall_score"],
        decision=report["decision"],
        risk_level=report["risk_level"],
        scores_json=report["scores"],
        risk_reasons_json=report["risk_reasons"],
        report_json=report,
    )

    db.add(quality_report)
    await db.commit()

    return {
        "ok": True,
        **serialize_quality_report(quality_report),
    }


@router.get("/api/quality-reports/{quality_report_id}")
async def get_quality_report(
    quality_report_id: str,
    db: AsyncSession = Depends(get_db),
):
    quality_report = await db.get(ParseQualityReport, quality_report_id)

    if quality_report is None:
        raise HTTPException(status_code=404, detail="Quality report not found")

    return {
        "ok": True,
        "quality_report": serialize_quality_report(quality_report),
    }
