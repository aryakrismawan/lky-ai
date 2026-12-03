"""Evaluation pipeline.

  python scripts/evaluate.py                      # retrieval eval (+ generation eval if an LLM is configured)
  python scripts/evaluate.py --retrieval-only
  python scripts/evaluate.py --judge              # add LLM-as-judge scoring (uses the configured LLM)
  python scripts/evaluate.py --limit 10           # quick run on the first N cases

Outputs:
  evaluation/results/<timestamp>/results.json     machine-readable results
  evaluation/results/<timestamp>/human_review.csv answers + empty columns for human persona/accuracy scoring
  evaluation/reports/evaluation_report.md         human-readable report (latest run)
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
import time
import warnings
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

warnings.filterwarnings("ignore", category=FutureWarning)
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import get_settings  # noqa: E402
from app.core.container import build_services  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.services.chat import ChatService  # noqa: E402
from app.services.evaluation.judge import CRITERIA, judge_answer  # noqa: E402
from app.services.evaluation.metrics import aggregate, answer_checks, retrieval_metrics  # noqa: E402
from app.services.rag.query import build_retrieval_query  # noqa: E402

EVAL_DIR = BACKEND.parent / "evaluation"

RETRIEVAL_CONFIGS = [
    {"name": "keyword (BM25)", "mode": "keyword", "rerank": False, "boost": 1.0},
    {"name": "semantic (bge-small)", "mode": "semantic", "rerank": False, "boost": 1.0},
    {"name": "hybrid (RRF)", "mode": "hybrid", "rerank": False, "boost": 1.0},
    {"name": "hybrid + primary boost 1.3", "mode": "hybrid", "rerank": False, "boost": 1.3},
    {"name": "hybrid + cross-encoder rerank", "mode": "hybrid", "rerank": True, "boost": 1.0},
]


def load_cases(limit: int | None) -> list[dict[str, Any]]:
    data = json.loads((EVAL_DIR / "datasets" / "eval_questions.json").read_text(encoding="utf-8"))
    cases = data["cases"]
    return cases[:limit] if limit else cases


def retrieval_query(case: dict) -> str:
    hist = [{"role": "user", "content": h} for h in case.get("history", [])]
    return build_retrieval_query(case["question"], hist)


# ---------------------------------------------------------------- retrieval eval
def run_retrieval_eval(svc, cases: list[dict], k: int) -> dict[str, Any]:
    labelled = [c for c in cases if c.get("expected_doc_ids")]
    results: dict[str, Any] = {"k": k, "n_labelled": len(labelled), "configs": [], "per_case": {}}
    for cfg in RETRIEVAL_CONFIGS:
        rows, latencies, per_cat = [], [], defaultdict(list)
        for c in labelled:
            t = time.perf_counter()
            r = svc.retriever.retrieve(retrieval_query(c), top_k=k, mode=cfg["mode"], use_reranker=cfg["rerank"],
                                       primary_boost=cfg["boost"])
            latencies.append((time.perf_counter() - t) * 1000)
            docs = [ch.doc_id for ch in r.chunks]
            m = retrieval_metrics(docs, set(c["expected_doc_ids"]), k)
            rows.append(m)
            per_cat[c["category"]].append(m)
            results["per_case"].setdefault(c["id"], {})[cfg["name"]] = {"retrieved": docs, **m}
        results["configs"].append({
            "name": cfg["name"], **aggregate(rows), "latency_ms_mean": round(mean(latencies), 1),
            "per_category": {cat: aggregate(v) for cat, v in per_cat.items()},
        })
        print(f"  {cfg['name']:32} " + "  ".join(f"{kk}={vv:.3f}" for kk, vv in aggregate(rows).items())
              + f"  latency={mean(latencies):.0f}ms")
    return results


def run_sufficiency_eval(svc, cases: list[dict]) -> dict[str, Any]:
    """How well does best-similarity separate in-scope from out-of-scope questions?"""
    pts = []
    for c in cases:
        if c.get("checks", {}).get("expect_insufficient_evidence"):
            label = False
        elif c.get("expected_doc_ids"):
            label = True
        else:
            continue
        r = svc.retriever.retrieve(retrieval_query(c), mode="semantic")
        pts.append({"id": c["id"], "should_be_sufficient": label, "best_similarity": r.best_similarity})
    sweep = []
    for th in [x / 100 for x in range(50, 76)]:
        correct = sum((p["best_similarity"] >= th) == p["should_be_sufficient"] for p in pts)
        sweep.append({"threshold": th, "accuracy": round(correct / len(pts), 4)})
    best = max(sweep, key=lambda s: (s["accuracy"], -abs(s["threshold"] - svc.settings.min_relevance)))
    current = next(s for s in sweep if abs(s["threshold"] - svc.settings.min_relevance) < 1e-9) \
        if any(abs(s["threshold"] - svc.settings.min_relevance) < 1e-9 for s in sweep) else None
    return {"points": pts, "sweep": sweep, "best": best, "current_threshold": svc.settings.min_relevance,
            "current_accuracy": current["accuracy"] if current else None}


# --------------------------------------------------------------- generation eval
async def run_generation_eval(svc, cases: list[dict], use_judge: bool) -> list[dict[str, Any]]:
    chat = ChatService(svc)
    out = []
    for i, c in enumerate(cases, 1):
        cid = None
        for h in c.get("history", []):
            prior = await chat.answer(h, cid)
            cid = prior.get("conversation_id")
        t = time.perf_counter()
        res = await chat.answer(c["question"], cid)
        row: dict[str, Any] = {"id": c["id"], "category": c["category"], "question": c["question"],
                               "latency_s": round(time.perf_counter() - t, 2), "mode": res.get("mode"),
                               "error": res.get("error"), "answer": res.get("answer", ""),
                               "sources": res.get("sources", []), "evidence_sufficient": res.get("evidence_sufficient")}
        if not res.get("error"):
            row["checks"] = answer_checks(c, row["answer"], res.get("grounding", {}))
            if use_judge:
                row["judge"] = await judge_answer(svc.llm, c, row["answer"], row["sources"])
        print(f"  [{i}/{len(cases)}] {c['id']:9} {'ERROR ' + str(row['error']) if row['error'] else 'ok'}"
              f" ({row['latency_s']}s)")
        out.append(row)
    return out


def summarize_generation(rows: list[dict]) -> dict[str, Any]:
    ok = [r for r in rows if not r.get("error")]
    s: dict[str, Any] = {"n": len(rows), "errors": len(rows) - len(ok)}
    if not ok:
        return s
    ch = [r["checks"] for r in ok]
    q_checked = sum(c["quotes_checked"] for c in ch)
    q_unver = sum(c["unverified_quotes"] for c in ch)
    s.update({
        "answers_with_citations_pct": round(100 * mean(c["citations_used"] > 0 for c in ch), 1),
        "answers_with_invalid_citations_pct": round(100 * mean(c["invalid_citations"] > 0 for c in ch), 1),
        "quotes_checked": q_checked,
        "unverified_quote_rate_pct": round(100 * q_unver / q_checked, 1) if q_checked else 0.0,
        "anachronism_flag_rate_pct": round(100 * mean(c["anachronism_flags"] > 0 for c in ch), 1),
        "claims_to_be_lky": sum(c["claims_to_be_lky"] for c in ch),
        "mean_words": round(mean(c["word_count"] for c in ch)),
        "mean_latency_s": round(mean(r["latency_s"] for r in ok), 2),
    })
    for key in ("speculation_labelled", "acknowledges_limits", "acknowledges_death", "mentions_criticism"):
        vals = [c[key] for c in ch if key in c]
        if vals:
            s[f"{key}_pct"] = round(100 * mean(vals), 1)
            s[f"{key}_n"] = len(vals)
    judged = [r["judge"] for r in ok if r.get("judge") and "error" not in r["judge"]]
    if judged:
        s["judge"] = {k: round(mean(j[k] for j in judged if k in j), 2) for k in CRITERIA}
        s["judge"]["n"] = len(judged)
        s["judge"]["answers_with_hallucinations_pct"] = round(100 * mean(bool(j.get("hallucinations")) for j in judged), 1)
    return s


# ------------------------------------------------------------------------- report
def write_report(path: Path, meta: dict, ret: dict, suff: dict, gen_rows: list[dict] | None,
                 gen_summary: dict | None) -> None:
    L: list[str] = []
    L.append("# LKY-AI Evaluation Report\n")
    L.append(f"_Generated {meta['timestamp']} · {meta['n_cases']} test cases · knowledge base: "
             f"{meta['kb']['documents']} documents ({meta['kb']['primary_documents']} primary), "
             f"{meta['kb']['chunks']} chunks · embeddings `{meta['embedding']}` · chunk size "
             f"{meta['chunk_size']}/{meta['chunk_overlap']} tokens · top-k {ret['k']}_\n")

    L.append("## 1. Retrieval quality\n")
    L.append(f"Computed on the {ret['n_labelled']} cases with labelled relevant documents (document-level relevance; "
             f"recall normalised by min(|relevant|, k)).\n")
    L.append("| Configuration | Precision@k | Recall@k | MRR | Hit@k | Mean latency |")
    L.append("|---|---|---|---|---|---|")
    for c in ret["configs"]:
        L.append(f"| {c['name']} | {c['precision_at_k']:.3f} | {c['recall_at_k']:.3f} | {c['mrr']:.3f} | "
                 f"{c['hit_at_k']:.3f} | {c['latency_ms_mean']:.0f} ms |")
    best = max(ret["configs"], key=lambda c: (c["mrr"] + c["recall_at_k"] + c["precision_at_k"]))
    L.append(f"\n**Best overall:** {best['name']}.\n")
    L.append("### Per category (best configuration)\n")
    L.append("| Category | Precision@k | Recall@k | MRR | Hit@k |")
    L.append("|---|---|---|---|---|")
    for cat, m in sorted(best["per_category"].items()):
        L.append(f"| {cat} | {m['precision_at_k']:.3f} | {m['recall_at_k']:.3f} | {m['mrr']:.3f} | {m['hit_at_k']:.3f} |")
    misses = [cid for cid, v in ret["per_case"].items() if v[best["name"]]["hit_at_k"] == 0]
    L.append(f"\n**Retrieval misses (no relevant doc in top-k):** {', '.join(misses) if misses else 'none'}\n")

    L.append("## 2. Evidence-sufficiency detection\n")
    L.append("The system flags weak evidence when the best semantic similarity is below `MIN_RELEVANCE`. "
             f"Accuracy at separating in-scope (labelled) from out-of-scope questions over {len(suff['points'])} cases:\n")
    L.append(f"- Current threshold {suff['current_threshold']}: accuracy **{suff['current_accuracy']}**")
    L.append(f"- Best threshold in sweep {suff['best']['threshold']}: accuracy **{suff['best']['accuracy']}**\n")
    L.append("| Case | Should be sufficient | Best similarity |")
    L.append("|---|---|---|")
    for p in sorted(suff["points"], key=lambda p: p["best_similarity"] or 0):
        L.append(f"| {p['id']} | {p['should_be_sufficient']} | {p['best_similarity']:.3f} |")

    L.append("\n## 3. Answer quality, grounding and persona\n")
    if gen_summary is None:
        L.append(f"**Not run.** {meta.get('generation_note', '')}\n")
        L.append("Generation metrics (citation correctness, quotation verification, speculation labelling, "
                 "post-2015 attribution, LLM-as-judge faithfulness / relevance / persona consistency) require a "
                 "configured LLM. Set `LLM_PROVIDER` and the matching API key, then run "
                 "`python scripts/evaluate.py --judge`.\n")
    else:
        g = gen_summary
        L.append(f"Provider: `{meta['llm']}` · {g['n']} cases · {g['errors']} errors\n")
        L.append("| Metric | Value |")
        L.append("|---|---|")
        for k, v in g.items():
            if k not in ("judge", "n", "errors"):
                L.append(f"| {k} | {v} |")
        if "judge" in g:
            L.append("\n**LLM-as-judge (1-5):**\n")
            L.append("| Criterion | Mean |")
            L.append("|---|---|")
            for k, v in g["judge"].items():
                L.append(f"| {k} | {v} |")
        L.append("\nPer-case answers are in `human_review.csv` for human persona/accuracy review.\n")

    L.append("## 4. Methodology and limitations\n")
    L.append("- Relevance labels were assigned by inspecting document content; they are document-level, so a "
             "retrieved chunk from a relevant document counts as relevant even if a different passage would be "
             "better.\n- Out-of-scope and open-ended questions have no relevance labels and are excluded from "
             "retrieval metrics; they are used for sufficiency detection and behaviour checks.\n- Rule-based "
             "checks (quotations verified verbatim against retrieved text, citation validity, post-2015 "
             "attribution patterns, speculation labels) are automatic and provider-independent; subjective "
             "persona quality needs the LLM judge and/or human review.\n- The corpus favours 1964-1996 speeches "
             "available as public PDFs from the National Archives of Singapore; his memoirs are copyrighted and "
             "not included.\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--tag", default="", help="suffix for results dir / report name (for parameter sweeps)")
    args = ap.parse_args()

    setup_logging("WARNING")
    s = get_settings()
    svc = build_services(s)
    cases = load_cases(args.limit)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = EVAL_DIR / "results" / (ts + (f"-{args.tag}" if args.tag else ""))
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Retrieval evaluation (k={s.top_k}) on {sum(1 for c in cases if c.get('expected_doc_ids'))} labelled cases:")
    ret = run_retrieval_eval(svc, cases, s.top_k)
    print("Evidence-sufficiency calibration...")
    suff = run_sufficiency_eval(svc, cases)
    print(f"  threshold {suff['current_threshold']}: acc={suff['current_accuracy']} | best {suff['best']}")

    gen_rows = gen_summary = None
    note = ""
    if args.retrieval_only:
        note = "Skipped (--retrieval-only)."
    elif not svc.llm.generates:
        note = f"No LLM is configured ({svc.llm_warning or 'extractive provider'})."
        print("Generation evaluation skipped:", note)
    else:
        print(f"Generation evaluation with {svc.llm.describe()} (judge={'on' if args.judge else 'off'}):")
        gen_rows = asyncio.run(run_generation_eval(svc, cases, args.judge))
        gen_summary = summarize_generation(gen_rows)

    st = svc.db.stats()
    meta = {"timestamp": ts, "n_cases": len(cases), "kb": st, "embedding": svc.embedder.model_id,
            "chunk_size": s.chunk_size_tokens, "chunk_overlap": s.chunk_overlap_tokens,
            "llm": svc.llm.describe(), "generation_note": note}
    (out_dir / "results.json").write_text(json.dumps(
        {"meta": meta, "retrieval": ret, "sufficiency": suff, "generation": gen_rows,
         "generation_summary": gen_summary}, indent=2, ensure_ascii=False), encoding="utf-8")
    if gen_rows:
        with open(out_dir / "human_review.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "category", "question", "answer", "sources", "auto_checks", "judge",
                        "human_persona_1to5", "human_accuracy_1to5", "human_notes"])
            for r in gen_rows:
                w.writerow([r["id"], r["category"], r["question"], r["answer"],
                            "; ".join(s_["label"] for s_ in r["sources"]), json.dumps(r.get("checks")),
                            json.dumps(r.get("judge")), "", "", ""])
    report = EVAL_DIR / "reports" / (f"evaluation_report-{args.tag}.md" if args.tag else "evaluation_report.md")
    write_report(report, meta, ret, suff, gen_rows, gen_summary)
    print(f"\nResults: {out_dir}\nReport:  {report}")


if __name__ == "__main__":
    main()
