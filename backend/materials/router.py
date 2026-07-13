import uuid
from datetime_utils import (
    serialize_utc_datetime,
    utc_now_naive,
)

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from db import get_db
from models import CourseMaterial, ParseRun
from document_parser.service import (
    DoclingPipelineError,
    parse_file_with_docling,
)


router = APIRouter(prefix="/api/materials", tags=["Materials"])


def serialize_material(material: CourseMaterial):
    return {
        "material_id": material.material_id,
        "unit_id": material.unit_id,
        "course_code": material.course_code,
        "week_number": material.week_number,
        "material_type": material.material_type,
        "original_filename": material.original_filename,
        "logical_path": material.logical_path,
        "file_hash": material.file_hash,
        "blob_path": material.blob_path,
        "status": material.status,
        "version": material.version,
        "created_at": serialize_utc_datetime(material.created_at),
        "parse_status": material.parse_status,
        "parse_error": material.parse_error,
        "parsed_at": serialize_utc_datetime(material.parsed_at),
    }


@router.get("/{material_id}")
async def get_material(
    material_id: str,
    db: AsyncSession = Depends(get_db),
):
    material = await db.get(CourseMaterial, material_id)

    if material is None:
        raise HTTPException(status_code=404, detail="Material not found")

    return {
        "ok": True,
        "material": serialize_material(material),
    }


@router.post("/{material_id}/parse")
async def parse_material(
    material_id: str,
    db: AsyncSession = Depends(get_db),
):
    material = await db.get(
        CourseMaterial,
        material_id,
    )

    if material is None:
        raise HTTPException(
            status_code=404,
            detail="Material not found",
        )

    if not material.blob_path:
        raise HTTPException(
            status_code=400,
            detail="Material has no blob path",
        )

    parse_run_id = str(uuid.uuid4())

    parse_run = ParseRun(
        parse_run_id=parse_run_id,
        material_id=material.material_id,
        extractor="docling",
        extractor_version=None,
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

    db.add(parse_run)

    material.parse_status = "processing"
    material.parse_error = None

    try:
        # Commit first so that the real ParseRun ID exists before
        # artifact extraction and persistence begin.
        await db.commit()

    except Exception as exc:
        await db.rollback()

        raise HTTPException(
            status_code=500,
            detail=(
                "Could not create ParseRun: "
                + str(exc)
            ),
        ) from exc

    try:
        # Docling conversion is synchronous and CPU-heavy.
        # Move it off the FastAPI event-loop thread.
        (
            parsed_document,
            artifact_metadata,
        ) = await run_in_threadpool(
            parse_file_with_docling,
            material.material_id,
            material.blob_path,
            parse_run_id,
        )

        parsed_json = (
            parsed_document.model_dump(
                mode="json"
            )
        )

        current_run = await db.get(
            ParseRun,
            parse_run_id,
        )

        current_material = await db.get(
            CourseMaterial,
            material_id,
        )

        if current_run is None:
            raise RuntimeError(
                "ParseRun disappeared during parsing"
            )

        if current_material is None:
            raise RuntimeError(
                "Material disappeared during parsing"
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

        current_material.parse_status = (
            "extracted"
        )
        current_material.parse_error = None
        current_material.parsed_at = (
        utc_now_naive()
        )

        await db.commit()

        preview_blocks = []

        if parsed_document.pages:
            preview_blocks = (
                parsed_document
                .pages[0]
                .blocks[:20]
            )

        return {
            "ok": True,
            "material_id": (
                current_material.material_id
            ),
            "parse_run_id": parse_run_id,
            "parse_status": "extracted",
            "extractor": (
                parsed_document.extractor
            ),
            "schema_version": (
                parsed_document.schema_version
            ),
            "normalizer_version": (
                parsed_document.normalizer_version
            ),
            "page_count": (
                parsed_document.page_count
            ),
            "block_count": (
                parsed_document.block_count
            ),
            "raw_artifact_path": (
                artifact_metadata.get(
                    "raw_artifact_path"
                )
            ),
            "raw_artifact_sha256": (
                artifact_metadata.get(
                    "raw_artifact_sha256"
                )
            ),
            "preview": [
                {
                    "block_type": (
                        block.block_type
                    ),
                    "text": block.text,
                }
                for block in preview_blocks
            ],
        }

    except Exception as exc:
        await db.rollback()

        failed_run = await db.get(
            ParseRun,
            parse_run_id,
        )

        failed_material = await db.get(
            CourseMaterial,
            material_id,
        )

        artifact_metadata = getattr(
            exc,
            "artifact_metadata",
            {},
        )

        failure_stage = getattr(
            exc,
            "stage",
            "unknown",
        )

        error_message = (
            "[{}] {}".format(
                failure_stage,
                str(exc),
            )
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

        if failed_material is not None:
            failed_material.parse_status = (
                "failed"
            )
            failed_material.parse_error = (
                error_message
            )

        try:
            await db.commit()
        except Exception:
            await db.rollback()

        raise HTTPException(
            status_code=500,
            detail=(
                "Parse failed "
                f"(run {parse_run_id}): "
                + error_message
            ),
        ) from exc