"""Document parser and boundary-aware text chunker for NeuroVault AI.

Chunking defaults:
- chunk_size = 500 characters
- chunk_overlap = 100 characters (20% overlap)

Why 500 / 100?
Technical runbooks, SOPs, and postmortems have dense procedural steps (~350-600
characters per section). 500-character chunks keep each step self-contained for
high-precision vector search, while 100-character overlap prevents context loss
across section boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass(frozen=True)
class DocumentChunk:
    id: str
    doc_id: str
    chunk_index: int
    text: str
    char_count: int


def parse_document_file(file_path: Path) -> str:
    """Read plain text, Markdown, or PDF document contents into a UTF-8 string."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(file_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages).strip()
    return file_path.read_text(encoding="utf-8").strip()


def chunk_text(
    text: str,
    doc_id: str,
    chunk_size: int = 500,
    chunk_overlap: int = 100,
) -> list[DocumentChunk]:
    """Split text into deterministic overlapping chunks with boundary snapping."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size")

    cleaned = "\n".join(line.rstrip() for line in text.strip().splitlines()).strip()
    if not cleaned:
        return []

    chunks: list[DocumentChunk] = []
    start = 0
    idx = 0
    n = len(cleaned)

    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            # Prefer snapping to a paragraph, newline, or sentence boundary in the back half
            window = cleaned[start:end]
            split_at = -1
            for sep in ("\n\n", "\n", ". ", " "):
                pos = window.rfind(sep)
                if pos >= chunk_size // 2:
                    split_at = start + pos + len(sep)
                    break
            if split_at > start:
                end = split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(
                DocumentChunk(
                    id=f"{doc_id}-CHK-{idx:03d}",
                    doc_id=doc_id,
                    chunk_index=idx,
                    text=piece,
                    char_count=len(piece),
                )
            )
            idx += 1

        if end >= n:
            break
        next_start = max(start + 1, end - chunk_overlap)
        start = next_start

    return chunks
