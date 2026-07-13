import re
from pathlib import Path
from typing import Optional


SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".ppt",
    ".pptx",
    ".doc",
    ".docx",
}


NEGATIVE_KEYWORDS = [
    "assignment",
    "rubric",
    "quiz",
    "solution",
    "answers",
    "policy",
    "outline",
    "admin",
    "assessment",
]


POSITIVE_LECTURE_KEYWORDS = [
    "lecture",
    "lec",
    "slides",
    "slide",
    "week",
    "wk",
    "topic",
    "seminar",
    "tutorial",
    "lab",
]


def detect_course(text: str) -> Optional[str]:
    """
    Detect course code like COMP5618, INFO4444, ELEC5618.
    """
    match = re.search(r"\b[A-Z]{4}\d{4}\b", text.upper())
    if match:
        return match.group(0)
    return None


def detect_week(text: str) -> Optional[int]:
    lowered = text.lower()

    patterns = [
        r"week[\s_-]*(\d{1,2})(?=\D|$)",
        r"wk[\s_-]*(\d{1,2})(?=\D|$)",
        r"\bw[\s_-]*(\d{1,2})(?=\D|$)",
        r"lecture[\s_-]*(\d{1,2})(?=\D|$)",
        r"lec[\s_-]*(\d{1,2})(?=\D|$)",
        r"(?:^|[/_\s-])w[\s_-]*(\d{1,2})(?=\D|$)"
    ]

    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            week = int(match.group(1))
            if 1 <= week <= 20:
                return week

    # 兜底：识别 08_INFO4444_xxx.pdf 这种格式
    prefix_match = re.search(r"(^|/)(\d{1,2})[_\s-]+[a-z]{4}\d{4}", lowered)
    if prefix_match:
        week = int(prefix_match.group(2))
        if 1 <= week <= 20:
            return week

    return None

def detect_material_type(text: str,
    extension: str,
    detected_course: Optional[str],
    detected_week: Optional[int],
) -> str:
    lowered = text.lower()
#Assessment detector
    if any(keyword in lowered for keyword in ["assignment",
        "assessment",
        "rubric",
        "quiz",
        "exam",
        "solution",
        "answers",
        "marking",
        "policy",
        "outline",]):
        return "assessment"

#tutorial detector
    if any(keyword in lowered for keyword in ["tutorial", "tut"]):
        return "tutorial"

#lab detector
    if any(keyword in lowered for keyword in ["lab", "workshop"]):
        return "lab"

#lecture detector
    if any(keyword in lowered for keyword in ["slide",
        "slides",
        "ppt",
        "lecture",
        "lec",
        "week",
        "wk",]):
        return "lecture"

#reading detector
    if any(keyword in lowered for keyword in ["reading", "paper", "article"]):
        return "reading"

    if (
        detected_course is not None
        and detected_week is not None
        and extension in [".pdf", ".ppt", ".pptx"]
    ):
        return "lecture"

    return "unknown"


def compute_confidence(
    relative_path: str,
    detected_course: Optional[str],
    detected_week: Optional[int],
    detected_type: str,
) -> float:
    lowered = relative_path.lower()

    score = 0.0

    if detected_course:
        score += 0.25

    if detected_week is not None:
        score += 0.25

    if detected_type != "unknown":
        score += 0.25

    if any(keyword in lowered for keyword in POSITIVE_LECTURE_KEYWORDS):
        score += 0.15

    if any(keyword in lowered for keyword in NEGATIVE_KEYWORDS):
        score -= 0.25

    return max(0.0, min(1.0, round(score, 2)))


def infer_asset_metadata(relative_path: str) -> dict:
    path = Path(relative_path)
    filename = path.name
    extension = path.suffix.lower()

    full_text = relative_path.replace("\\", "/")

    detected_course = detect_course(full_text)
    detected_week = detect_week(full_text)
    detected_type = detect_material_type(
    text=full_text,
    extension=extension,
    detected_course=detected_course,
    detected_week=detected_week,
)

    supported = extension in SUPPORTED_EXTENSIONS

    confidence = compute_confidence(
        relative_path=full_text,
        detected_course=detected_course,
        detected_week=detected_week,
        detected_type=detected_type,
    )

    selected_by_default = (
        supported
        and detected_type in ["lecture", "tutorial", "lab", "reading"]
        and confidence >= 0.5
    )

    if detected_type == "assessment":
        selected_by_default = False

    return {
        "filename": filename,
        "relative_path": full_text,
        "extension": extension,
        "supported": supported,
        "detected_course": detected_course,
        "detected_week": detected_week,
        "detected_type": detected_type,
        "confidence": confidence,
        "selected_by_default": selected_by_default,
    }