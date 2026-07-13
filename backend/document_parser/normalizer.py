import uuid
from typing import Any, Dict, List, Optional, Set, Tuple
from dataclasses import dataclass
import hashlib

from document_parser.schemas import (
    BlockProvenance,
    DocumentBlock,
    DocumentPage,
    ImageContent,
    ParsedDocument,
    TableCell,
    TableContent,
)

DOCLING_GROUP_COLLECTION = "groups"

DOCLING_ATOMIC_COLLECTIONS = {
    "texts",
    "pictures",
    "tables",
    "key_value_items",
    "form_items",
}

DOCLING_SUPPORTED_COLLECTIONS = (
    DOCLING_ATOMIC_COLLECTIONS
    | {DOCLING_GROUP_COLLECTION}
)


ResolvedDoclingItem = Tuple[
    str,             # source ref, e.g. "#/texts/0"
    str,             # collection, e.g. "texts"
    int,             # collection index
    Dict[str, Any],  # resolved Docling item
]

@dataclass
class TraversedDoclingItem:
    """
    One atomic Docling item emitted from the document content tree.

    parent_ref preserves structural ownership, for example:

        picture
          └── OCR text

    hierarchy_depth records its nesting depth in the Docling tree.
    """

    ref: str
    collection: str
    index: int
    item: Dict[str, Any]

    parent_ref: Optional[str]
    hierarchy_depth: int

def extract_docling_child_ref(child: Any) -> Optional[str]:
    """
    Extract a Docling JSON reference from a tree child.

    Common shape:
        {"$ref": "#/texts/0"}

    A raw string ref is also accepted defensively.
    """
    if isinstance(child, str):
        value = child.strip()
        return value if value else None

    if isinstance(child, dict):
        value = child.get("$ref")

        if isinstance(value, str):
            value = value.strip()
            return value if value else None

    return None


def parse_docling_ref(
    ref: str,
) -> Optional[Tuple[str, int]]:
    """
    Parse only supported Docling references.

    Accepted examples:
        #/texts/0
        #/pictures/4
        #/tables/1
        #/groups/3

    Arbitrary JSON paths are intentionally unsupported.
    """
    if not isinstance(ref, str):
        return None

    value = ref.strip()

    if not value.startswith("#/"):
        return None

    parts = value[2:].split("/")

    if len(parts) != 2:
        return None

    collection = parts[0]
    index_text = parts[1]

    if collection not in DOCLING_SUPPORTED_COLLECTIONS:
        return None

    try:
        index = int(index_text)
    except (TypeError, ValueError):
        return None

    if index < 0:
        return None

    return collection, index


def resolve_docling_ref(
    docling_json: Dict[str, Any],
    ref: str,
) -> Optional[ResolvedDoclingItem]:
    """
    Resolve a supported Docling reference safely.

    Returns:
        (ref, collection, index, item)

    Returns None when:
        - ref syntax is invalid
        - collection is unsupported
        - collection does not exist
        - index is out of range
        - referenced value is not a dictionary
    """
    parsed = parse_docling_ref(ref)

    if parsed is None:
        return None

    collection, index = parsed
    items = docling_json.get(collection)

    if not isinstance(items, list):
        return None

    if index >= len(items):
        return None

    item = items[index]

    if not isinstance(item, dict):
        return None

    return ref, collection, index, item


def traverse_docling_document_tree(
    docling_json: Dict[str, Any],
) -> Tuple[List[ResolvedDoclingItem], Dict[str, List[str]]]:
    """
    Traverse Docling body/groups in document-tree order.

    Behaviour:
    - starts from body.children
    - recursively expands group references
    - emits atomic references in traversal order
    - prevents cyclic group recursion
    - emits duplicated atomic references only once
    - records malformed/unresolved/duplicate/cyclic refs

    This function does not yet convert items into DocumentBlock.
    It only establishes a reliable ordered atomic-item stream.
    """
    ordered_items: List[ResolvedDoclingItem] = []

    emitted_atomic_refs: Set[str] = set()

    diagnostics: Dict[str, List[str]] = {
        "malformed_children": [],
        "unresolved_refs": [],
        "cycle_refs": [],
        "duplicate_atomic_refs": [],
    }

    def walk_children(
        children: Any,
        active_group_refs: Set[str],
    ) -> None:
        if not isinstance(children, list):
            return

        for child in children:
            ref = extract_docling_child_ref(child)

            if ref is None:
                diagnostics["malformed_children"].append(
                    repr(child)[:300]
                )
                continue

            resolved = resolve_docling_ref(
                docling_json=docling_json,
                ref=ref,
            )

            if resolved is None:
                diagnostics["unresolved_refs"].append(ref)
                continue

            (
                resolved_ref,
                collection,
                _index,
                item,
            ) = resolved

            if collection == DOCLING_GROUP_COLLECTION:
                if resolved_ref in active_group_refs:
                    diagnostics["cycle_refs"].append(
                        resolved_ref
                    )
                    continue

                next_active_group_refs = set(
                    active_group_refs
                )
                next_active_group_refs.add(resolved_ref)

                walk_children(
                    children=item.get("children") or [],
                    active_group_refs=next_active_group_refs,
                )
                continue

            if resolved_ref in emitted_atomic_refs:
                diagnostics["duplicate_atomic_refs"].append(
                    resolved_ref
                )
                continue

            emitted_atomic_refs.add(resolved_ref)
            ordered_items.append(resolved)

    body = docling_json.get("body") or {}

    if not isinstance(body, dict):
        return ordered_items, diagnostics

    walk_children(
        children=body.get("children") or [],
        active_group_refs=set(),
    )

    return ordered_items, diagnostics
    

def extract_coord_origin(
    item: Dict[str, Any],
) -> Optional[str]:
    """
    Extract the coordinate origin from an item's first provenance bbox.

    Docling may use different coordinate origins for different objects,
    so this value must be preserved per block rather than assumed globally.
    """
    provenance = (
        item.get("prov")
        or item.get("provenance")
        or []
    )

    bbox = None

    if isinstance(provenance, list) and provenance:
        first = provenance[0]

        if isinstance(first, dict):
            bbox = first.get("bbox")

    if bbox is None:
        bbox = item.get("bbox")

    if not isinstance(bbox, dict):
        return None

    coord_origin = bbox.get("coord_origin")

    if coord_origin is None:
        return None

    value = str(coord_origin).strip()

    return value if value else None


def extract_coord_origin_from_bbox(
    bbox: Any,
) -> Optional[str]:
    if not isinstance(bbox, dict):
        return None

    coord_origin = bbox.get("coord_origin")

    if coord_origin is None:
        return None

    value = str(coord_origin).strip()

    return value if value else None


def make_stable_block_id(
    material_id: str,
    source_ref: str,
) -> str:
    """
    Create a deterministic block ID for the same material and Docling item.

    This replaces random UUID-only identity for canonical v2 blocks.
    """
    identity = "{}|{}".format(
        material_id,
        source_ref,
    )

    digest = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()[:20]

    return "block_{}".format(digest)


def extract_reference_list(
    values: Any,
) -> List[str]:
    references: List[str] = []

    if not isinstance(values, list):
        return references

    for value in values:
        ref = extract_docling_child_ref(value)

        if ref is not None:
            references.append(ref)

    return references


def resolve_text_references(
    docling_json: Dict[str, Any],
    references: List[str],
) -> List[str]:
    resolved_texts: List[str] = []

    for ref in references:
        resolved = resolve_docling_ref(
            docling_json=docling_json,
            ref=ref,
        )

        if resolved is None:
            continue

        (
            _resolved_ref,
            collection,
            _index,
            item,
        ) = resolved

        if collection != "texts":
            continue

        text = get_item_text(item)

        if text:
            resolved_texts.append(text)

    return resolved_texts


def normalize_docling_table_cell(
    cell: Dict[str, Any],
) -> TableCell:
    """
    Convert one Docling table cell into extractor-independent canonical form.

    Docling offset indexes are preserved as start/end offsets.
    """
    raw_bbox = cell.get("bbox")

    return TableCell(
        text=get_item_text(cell),
        row_start=(
            safe_int(
                cell.get("start_row_offset_idx"),
                0,
            )
            if cell.get("start_row_offset_idx") is not None
            else None
        ),
        row_end=(
            safe_int(
                cell.get("end_row_offset_idx"),
                0,
            )
            if cell.get("end_row_offset_idx") is not None
            else None
        ),
        col_start=(
            safe_int(
                cell.get("start_col_offset_idx"),
                0,
            )
            if cell.get("start_col_offset_idx") is not None
            else None
        ),
        col_end=(
            safe_int(
                cell.get("end_col_offset_idx"),
                0,
            )
            if cell.get("end_col_offset_idx") is not None
            else None
        ),
        row_span=(
            safe_int(cell.get("row_span"), 1)
            if cell.get("row_span") is not None
            else None
        ),
        col_span=(
            safe_int(cell.get("col_span"), 1)
            if cell.get("col_span") is not None
            else None
        ),
        is_row_header=(
            bool(cell.get("row_header"))
            if cell.get("row_header") is not None
            else None
        ),
        is_column_header=(
            bool(cell.get("column_header"))
            if cell.get("column_header") is not None
            else None
        ),
        bbox=extract_bbox(
            {"bbox": raw_bbox}
        ),
        coord_origin=extract_coord_origin_from_bbox(
            raw_bbox
        ),
        row_section=(
            bool(cell.get("row_section"))
            if cell.get("row_section") is not None
            else None
        ),
        fillable=(
            bool(cell.get("fillable"))
            if cell.get("fillable") is not None
            else None
        ),
        raw={
            "source": "docling_structured",
        },
    )


def normalize_docling_table_content(
    item: Dict[str, Any],
) -> TableContent:
    data = item.get("data") or {}

    if not isinstance(data, dict):
        data = {}

    raw_cells = data.get("table_cells") or []

    cells: List[TableCell] = []

    if isinstance(raw_cells, list):
        for raw_cell in raw_cells:
            if not isinstance(raw_cell, dict):
                continue

            cells.append(
                normalize_docling_table_cell(
                    raw_cell
                )
            )

    grid = data.get("grid")

    if not isinstance(grid, list):
        grid = None

    return TableContent(
        num_rows=(
            safe_int(data.get("num_rows"), 0)
            if data.get("num_rows") is not None
            else None
        ),
        num_cols=(
            safe_int(data.get("num_cols"), 0)
            if data.get("num_cols") is not None
            else None
        ),
        cells=cells,

        # Grid may repeat cells where row/column spans exist.
        # Canonical cells above remain the primary representation.
        grid=grid,
        markdown=None,
    )


def normalize_docling_image_content(
    docling_json: Dict[str, Any],
    item: Dict[str, Any],
) -> ImageContent:
    caption_refs = extract_reference_list(
        item.get("captions") or []
    )

    caption_texts = resolve_text_references(
        docling_json=docling_json,
        references=caption_refs,
    )

    caption = (
        "\n".join(caption_texts)
        if caption_texts
        else None
    )

    annotations = item.get("annotations")

    if not isinstance(annotations, list):
        annotations = []

    return ImageContent(
        # The audited raw Docling JSON contains no persisted image artifact.
        artifact_id=None,
        caption=caption,
        caption_refs=caption_refs,
        annotations=annotations,
    )


def build_canonical_v2_blocks(
    material_id: str,
    docling_json: Dict[str, Any],
) -> Tuple[
    List[DocumentBlock],
    Dict[str, List[str]],
]:
    """
    Convert the complete Docling content tree into canonical v2 blocks.

    This function does not yet replace the production normalizer.
    It is an isolated adapter that can be validated first.
    """
    traversed_items, diagnostics = (
        traverse_docling_content_tree(
            docling_json
        )
    )

    canonical_blocks: List[DocumentBlock] = []
    page_order_counters: Dict[int, int] = {}

    for document_order, traversed in enumerate(
        traversed_items
    ):
        item = traversed.item
        collection = traversed.collection
        source_ref = traversed.ref

        page_number = extract_page_no(
            item,
            default=1,
        )

        page_order = page_order_counters.get(
            page_number,
            0,
        )

        page_order_counters[page_number] = (
            page_order + 1
        )

        label = item.get("label")
        text: Optional[str] = None
        table: Optional[TableContent] = None
        image: Optional[ImageContent] = None

        if collection == "texts":
            text = get_item_text(item)

            block_type = normalize_label_to_block_type(
                label,
                fallback="paragraph",
            )

            if (
                text
                and "|" in text
                and block_type == "paragraph"
            ):
                block_type = "table_or_text"

        elif collection == "pictures":
            block_type = "image"

            image = normalize_docling_image_content(
                docling_json=docling_json,
                item=item,
            )

        elif collection == "tables":
            block_type = "table"

            table = normalize_docling_table_content(
                item
            )

        elif collection == "key_value_items":
            block_type = "key_value"
            text = get_item_text(item)

        elif collection == "form_items":
            block_type = "form"
            text = get_item_text(item)

        else:
            block_type = normalize_label_to_block_type(
                label,
                fallback="unknown",
            )
            text = get_item_text(item)

        bbox = extract_bbox(item)

        provenance = BlockProvenance(
            page_number=page_number,
            bbox=bbox,
            coord_origin=extract_coord_origin(
                item
            ),
            source_ref=source_ref,
        )

        canonical_blocks.append(
            DocumentBlock(
                block_id=make_stable_block_id(
                    material_id=material_id,
                    source_ref=source_ref,
                ),
                page_number=page_number,
                block_type=block_type,
                document_order=document_order,
                page_order=page_order,
                parent_ref=traversed.parent_ref,
                hierarchy_depth=(
                    traversed.hierarchy_depth
                ),
                content_layer=(
                    str(item.get("content_layer"))
                    if item.get("content_layer") is not None
                    else None
                ),
                order_source="docling_tree",
                text=text,
                table=table,
                image=image,
                provenance=provenance,

                # Temporary v1/frontend compatibility.
                bbox=bbox,

                confidence=None,
                raw={
                    "source": "docling_structured",
                    "collection": collection,
                    "collection_index": (
                        traversed.index
                    ),
                    "self_ref": item.get(
                        "self_ref"
                    ),
                    "label": label,
                },
            )
        )

    return canonical_blocks, diagnostics

def safe_int(value: Any, default: int = 1) -> int:
    try:
        return int(value)
    except Exception:
        return default

def safe_float(
    value: Any,
    default: Optional[float] = None,
) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def extract_page_no(item: Dict[str, Any], default: int = 1) -> int:
    """
    Extract page number from Docling item.
    Expected location: item["prov"][0]["page_no"]
    """
    prov = item.get("prov") or item.get("provenance") or []

    if isinstance(prov, list) and len(prov) > 0:
        first = prov[0]
        if isinstance(first, dict):
            if "page_no" in first:
                return safe_int(first.get("page_no"), default)
            if "page" in first:
                return safe_int(first.get("page"), default)
            if "page_number" in first:
                return safe_int(first.get("page_number"), default)

    if "page_no" in item:
        return safe_int(item.get("page_no"), default)

    return default


def extract_bbox(item: Dict[str, Any]) -> Optional[List[float]]:
    """
    Extract bbox from Docling item provenance.

    Common shape:
    item["prov"][0]["bbox"] = {"l": ..., "t": ..., "r": ..., "b": ...}

    Fallbacks:
    - bbox as list
    - bbox as dict with x0/y0/x1/y1
    """
    prov = item.get("prov") or item.get("provenance") or []

    bbox = None

    if isinstance(prov, list) and len(prov) > 0:
        first = prov[0]
        if isinstance(first, dict):
            bbox = first.get("bbox")

    if bbox is None:
        bbox = item.get("bbox")

    if bbox is None:
        return None

    if isinstance(bbox, list):
        values = []
        for value in bbox[:4]:
            try:
                values.append(float(value))
            except Exception:
                return None
        return values if len(values) == 4 else None

    if isinstance(bbox, dict):
        # Docling often uses l/t/r/b
        if all(key in bbox for key in ["l", "t", "r", "b"]):
            return [
                float(bbox["l"]),
                float(bbox["t"]),
                float(bbox["r"]),
                float(bbox["b"]),
            ]

        # Common alternative
        if all(key in bbox for key in ["x0", "y0", "x1", "y1"]):
            return [
                float(bbox["x0"]),
                float(bbox["y0"]),
                float(bbox["x1"]),
                float(bbox["y1"]),
            ]

    return None


def normalize_label_to_block_type(label: Optional[str], fallback: str = "paragraph") -> str:
    if not label:
        return fallback

    value = str(label).lower()

    if value in ["title", "document_title"]:
        return "title"

    if value in ["section_header", "heading", "header"]:
        return "title"

    if value in ["list_item", "list"]:
        return "list_item"

    if value in ["table"]:
        return "table"

    if value in ["picture", "image", "figure"]:
        return "image"

    if value in ["formula", "equation"]:
        return "formula"

    if value in ["caption"]:
        return "caption"

    if value in ["text", "paragraph"]:
        return "paragraph"

    return fallback


def get_item_text(item: Dict[str, Any]) -> Optional[str]:
    text = item.get("text")

    if text is None:
        text = item.get("orig")

    if text is None:
        return None

    text = str(text).strip()

    return text if text else None


def make_block(
    item: Dict[str, Any],
    page_number: int,
    block_type: str,
    index: int,
    text: Optional[str] = None,
) -> DocumentBlock:
    return DocumentBlock(
        block_id=f"block_{page_number:04d}_{index:04d}_{uuid.uuid4().hex[:8]}",
        page_number=page_number,
        block_type=block_type,
        text=text,
        bbox=extract_bbox(item),
        confidence=None,
        raw={
            "source": "docling_structured",
            "self_ref": item.get("self_ref"),
            "label": item.get("label"),
            "content_layer": item.get("content_layer"),
        },
    )


def get_page_numbers(docling_json: Dict[str, Any]) -> List[int]:
    pages = docling_json.get("pages") or {}

    page_numbers = []

    if isinstance(pages, dict):
        for key, value in pages.items():
            if isinstance(value, dict):
                page_numbers.append(
                    safe_int(value.get("page_no", key), safe_int(key, 1))
                )
            else:
                page_numbers.append(safe_int(key, 1))

    elif isinstance(pages, list):
        for index, value in enumerate(pages):
            if isinstance(value, dict):
                page_numbers.append(safe_int(value.get("page_no"), index + 1))
            else:
                page_numbers.append(index + 1)

    page_numbers = sorted(set(page_numbers))

    if not page_numbers:
        page_numbers = [1]

    return page_numbers

def extract_page_geometry_map(
    docling_json: Dict[str, Any],
) -> Dict[int, Dict[str, Optional[float]]]:
    """
    Extract page width and height from Docling page metadata.

    The function is defensive because different Docling versions may use
    width/height or w/h inside the page size object.
    """
    pages = docling_json.get("pages") or {}

    geometry_map: Dict[
        int,
        Dict[str, Optional[float]],
    ] = {}

    def register_page(
        fallback_page_number: int,
        page_value: Any,
    ) -> None:
        if not isinstance(page_value, dict):
            geometry_map[fallback_page_number] = {
                "width": None,
                "height": None,
            }
            return

        page_number = safe_int(
            page_value.get(
                "page_no",
                page_value.get(
                    "page_number",
                    fallback_page_number,
                ),
            ),
            fallback_page_number,
        )

        size = page_value.get("size") or {}

        if not isinstance(size, dict):
            size = {}

        width = safe_float(
            size.get(
                "width",
                size.get(
                    "w",
                    page_value.get("width"),
                ),
            )
        )

        height = safe_float(
            size.get(
                "height",
                size.get(
                    "h",
                    page_value.get("height"),
                ),
            )
        )

        geometry_map[page_number] = {
            "width": width,
            "height": height,
        }

    if isinstance(pages, dict):
        for key, value in pages.items():
            register_page(
                fallback_page_number=safe_int(
                    key,
                    1,
                ),
                page_value=value,
            )

    elif isinstance(pages, list):
        for index, value in enumerate(pages):
            register_page(
                fallback_page_number=index + 1,
                page_value=value,
            )

    return geometry_map


def normalize_docling_structured_result(
    material_id: str,
    raw_result: Dict[str, Any],
) -> ParsedDocument:
    """
    Normalize a Docling structured result into Canonical Parse Schema v2.

    Main guarantees:
    - preserves Docling document-tree order
    - preserves nested picture/table children
    - retains structured table data
    - retains image semantic items and provenance
    - retains all source pages, including pages without blocks
    """
    docling_json = raw_result.get("docling_json") or {}

    if not isinstance(docling_json, dict):
        docling_json = {}

    canonical_blocks, diagnostics = (
        build_canonical_v2_blocks(
            material_id=material_id,
            docling_json=docling_json,
        )
    )

    page_numbers = get_page_numbers(
        docling_json
    )

    page_geometry = extract_page_geometry_map(
        docling_json
    )

    blocks_by_page: Dict[
        int,
        List[DocumentBlock],
    ] = {
        page_number: []
        for page_number in page_numbers
    }

    for block in canonical_blocks:
        blocks_by_page.setdefault(
            block.page_number,
            [],
        ).append(block)

    document_pages: List[DocumentPage] = []

    for page_number in sorted(
        blocks_by_page.keys()
    ):
        blocks = blocks_by_page[page_number]

        text_length = sum(
            len((block.text or "").strip())
            for block in blocks
            if block.text
        )

        image_count = sum(
            1
            for block in blocks
            if block.block_type == "image"
        )

        table_count = sum(
            1
            for block in blocks
            if block.block_type == "table"
        )

        # Preserve compatibility with the current quality gate.
        table_like_block_count = sum(
            1
            for block in blocks
            if block.block_type in {
                "table",
                "table_or_text",
            }
        )

        geometry = page_geometry.get(
            page_number,
            {},
        )

        document_pages.append(
            DocumentPage(
                page_number=page_number,
                text_length=text_length,
                blocks=blocks,
                page_width=geometry.get("width"),
                page_height=geometry.get(
                    "height"
                ),
                image_count=image_count,
                table_like_block_count=(
                    table_like_block_count
                ),
                table_count=table_count,
                raw={
                    "source": (
                        "docling_structured"
                    ),
                    "schema_version": 2,
                    "block_count": len(blocks),
                },
            )
        )

    text_block_count = sum(
        1
        for block in canonical_blocks
        if block.block_type not in {
            "image",
            "table",
        }
    )

    image_block_count = sum(
        1
        for block in canonical_blocks
        if block.block_type == "image"
    )

    table_block_count = sum(
        1
        for block in canonical_blocks
        if block.block_type == "table"
    )

    furniture_block_count = sum(
        1
        for block in canonical_blocks
        if block.content_layer == "furniture"
    )

    return ParsedDocument(
        schema_version=2,
        normalizer_version="2.0.0",
        material_id=material_id,
        extractor="docling",
        page_count=len(document_pages),
        block_count=len(canonical_blocks),
        pages=document_pages,
        raw={
            "raw_type": raw_result.get(
                "raw_type"
            ),
            "extraction_mode": (
                "docling_structured_tree_v2"
            ),
            "docling_top_keys": list(
                docling_json.keys()
            ),
            "text_item_count": len(
                docling_json.get("texts") or []
            ),
            "picture_item_count": len(
                docling_json.get(
                    "pictures"
                ) or []
            ),
            "table_item_count": len(
                docling_json.get("tables") or []
            ),
            "canonical_text_block_count": (
                text_block_count
            ),
            "canonical_image_block_count": (
                image_block_count
            ),
            "canonical_table_block_count": (
                table_block_count
            ),
            "furniture_block_count": (
                furniture_block_count
            ),
            "tree_diagnostics": diagnostics,
        },
    )

def normalize_docling_markdown_fallback(
    material_id: str,
    raw_result: Dict[str, Any],
) -> ParsedDocument:
    """
    Old fallback: if structured output fails, keep old markdown-line behavior.
    """
    markdown = raw_result.get("markdown") or ""

    lines = [line.strip() for line in markdown.splitlines() if line.strip()]
    blocks: List[DocumentBlock] = []

    for index, line in enumerate(lines):
        if line.startswith("#"):
            block_type = "title"
        elif line.startswith("-") or line.startswith("*"):
            block_type = "list_item"
        elif "|" in line:
            block_type = "table_or_markdown"
        else:
            block_type = "paragraph"

        blocks.append(
            DocumentBlock(
                block_id=f"block_0001_{index + 1:04d}_{uuid.uuid4().hex[:8]}",
                page_number=1,
                block_type=block_type,
                text=line,
                confidence=None,
                raw={"source": "docling_markdown_fallback"},
            )
        )

    page = DocumentPage(
        page_number=1,
        text_length=len(markdown),
        blocks=blocks,
        image_count=sum(1 for line in lines if "<!-- image -->" in line),
        table_like_block_count=sum(1 for line in lines if "|" in line),
        raw={
            "source": "docling_markdown_fallback",
            "block_count": len(blocks),
        },
    )

    return ParsedDocument(
        material_id=material_id,
        extractor="docling",
        page_count=1,
        block_count=len(blocks),
        pages=[page],
        raw={
            "raw_type": raw_result.get("raw_type"),
            "extraction_mode": "docling_markdown_fallback",
            "docling_markdown_length": len(markdown),
            "docling_markdown_preview": markdown[:3000],
        },
    )

def traverse_docling_content_tree(
    docling_json: Dict[str, Any],
) -> Tuple[
    List[TraversedDoclingItem],
    Dict[str, List[str]],
]:
    """
    Traverse the complete Docling content tree in reading order.

    It follows:
    - body children
    - group children
    - picture children
    - table children
    - other supported atomic-item children

    Groups are structural containers and are not emitted as blocks.
    Atomic content items are emitted once.
    """

    ordered_items: List[TraversedDoclingItem] = []
    emitted_atomic_refs: Set[str] = set()

    diagnostics: Dict[str, List[str]] = {
        "malformed_children": [],
        "unresolved_refs": [],
        "cycle_refs": [],
        "duplicate_atomic_refs": [],
    }

    def walk_children(
        children: Any,
        parent_ref: Optional[str],
        hierarchy_depth: int,
        active_refs: Set[str],
    ) -> None:
        if not isinstance(children, list):
            return

        for child in children:
            ref = extract_docling_child_ref(child)

            if ref is None:
                diagnostics["malformed_children"].append(
                    repr(child)[:300]
                )
                continue

            walk_ref(
                ref=ref,
                parent_ref=parent_ref,
                hierarchy_depth=hierarchy_depth,
                active_refs=active_refs,
            )

    def walk_ref(
        ref: str,
        parent_ref: Optional[str],
        hierarchy_depth: int,
        active_refs: Set[str],
    ) -> None:
        resolved = resolve_docling_ref(
            docling_json=docling_json,
            ref=ref,
        )

        if resolved is None:
            diagnostics["unresolved_refs"].append(ref)
            return

        resolved_ref, collection, index, item = resolved

        if resolved_ref in active_refs:
            diagnostics["cycle_refs"].append(
                resolved_ref
            )
            return

        next_active_refs = set(active_refs)
        next_active_refs.add(resolved_ref)

        if collection == DOCLING_GROUP_COLLECTION:
            walk_children(
                children=item.get("children") or [],
                parent_ref=resolved_ref,
                hierarchy_depth=hierarchy_depth + 1,
                active_refs=next_active_refs,
            )
            return

        if resolved_ref in emitted_atomic_refs:
            diagnostics["duplicate_atomic_refs"].append(
                resolved_ref
            )
            return

        emitted_atomic_refs.add(resolved_ref)

        ordered_items.append(
            TraversedDoclingItem(
                ref=resolved_ref,
                collection=collection,
                index=index,
                item=item,
                parent_ref=parent_ref,
                hierarchy_depth=hierarchy_depth,
            )
        )

        # Pictures and tables may contain OCR text, captions,
        # or other nested semantic children.
        walk_children(
            children=item.get("children") or [],
            parent_ref=resolved_ref,
            hierarchy_depth=hierarchy_depth + 1,
            active_refs=next_active_refs,
        )

    body = docling_json.get("body") or {}

    if not isinstance(body, dict):
        return ordered_items, diagnostics

    walk_children(
        children=body.get("children") or [],
        parent_ref=None,
        hierarchy_depth=0,
        active_refs=set(),
    )

    return ordered_items, diagnostics
