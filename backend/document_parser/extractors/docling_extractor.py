from pathlib import Path
from typing import Any, Dict


def export_docling_document_to_dict(document: Any) -> Dict[str, Any]:
    """
    Export DoclingDocument to dict with version-compatible fallbacks.
    Different Docling versions may expose different methods.
    """
    export_methods = [
        "export_to_dict",
        "model_dump",
        "dict",
        "to_dict",
    ]

    last_error = None

    for method_name in export_methods:
        if not hasattr(document, method_name):
            continue

        try:
            method = getattr(document, method_name)
            exported = method()

            if isinstance(exported, dict):
                return exported

        except Exception as exc:
            last_error = exc

    raise RuntimeError(
        f"Cannot export Docling document to dict. Last error: {last_error}"
    )


def extract_with_docling(file_path: str) -> Dict[str, Any]:
    """
    Run Docling extraction and return both markdown and native structured JSON.

    Markdown is useful for preview/debug.
    Structured JSON is used for page-level DocumentBlocks.
    """
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as exc:
        raise RuntimeError(
            "Docling is not installed. Run: pip install docling"
        ) from exc

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    converter = DocumentConverter()
    result = converter.convert(str(path))
    document = result.document

    markdown = document.export_to_markdown()
    docling_json = export_docling_document_to_dict(document)

    return {
        "extractor": "docling",
        "file_path": str(path),
        "markdown": markdown,
        "docling_json": docling_json,
        "raw_type": str(type(document)),
    }