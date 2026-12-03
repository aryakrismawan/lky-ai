from types import SimpleNamespace

from app.prompts.persona import SYSTEM_PROMPT, build_user_turn
from app.services.rag.grounding import validate_answer
from app.services.rag.query import build_retrieval_query, classify_mode


# ------------------------------------------------------------------ query analysis
def test_mode_classification_matches_spec_examples():
    assert classify_mode("What were the biggest challenges Singapore faced after independence?")[0] == "historical"
    assert classify_mode("I'm 25 years old. What should I focus on if I want to become successful?")[0] == "advice"
    assert classify_mode("How should Southeast Asia respond to competition between China and the United States?")[0] \
        == "geopolitical"
    assert classify_mode("If Lee Kuan Yew were leading Indonesia today, what would he prioritize?")[0] == "hypothetical"
    assert classify_mode("Was Lee Kuan Yew's approach to democracy justified?")[0] == "critical"
    mode, contemporary = classify_mode("What do you think about artificial intelligence in 2024?")
    assert contemporary and mode == "contemporary"


def test_followup_query_folds_in_previous_question():
    hist = [{"role": "user", "content": "Why did Singapore leave Malaysia in 1965?"},
            {"role": "assistant", "content": "..."}]
    assert build_retrieval_query("Why did he agree to that?", hist).startswith("Why did Singapore leave")
    long_q = "Explain the development of the Central Provident Fund and how housing policy shaped home ownership rates"
    assert build_retrieval_query(long_q, hist) == long_q
    assert build_retrieval_query("Why?", []) == "Why?"


# ---------------------------------------------------------------------- retrieval
def test_keyword_and_hybrid_retrieval_find_relevant_doc(services):
    for mode in ("keyword", "hybrid", "semantic"):
        r = services.retriever.retrieve("container shipping harbour dredging", top_k=3, mode=mode)
        assert r.chunks, mode
        assert r.chunks[0].doc_id == "fx-harbour", mode


def test_metadata_filters(services):
    r = services.retriever.retrieve("bilingual education examinations", top_k=5,
                                    filters={"source_kind": ["primary"]}, mode="hybrid")
    assert all(c.source_kind == "primary" for c in r.chunks)
    r = services.retriever.retrieve("orchid", top_k=5, filters={"year_from": 2000}, mode="keyword")
    assert [c.doc_id for c in r.chunks] == ["fx-orchids"]
    r = services.retriever.retrieve("orchid", top_k=5, filters={"year_to": 1990}, mode="keyword")
    assert "fx-orchids" not in [c.doc_id for c in r.chunks]


def test_citation_label_includes_title_date_section(services):
    r = services.retriever.retrieve("dredging channel", top_k=1, mode="keyword")
    label = r.chunks[0].citation_label()
    assert "Harbour Logistics" in label and "1970-05-01" in label


# ---------------------------------------------------------------------- grounding
def _src(text):
    return SimpleNamespace(text=text)


def test_invalid_citations_removed():
    final, rep = validate_answer("Ports matter [1]. Also [7].", [_src("ports matter")])
    assert rep["citations_used"] == [1] and rep["invalid_citations_removed"] == [7]
    assert "[7]" not in final and "[1]" in final


def test_quote_verification():
    src = [_src("A nation must be disciplined and its people well educated to survive.")]
    _, ok = validate_answer('He said "its people well educated to survive" [1].', src)
    assert ok["quotes_checked"] == 1 and ok["quotes_verified"] == 1
    _, bad = validate_answer('He said "freedom is the highest value of all men" [1].', src)
    assert bad["unverified_quotes"] == ["freedom is the highest value of all men"]
    _, ell = validate_answer('"A nation must be disciplined ... to survive" [1]', src)
    assert ell["unverified_quotes"] == []


def test_anachronism_flag():
    _, rep = validate_answer("In 2020 Lee argued that remote work was essential.", [_src("x")])
    assert rep["anachronism_flags"]
    _, rep2 = validate_answer("Lee died in 2015; he would likely have argued for caution in 2020.", [_src("x")])
    assert not rep2["anachronism_flags"]


def test_uncited_flag_only_for_generated():
    _, rep = validate_answer("No citations here.", [_src("x")], generated=True)
    assert rep["uncited"]
    _, rep = validate_answer("No citations here.", [_src("x")], generated=False)
    assert not rep["uncited"]


# ------------------------------------------------------------------------ persona
def test_system_prompt_core_rules():
    for must in ("not Lee Kuan Yew", "23 March 2015", "Never fabricate quotations", "PRIMARY", "Speculation"):
        assert must in SYSTEM_PROMPT


def test_user_turn_contains_numbered_sources_and_guidance(services):
    r = services.retriever.retrieve("harbour", top_k=2, mode="keyword")
    turn = build_user_turn("Q?", r.chunks, "hypothetical", contemporary=True, sufficient=False)
    assert "[1]" in turn and "PRIMARY" in turn
    assert "speculation" in turn.lower() and "EVIDENCE WARNING" in turn and "after his death" in turn
    assert turn.rstrip().endswith("Q?")
