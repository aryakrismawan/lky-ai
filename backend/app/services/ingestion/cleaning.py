"""Text cleaning and normalisation.

Handles artefacts common in the National Archives of Singapore transcripts
(file-path headers, release numbers, page markers, hard-wrapped lines) as well
as general PDF/HTML noise.
"""
from __future__ import annotations

import re
import unicodedata

_NOISE_LINE_PATTERNS = [
    re.compile(r"^\s*\d*\s*lky\s*[\\/].*\.doc\s*$", re.I),        # "1 lky/1964/lky0408.doc"
    re.compile(r"^\s*release\s*no\.?\s*:.*$", re.I),               # "Release No.: 21\OCT 02-1\90\10\15"
    re.compile(r"^\s*\d{1,2}\s*[\\/]\s*[a-z]{3,9}\s*\d{2}.*$", re.I),  # "11/MAY 02-2/92/05/11"
    re.compile(r"^\s*-?\s*\d{1,3}\s*-?\s*$"),                       # page numbers "- 2 -", "3"
    re.compile(r"^\s*[=\-_*]{4,}\s*$"),                             # rulers
    re.compile(r"^\s*page\s+\d+(\s+of\s+\d+)?\s*$", re.I),
    re.compile(r"^\s*\[?edit\]?\s*$", re.I),
    re.compile(r"^\s*(embargo|check against delivery).*$", re.I),
]

_SENT_END = re.compile(r"[.!?:;\"'”)]\s*$")


def normalize_unicode(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    replacements = {
        "‘": "'", "’": "'", "“": '"', "”": '"',
        "–": "-", "—": " - ", " ": " ", "­": "", "﻿": "",
    }
    for a, b in replacements.items():
        text = text.replace(a, b)
    return text


def _is_noise(line: str) -> bool:
    return any(p.match(line) for p in _NOISE_LINE_PATTERNS)


def reflow(text: str) -> str:
    """Join hard-wrapped lines into paragraphs.

    A blank line always ends a paragraph. Otherwise a line break is treated as a
    paragraph break only when the previous line ends a sentence AND is clearly
    shorter than the typical line width (i.e. the line was not wrapped).
    """
    lines = [ln.rstrip() for ln in text.splitlines()]
    nonblank = [len(ln) for ln in lines if ln.strip()]
    if not nonblank:
        return ""
    typical = sorted(nonblank)[int(len(nonblank) * 0.8)] if len(nonblank) > 4 else max(nonblank)

    paras: list[str] = []
    cur: list[str] = []
    for ln in lines:
        s = ln.strip()
        if not s:
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        if cur:
            prev = cur[-1]
            if prev.endswith("-") and not prev.endswith(" -") and s[:1].islower():
                cur[-1] = prev[:-1] + s  # de-hyphenate "develop-\nment"
                continue
            if _SENT_END.search(prev) and len(prev) < 0.7 * typical:
                paras.append(" ".join(cur))
                cur = []
        cur.append(s)
    if cur:
        paras.append(" ".join(cur))
    # Second pass: re-join paragraphs split mid-sentence (double-spaced typescripts
    # produce blank lines between every line): prev has no terminal punctuation and
    # next starts lower-case.
    merged: list[str] = []
    for p in paras:
        if merged and not _SENT_END.search(merged[-1]) and p[:1].islower():
            merged[-1] = merged[-1] + " " + p
        else:
            merged.append(p)
    return "\n\n".join(merged)


def clean_text(text: str) -> str:
    text = normalize_unicode(text)
    text = "\n".join("" if _is_noise(ln) else ln for ln in text.splitlines())
    text = reflow(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
