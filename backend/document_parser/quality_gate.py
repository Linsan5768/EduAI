from typing import Dict, Any, List


def clamp(value: float, min_value: float = 0.0, max_value: float = 1.0) -> float:
    return max(min_value, min(max_value, value))


def evaluate_parse_quality(normalized_json: Dict[str, Any]) -> Dict[str, Any]:
    pages = normalized_json.get("pages") or []

    all_blocks: List[Dict[str, Any]] = []
    for page in pages:
        all_blocks.extend(page.get("blocks") or [])

    block_count = len(all_blocks)

    text_blocks = [
        block for block in all_blocks
        if (block.get("text") or "").strip()
    ]

    text_count = len(text_blocks)

    total_text_length = sum(
        len((block.get("text") or "").strip())
        for block in text_blocks
    )

    title_blocks = [
        block for block in all_blocks
        if block.get("block_type") in ["title", "title_candidate"]
    ]

    image_blocks = [
        block for block in all_blocks
        if block.get("block_type") == "image"
    ]

    image_placeholders = [
        block for block in all_blocks
        if "<!-- image -->" in (block.get("text") or "")
    ]

    all_image_signals = image_blocks + image_placeholders

    table_blocks = [
        block for block in all_blocks
        if block.get("block_type") in [
            "table",
            "table_or_text",
            "table_or_markdown",
        ]
    ]

    empty_ratio = 1.0
    if block_count > 0:
        empty_ratio = 1 - (text_count / block_count)

    # 1. block coverage
    if block_count >= 80:
        block_coverage_score = 1.0
    elif block_count >= 30:
        block_coverage_score = 0.85
    elif block_count >= 10:
        block_coverage_score = 0.65
    else:
        block_coverage_score = 0.35

    # 2. text density
    if total_text_length >= 3000:
        text_density_score = 1.0
    elif total_text_length >= 1000:
        text_density_score = 0.85
    elif total_text_length >= 300:
        text_density_score = 0.6
    else:
        text_density_score = 0.3

    # 3. heading quality
    title_count = len(title_blocks)
    if title_count >= 3:
        heading_quality_score = 0.9
    elif title_count >= 1:
        heading_quality_score = 0.7
    else:
        heading_quality_score = 0.4

    # 4. image / OCR risk score
    image_ratio = 0.0
    if block_count > 0:
        image_ratio = len(all_image_signals) / block_count

    image_ocr_score = clamp(1.0 - image_ratio * 2.5)

    # 5. table signal
    if len(table_blocks) > 0:
        table_score = 0.9
    else:
        table_score = 0.85

    # 6. empty block score
    empty_block_score = clamp(1.0 - empty_ratio)

    scores = {
        "block_coverage": round(block_coverage_score, 3),
        "text_density": round(text_density_score, 3),
        "heading_quality": round(heading_quality_score, 3),
        "image_ocr": round(image_ocr_score, 3),
        "table_signal": round(table_score, 3),
        "empty_block": round(empty_block_score, 3),
    }

    overall_score = (
        scores["block_coverage"] * 0.20
        + scores["text_density"] * 0.25
        + scores["heading_quality"] * 0.20
        + scores["image_ocr"] * 0.15
        + scores["table_signal"] * 0.10
        + scores["empty_block"] * 0.10
    )

    risk_reasons = []

    if block_count < 30:
        risk_reasons.append("low_block_count")

    if total_text_length < 1000:
        risk_reasons.append("low_text_density")

    if title_count == 0:
        risk_reasons.append("no_title_detected")

    if image_ratio > 0.10:
        risk_reasons.append("high_image_signal_ratio")

    if image_ocr_score < 0.75:
        risk_reasons.append("image_ocr_score_low")

    if empty_ratio > 0.4:
        risk_reasons.append("high_empty_block_ratio")

    risk_pages = []

    for page in pages:
        page_number = page.get("page_number")
        page_blocks = page.get("blocks") or []

        page_text_length = page.get("text_length")
        if page_text_length is None:
            page_text_length = sum(
                len((block.get("text") or "").strip())
                for block in page_blocks
            )

        page_image_count = page.get("image_count") or 0
        page_table_count = page.get("table_like_block_count") or 0
        page_block_count = len(page_blocks)

        if page_image_count == 0:
            page_image_count = sum(
                1 for block in page_blocks
                if block.get("block_type") == "image"
            )

        if page_table_count == 0:
            page_table_count = sum(
                1 for block in page_blocks
                if block.get("block_type") in [
                    "table",
                    "table_or_text",
                    "table_or_markdown",
                ]
            )

        if page_block_count == 0:
            risk_pages.append({
                "page": page_number,
                "risk_type": "empty_page",
                "severity": "high",
                "reason": "No blocks extracted on this page",
            })
            continue

        if page_text_length < 80 and page_image_count > 0:
            risk_pages.append({
                "page": page_number,
                "risk_type": "image_ocr",
                "severity": "medium",
                "reason": "Low extracted text but image blocks are present",
            })

        elif page_text_length < 80:
            risk_pages.append({
                "page": page_number,
                "risk_type": "low_text_page",
                "severity": "low",
                "reason": "Very low extracted text on this page",
            })

        if page_table_count > 0:
            risk_pages.append({
                "page": page_number,
                "risk_type": "table_review_candidate",
                "severity": "low",
                "reason": "Table block detected; may need structure verification",
            })

    if len(risk_pages) > 0:
        risk_reasons.append("page_level_risks_detected")

    if overall_score >= 0.95 and len(risk_pages) == 0:
        decision = "trusted"
        risk_level = "low"
    elif overall_score >= 0.88:
        decision = "usable_with_review"
        risk_level = "medium"
    elif overall_score >= 0.75:
        decision = "needs_repair"
        risk_level = "high"
    else:
        decision = "failed"
        risk_level = "critical"

    return {
        "overall_score": round(overall_score, 3),
        "decision": decision,
        "risk_level": risk_level,
        "scores": scores,
        "risk_reasons": risk_reasons,
        "risk_pages": risk_pages,
        "metrics": {
            "page_count": normalized_json.get("page_count"),
            "block_count": block_count,
            "text_block_count": text_count,
            "total_text_length": total_text_length,
            "title_count": title_count,
            "image_block_count": len(image_blocks),
            "image_placeholder_count": len(image_placeholders),
            "image_signal_count": len(all_image_signals),
            "table_block_count": len(table_blocks),
            "empty_ratio": round(empty_ratio, 3),
        },
    }