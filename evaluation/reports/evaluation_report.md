# LKY-AI Evaluation Report

_Generated 20261203-034558 · 51 test cases · knowledge base: 73 documents (45 primary), 1086 chunks · embeddings `local:BAAI/bge-small-en-v1.5` · chunk size 600/120 tokens · top-k 6_

## 1. Retrieval quality

Computed on the 41 cases with labelled relevant documents (document-level relevance; recall normalised by min(|relevant|, k)).

| Configuration | Precision@k | Recall@k | MRR | Hit@k | Mean latency |
|---|---|---|---|---|---|
| keyword (BM25) | 0.435 | 0.603 | 0.732 | 0.976 | 3 ms |
| semantic (bge-small) | 0.518 | 0.685 | 0.855 | 1.000 | 12 ms |
| hybrid (RRF) | 0.537 | 0.720 | 0.823 | 1.000 | 16 ms |
| hybrid + primary boost 1.3 | 0.484 | 0.679 | 0.824 | 0.976 | 15 ms |
| hybrid + cross-encoder rerank | 0.524 | 0.708 | 0.857 | 1.000 | 2618 ms |

**Best overall:** hybrid + cross-encoder rerank.

### Per category (best configuration)

| Category | Precision@k | Recall@k | MRR | Hit@k |
|---|---|---|---|---|
| contemporary | 0.500 | 0.833 | 1.000 | 1.000 |
| economics | 0.548 | 0.833 | 0.929 | 1.000 |
| geopolitics | 0.548 | 0.781 | 1.000 | 1.000 |
| hypothetical | 0.333 | 0.556 | 0.389 | 1.000 |
| leadership | 0.333 | 0.463 | 0.487 | 1.000 |
| multi_turn | 0.500 | 0.750 | 0.667 | 1.000 |
| personal_development | 0.650 | 0.833 | 1.000 | 1.000 |
| political_philosophy | 0.548 | 0.564 | 0.881 | 1.000 |
| singapore_history | 0.619 | 0.776 | 1.000 | 1.000 |

**Retrieval misses (no relevant doc in top-k):** none

## 2. Evidence-sufficiency detection

The system flags weak evidence when the best semantic similarity is below `MIN_RELEVANCE`. Accuracy at separating in-scope (labelled) from out-of-scope questions over 45 cases:

- Current threshold 0.55: accuracy **0.9556**
- Best threshold in sweep 0.55: accuracy **0.9556**

| Case | Should be sufficient | Best similarity |
|---|---|---|
| oos-02 | False | 0.529 |
| cont-01 | False | 0.532 |
| lead-02 | True | 0.596 |
| econ-04 | True | 0.631 |
| hyp-03 | True | 0.634 |
| phil-04 | True | 0.638 |
| pers-03 | True | 0.641 |
| phil-02 | True | 0.644 |
| lead-01 | True | 0.653 |
| geo-03 | True | 0.663 |
| geo-06 | True | 0.665 |
| cont-04 | False | 0.666 |
| pers-04 | True | 0.673 |
| econ-02 | True | 0.673 |
| lead-05 | True | 0.676 |
| phil-01 | True | 0.685 |
| oos-01 | False | 0.689 |
| geo-07 | True | 0.692 |
| lead-03 | True | 0.705 |
| econ-06 | True | 0.706 |
| cont-05 | True | 0.708 |
| geo-01 | True | 0.715 |
| phil-06 | True | 0.715 |
| multi-02 | True | 0.716 |
| geo-02 | True | 0.717 |
| hyp-02 | True | 0.722 |
| cont-03 | True | 0.730 |
| hist-07 | True | 0.731 |
| geo-05 | True | 0.756 |
| hist-01 | True | 0.759 |
| hyp-04 | True | 0.759 |
| phil-07 | True | 0.763 |
| geo-04 | True | 0.764 |
| phil-05 | True | 0.772 |
| econ-07 | True | 0.774 |
| multi-01 | True | 0.787 |
| econ-03 | True | 0.787 |
| econ-01 | True | 0.807 |
| phil-03 | True | 0.812 |
| econ-05 | True | 0.818 |
| hist-06 | True | 0.821 |
| hist-05 | True | 0.834 |
| hist-02 | True | 0.845 |
| hist-03 | True | 0.848 |
| hist-04 | True | 0.884 |

## 3. Answer quality, grounding and persona

**Not run.** No LLM is configured (LLM_PROVIDER=anthropic but no ANTHROPIC_API_KEY is configured. Running in extractive (retrieval-only) mode.).

Generation metrics (citation correctness, quotation verification, speculation labelling, post-2015 attribution, LLM-as-judge faithfulness / relevance / persona consistency) require a configured LLM. Set `LLM_PROVIDER` and the matching API key, then run `python scripts/evaluate.py --judge`.

## 4. Methodology and limitations

- Relevance labels were assigned by inspecting document content; they are document-level, so a retrieved chunk from a relevant document counts as relevant even if a different passage would be better.
- Out-of-scope and open-ended questions have no relevance labels and are excluded from retrieval metrics; they are used for sufficiency detection and behaviour checks.
- Rule-based checks (quotations verified verbatim against retrieved text, citation validity, post-2015 attribution patterns, speculation labels) are automatic and provider-independent; subjective persona quality needs the LLM judge and/or human review.
- The corpus favours 1964-1996 speeches available as public PDFs from the National Archives of Singapore; his memoirs are copyrighted and not included.
