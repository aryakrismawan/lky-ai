"""Structure-aware chunking.

Paragraphs are packed into chunks of ~`chunk_size` tokens; paragraphs longer
than a chunk are split on sentence boundaries. Consecutive chunks share
~`overlap` tokens of trailing sentences. Chunks never span two sections, so a
chunk's section / page metadata stays accurate for citations.

Token counts are approximated (1 token ~= 0.75 English words), which is accurate
enough for sizing and avoids a tokenizer dependency.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .loaders import Segment

_SENT_SPLIT = re.compile(r"(?<=[.!?])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9])")


def approx_tokens(text: str) -> int:
    return max(1, round(len(text.split()) / 0.75))


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENT_SPLIT.split(text) if p and p.strip()]
    out: list[str] = []
    for p in parts:  # hard-split pathological run-on "sentences"
        words = p.split()
        if len(words) > 300:
            out.extend(" ".join(words[i:i + 200]) for i in range(0, len(words), 200))
        else:
            out.append(p)
    return out


@dataclass
class Chunk:
    idx: int
    text: str
    section: str | None
    page_start: int | None
    page_end: int | None
    n_tokens: int = 0


@dataclass
class _Unit:
    text: str
    page: int | None
    tokens: int = field(init=False)

    def __post_init__(self) -> None:
        self.tokens = approx_tokens(self.text)


def _units_for_section(segments: list[tuple[str, int | None]], chunk_size: int) -> list[_Unit]:
    units: list[_Unit] = []
    for text, page in segments:
        for para in re.split(r"\n\s*\n", text):
            para = para.strip()
            if not para:
                continue
            if approx_tokens(para) <= chunk_size:
                units.append(_Unit(para, page))
            else:
                units.extend(_Unit(s, page) for s in split_sentences(para))
    return units


def chunk_segments(segments: list[Segment], chunk_size: int = 600, overlap: int = 120,
                   min_tokens: int = 25) -> list[Chunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    # Group consecutive segments by section so chunks never cross sections.
    groups: list[tuple[str | None, list[tuple[str, int | None]]]] = []
    for seg in segments:
        if groups and groups[-1][0] == seg.section:
            groups[-1][1].append((seg.text, seg.page))
        else:
            groups.append((seg.section, [(seg.text, seg.page)]))

    chunks: list[Chunk] = []
    for section, segs in groups:
        units = _units_for_section(segs, chunk_size)
        buf: list[_Unit] = []
        buf_tokens = 0

        def flush() -> None:
            nonlocal buf, buf_tokens
            if not buf:
                return
            text = "\n\n".join(u.text for u in buf)
            pages = [u.page for u in buf if u.page is not None]
            chunks.append(Chunk(idx=len(chunks), text=text, section=section,
                                page_start=min(pages) if pages else None,
                                page_end=max(pages) if pages else None,
                                n_tokens=approx_tokens(text)))
            # carry trailing sentences forward as overlap
            carry: list[_Unit] = []
            carried = 0
            for u in reversed(buf):
                tail = split_sentences(u.text)
                for s in reversed(tail):
                    st = approx_tokens(s)
                    if carried + st > overlap:
                        break
                    carry.insert(0, _Unit(s, u.page))
                    carried += st
                else:
                    continue
                break
            buf, buf_tokens = carry, carried

        for u in units:
            if buf_tokens + u.tokens > chunk_size and buf_tokens > overlap:
                flush()
            buf.append(u)
            buf_tokens += u.tokens
        # final flush for the section (without carrying overlap into the next section)
        if buf and (buf_tokens >= min_tokens or not chunks or chunks[-1].section != section):
            text = "\n\n".join(u.text for u in buf)
            # skip a final chunk that is pure overlap of the previous chunk
            if not (chunks and chunks[-1].section == section and text in chunks[-1].text):
                pages = [u.page for u in buf if u.page is not None]
                chunks.append(Chunk(idx=len(chunks), text=text, section=section,
                                    page_start=min(pages) if pages else None,
                                    page_end=max(pages) if pages else None,
                                    n_tokens=approx_tokens(text)))
    # Small chunks (short sections) are merged into the previous chunk rather than
    # dropped, so no content is lost; only fragments of a few words are discarded.
    merged: list[Chunk] = []
    for c in chunks:
        if c.n_tokens < min_tokens and merged and merged[-1].n_tokens + c.n_tokens <= int(chunk_size * 1.25):
            prev = merged[-1]
            prev.text = f"{prev.text}\n\n{c.text}"
            prev.n_tokens = approx_tokens(prev.text)
            if c.page_end is not None:
                prev.page_end = max(prev.page_end or c.page_end, c.page_end)
                prev.page_start = prev.page_start or c.page_start
        elif c.n_tokens >= 8 or len(chunks) == 1:
            merged.append(c)
    chunks = merged
    for i, c in enumerate(chunks):
        c.idx = i
    return chunks
