from __future__ import annotations

import os
import re
import secrets
from pathlib import Path


MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
ALLOWED_DOCUMENT_TYPES = {
    "application/pdf": ("pdf", b"%PDF-"),
    "image/jpeg": ("jpg", b"\xff\xd8\xff"),
    "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
}


class LocalDocumentStorage:
    def __init__(self, root: Path | None = None) -> None:
        configured = os.getenv("DOCUMENT_STORAGE_ROOT", "").strip()
        self.root = root or (Path(configured) if configured else Path(__file__).resolve().parents[1] / "private_documents")
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def safe_original_filename(filename: str) -> str:
        name = re.sub(r"[^\w.\- ()]", "_", Path(filename).name, flags=re.ASCII)
        name = name.strip(". ") or "document"
        return name[:255]

    def create_key(self, owner_id: str, document_id: str, extension: str) -> str:
        owner_dir = re.sub(r"[^a-zA-Z0-9_-]", "_", owner_id)
        directory = self.root / owner_dir
        directory.mkdir(parents=True, exist_ok=True)
        key = f"{document_id}-{secrets.token_hex(16)}.{extension}"
        return str(directory / key)

    def save(self, key: str, content: bytes) -> None:
        path = Path(key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Storage path escaped the private document root.")
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_bytes(content)
        temporary.replace(path)

    def read(self, key: str) -> bytes:
        path = Path(key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Storage path escaped the private document root.")
        if not path.is_file():
            raise FileNotFoundError(key)
        return path.read_bytes()

    def delete(self, key: str) -> None:
        path = Path(key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Storage path escaped the private document root.")
        path.unlink(missing_ok=True)
