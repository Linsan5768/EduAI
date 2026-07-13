from __future__ import annotations
import json
from pathlib import Path
from typing import Any


SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
}


def is_skipped(path: Path) -> bool:
    return any(part in SKIP_DIRS for part in path.parts)


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ):
        return None


def looks_like_parse_result(data: Any) -> bool:
    if not isinstance(data, dict):
        return False

    keys = set(data.keys())

    docling_score = len(
        keys & {"pages", "texts", "pictures", "tables", "body"}
    )

    normalized_score = len(
        keys & {"pages", "page_count", "block_count", "blocks"}
    )

    return docling_score >= 2 or normalized_score >= 2


def extract_page_numbers(pages: Any) -> list[int]:
    numbers: list[int] = []

    if isinstance(pages, dict):
        for key, value in pages.items():
            candidates = [key]

            if isinstance(value, dict):
                candidates.extend(
                    [
                        value.get("page_no"),
                        value.get("page_number"),
                        value.get("page"),
                    ]
                )

            for candidate in candidates:
                try:
                    numbers.append(int(candidate))
                    break
                except (TypeError, ValueError):
                    continue

    elif isinstance(pages, list):
        for page in pages:
            if not isinstance(page, dict):
                continue

            candidate = (
                page.get("page_no")
                or page.get("page_number")
                or page.get("page")
                or page.get("number")
            )

            try:
                numbers.append(int(candidate))
            except (TypeError, ValueError):
                continue

    return sorted(set(numbers))


def collection_count(value: Any) -> int | None:
    if isinstance(value, (list, dict)):
        return len(value)
    return None


def first_dict(value: Any) -> dict[str, Any] | None:
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                return item

    if isinstance(value, dict):
        for item in value.values():
            if isinstance(item, dict):
                return item

    return None


def main() -> None:
    candidates: list[tuple[Path, dict[str, Any]]] = []

    for path in Path(".").rglob("*.json"):
        if not path.is_file() or is_skipped(path):
            continue

        data = load_json(path)

        if looks_like_parse_result(data):
            candidates.append((path, data))

    print("=== SCHEMA AUDIT SUMMARY ===")
    print(f"candidate_count: {len(candidates)}")

    for index, (path, data) in enumerate(candidates, start=1):
        print()
        print("=" * 72)
        print(f"CANDIDATE #{index}")
        print(f"path: {path}")
        print(f"size_bytes: {path.stat().st_size}")
        print(f"top_keys: {list(data.keys())}")

        pages = data.get("pages")
        page_numbers = extract_page_numbers(pages)

        print()
        print("[PAGES]")
        print(f"pages_python_type: {type(pages).__name__}")
        print(f"pages_collection_count: {collection_count(pages)}")
        print(f"reported_page_count: {data.get('page_count')}")
        print(f"distinct_page_count: {len(page_numbers)}")
        print(f"first_page: {page_numbers[0] if page_numbers else None}")
        print(f"last_page: {page_numbers[-1] if page_numbers else None}")

        if page_numbers:
            expected = set(
                range(page_numbers[0], page_numbers[-1] + 1)
            )
            missing = sorted(expected - set(page_numbers))
        else:
            missing = []

        print(f"missing_pages: {missing}")

        print()
        print("[COLLECTION COUNTS]")
        print(f"texts: {collection_count(data.get('texts'))}")
        print(f"pictures: {collection_count(data.get('pictures'))}")
        print(f"tables: {collection_count(data.get('tables'))}")
        print(f"blocks: {collection_count(data.get('blocks'))}")

        picture = first_dict(data.get("pictures"))
        table = first_dict(data.get("tables"))

        print()
        print("[PICTURE SCHEMA]")
        if picture:
            print(f"picture_keys: {list(picture.keys())}")
            print(
                "picture_prov_type:",
                type(picture.get("prov")).__name__,
            )
            print(
                "picture_has_artifact_fields:",
                any(
                    key in picture
                    for key in (
                        "path",
                        "uri",
                        "url",
                        "image",
                        "image_path",
                        "artifact",
                        "artifact_id",
                        "base64",
                    )
                ),
            )
        else:
            print("no_picture_sample")

        print()
        print("[TABLE SCHEMA]")
        if table:
            print(f"table_keys: {list(table.keys())}")

            table_data = table.get("data")

            print(
                "table_data_type:",
                type(table_data).__name__,
            )

            if isinstance(table_data, dict):
                print(
                    "table_data_keys:",
                    list(table_data.keys()),
                )
        else:
            print("no_table_sample")

        print()
        print("[BODY]")
        body = data.get("body")

        print(f"body_type: {type(body).__name__}")

        if isinstance(body, dict):
            print(f"body_keys: {list(body.keys())}")

            children = body.get("children")

            print(
                "body_children_count:",
                len(children) if isinstance(children, list) else None,
            )

            if isinstance(children, list):
                print(
                    "body_children_sample:",
                    children[:10],
                )

    print()
    print("=" * 72)
    print("END")


if __name__ == "__main__":
    main()
