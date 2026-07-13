import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Any, Dict, Optional


STORAGE_ROOT = Path("storage")
PARSE_RUN_ARTIFACT_ROOT = STORAGE_ROOT / "parse_runs"

RAW_DOCLING_FILENAME = "docling_raw.json"
MARKDOWN_FILENAME = "docling.md"


def validate_parse_run_id(parse_run_id: str) -> str:
    """
    Validate and canonicalise a server-generated ParseRun UUID.

    This prevents path traversal and ensures artifact directories are always
    derived from a controlled identifier.
    """
    try:
        parsed = uuid.UUID(str(parse_run_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(
            "parse_run_id must be a valid UUID"
        ) from exc

    return str(parsed)


def get_parse_run_artifact_dir(
    parse_run_id: str,
    storage_root: Path = STORAGE_ROOT,
) -> Path:
    canonical_id = validate_parse_run_id(parse_run_id)

    root = storage_root.resolve()
    artifact_dir = (
        storage_root
        / "parse_runs"
        / canonical_id
    ).resolve()

    try:
        artifact_dir.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Resolved artifact path escapes storage root"
        ) from exc

    return artifact_dir


def atomic_write_bytes(
    target_path: Path,
    content: bytes,
) -> None:
    """
    Write bytes atomically using a temporary sibling file and os.replace().
    """
    target_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temp_path = target_path.with_name(
        "{}.{}.tmp".format(
            target_path.name,
            uuid.uuid4().hex,
        )
    )

    try:
        with temp_path.open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())

        os.replace(
            str(temp_path),
            str(target_path),
        )

    finally:
        if temp_path.exists():
            temp_path.unlink()


def serialize_docling_json(
    docling_json: Dict[str, Any],
) -> bytes:
    """
    Serialize the raw Docling document deterministically.

    The persisted artifact contains the native Docling document dictionary,
    not the canonical normalised document.
    """
    if not isinstance(docling_json, dict):
        raise TypeError(
            "docling_json must be a dictionary"
        )

    text = json.dumps(
        docling_json,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
    )

    return text.encode("utf-8")


def persist_docling_raw_artifacts(
    parse_run_id: str,
    raw_result: Dict[str, Any],
    storage_root: Path = STORAGE_ROOT,
    persist_markdown: bool = True,
) -> Dict[str, Any]:
    """
    Persist raw Docling extraction artifacts.

    Required artifact:
        docling_raw.json

    Optional artifact:
        docling.md

    Returns JSON-safe metadata suitable for storing on ParseRun.
    """
    if not isinstance(raw_result, dict):
        raise TypeError(
            "raw_result must be a dictionary"
        )

    docling_json = raw_result.get(
        "docling_json"
    )

    if not isinstance(docling_json, dict):
        raise ValueError(
            "raw_result contains no valid docling_json"
        )

    artifact_dir = get_parse_run_artifact_dir(
        parse_run_id=parse_run_id,
        storage_root=storage_root,
    )

    raw_path = (
        artifact_dir
        / RAW_DOCLING_FILENAME
    )

    raw_bytes = serialize_docling_json(
        docling_json
    )

    raw_sha256 = hashlib.sha256(
        raw_bytes
    ).hexdigest()

    atomic_write_bytes(
        target_path=raw_path,
        content=raw_bytes,
    )

    markdown_path: Optional[Path] = None

    if persist_markdown:
        markdown = raw_result.get("markdown")

        if isinstance(markdown, str):
            markdown_path = (
                artifact_dir
                / MARKDOWN_FILENAME
            )

            atomic_write_bytes(
                target_path=markdown_path,
                content=markdown.encode("utf-8"),
            )

    return {
        "raw_artifact_path": str(raw_path),
        "raw_artifact_sha256": raw_sha256,
        "raw_artifact_size_bytes": len(
            raw_bytes
        ),
        "markdown_artifact_path": (
            str(markdown_path)
            if markdown_path is not None
            else None
        ),
    }


def verify_raw_artifact(
    artifact_path: str,
    expected_sha256: str,
) -> bool:
    """
    Verify that a persisted raw artifact exists and matches its stored hash.
    """
    path = Path(artifact_path)

    if not path.is_file():
        return False

    sha256 = hashlib.sha256()

    with path.open("rb") as file:
        while True:
            chunk = file.read(
                1024 * 1024
            )

            if not chunk:
                break

            sha256.update(chunk)

    return (
        sha256.hexdigest()
        == expected_sha256
    )

def resolve_existing_artifact_path(
    artifact_path: str,
    storage_root: Path = STORAGE_ROOT,
) -> Path:
    """
    Resolve an existing artifact while ensuring that it remains inside the
    configured storage root.
    """
    if not artifact_path:
        raise ValueError(
            "Artifact path is empty"
        )

    root = storage_root.resolve()

    candidate = Path(artifact_path)

    if not candidate.is_absolute():
        candidate = (
            Path.cwd()
            / candidate
        )

    candidate = candidate.resolve()

    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Artifact path escapes storage root"
        ) from exc

    if not candidate.is_file():
        raise FileNotFoundError(
            f"Artifact does not exist: {candidate}"
        )

    return candidate


def load_docling_raw_artifact(
    artifact_path: str,
    expected_sha256: str,
    storage_root: Path = STORAGE_ROOT,
) -> Dict[str, Any]:
    """
    Load and verify an immutable Docling raw JSON artifact.
    """
    path = resolve_existing_artifact_path(
        artifact_path=artifact_path,
        storage_root=storage_root,
    )

    raw_bytes = path.read_bytes()

    actual_sha256 = hashlib.sha256(
        raw_bytes
    ).hexdigest()

    if not expected_sha256:
        raise ValueError(
            "Expected raw artifact SHA-256 is missing"
        )

    if actual_sha256 != expected_sha256:
        raise ValueError(
            "Raw artifact SHA-256 mismatch: "
            f"expected={expected_sha256}, "
            f"actual={actual_sha256}"
        )

    try:
        payload = json.loads(
            raw_bytes.decode("utf-8")
        )
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError(
            "Raw Docling artifact is not valid UTF-8 JSON"
        ) from exc

    if not isinstance(payload, dict):
        raise ValueError(
            "Raw Docling artifact root must be an object"
        )

    return payload


def load_optional_markdown_artifact(
    artifact_path: Optional[str],
    storage_root: Path = STORAGE_ROOT,
) -> Optional[str]:
    """
    Load the optional Markdown debug artifact.

    A missing Markdown artifact does not invalidate the raw Docling JSON.
    """
    if not artifact_path:
        return None

    try:
        path = resolve_existing_artifact_path(
            artifact_path=artifact_path,
            storage_root=storage_root,
        )
    except FileNotFoundError:
        return None

    return path.read_text(
        encoding="utf-8"
    )