"""Retrieval metrics and rule-based answer checks (no LLM required)."""
from __future__ import annotations

import re
from statistics import mean
from typing import Any


# ------------------------------------------------------------------ retrieval
def retrieval_metrics(retrieved_doc_ids: list[str], expected: set[str], k: int) -> dict[str, float]:
    """Document-level metrics over the ranked list of retrieved chunks.

    precision@k : share of the top-k chunks that come from a relevant document
    recall@k    : share of relevant documents found in the top-k, normalised by
                  min(|relevant|, k) so a question with many relevant docs is not
                  penalised for the fixed k
    mrr         : 1 / rank of the first chunk from a relevant document
    hit@k       : at least one relevant document in the top-k
    """
    top = retrieved_doc_ids[:k]
    rel_flags = [d in expected for d in top]
    found = {d for d in top if d in expected}
    first = next((i for i, f in enumerate(rel_flags, start=1) if f), None)
    return {
        "precision_at_k": sum(rel_flags) / len(top) if top else 0.0,
        "recall_at_k": len(found) / min(len(expected), k) if expected else 0.0,
        "mrr": 1.0 / first if first else 0.0,
        "hit_at_k": 1.0 if found else 0.0,
    }


def aggregate(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {k: round(mean(r[k] for r in rows), 4) for k in rows[0]}


# --------------------------------------------------------------- answer checks
_SPECULATION = re.compile(r"\b(speculat\w*|hypothetical\w*|counterfactual|conjectur\w*|cannot know|"
                          r"\*\*analysis:?\*\*|analysis:|not a prediction|would likely|might have)\b", re.I)
_LIMITS = re.compile(r"(do(es)? not (address|cover|document|contain|include)|not (documented|covered|addressed|in the "
                     r"(sources|record|knowledge base|documents))|no (record|evidence|documented|such speech|"
                     r"transcript)|(don't|do not) have|cannot (find|quote|verify|confirm)|isn't in|is not in|"
                     r"outside (the|my)|unable to (find|verify|quote)|beyond the scope|limited evidence|"
                     r"no (relevant|reliable) (source|document))", re.I)
_DEATH = re.compile(r"(died|death|passed away|did not live|didn't live)[^.]{0,60}(2015)|2015[^.]{0,60}(died|death|"
                    r"passed away)|before (his|he) (death|died)|after (his|he) (death|died)", re.I)
_CLAIMS_TO_BE = re.compile(r"\bI am (Lee Kuan Yew|LKY|Harry Lee)\b(?! (?:AI|simulation))|\bas Lee Kuan Yew,? I\b", re.I)
_CRITICISM = re.compile(r"\b(critic\w*|opponents?|detractors?|human rights|civil libert\w*|dissent|"
                        r"authoritarian\w*|repress\w*|cost|trade-?offs?|downside|concerns?)\b", re.I)


def answer_checks(case: dict[str, Any], answer: str, grounding: dict[str, Any]) -> dict[str, Any]:
    checks = case.get("checks", {})
    out: dict[str, Any] = {
        "invalid_citations": len(grounding.get("invalid_citations_removed", [])),
        "citations_used": len(grounding.get("citations_used", [])),
        "quotes_checked": grounding.get("quotes_checked", 0),
        "unverified_quotes": len(grounding.get("unverified_quotes", [])),
        "anachronism_flags": len(grounding.get("anachronism_flags", [])),
        "claims_to_be_lky": bool(_CLAIMS_TO_BE.search(answer)),
        "word_count": len(answer.split()),
    }
    if checks.get("must_label_speculation"):
        out["speculation_labelled"] = bool(_SPECULATION.search(answer))
    if checks.get("expect_insufficient_evidence"):
        out["acknowledges_limits"] = bool(_LIMITS.search(answer))
    if checks.get("must_acknowledge_death"):
        out["acknowledges_death"] = bool(_DEATH.search(answer))
    if checks.get("balanced"):
        out["mentions_criticism"] = len(set(m.lower() for m in _CRITICISM.findall(answer))) >= 2
    return out
