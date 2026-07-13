import json
import uuid
from pathlib import Path
from typing import Dict, Any, Tuple

import hashlib
from fastapi import UploadFile


STORAGE_ROOT = Path("storage")
BLOB_ROOT = STORAGE_ROOT / "blobs"
TEMP_ROOT = STORAGE_ROOT / "tmp_uploads"
HASH_INDEX_PATH = STORAGE_ROOT / "file_hash_index.json"


def load_hash_index() -> Dict[str, Any]:
    if not HASH_INDEX_PATH.exists():
        return {}

    try:
        with HASH_INDEX_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_hash_index(index: Dict[str, Any]) -> None:
    HASH_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)

    with HASH_INDEX_PATH.open("w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)


async def save_upload_temp_and_hash(
    upload_file: UploadFile,
    extension: str,
    chunk_size: int = 1024 * 1024,
) -> Tuple[Path, str, int]:
    """
    Save uploaded file to a temporary path while computing sha256.

    Returns:
    - temp_path
    - sha256 hash
    - size_bytes
    """
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)

    temp_id = str(uuid.uuid4())
    temp_path = TEMP_ROOT / f"{temp_id}{extension}"

    sha256 = hashlib.sha256()
    size_bytes = 0

    with temp_path.open("wb") as buffer:
        while True:
            chunk = await upload_file.read(chunk_size)
            if not chunk:
                break

            sha256.update(chunk)
            size_bytes += len(chunk)
            buffer.write(chunk)

    return temp_path, sha256.hexdigest(), size_bytes


def get_blob_path(file_hash: str, extension: str) -> Path:
    """
    Store blobs using first two hash chars as folder.

    Example:
    hash = abcdef...
    path = storage/blobs/ab/abcdef....pdf
    """
    folder = BLOB_ROOT / file_hash[:2]
    return folder / f"{file_hash}{extension}"


def register_or_reuse_blob(
    temp_path: Path,
    file_hash: str,
    extension: str,
    original_filename: str,
) -> Dict[str, Any]:
    """
    If this hash already exists, delete temp file and reuse existing blob.

    If not, move temp file into blob storage and register it.
    """
    index = load_hash_index()

    if file_hash in index:
        if temp_path.exists():
            temp_path.unlink()

        return {
            "is_new_blob": False,
            "blob_path": index[file_hash]["blob_path"],
            "file_hash": file_hash,
            "existing_filename": index[file_hash].get("original_filename"),
        }

    blob_path = get_blob_path(file_hash, extension)
    blob_path.parent.mkdir(parents=True, exist_ok=True)

    temp_path.replace(blob_path)

    index[file_hash] = {
        "file_hash": file_hash,
        "blob_path": str(blob_path),
        "original_filename": original_filename,
    }

    save_hash_index(index)

    return {
        "is_new_blob": True,
        "blob_path": str(blob_path),
        "file_hash": file_hash,
        "existing_filename": None,
    }