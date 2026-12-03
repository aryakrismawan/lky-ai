"""Text extraction for supported document formats.

Every loader returns a list of `Segment`s: a piece of text plus optional page
number and section heading, so citations can point at pages / sections.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Segment:
    text: str
    page: int | None = None
    section: str | None = None


class UnsupportedFormat(ValueError):
    pass


def load_pdf(path: Path) -> list[Segment]:
    import pymupdf as fitz

    segs: list[Segment] = []
    with fitz.open(str(path)) as doc:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            if text.strip():
                segs.append(Segment(text=text, page=i))
    return segs


def load_text(path: Path) -> list[Segment]:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return split_wiki_sections(text)


_WIKI_HEADING = re.compile(r"^\s*(={2,6})\s*(.+?)\s*\1\s*$", re.M)
_MD_HEADING = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$", re.M)


def split_wiki_sections(text: str) -> list[Segment]:
    """Split plain text on `== Heading ==` (MediaWiki) or `# Heading` (Markdown) lines."""
    pattern = _WIKI_HEADING if _WIKI_HEADING.search(text) else _MD_HEADING
    matches = list(pattern.finditer(text))
    if not matches:
        return [Segment(text=text)]
    segs: list[Segment] = []
    if matches[0].start() > 0 and text[: matches[0].start()].strip():
        segs.append(Segment(text=text[: matches[0].start()], section="Introduction"))
    for i, m in enumerate(matches):
        heading = m.group(m.lastindex or 1).strip()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end]
        if body.strip():
            segs.append(Segment(text=body, section=heading))
    return segs


def load_html(path: Path) -> list[Segment]:
    from bs4 import BeautifulSoup

    raw = path.read_bytes()
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "form", "iframe"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup.body or soup
    segs: list[Segment] = []
    current_section: str | None = None
    buf: list[str] = []
    for el in body.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "pre", "td"]):
        txt = el.get_text(" ", strip=True)
        if not txt:
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            if buf:
                segs.append(Segment(text="\n\n".join(buf), section=current_section))
                buf = []
            current_section = txt
        else:
            buf.append(txt)
    if buf:
        segs.append(Segment(text="\n\n".join(buf), section=current_section))
    if not segs:  # page without semantic tags (e.g. old press-release HTML)
        segs = [Segment(text=body.get_text("\n", strip=True))]
    return segs


def load_docx(path: Path) -> list[Segment]:
    import docx

    d = docx.Document(str(path))
    segs: list[Segment] = []
    current: str | None = None
    buf: list[str] = []
    for p in d.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        style = (p.style.name or "").lower() if p.style is not None else ""
        if style.startswith("heading") or style == "title":
            if buf:
                segs.append(Segment(text="\n\n".join(buf), section=current))
                buf = []
            current = txt
        else:
            buf.append(txt)
    if buf:
        segs.append(Segment(text="\n\n".join(buf), section=current))
    return segs


LOADERS = {
    ".pdf": load_pdf,
    ".txt": load_text,
    ".md": load_text,
    ".html": load_html,
    ".htm": load_html,
    ".docx": load_docx,
}


def load_document(path: Path) -> list[Segment]:
    ext = path.suffix.lower()
    if ext not in LOADERS:
        raise UnsupportedFormat(f"Unsupported file type: {ext}")
    return LOADERS[ext](path)
