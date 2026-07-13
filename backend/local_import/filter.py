from pathlib import Path


SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".ppt",
    ".pptx",
    ".doc",
    ".docx",
}


IGNORED_FILENAMES = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
}


IGNORED_PATH_PARTS = {
    "__MACOSX",
    ".git",
    ".svn",
    ".idea",
    ".vscode",
    "__pycache__",
    "node_modules",
}


def should_skip_upload(relative_path: str) -> bool:
    normalized = relative_path.replace("\\", "/").lstrip("/")
    path = Path(normalized)

    filename = path.name
    extension = path.suffix.lower()

    # Empty or broken path
    if not filename:
        return True

    # Known OS / system files
    if filename in IGNORED_FILENAMES:
        return True

    # Hidden files like .DS_Store, .env, .gitignore
    if filename.startswith("."):
        return True

    # Ignore system / dev folders
    if any(part in IGNORED_PATH_PARTS for part in path.parts):
        return True

    # Only allow supported course material formats
    if extension not in SUPPORTED_EXTENSIONS:
        return True

    return False