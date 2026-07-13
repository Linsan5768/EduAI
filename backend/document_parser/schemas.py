from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class BlockProvenance(BaseModel):
    """
    Extractor-independent source location of a document block.

    bbox temporarily remains duplicated on DocumentBlock for compatibility
    with the existing frontend and quality gate.
    """

    page_number: int
    bbox: Optional[List[float]] = None

    # Only populate this after verifying the extractor convention.
    coord_origin: Optional[str] = None

    # For Docling this is normally something like "#/texts/12".
    source_ref: Optional[str] = None


class TableCell(BaseModel):
    """
    Canonical representation of one extracted table cell.

    These field names belong to our canonical schema, not directly to
    Docling. The normalizer will map Docling-specific fields into them.
    """

    text: Optional[str] = None

    bbox: Optional[List[float]] = None
    coord_origin: Optional[str] = None

    row_section: Optional[bool] = None
    fillable: Optional[bool] = None

    row_start: Optional[int] = None
    row_end: Optional[int] = None
    col_start: Optional[int] = None
    col_end: Optional[int] = None

    row_span: Optional[int] = None
    col_span: Optional[int] = None

    is_row_header: Optional[bool] = None
    is_column_header: Optional[bool] = None

    raw: Optional[Dict[str, Any]] = None


class TableContent(BaseModel):
    """
    Extractor-independent structured table payload.
    """

    num_rows: Optional[int] = None
    num_cols: Optional[int] = None

    cells: List[TableCell] = Field(default_factory=list)

    # Kept flexible until we inspect and map the exact Docling grid shape.
    grid: Optional[List[Any]] = None

    # Optional fallback for future Markdown rendering.
    markdown: Optional[str] = None


class ImageContent(BaseModel):
    """
    Canonical picture/image payload.

    The current Docling JSON does not contain a persisted visual artifact,
    so artifact_id remains null until artifact generation is implemented.
    """

    artifact_id: Optional[str] = None
    caption: Optional[str] = None

    caption_refs: List[str] = Field(default_factory=list)
    annotations: List[Any] = Field(default_factory=list)


class DocumentBlock(BaseModel):
    block_id: str
    page_number: int
    block_type: str

    # Reading order in canonical schema v2.
    # We will use zero-based indexes consistently.
    document_order: Optional[int] = None
    page_order: Optional[int] = None

    # Structural ownership in the Docling content tree.
    parent_ref: Optional[str] = None
    hierarchy_depth: Optional[int] = None

    # Examples: "body", "furniture".
    content_layer: Optional[str] = None

    # Normally "docling_tree"; reserved for future fallback ordering.
    order_source: Optional[str] = None

    text: Optional[str] = None

    table: Optional[TableContent] = None
    image: Optional[ImageContent] = None
    provenance: Optional[BlockProvenance] = None

    # Deprecated compatibility field.
    # Keep this until the current frontend and quality gate use provenance.
    bbox: Optional[List[float]] = None

    confidence: Optional[float] = None
    raw: Optional[Dict[str, Any]] = None


class DocumentPage(BaseModel):
    page_number: int
    text_length: int
    blocks: List[DocumentBlock]

    # Required later for mapping Docling bbox coordinates to PDF rendering.
    page_width: Optional[float] = None
    page_height: Optional[float] = None

    image_count: Optional[int] = None

    # Keep for compatibility with the existing quality gate.
    table_like_block_count: Optional[int] = None

    # Canonical exact table count.
    table_count: Optional[int] = None

    raw: Optional[Dict[str, Any]] = None


class ParsedDocument(BaseModel):
    # Every newly generated document uses v2.
    # Historical JSON without this key must be treated as legacy v1
    # by the API/read-model layer.
    schema_version: int = 2
    normalizer_version: Optional[str] = None

    material_id: str
    extractor: str
    page_count: int
    block_count: int
    pages: List[DocumentPage]

    raw: Optional[Dict[str, Any]] = None