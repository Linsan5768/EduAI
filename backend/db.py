import os
from dotenv import load_dotenv

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase


load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://edumap:edumap_password@localhost:5432/edumap_db",
)


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    DATABASE_URL,
    echo=True,
)


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


async def init_db():
    from models import Unit, FileBlob, ImportSession, StagedImportAsset, CourseMaterial, ParseRun, ParseQualityReport

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # Dev-only migration.
        # Base.metadata.create_all only creates missing tables;
        # this raw SQL makes sure parse_runs exists during MVP development.
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS parse_quality_reports (
                quality_report_id VARCHAR(100) PRIMARY KEY,
                parse_run_id VARCHAR(100) NOT NULL,
                material_id VARCHAR(100) NOT NULL,
                overall_score FLOAT,
                decision VARCHAR(50) NOT NULL,
                risk_level VARCHAR(50) NOT NULL,
                scores_json JSONB,
                risk_reasons_json JSONB,
                report_json JSONB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        )
        parse_run_migrations = [
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS schema_version INTEGER
            """,
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS normalizer_version VARCHAR(50)
            """,
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS raw_artifact_path TEXT
            """,
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS raw_artifact_sha256 VARCHAR(64)
            """,
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS raw_artifact_size_bytes BIGINT
            """,
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS markdown_artifact_path TEXT
            """,
            """
            ALTER TABLE parse_runs
            ADD COLUMN IF NOT EXISTS source_parse_run_id VARCHAR(100)
            """,
        ]

        for statement in parse_run_migrations:
            await conn.execute(
                text(statement)
            )