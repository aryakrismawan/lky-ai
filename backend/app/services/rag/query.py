"""Query processing: conversation-mode classification and retrieval-query
construction for multi-turn conversations (no LLM call needed)."""
from __future__ import annotations

import re
from dataclasses import dataclass

_HYPOTHETICAL = re.compile(
    r"\b(if (lee|lky|he|you) (were|was|had|could)|what would (lee|lky|he|you)|would (lee|lky|he) have|"
    r"imagine|suppose|hypothetical(ly)?|were (he|lee|lky) (alive|leading|in charge|running)|"
    r"(lee|lky|he) (be )?leading|in (his|lee'?s) shoes|alive today)\b", re.I)
_CRITICAL = re.compile(
    r"\b(justif|criticis|criticiz|critic|mistake|wrong|authoritarian|dictator|fair to|was (he|lee|lky) right|"
    r"legacy|evaluate|assessment of|controvers|human rights|detention|detain|without trial|press freedom|"
    r"opposition|repress|defamation|lawsuit|failures?|downside|trade-?offs?|nanny state|elitis)", re.I)
_ADVICE = re.compile(
    r"\b(i am|i'm|i’m|should i|how (can|do|should) i|my (career|life|job|business|studies|future|son|daughter|"
    r"children|kids|team|company)|advice|advise|years old|as a (student|young|manager|founder|leader)|"
    r"young people|become successful|succeed in life|self[- ]improvement|discipline myself)\b", re.I)
_CONTEMPORARY = re.compile(
    r"\b(20(1[6-9]|[2-9]\d)|today|currently|nowadays|right now|these days|modern|present[- ]day|"
    r"artificial intelligence|\bai\b|chatgpt|social media|covid|pandemic|trump|biden|xi jinping|ukraine|"
    r"gaza|brexit|crypto|bitcoin|tiktok|climate change|lawrence wong|current)\b", re.I)
_GEOPOLITICAL = re.compile(
    r"\b(china|chinese government|beijing|united states|america|american|\bus\b|u\.s\.|washington|asean|"
    r"southeast asia|asia[- ]pacific|geopolit|superpower|great power|foreign policy|indonesia|malaysia|japan|"
    r"india|russia|soviet|taiwan|south china sea|cold war|security|alliance|military|war|diplomac|vietnam|"
    r"korea|europe|balance of power|globali[sz]ation|trade war)\b", re.I)
_HISTORICAL = re.compile(
    r"\b(history|historical|independence|separation|merger|1[89]\d\d|200\d|201[0-5]|colonial|british|"
    r"japanese occupation|how did|what happened|when did|early years|founding|after independence|"
    r"post-?independence|riots|konfrontasi|confrontation|singapore'?s (development|success|growth))\b", re.I)

_FOLLOWUP_START = re.compile(r"^(and|but|so|also|then|what about|what of|elaborate|tell me more|more|really|"
                             r"is that|was that|why not|how so)\b", re.I)
_ANAPHORA = re.compile(r"\b(he|his|him|it|its|that|this|those|these|they|them|their|there|then)\b", re.I)


@dataclass
class QueryAnalysis:
    mode: str
    contemporary: bool
    retrieval_query: str


def classify_mode(question: str) -> tuple[str, bool]:
    q = question.strip()
    contemporary = bool(_CONTEMPORARY.search(q))
    if _HYPOTHETICAL.search(q):
        mode = "hypothetical"
    elif _CRITICAL.search(q):
        mode = "critical"
    elif _ADVICE.search(q):
        mode = "advice"
    elif contemporary and not _HISTORICAL.search(q):
        mode = "contemporary"
    elif _GEOPOLITICAL.search(q):
        mode = "geopolitical"
    elif _HISTORICAL.search(q):
        mode = "historical"
    else:
        mode = "general"
    return mode, contemporary


def build_retrieval_query(question: str, history: list[dict]) -> str:
    """For short / anaphoric follow-ups, fold in the previous user question so
    retrieval has the topic ("Why did he do that?" -> previous question + this)."""
    q = question.strip()
    prev_user = [m["content"] for m in history if m.get("role") == "user"]
    n = len(q.split())
    is_followup = n <= 6 or _FOLLOWUP_START.search(q) or (n <= 20 and _ANAPHORA.search(q))
    if prev_user and is_followup:
        return f"{prev_user[-1][:400]} {q}"
    return q


def analyze(question: str, history: list[dict]) -> QueryAnalysis:
    mode, contemporary = classify_mode(question)
    return QueryAnalysis(mode=mode, contemporary=contemporary,
                         retrieval_query=build_retrieval_query(question, history))
