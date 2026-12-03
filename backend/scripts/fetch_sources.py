"""Download the knowledge-base sources listed in data/sources/manifest.json.

  python scripts/fetch_sources.py            # fetch everything missing
  python scripts/fetch_sources.py --only wikipedia

* NAS speech transcripts are fetched only from their direct public PDF URLs.
  Pages protected by a bot challenge are NOT bypassed; they are skipped.
* Wikipedia articles are fetched as plain text through the MediaWiki API
  (CC BY-SA 4.0); the revision id is recorded for attribution.
* Each file gets a sidecar `<file>.meta.json` with provenance metadata.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from app.services.ingestion.cleaning import normalize_unicode  # noqa: E402

# Wikimedia's robot policy requires contact info (URL or e-mail) in the User-Agent.
# Set FETCH_CONTACT to your own project URL or e-mail before fetching.
UA = f"lky-ai/0.1 ({os.environ.get('FETCH_CONTACT', 'https://example.org/lky-ai')}; educational research)"
NAS_PDF_URL = "https://www.nas.gov.sg/archivesonline/data/pdfdoc/{id}.pdf"
WIKI_API = "https://en.wikipedia.org/w/api.php"
NAS_LICENSE = ("National Archives of Singapore - Speeches and Press Releases. Copyright Government of Singapore. "
               "Retrieved for local, non-commercial research use; consult NAS terms before redistribution.")

_TITLE_START = re.compile(r"\b(TRANSCRIPT|SPEECH|TEXT OF|ADDRESS|INTERVIEW|STATEMENT|PRESS CONFERENCE|TALK|"
                          r"BROADCAST|EDITED VERSION|TRANSLATION|MESSAGE|TOAST|REMARKS|EULOGY|LECTURE)", re.I)


def _date_from_id(doc_id: str) -> str | None:
    m = re.search(r"(19|20)(\d{2})(\d{2})(\d{2})", doc_id)
    if not m:
        return None
    y, mo, d = int(m.group(1) + m.group(2)), int(m.group(3)), int(m.group(4))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return str(y)


def _speaker_role(year: int) -> str:
    if year <= 1990:
        return "Prime Minister"
    if year <= 2004:
        return "Senior Minister"
    return "Minister Mentor"


_SKIP_LINE = re.compile(r"^(\d+|page \d+( of \d+)?|actual speech|check against delivery|embargo.*|"
                        r"\d*\s*lky\s*[\\/].*|release no\.?.*|\d{1,2}\s*[\\/]\s*[a-z]{3,9}.*|=+|-+)$", re.I)
_SMALL = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "from", "into"}


def _upper_ratio(s: str) -> float:
    letters = [c for c in s if c.isalpha()]
    return sum(c.isupper() for c in letters) / len(letters) if letters else 0.0


def smart_title(s: str) -> str:
    """Title-case an ALL-CAPS heading without '29Th' / "John'S" artefacts."""
    words = s.lower().split()
    out = []
    for i, w in enumerate(words):
        if i > 0 and w in _SMALL:
            out.append(w)
        elif re.fullmatch(r"[a-z]\.([a-z]\.)+,?", w):  # initials / acronyms: n.t.u.c.
            out.append(w.upper())
        else:
            out.append(w[:1].upper() + w[1:])
    t = " ".join(out)
    t = re.sub(r"(\w)-(\w)", lambda m: f"{m.group(1)}-{m.group(2).upper()}", t)
    t = re.sub(r'"([a-z])', lambda m: '"' + m.group(1).upper(), t)        # "the Role -> "The Role
    t = re.sub(r"\bMr\.(\w)", lambda m: "Mr. " + m.group(1).upper(), t)  # Mr.lee -> Mr. Lee
    return t


def extract_nas_title(pdf_path: Path) -> str | None:
    """Title = the upper-case heading block at the top of the transcript (its own words)."""
    import pymupdf as fitz

    with fitz.open(str(pdf_path)) as doc:
        text = doc[0].get_text("text") if len(doc) else ""
    text = normalize_unicode(text).replace("�", "'")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not _SKIP_LINE.match(ln)]
    for i, ln in enumerate(lines[:20]):
        if _upper_ratio(ln) < 0.7 or (len(ln.split()) < 3 and not _TITLE_START.search(ln)):
            continue
        block = [ln]
        for nxt in lines[i + 1:i + 6]:
            if _upper_ratio(nxt) < 0.7:  # body text starts
                break
            block.append(nxt)
        title = re.sub(r"\s+", " ", " ".join(block)).strip(" .:-")
        title = re.split(r"\s+\(?EMBARGO", title, flags=re.I)[0]
        return smart_title(title[:240]) if title.isupper() or _upper_ratio(title) > 0.9 else title[:240]
    return None


def classify_nas(title: str) -> str:
    t = title.lower()
    if "proclamation" in t:
        return "other"
    if "interview" in t or "press conference" in t:
        return "interview"
    if "parliament" in t or "legislative assembly" in t or "moving the motion" in t:
        return "parliamentary"
    return "speech"


def fetch_nas(client: httpx.Client, ids: list[str], out_dir: Path, force: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for doc_id in ids:
        pdf = out_dir / f"{doc_id}.pdf"
        if pdf.exists() and not force:
            print(f"  = {doc_id} (cached)")
            continue
        url = NAS_PDF_URL.format(id=doc_id)
        r = client.get(url)
        if r.status_code != 200 or "pdf" not in r.headers.get("content-type", ""):
            print(f"  ! {doc_id}: HTTP {r.status_code} {r.headers.get('content-type')} - skipped")
            time.sleep(1)
            continue
        pdf.write_bytes(r.content)
        d = _date_from_id(doc_id)
        year = int(d[:4]) if d else None
        title = extract_nas_title(pdf) or f"Lee Kuan Yew transcript {doc_id}"
        meta = {
            "id": f"nas-{doc_id}",
            "title": title,
            "author": f"Lee Kuan Yew ({_speaker_role(year)})" if year else "Lee Kuan Yew",
            "date": d,
            "doc_type": classify_nas(title),
            "source_kind": "primary",
            "layer": "historical",
            "url": url,
            "publisher": "National Archives of Singapore",
            "license": NAS_LICENSE,
            "nas_document_number": doc_id,
            "note": "Transcript as archived by NAS; OCR/transcription errors may exist.",
        }
        (out_dir / f"{doc_id}.pdf.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
        print(f"  + {doc_id}: {title[:90]}")
        time.sleep(1.0)  # be polite


def fetch_wikipedia(client: httpx.Client, titles: list[str], out_dir: Path, force: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for title in titles:
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        path = out_dir / f"{slug}.txt"
        if path.exists() and not force:
            print(f"  = {title} (cached)")
            continue
        r = client.get(WIKI_API, params={
            "action": "query", "format": "json", "formatversion": 2, "prop": "extracts|revisions|info",
            "explaintext": 1, "exsectionformat": "wiki", "redirects": 1, "titles": title,
            "rvprop": "ids|timestamp", "inprop": "url"})
        r.raise_for_status()
        pages = r.json().get("query", {}).get("pages", [])
        if not pages or pages[0].get("missing") or not pages[0].get("extract"):
            print(f"  ! {title}: not found - skipped")
            continue
        p = pages[0]
        text = p["extract"]
        # drop reference-only tail sections
        text = re.split(r"\n==\s*(See also|References|Notes|Further reading|External links|Bibliography|"
                        r"Citations|Sources)\s*==", text)[0]
        path.write_text(text, encoding="utf-8")
        rev = (p.get("revisions") or [{}])[0]
        meta = {
            "id": f"wiki-{slug}",
            "title": f"{p['title']} (Wikipedia)",
            "author": "Wikipedia contributors",
            "date": (rev.get("timestamp") or "")[:10] or None,
            "doc_type": "encyclopedia",
            "source_kind": "secondary",
            # Encyclopedia articles describe the historical record but are written/revised today.
            "layer": "historical",
            "url": p.get("fullurl") or f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
            "publisher": "Wikipedia",
            "license": "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)",
            "revision_id": rev.get("revid"),
            "note": "Third-party encyclopedia summary; not Lee Kuan Yew's own words. 'date' is the revision date.",
        }
        # an encyclopedia revision date is not a publication year of the events; keep year out of it
        meta["year"] = None
        (out_dir / f"{slug}.txt.meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                                                       encoding="utf-8")
        print(f"  + {p['title']} ({len(text):,} chars, rev {rev.get('revid')})")
        time.sleep(0.5)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["nas", "wikipedia"])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    manifest = json.loads((s.sources_dir / "manifest.json").read_text(encoding="utf-8"))
    with httpx.Client(headers={"User-Agent": UA}, timeout=60, follow_redirects=True) as client:
        if args.only in (None, "nas"):
            print("National Archives of Singapore transcripts:")
            fetch_nas(client, manifest["nas_pdf"], s.raw_dir / "nas", args.force)
        if args.only in (None, "wikipedia"):
            print("Wikipedia (CC BY-SA 4.0):")
            fetch_wikipedia(client, manifest["wikipedia"], s.raw_dir / "wikipedia", args.force)


if __name__ == "__main__":
    main()
