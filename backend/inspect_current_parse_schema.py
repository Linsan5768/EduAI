# inspect_current_parse_schema.py

import json
from pathlib import Path
from typing import Any


def summarise_pages(pages: Any) -> None:
    print("\n=== PAGES ===")
    print("python_type:", type(pages))

    if isinstance(pages, dict):
        keys = list(pages.keys())
        numeric_keys = sorted(
            (int(key) for key in keys if str(key).isdigit())
        )

        print("page_count:", len(pages))
        print("first_page:", numeric_keys[0] if numeric_keys else None)
        print("last_page:", numeric_keys[-1] if numeric_keys else None)
        print("page_numbers:", numeric_keys)

        if numeric_keys:
            expected = set(
                range(numeric_keys[0], numeric_keys[-1] + 1)
            )
            missing = sorted(expected - set(numeric_keys))
            print("missing_pages:", missing)

    elif isinstance(pages, list):
        print("page_count:", len(pages))

        page_numbers = []

        for page in pages:
            if not isinstance(page, dict):
                continue

            page_no = (
                page.get("page_no")
                or page.get("page_number")
                or page.get("page")
            )

            if page_no is not None:
                try:
                    page_numbers.append(int(page_no))
                except (TypeError, ValueError):
                    pass

        print("page_numbers:", sorted(page_numbers))
        print("distinct_page_count:", len(set(page_numbers)))

    else:
        print("Unsupported pages shape")


def inspect_collection(
    name: str,
    items: Any,
    sample_count: int = 2,
) -> None:
    print(f"\n=== {name.upper()} ===")
    print("python_type:", type(items))

    if not isinstance(items, list):
        print("Not a list")
        return

    print("count:", len(items))

    for index, item in enumerate(items[:sample_count]):
        print(f"\n--- {name}[{index}] ---")
        print(json.dumps(
            item,
            indent=2,
            ensure_ascii=False,
            default=str,
        ))


def main() -> None:
    path = Path("docling_structured_sample.json")

    if not path.exists():
        raise FileNotFoundError(
            f"Structured result not found: {path.resolve()}"
        )

    with path.open("r", encoding="utf-8") as file:
        result = json.load(file)

    print("=== TOP LEVEL ===")
    print("keys:", list(result.keys()))

    summarise_pages(result.get("pages"))

    inspect_collection("texts", result.get("texts"))
    inspect_collection("pictures", result.get("pictures"))
    inspect_collection("tables", result.get("tables"))

    body = result.get("body")

    print("\n=== BODY ===")
    print(json.dumps(
        body,
        indent=2,
        ensure_ascii=False,
        default=str,
    )[:10000])


if __name__ == "__main__":
    main()
    