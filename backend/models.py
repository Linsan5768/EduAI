import uuid
from datetime import datetime
from typing import Optional
from datetime_utils import utc_now_naive



from sqlalchemy import (
    String,
    Integer,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    BigInteger,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from db import Base



def new_id() -> str:
    return str(uuid.uuid4())


class FileBlob(Base):
    __tablename__ = "file_blobs"

    file_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    blob_path: Mapped[str] = mapped_column(Text, nullable=False)

    extension: Mapped[str] = mapped_column(String(20), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    first_original_filename: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)


class ImportSession(Base):
    __tablename__ = "import_sessions"

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)

    status: Mapped[str] = mapped_column(String(50), default="preview")
    asset_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)


class StagedImportAsset(Base):
    __tablename__ = "staged_import_assets"

    asset_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)

    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("import_sessions.session_id"),
        nullable=False,
    )

    unit_id: Mapped[str] = mapped_column(String(100), nullable=False)

    file_hash: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("file_blobs.file_hash"),
        nullable=False,
    )

    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    logical_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    detected_course: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    detected_week: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    detected_type: Mapped[str] = mapped_column(String(50), default="unknown")

    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    selected_by_default: Mapped[bool] = mapped_column(Boolean, default=False)

    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    blob_path: Mapped[str] = mapped_column(Text, nullable=False)
    is_new_blob: Mapped[bool] = mapped_column(Boolean, default=False)

    slot_key: Mapped[str] = mapped_column(Text, nullable=False)
    material_key: Mapped[str] = mapped_column(Text, nullable=False)

    duplicate_status: Mapped[str] = mapped_column(String(80), default="new")
    duplicate_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duplicate_of_asset_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    available_actions: Mapped[dict] = mapped_column(JSONB, default=dict)
    default_action: Mapped[str] = mapped_column(String(50), default="import")
    chosen_action: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    status: Mapped[str] = mapped_column(String(50), default="staged")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)




class CourseMaterial(Base):
    __tablename__ = "course_materials"

    material_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)

    unit_id: Mapped[str] = mapped_column(String(100), nullable=False)
    course_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    week_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    material_type: Mapped[str] = mapped_column(String(50), default="unknown")

    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    logical_path: Mapped[str] = mapped_column(Text, nullable=False)

    file_hash: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("file_blobs.file_hash"),
        nullable=False,
    )

    blob_path: Mapped[str] = mapped_column(Text, nullable=False)

    slot_key: Mapped[str] = mapped_column(Text, nullable=False)
    material_key: Mapped[str] = mapped_column(Text, nullable=False)

    status: Mapped[str] = mapped_column(String(50), default="active")
    version: Mapped[int] = mapped_column(Integer, default=1)

    replaced_material_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    duplicate_group_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)

    parse_status: Mapped[str] = mapped_column(
    String(50),
    default="not_parsed",
    nullable=False,
    )

    parse_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    parsed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        nullable=True,
    )


class Unit(Base):
    __tablename__ = "units"

    unit_id: Mapped[str] = mapped_column(String(100), primary_key=True)

    title: Mapped[str] = mapped_column(Text, nullable=False)
    course_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    status: Mapped[str] = mapped_column(String(50), default="active")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        onupdate=utc_now_naive,
    )


class ParseRun(Base):
    __tablename__ = "parse_runs"

    parse_run_id: Mapped[str] = mapped_column(String(100), primary_key=True,)

    material_id: Mapped[str] = mapped_column(String(100), nullable=False,)

    source_parse_run_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True,)

    extractor: Mapped[str] = mapped_column(String(50), nullable=False)
    extractor_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    status: Mapped[str] = mapped_column(String(50), nullable=False)

    page_count: Mapped[Optional[int]] = mapped_column(nullable=True)
    block_count: Mapped[Optional[int]] = mapped_column(nullable=True)

    normalized_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    schema_version: Mapped[Optional[int]] = mapped_column(
        nullable=True
    )

    normalizer_version: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )

    raw_artifact_path: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    raw_artifact_sha256: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
    )

    raw_artifact_size_bytes: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        nullable=True,
    )

    markdown_artifact_path: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)

class ParseQualityReport(Base):
    __tablename__ = "parse_quality_reports"

    quality_report_id: Mapped[str] = mapped_column(String(100), primary_key=True)

    parse_run_id: Mapped[str] = mapped_column(String(100), nullable=False)
    material_id: Mapped[str] = mapped_column(String(100), nullable=False)

    overall_score: Mapped[Optional[float]] = mapped_column(nullable=True)
    decision: Mapped[str] = mapped_column(String(50), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(50), nullable=False)

    scores_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    risk_reasons_json: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    report_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)