# local_import/dedupe.py

import hashlib
import re
from pathlib import Path
from typing import Optional


def compute_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """
    Compute SHA-256 hash for exact duplicate detection.
    Same file content will produce the same hash.
    """
    sha256 = hashlib.sha256()

    with file_path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            sha256.update(chunk)

    return sha256.hexdigest()


def normalize_title_for_key(filename: str) -> str:
    """
    Convert filename into a normalized title key.

    Examples:
    INFO4444_W1_Introduction_IT Innovations.pdf
    -> introduction it innovations

    04_INFO4444_Open and Closed Innovation.pdf
    -> open and closed innovation

    Week1.pdf
    -> ""
    """
    stem = Path(filename).stem.lower()

    # normalize separators early
    stem = stem.replace("\\", "/")

    # remove course code, e.g. info4444
    # use negative lookaround instead of \b, because "_" is treated as word char
    stem = re.sub(r"(?<![a-z0-9])[a-z]{4}\d{4}(?![a-z0-9])", " ", stem)

    # remove numeric prefix like 04_ or 04-
    stem = re.sub(r"(^|/)\d{1,2}[\s_-]+", " ", stem)

    # remove week forms: week1, wk1, w1
    stem = re.sub(r"week[\s_-]*\d{1,2}(?=\D|$)", " ", stem)
    stem = re.sub(r"wk[\s_-]*\d{1,2}(?=\D|$)", " ", stem)
    stem = re.sub(r"(?:^|[/_\s-])w[\s_-]*\d{1,2}(?=\D|$)", " ", stem)

    # normalize separators
    stem = re.sub(r"[^a-z0-9]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()

    return stem

def build_slot_key(
    detected_course: Optional[str],
    detected_week: Optional[int],
    detected_type: str,
) -> str:
    course_part = detected_course or "unknown_course"
    week_part = f"w{detected_week}" if detected_week is not None else "unknown_week"
    type_part = detected_type or "unknown_type"

    return f"{course_part}:{week_part}:{type_part}"

def build_material_key(
    detected_course: Optional[str],
    detected_week: Optional[int],
    detected_type: str,
    filename: str,
) -> str:
    slot_key = build_slot_key(
        detected_course=detected_course,
        detected_week=detected_week,
        detected_type=detected_type,
    )

    title_part = normalize_title_for_key(filename)

    if not title_part:
        title_part = "no_title"

    return f"{slot_key}:{title_part}"


