import json
import sys
from pathlib import Path


def safe_export_document(document):
    result = {}

    result["python_type"] = str(type(document))
    result["dir_preview"] = [
        name for name in dir(document)
        if not name.startswith("_")
    ][:100]

    # Try common export methods
    for method_name in [
        "export_to_dict",
        "model_dump",
        "dict",
        "to_dict",
    ]:
        if hasattr(document, method_name):
            try:
                method = getattr(document, method_name)
                exported = method()
                result[f"{method_name}_ok"] = True
                result[f"{method_name}_type"] = str(type(exported))

                if isinstance(exported, dict):
                    result[f"{method_name}_top_keys"] = list(exported.keys())
                    result[f"{method_name}_sample"] = exported
                else:
                    result[f"{method_name}_sample"] = str(exported)[:3000]

                return result

            except Exception as exc:
                result[f"{method_name}_ok"] = False
                result[f"{method_name}_error"] = str(exc)

    result["export_failed"] = True
    return result


def summarize_dict(obj, depth=0, max_depth=3):
    """
    Make a compact structural summary of a nested dict/list.
    Avoid dumping the whole document.
    """
    if depth >= max_depth:
        return f"<{type(obj).__name__}>"

    if isinstance(obj, dict):
        summary = {}
        for key, value in list(obj.items())[:30]:
            if isinstance(value, (dict, list)):
                summary[key] = summarize_dict(value, depth + 1, max_depth)
            else:
                text = str(value)
                summary[key] = text[:200]
        return summary

    if isinstance(obj, list):
        return [
            summarize_dict(item, depth + 1, max_depth)
            for item in obj[:5]
        ]

    return str(obj)[:200]


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 inspect_docling_structure.py <file_path>")
        sys.exit(1)

    file_path = Path(sys.argv[1])

    if not file_path.exists():
        print(f"File not found: {file_path}")
        sys.exit(1)

    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    result = converter.convert(str(file_path))
    document = result.document

    print("\n=== DOCUMENT TYPE ===")
    print(type(document))

    print("\n=== DOCUMENT DIR PREVIEW ===")
    public_attrs = [name for name in dir(document) if not name.startswith("_")]
    print(public_attrs[:120])

    print("\n=== MARKDOWN PREVIEW ===")
    try:
        markdown = document.export_to_markdown()
        print(markdown[:3000])
        print("\nMarkdown length:", len(markdown))
    except Exception as exc:
        print("export_to_markdown failed:", exc)

    print("\n=== STRUCTURED EXPORT SUMMARY ===")
    exported_info = safe_export_document(document)

    for key, value in exported_info.items():
        if key.endswith("_sample") and isinstance(value, dict):
            print(f"\n--- {key} structural summary ---")
            print(json.dumps(summarize_dict(value), indent=2, ensure_ascii=False))
        elif key.endswith("_sample"):
            print(f"\n--- {key} ---")
            print(str(value)[:3000])
        else:
            print(key, "=", value)

    # Save full structured output if available
    for key, value in exported_info.items():
        if key.endswith("_sample") and isinstance(value, dict):
            output_path = Path("docling_structured_sample.json")
            output_path.write_text(
                json.dumps(value, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            print(f"\nSaved full structured JSON to: {output_path.resolve()}")
            break


if __name__ == "__main__":
    main()