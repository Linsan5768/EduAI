import json
from collections import Counter
from pathlib import Path

from document_parser.normalizer import (
    extract_bbox,
    extract_page_no,
    get_item_text,
    traverse_docling_document_tree,
)


SOURCE_PATH = Path("docling_structured_sample.json")


def canonical_ref(collection, index, item):
    self_ref = item.get("self_ref")

    if isinstance(self_ref, str) and self_ref.strip():
        return self_ref.strip()

    return "#/{}/{}".format(collection, index)


def traverse_root(document, root):
    shadow_document = dict(document)
    shadow_document["body"] = root if isinstance(root, dict) else {}

    return traverse_docling_document_tree(
        shadow_document
    )


def get_parent_ref(item):
    parent = item.get("parent")

    if isinstance(parent, str):
        return parent

    if isinstance(parent, dict):
        ref = parent.get("$ref")

        if isinstance(ref, str):
            return ref

    return None


def get_coord_origin(item):
    provenance = (
        item.get("prov")
        or item.get("provenance")
        or []
    )

    if not isinstance(provenance, list) or not provenance:
        return None

    first = provenance[0]

    if not isinstance(first, dict):
        return None

    bbox = first.get("bbox")

    if not isinstance(bbox, dict):
        return None

    return bbox.get("coord_origin")


def text_signature(item):
    text = get_item_text(item) or ""
    text = " ".join(text.lower().split())

    bbox = extract_bbox(item)

    if bbox:
        bbox_key = tuple(round(value, 2) for value in bbox)
    else:
        bbox_key = None

    return (
        extract_page_no(item, default=1),
        text,
        bbox_key,
    )


with SOURCE_PATH.open("r", encoding="utf-8") as file:
    document = json.load(file)


body_items, body_diagnostics = traverse_root(
    document,
    document.get("body") or {},
)

furniture_items, furniture_diagnostics = traverse_root(
    document,
    document.get("furniture") or {},
)


body_refs = {
    ref
    for ref, _collection, _index, _item
    in body_items
}

furniture_refs = {
    ref
    for ref, _collection, _index, _item
    in furniture_items
}


texts = document.get("texts") or []

all_texts = {}

for index, item in enumerate(texts):
    if not isinstance(item, dict):
        continue

    ref = canonical_ref(
        "texts",
        index,
        item,
    )

    all_texts[ref] = item


all_text_refs = set(all_texts.keys())

body_text_refs = {
    ref
    for ref in body_refs
    if ref.startswith("#/texts/")
}

furniture_text_refs = {
    ref
    for ref in furniture_refs
    if ref.startswith("#/texts/")
}


not_in_body_refs = (
    all_text_refs
    - body_text_refs
)

furniture_only_refs = (
    not_in_body_refs
    & furniture_text_refs
)

orphan_refs = (
    all_text_refs
    - body_text_refs
    - furniture_text_refs
)


def print_distribution(title, refs):
    items = [
        all_texts[ref]
        for ref in refs
    ]

    labels = Counter(
        str(item.get("label"))
        for item in items
    )

    content_layers = Counter(
        str(item.get("content_layer"))
        for item in items
    )

    parent_collections = Counter()

    page_counts = Counter(
        extract_page_no(item, default=1)
        for item in items
    )

    coord_origins = Counter(
        str(get_coord_origin(item))
        for item in items
    )

    for item in items:
        parent_ref = get_parent_ref(item)

        if (
            isinstance(parent_ref, str)
            and parent_ref.startswith("#/")
        ):
            parts = parent_ref.split("/")

            parent_collection = (
                parts[1]
                if len(parts) > 1
                else "unknown"
            )
        else:
            parent_collection = "none"

        parent_collections[parent_collection] += 1

    print()
    print("[{}]".format(title))
    print("count:", len(refs))
    print("labels:", dict(labels))
    print("content_layers:", dict(content_layers))
    print("parent_collections:", dict(parent_collections))
    print("coord_origins:", dict(coord_origins))
    print("pages_with_items:", len(page_counts))
    print("first_page_counts:", sorted(page_counts.items())[:10])


print("=== UNREFERENCED TEXT AUDIT ===")
print()

print("[REFERENCE COVERAGE]")
print("all_texts:", len(all_text_refs))
print("body_texts:", len(body_text_refs))
print("furniture_texts:", len(furniture_text_refs))
print("not_in_body:", len(not_in_body_refs))
print("furniture_only:", len(furniture_only_refs))
print("true_orphans:", len(orphan_refs))

print_distribution(
    "BODY TEXTS",
    body_text_refs,
)

print_distribution(
    "FURNITURE-ONLY TEXTS",
    furniture_only_refs,
)

print_distribution(
    "TRUE ORPHAN TEXTS",
    orphan_refs,
)


body_signatures = {
    text_signature(all_texts[ref])
    for ref in body_text_refs
}

orphan_duplicate_refs = [
    ref
    for ref in orphan_refs
    if text_signature(all_texts[ref])
    in body_signatures
]

print()
print("[ORPHAN DUPLICATE CHECK]")
print(
    "orphans_matching_body_signature:",
    len(orphan_duplicate_refs),
)
print(
    "duplicate_ref_sample:",
    sorted(orphan_duplicate_refs)[:20],
)


def print_samples(title, refs, limit=20):
    print()
    print("[{}]".format(title))

    sorted_refs = sorted(
        refs,
        key=lambda ref: (
            extract_page_no(
                all_texts[ref],
                default=1,
            ),
            ref,
        ),
    )

    for ref in sorted_refs[:limit]:
        item = all_texts[ref]
        text = get_item_text(item) or ""

        print({
            "ref": ref,
            "page": extract_page_no(
                item,
                default=1,
            ),
            "label": item.get("label"),
            "content_layer": item.get(
                "content_layer"
            ),
            "parent": get_parent_ref(item),
            "coord_origin": get_coord_origin(item),
            "text": text[:140],
        })


print_samples(
    "FURNITURE SAMPLE",
    furniture_only_refs,
)

print_samples(
    "TRUE ORPHAN SAMPLE",
    orphan_refs,
)


print()
print("[TREE DIAGNOSTICS]")
print("body:", body_diagnostics)
print("furniture:", furniture_diagnostics)
