import uuid
from pathlib import Path
from typing import List, Optional, Literal

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_db
from models import FileBlob, ImportSession, StagedImportAsset, CourseMaterial, Unit

from .infer import infer_asset_metadata
from .dedupe import build_material_key, build_slot_key
from .storage import save_upload_temp_and_hash, register_or_reuse_blob
from .filter import should_skip_upload


router = APIRouter(prefix="/api/local-import", tags=["Local Import"])

ImportAction = Literal[
    "import",
    "skip_new",
    "replace_existing",
    "keep_both",
]


class ConfirmDecision(BaseModel):
    asset_id: str
    action: ImportAction


class ConfirmImportRequest(BaseModel):
    session_id: str
    decisions: List[ConfirmDecision]


@router.post("/preview")
async def preview_local_import(
    unit_id: str = Form(...),
    files: List[UploadFile] = File(...),
    relative_paths: Optional[List[str]] = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload multiple files and return inferred metadata preview.

    This version:
    - skips system / unsupported files
    - computes file hash
    - reuses existing blob if same file already exists
    - avoids storing duplicate files twice
    - detects exact and possible duplicates in current upload batch
    """

    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    session_id = str(uuid.uuid4())

    session_record = ImportSession(
    session_id=session_id,
    status="preview",
    asset_count=0,
    skipped_count=0,
)

    db.add(session_record)

    assets = []
    skipped_assets = []

    seen_hashes = {}
    seen_slot_keys = {}
    seen_material_keys = {}

    for index, file in enumerate(files):
        if relative_paths and index < len(relative_paths):
            relative_path = relative_paths[index]
        else:
            relative_path = file.filename

        if not relative_path:
            relative_path = file.filename

        safe_relative_path = relative_path.replace("\\", "/").lstrip("/")

        # 1. Skip system files / unsupported files before saving
        if should_skip_upload(safe_relative_path):
            skipped_assets.append({
                "filename": Path(safe_relative_path).name,
                "relative_path": safe_relative_path,
                "status": "skipped",
                "reason": "Unsupported, hidden, or system file",
            })
            continue

        # 2. Infer course/week/type metadata from path
        metadata = infer_asset_metadata(safe_relative_path)

        extension = metadata.get("extension") or Path(safe_relative_path).suffix.lower()

        # 3. Save to temp and compute hash
        temp_path, file_hash, size_bytes = await save_upload_temp_and_hash(
            upload_file=file,
            extension=extension,
        )

        # 4. Register or reuse content-addressed blob
        blob_result = register_or_reuse_blob(
            temp_path=temp_path,
            file_hash=file_hash,
            extension=extension,
            original_filename=Path(safe_relative_path).name,
        )

        # 5. Build duplicate keys
        material_key = build_material_key(
            detected_course=metadata.get("detected_course"),
            detected_week=metadata.get("detected_week"),
            detected_type=metadata.get("detected_type"),
            filename=metadata.get("filename"),
        )

        slot_key = build_slot_key(
            detected_course=metadata.get("detected_course"),
            detected_week=metadata.get("detected_week"),
            detected_type=metadata.get("detected_type"),
        )

        existing_material_by_hash = await find_active_material_by_hash(
            db=db,
            unit_id=unit_id,
            file_hash=file_hash,
        )

        existing_material_by_slot = await find_active_material_by_slot(
            db=db,
            unit_id=unit_id,
            slot_key=slot_key,
        )

        duplicate_status = "new"
        duplicate_reason = None
        duplicate_of_asset_id = None

        # 1. Exact duplicate in this upload batch
        if file_hash in seen_hashes:
            duplicate_status = "exact_duplicate_in_batch"
            duplicate_reason = "Same file content already uploaded in this batch"
            duplicate_of_asset_id = seen_hashes[file_hash]["asset_id"]

        # 2. Same slot already exists in this Unit
        elif existing_material_by_slot is not None:
            if existing_material_by_slot.file_hash == file_hash:
                duplicate_status = "exact_duplicate_existing"
                duplicate_reason = "Same file already exists in this week/type slot"
            else:
                duplicate_status = "possible_duplicate_existing"
                duplicate_reason = "A different file already exists in the same week/type slot"

        # 3. Same file content exists somewhere else in this Unit
        elif existing_material_by_hash is not None:
            duplicate_status = "same_content_existing_elsewhere"
            duplicate_reason = "Same file content already exists in another week/type slot"

        # 4. Possible duplicate by same material title in this upload batch
        elif material_key in seen_material_keys:
            duplicate_status = "possible_duplicate_same_title_in_batch"
            duplicate_reason = "Similar course/week/type/title already exists in this batch"
            duplicate_of_asset_id = seen_material_keys[material_key]["asset_id"]

        # 5. Possible duplicate by same course/week/type in this upload batch
        elif slot_key in seen_slot_keys and metadata.get("detected_type") == "lecture":
            duplicate_status = "possible_duplicate_same_slot_in_batch"
            duplicate_reason = "Same course/week/type already exists in this batch"
            duplicate_of_asset_id = seen_slot_keys[slot_key]["asset_id"]

        asset_id = str(uuid.uuid4())

        metadata.update({
            "asset_id": asset_id,
            "session_id": session_id,

            "stored_path": blob_result["blob_path"],
            "blob_path": blob_result["blob_path"],
            "is_new_blob": blob_result["is_new_blob"],

            "size_bytes": size_bytes,
            "status": "staged",

            "file_hash": file_hash,
            "slot_key": slot_key,
            "material_key": material_key,

            "duplicate_status": duplicate_status,
            "duplicate_reason": duplicate_reason,
            "duplicate_of_asset_id": duplicate_of_asset_id,
        })

        # Duplicate files should not be selected by default
        if duplicate_status != "new":
            metadata["selected_by_default"] = False


        # Save file blob record if it does not exist
        existing_blob = await db.get(FileBlob, file_hash)

        if existing_blob is None:
            db.add(FileBlob(
                file_hash=file_hash,
                blob_path=blob_result["blob_path"],
                extension=extension,
                size_bytes=size_bytes,
                first_original_filename=metadata.get("filename"),
            ))

        available_actions = ["import"]
        default_action = "import"

        if duplicate_status == "new":
            available_actions = ["import"]
            default_action = "import"

        elif duplicate_status == "possible_duplicate_existing":
            available_actions = ["skip_new", "replace_existing", "keep_both"]
            default_action = "replace_existing"

        elif duplicate_status in [
            "possible_duplicate_same_title_in_batch",
            "possible_duplicate_same_slot_in_batch",
        ]:
            available_actions = ["skip_new", "replace_existing", "keep_both"]
            default_action = "skip_new"

        elif duplicate_status == "exact_duplicate_existing":
            available_actions = ["skip_new", "replace_existing", "keep_both"]
            default_action = "skip_new"

        elif duplicate_status == "same_content_existing_elsewhere":
            available_actions = ["import", "skip_new", "keep_both"]
            default_action = "import"

        elif duplicate_status == "exact_duplicate_in_batch":
            available_actions = ["skip_new", "keep_both"]
            default_action = "skip_new"

        else:
            available_actions = ["skip_new"]
            default_action = "skip_new"


        metadata.update({
            "available_actions": available_actions,
            "default_action": default_action,
        })

        staged_asset = StagedImportAsset(
            asset_id=asset_id,
            session_id=session_id,
            unit_id=unit_id,

            file_hash=file_hash,

            original_filename=metadata.get("filename"),
            relative_path=metadata.get("relative_path"),
            logical_path=metadata.get("logical_path"),

            detected_course=metadata.get("detected_course"),
            detected_week=metadata.get("detected_week"),
            detected_type=metadata.get("detected_type"),

            confidence=metadata.get("confidence", 0.0),
            selected_by_default=metadata.get("selected_by_default", False),

            size_bytes=size_bytes,
            blob_path=blob_result["blob_path"],
            is_new_blob=blob_result["is_new_blob"],

            slot_key=slot_key,
            material_key=material_key,

            duplicate_status=duplicate_status,
            duplicate_reason=duplicate_reason,
            duplicate_of_asset_id=duplicate_of_asset_id,

            available_actions={"actions": available_actions},
            default_action=default_action,

            status="staged",
        )

        db.add(staged_asset)

        assets.append(metadata)

        # Only register new assets as references for later files in this batch
        if duplicate_status == "new":
            seen_hashes[file_hash] = {
                "asset_id": asset_id,
                "filename": metadata.get("filename"),
                "relative_path": metadata.get("relative_path"),
            }

            seen_slot_keys[slot_key] = {
                "asset_id": asset_id,
                "filename": metadata.get("filename"),
                "relative_path": metadata.get("relative_path"),
            }

            seen_material_keys[material_key] = {
                "asset_id": asset_id,
                "filename": metadata.get("filename"),
                "relative_path": metadata.get("relative_path"),
            }


    session_record.asset_count = len(assets)
    session_record.skipped_count = len(skipped_assets)

    await db.commit()

    return {
        "ok": True,
        "session_id": session_id,
        "asset_count": len(assets),
        "skipped_count": len(skipped_assets),
        "assets": assets,
        "skipped_assets": skipped_assets,
    }

def make_material_id() -> str:
    return str(uuid.uuid4())


def make_copy_filename(filename: str) -> str:
    path = Path(filename)
    return f"{path.stem} (copy){path.suffix}"


def build_logical_path_from_asset(
    asset: StagedImportAsset,
    force_copy: bool = False,
) -> str:
    course = asset.detected_course or asset.unit_id or "unknown_course"

    if asset.detected_week is not None:
        week_part = f"Week {asset.detected_week}"
    else:
        week_part = "Unknown Week"

    material_type = asset.detected_type or "unknown"

    filename = asset.original_filename
    if force_copy:
        filename = make_copy_filename(filename)

    return f"{course}/{week_part}/{material_type}/{filename}"


async def find_active_material_by_hash(
    db: AsyncSession,
    unit_id: str,
    file_hash: str,
):
    stmt = select(CourseMaterial).where(
        CourseMaterial.unit_id == unit_id,
        CourseMaterial.file_hash == file_hash,
        CourseMaterial.status == "active",
    )

    result = await db.execute(stmt)
    return result.scalars().first()


async def find_active_material_by_slot(
    db: AsyncSession,
    unit_id: str,
    slot_key: str,
):
    stmt = (
        select(CourseMaterial)
        .where(
            CourseMaterial.unit_id == unit_id,
            CourseMaterial.slot_key == slot_key,
            CourseMaterial.status == "active",
        )
        .order_by(
            CourseMaterial.version.desc(),
            CourseMaterial.created_at.desc(),
        )
    )

    result = await db.execute(stmt)
    return result.scalars().first()


async def get_next_version_by_slot(
    db: AsyncSession,
    unit_id: str,
    slot_key: str,
) -> int:
    stmt = select(func.max(CourseMaterial.version)).where(
        CourseMaterial.unit_id == unit_id,
        CourseMaterial.slot_key == slot_key,
    )

    result = await db.execute(stmt)
    max_version = result.scalar()

    if max_version is None:
        return 1

    return max_version + 1


async def archive_active_materials_by_slot(
        db: AsyncSession,
        unit_id: str,
        slot_key: str,
    ):
        stmt = select(CourseMaterial).where(
            CourseMaterial.unit_id == unit_id,
            CourseMaterial.slot_key == slot_key,
            CourseMaterial.status == "active",
        )

        result = await db.execute(stmt)
        materials = result.scalars().all()

        for material in materials:
            material.status = "replaced"

        return materials




def create_course_material_from_asset(
    asset: StagedImportAsset,
    action: str,
    version: int,
    replaced_material: Optional[CourseMaterial] = None,
    force_copy: bool = False,
) -> CourseMaterial:
    replaced_material_id = None
    duplicate_group_id = None

    if replaced_material is not None:
        replaced_material_id = replaced_material.material_id
        duplicate_group_id = replaced_material.duplicate_group_id or str(uuid.uuid4())

    if action == "keep_both":
        duplicate_group_id = duplicate_group_id or str(uuid.uuid4())

    logical_path = build_logical_path_from_asset(
        asset=asset,
        force_copy=force_copy,
    )

    return CourseMaterial(
        material_id=make_material_id(),
        unit_id=asset.unit_id,
        course_code=asset.detected_course,
        week_number=asset.detected_week,
        material_type=asset.detected_type,
        original_filename=asset.original_filename,
        logical_path=logical_path,
        file_hash=asset.file_hash,
        blob_path=asset.blob_path,
        slot_key=asset.slot_key,
        material_key=asset.material_key,
        status="active",
        version=version,
        replaced_material_id=replaced_material_id,
        duplicate_group_id=duplicate_group_id,
    )

async def get_or_create_unit(
    db: AsyncSession,
    unit_id: str,
    course_code: Optional[str] = None,
):
    unit = await db.get(Unit, unit_id)

    if unit is not None:
        return unit

    unit = Unit(
        unit_id=unit_id,
        title=unit_id,
        course_code=course_code or unit_id,
        status="active",
    )

    db.add(unit)
    return unit


@router.post("/confirm")
async def confirm_local_import(
    payload: ConfirmImportRequest,
    db: AsyncSession = Depends(get_db),
):
    session = await db.get(ImportSession, payload.session_id)

    if session is None:
        raise HTTPException(status_code=404, detail="Import session not found")

    results = []

    imported_count = 0
    skipped_count = 0
    replaced_count = 0
    kept_both_count = 0

    session_unit_id = None

    for decision in payload.decisions:
        asset = await db.get(StagedImportAsset, decision.asset_id)

        if asset is None:
            results.append({
                "asset_id": decision.asset_id,
                "action": decision.action,
                "status": "not_found",
                "message": "Staged asset not found",
            })
            continue

        if asset.session_id != payload.session_id:
            results.append({
                "asset_id": decision.asset_id,
                "action": decision.action,
                "status": "session_mismatch",
                "message": "Asset does not belong to this session",
            })
            continue

        if session_unit_id is None:
            session_unit_id = asset.unit_id

        asset.chosen_action = decision.action

        if decision.action == "skip_new":
            asset.status = "skipped"
            skipped_count += 1

            results.append({
                "asset_id": asset.asset_id,
                "filename": asset.original_filename,
                "action": decision.action,
                "status": "skipped",
            })

            continue

        if decision.action == "import":
            existing_same_slot = await find_active_material_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            # Only skip if the same file already exists in the same week/type slot.
            # Same content in another week/type slot should still be importable.
            if (
                existing_same_slot is not None
                and existing_same_slot.file_hash == asset.file_hash
            ):
                asset.status = "skipped_duplicate"
                skipped_count += 1

                results.append({
                    "asset_id": asset.asset_id,
                    "filename": asset.original_filename,
                    "action": decision.action,
                    "status": "skipped_duplicate",
                    "existing_material_id": existing_same_slot.material_id,
                    "message": "Same file already exists in the same week/type slot",
                })

                continue

            # If the same slot exists but with a different file, this should normally be handled
            # by replace_existing or keep_both. To be safe, prevent silent overwrite here.
            if (
                existing_same_slot is not None
                and existing_same_slot.file_hash != asset.file_hash
            ):
                asset.status = "needs_conflict_resolution"
                skipped_count += 1

                results.append({
                    "asset_id": asset.asset_id,
                    "filename": asset.original_filename,
                    "action": decision.action,
                    "status": "needs_conflict_resolution",
                    "existing_material_id": existing_same_slot.material_id,
                    "message": "A different file already exists in the same week/type slot. Use replace_existing or keep_both.",
                })

                continue

            await get_or_create_unit(
                db=db,
                unit_id=asset.unit_id,
                course_code=asset.detected_course,
            )

            next_version = await get_next_version_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            material = create_course_material_from_asset(
                asset=asset,
                action="import",
                version=next_version,
            )

            db.add(material)

            asset.status = "imported"
            imported_count += 1

            results.append({
                "asset_id": asset.asset_id,
                "filename": asset.original_filename,
                "action": decision.action,
                "status": "imported",
                "material_id": material.material_id,
            })

            continue

           

        if decision.action == "replace_existing":
            existing_material = await find_active_material_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            await get_or_create_unit(
                db=db,
                unit_id=asset.unit_id,
                course_code=asset.detected_course,
            )

            await archive_active_materials_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            next_version = await get_next_version_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            material = create_course_material_from_asset(
                asset=asset,
                action="replace_existing",
                version=next_version,
                replaced_material=existing_material,
            )

            db.add(material)

            asset.status = "imported_replace"
            replaced_count += 1

            results.append({
                "asset_id": asset.asset_id,
                "filename": asset.original_filename,
                "action": decision.action,
                "status": "replaced",
                "old_material_id": existing_material.material_id if existing_material else None,
                "new_material_id": material.material_id,
            })

            continue

        if decision.action == "keep_both":
            existing_material = await find_active_material_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            await get_or_create_unit(
                db=db,
                unit_id=asset.unit_id,
                course_code=asset.detected_course,
            )

            next_version = await get_next_version_by_slot(
                db=db,
                unit_id=asset.unit_id,
                slot_key=asset.slot_key,
            )

            material = create_course_material_from_asset(
                asset=asset,
                action="keep_both",
                version=next_version,
                replaced_material=existing_material,
                force_copy=True,
            )

            db.add(material)

            asset.status = "imported_copy"
            kept_both_count += 1

            results.append({
                "asset_id": asset.asset_id,
                "filename": asset.original_filename,
                "action": decision.action,
                "status": "kept_both",
                "existing_material_id": existing_material.material_id if existing_material else None,
                "new_material_id": material.material_id,
            })

            continue

        results.append({
            "asset_id": asset.asset_id,
            "filename": asset.original_filename,
            "action": decision.action,
            "status": "unsupported_action",
        })

    session.status = "confirmed"

    await db.commit()

    return {
        "ok": True,
        "session_id": payload.session_id,
        "unit_id": session_unit_id,
        "summary": {
            "imported": imported_count,
            "skipped": skipped_count,
            "replaced": replaced_count,
            "kept_both": kept_both_count,
        },
        "results": results,
    }

   