"""Simple, dependency-free chunker. Splits on blank lines first, then packs
paragraphs into ~chunk_size windows with overlap so context isn't lost at edges."""
from app.config import settings


def chunk_text(text: str, size: int | None = None, overlap: int | None = None) -> list[str]:
    size = size or settings.chunk_size
    overlap = overlap or settings.chunk_overlap
    text = text.strip()
    if not text:
        return []

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 <= size:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(current)
            # If a single paragraph is larger than `size`, hard-split it.
            while len(para) > size:
                chunks.append(para[:size])
                para = para[size - overlap:]
            current = para
    if current:
        chunks.append(current)

    # Add overlap by prefixing each chunk with the tail of the previous one.
    if overlap and len(chunks) > 1:
        overlapped = [chunks[0]]
        for prev, cur in zip(chunks, chunks[1:]):
            overlapped.append((prev[-overlap:] + "\n" + cur).strip())
        chunks = overlapped
    return chunks
