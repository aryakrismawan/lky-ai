from pathlib import Path

import pytest

from app.services.ingestion.chunking import approx_tokens, chunk_segments
from app.services.ingestion.cleaning import clean_text
from app.services.ingestion.loaders import Segment, UnsupportedFormat, load_document, split_wiki_sections
from app.services.ingestion.pipeline import normalize_metadata


def test_clean_removes_nas_noise_and_dehyphenates():
    raw = ("1\nlky/1964/lky0408.doc\nRelease No.: 21\\OCT 02-1\\90\\10\\15\n"
           "The economy needs develop-\nment of industry and the people\nmust work hard.\n- 2 -\n")
    out = clean_text(raw)
    assert "lky0408" not in out and "Release" not in out and "- 2 -" not in out
    assert "development of industry and the people must work hard." in out


def test_clean_rejoins_paragraph_split_mid_sentence():
    raw = "We would like, within the limits\n\nof our position, to settle the matter."
    assert clean_text(raw) == "We would like, within the limits of our position, to settle the matter."


def test_clean_normalizes_quotes():
    assert clean_text("“Hello” ‘x’") == "\"Hello\" 'x'"


def test_split_wiki_sections():
    segs = split_wiki_sections("Lead text.\n== History ==\nBody one.\n=== Sub ===\nBody two.")
    assert [s.section for s in segs] == ["Introduction", "History", "Sub"]


def test_chunking_respects_size_overlap_and_sections():
    para = " ".join(f"Sentence number {i} talks about ports and trade." for i in range(200))
    segs = [Segment(text=para, page=1, section="A"), Segment(text="Short closing section text " * 10, section="B")]
    chunks = chunk_segments(segs, chunk_size=200, overlap=40)
    assert len(chunks) > 3
    assert all(c.n_tokens <= 260 for c in chunks)
    assert {c.section for c in chunks} == {"A", "B"}
    # consecutive chunks in the same section share overlapping text
    a = [c for c in chunks if c.section == "A"]
    last_sentence = a[0].text.split("\n\n")[-1]
    assert last_sentence in a[1].text
    assert all(c.page_start == 1 for c in a)


def test_chunking_rejects_bad_overlap():
    with pytest.raises(ValueError):
        chunk_segments([Segment(text="x")], chunk_size=100, overlap=100)


def test_short_sections_are_merged_not_dropped():
    segs = [Segment(text="Long section text about ports. " * 30, section="A"),
            Segment(text="Tiny tail section.", section="B")]
    chunks = chunk_segments(segs, chunk_size=600, overlap=100)
    assert "Tiny tail section." in chunks[-1].text


def test_approx_tokens():
    assert approx_tokens("one two three") == 4


def test_loaders_txt_html_docx_pdf(tmp_path: Path):
    (tmp_path / "a.txt").write_text("== S ==\nhello world", encoding="utf-8")
    assert load_document(tmp_path / "a.txt")[0].section == "S"

    (tmp_path / "b.html").write_text("<html><body><script>x()</script><h2>Head</h2><p>Para one.</p></body></html>")
    segs = load_document(tmp_path / "b.html")
    assert segs[0].section == "Head" and "Para one." in segs[0].text and "x()" not in segs[0].text

    import docx
    d = docx.Document()
    d.add_heading("Heading One", level=1)
    d.add_paragraph("Docx body text.")
    d.save(str(tmp_path / "c.docx"))
    segs = load_document(tmp_path / "c.docx")
    assert segs[0].section == "Heading One" and "Docx body text." in segs[0].text

    import pymupdf
    pdf = pymupdf.open()
    for i in range(2):
        pdf.new_page().insert_text((72, 72), f"Page {i + 1} content about harbours.")
    pdf.save(str(tmp_path / "d.pdf"))
    segs = load_document(tmp_path / "d.pdf")
    assert [s.page for s in segs] == [1, 2]

    (tmp_path / "e.exe").write_bytes(b"MZ")
    with pytest.raises(UnsupportedFormat):
        load_document(tmp_path / "e.exe")


def test_metadata_defaults_are_conservative(tmp_path: Path):
    m = normalize_metadata({}, tmp_path / "Some_File.pdf")
    assert m["source_kind"] == "secondary"  # never assume his own words
    assert m["doc_type"] == "other" and m["id"] == "some-file"
    m2 = normalize_metadata({"date": "2019-01-01"}, tmp_path / "x.txt")
    assert m2["layer"] == "contemporary" and m2["year"] == 2019
    m3 = normalize_metadata({"date": "2024-01-01", "year": None}, tmp_path / "x.txt")
    assert m3["year"] is None


def test_ingested_fixture_corpus(services):
    st = services.db.stats()
    assert st["documents"] >= 3 and st["chunks"] >= 3
    assert services.store.count() == st["chunks"]
    # re-ingesting unchanged files is skipped
    res = services.ingestion.ingest_directory(services.settings.raw_dir / "fixtures")
    assert all(r.skipped and r.reason == "unchanged" for r in res)
