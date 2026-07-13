from typing import Any, Dict, Optional, Tuple

from document_parser.artifacts import (
    load_docling_raw_artifact,
    load_optional_markdown_artifact,
    persist_docling_raw_artifacts,
)
from document_parser.extractors.docling_extractor import (
    extract_with_docling,
)
from document_parser.normalizer import (
    normalize_docling_structured_result,
)
from document_parser.schemas import ParsedDocument


class DoclingPipelineError(RuntimeError):
    """
    Error raised by a specific Docling pipeline stage.

    Artifact metadata is retained when extraction and persistence succeeded
    but canonical normalization later failed.
    """

    def __init__(
        self,
        message: str,
        *,
        stage: str,
        artifact_metadata: Optional[
            Dict[str, Any]
        ] = None,
    ) -> None:
        super().__init__(message)

        self.stage = stage
        self.artifact_metadata = (
            artifact_metadata or {}
        )


def parse_file_with_docling(
    material_id: str,
    file_path: str,
    parse_run_id: str,
) -> Tuple[
    ParsedDocument,
    Dict[str, Any],
]:
    """
    Execute the authoritative Docling parse pipeline.

    Processing order:
    1. Run Docling extraction.
    2. Persist extractor-native raw artifacts.
    3. Normalize to Canonical Parse Schema v2.

    This function intentionally does not silently fall back to Markdown.
    A structured normalization failure must remain observable.
    """
    try:
        raw_result = extract_with_docling(
            file_path
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Docling extraction failed: "
            + str(exc),
            stage="extraction",
        ) from exc

    try:
        artifact_metadata = (
            persist_docling_raw_artifacts(
                parse_run_id=parse_run_id,
                raw_result=raw_result,
            )
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Raw artifact persistence failed: "
            + str(exc),
            stage="artifact_persistence",
        ) from exc

    try:
        parsed_document = (
            normalize_docling_structured_result(
                material_id=material_id,
                raw_result=raw_result,
            )
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Canonical normalization failed: "
            + str(exc),
            stage="normalization",
            artifact_metadata=(
                artifact_metadata
            ),
        ) from exc

    if parsed_document.block_count <= 0:
        raise DoclingPipelineError(
            (
                "Canonical normalization produced "
                "zero blocks"
            ),
            stage="normalization",
            artifact_metadata=(
                artifact_metadata
            ),
        )

    return (
        parsed_document,
        artifact_metadata,
    )

def renormalize_docling_artifact(
    material_id: str,
    source_raw_artifact_path: str,
    source_raw_artifact_sha256: str,
    source_markdown_artifact_path: Optional[str],
    target_parse_run_id: str,
) -> Tuple[
    ParsedDocument,
    Dict[str, Any],
]:
    """
    Rebuild the current Canonical Parse Schema from a verified historical
    Docling raw artifact.

    The source ParseRun is never modified. Raw artifacts are copied into the
    new target ParseRun directory so that each run remains self-contained.
    """
    try:
        docling_json = load_docling_raw_artifact(
            artifact_path=(
                source_raw_artifact_path
            ),
            expected_sha256=(
                source_raw_artifact_sha256
            ),
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Raw artifact loading or verification failed: "
            + str(exc),
            stage="artifact_loading",
        ) from exc

    try:
        markdown = load_optional_markdown_artifact(
            source_markdown_artifact_path
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Markdown artifact loading failed: "
            + str(exc),
            stage="artifact_loading",
        ) from exc

    raw_result = {
        "extractor": "docling",
        "file_path": None,
        "markdown": markdown,
        "docling_json": docling_json,
        "raw_type": "docling_artifact_replay",
    }

    try:
        artifact_metadata = (
            persist_docling_raw_artifacts(
                parse_run_id=target_parse_run_id,
                raw_result=raw_result,
                persist_markdown=(
                    markdown is not None
                ),
            )
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Replay artifact persistence failed: "
            + str(exc),
            stage="artifact_persistence",
        ) from exc

    target_sha256 = artifact_metadata.get(
        "raw_artifact_sha256"
    )

    if (
        target_sha256
        != source_raw_artifact_sha256
    ):
        raise DoclingPipelineError(
            (
                "Replay artifact hash differs from "
                "the verified source artifact"
            ),
            stage="artifact_persistence",
            artifact_metadata=artifact_metadata,
        )

    try:
        parsed_document = (
            normalize_docling_structured_result(
                material_id=material_id,
                raw_result=raw_result,
            )
        )
    except Exception as exc:
        raise DoclingPipelineError(
            "Replay canonical normalization failed: "
            + str(exc),
            stage="normalization",
            artifact_metadata=artifact_metadata,
        ) from exc

    if parsed_document.block_count <= 0:
        raise DoclingPipelineError(
            (
                "Replay canonical normalization "
                "produced zero blocks"
            ),
            stage="normalization",
            artifact_metadata=artifact_metadata,
        )

    return (
        parsed_document,
        artifact_metadata,
    )