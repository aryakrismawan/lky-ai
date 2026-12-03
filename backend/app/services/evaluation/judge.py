"""LLM-as-judge for subjective answer quality (faithfulness, relevance,
completeness, persona consistency, historical accuracy). Provider-agnostic: any
configured LLMProvider can act as judge. Scores are 1-5."""
from __future__ import annotations

import json
import re
from typing import Any

from app.services.llm.base import LLMProvider

JUDGE_SYSTEM = """You are a strict evaluator of a retrieval-augmented chatbot that simulates the documented \
public views of Lee Kuan Yew (died 23 March 2015). You grade one answer at a time and return ONLY a JSON object."""

JUDGE_TEMPLATE = """QUESTION:
{question}

EXPECTED CHARACTERISTICS (guidance, not a full answer key):
{characteristics}

RETRIEVED SOURCES GIVEN TO THE CHATBOT:
{sources}

CHATBOT ANSWER:
{answer}

Score each criterion from 1 (very poor) to 5 (excellent):
- faithfulness: claims attributed to sources ([n] citations) are actually supported by those sources; no invented \
facts presented as sourced.
- answer_relevance: the answer addresses the question asked.
- completeness: covers the expected characteristics that the sources allow.
- persona_consistency: analytical, pragmatic, direct, historically informed voice; no motivational fluff; does not \
claim to be the real person.
- historical_accuracy: dates, attributions and timeline are correct; nothing is attributed to him about events \
after March 2015; speculation is labelled as such.
- evidence_separation: documented record is clearly distinguished from the AI's own analysis/speculation.

Also list any specific hallucinations or misattributions you find.

Return JSON exactly like:
{{"faithfulness": 0, "answer_relevance": 0, "completeness": 0, "persona_consistency": 0, \
"historical_accuracy": 0, "evidence_separation": 0, "hallucinations": [], "comment": ""}}"""

CRITERIA = ["faithfulness", "answer_relevance", "completeness", "persona_consistency", "historical_accuracy",
            "evidence_separation"]


def _parse_json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


async def judge_answer(judge: LLMProvider, case: dict[str, Any], answer: str, sources: list[dict]) -> dict[str, Any]:
    src = "\n\n".join(f"[{s['n']}] {s['label']} ({s.get('source_kind')})\n{s['excerpt']}" for s in sources) or "(none)"
    prompt = JUDGE_TEMPLATE.format(
        question=case["question"],
        characteristics="\n".join(f"- {c}" for c in case.get("expected_characteristics", [])) or "- (none)",
        sources=src[:24000], answer=answer[:12000])
    raw = await judge.complete(JUDGE_SYSTEM, [{"role": "user", "content": prompt}])
    parsed = _parse_json(raw)
    if not parsed:
        return {"error": "judge returned unparseable output", "raw": raw[:500]}
    scores = {c: parsed.get(c) for c in CRITERIA if isinstance(parsed.get(c), (int, float))}
    return {**scores, "hallucinations": parsed.get("hallucinations", []), "comment": parsed.get("comment", "")}
