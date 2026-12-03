"""Post-generation citation and grounding validation.

Checks performed on every generated answer:
1. Citation validity: every [n] must refer to a retrieved source; invalid markers
   are removed from the final text.
2. Quotation verification: every quoted passage of >= 5 words must appear
   (normalised) in a retrieved source; otherwise it is flagged as unverified.
3. Anachronism guard: sentences attributing a statement to Lee Kuan Yew next to
   a post-2015 year are flagged.
"""
from __future__ import annotations

import re
from typing import Any

_CITE = re.compile(r"\[(\d{1,2})\]")
_WEB_CITE = re.compile(r"\[W(\d{1,2})\]")
_QUOTE = re.compile(r"[\"“]([^\"“”]{12,600})[\"”]")
_ATTRIB = re.compile(r"\b(Lee|Lee Kuan Yew|LKY|Mr Lee|he)\b[^.?!]{0,80}\b(said|says|argued|argues|stated|believed|"
                     r"believes|warned|told|wrote|criticis|criticiz|praised|commented|endorsed|opposed|"
                     r"supported|predicted|called)\b", re.I)
_POST_2015_YEAR = re.compile(r"\b(201[6-9]|20[2-9]\d)\b")


def _norm(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'")
    return " ".join(re.findall(r"[a-z0-9']+", text))


def _quote_in_sources(quote: str, sources_norm: list[str]) -> bool:
    fragments = [f for f in re.split(r"\.\.\.|…|\[[^\]]*\]", quote) if len(f.split()) >= 3]
    if not fragments:
        fragments = [quote]
    for frag in fragments:
        nf = _norm(frag)
        if nf and not any(nf in s for s in sources_norm):
            return False
    return True


def validate_answer(answer: str, sources: list[Any], n_web: int = 0, generated: bool = True) -> tuple[str, dict]:
    n = len(sources)
    cited = [int(m) for m in _CITE.findall(answer)]
    invalid = sorted({c for c in cited if c < 1 or c > n})
    valid_used = sorted({c for c in cited if 1 <= c <= n})
    web_cited = sorted({int(m) for m in _WEB_CITE.findall(answer)})
    invalid_web = [w for w in web_cited if w < 1 or w > n_web]

    final = answer
    if invalid:
        final = _CITE.sub(lambda m: "" if int(m.group(1)) in invalid else m.group(0), final)
    if invalid_web:
        final = _WEB_CITE.sub(lambda m: "" if int(m.group(1)) in invalid_web else m.group(0), final)

    def _text(s: Any) -> str:
        if isinstance(s, str):
            return s
        if isinstance(s, dict):
            return s.get("text", "")
        return getattr(s, "text", "") or ""

    sources_norm = [_norm(_text(s)) for s in sources]
    checked, unverified = 0, []
    if generated:
        for q in _QUOTE.findall(answer):
            if len(q.split()) < 5:
                continue
            checked += 1
            if not _quote_in_sources(q, sources_norm):
                unverified.append(q.strip())

    anachronisms = []
    for sent in re.split(r"(?<=[.!?])\s+", answer):
        if _ATTRIB.search(sent) and _POST_2015_YEAR.search(sent):
            if not re.search(r"\b(would|might|could|may|likely|probably|speculat|hypothetical|not|never|no)\b",
                             sent, re.I):
                anachronisms.append(sent.strip()[:300])

    report = {
        "citations_used": valid_used,
        "invalid_citations_removed": invalid + [f"W{w}" for w in invalid_web],
        "web_citations_used": [w for w in web_cited if w not in invalid_web],
        "quotes_checked": checked,
        "quotes_verified": checked - len(unverified),
        "unverified_quotes": unverified,
        "anachronism_flags": anachronisms,
        "uncited": generated and n > 0 and not valid_used,
    }
    return final, report
