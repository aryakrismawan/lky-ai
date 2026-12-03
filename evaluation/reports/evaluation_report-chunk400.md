# LKY-AI Evaluation Report

_Generated 20261203-033832 · 51 test cases · knowledge base: 73 documents (45 primary), 1504 chunks · embeddings `local:BAAI/bge-small-en-v1.5` · chunk size 400/80 tokens · top-k 6_

## 1. Retrieval quality

Computed on the 41 cases with labelled relevant documents (document-level relevance; recall normalised by min(|relevant|, k)).

| Configuration | Precision@k | Recall@k | MRR | Hit@k | Mean latency |
|---|---|---|---|---|---|
| keyword (BM25) | 0.423 | 0.575 | 0.766 | 0.951 | 3 ms |
| semantic (bge-small) | 0.536 | 0.666 | 0.817 | 0.951 | 12 ms |
| hybrid (RRF) | 0.520 | 0.683 | 0.833 | 0.976 | 17 ms |
| hybrid + primary boost 1.3 | 0.500 | 0.669 | 0.838 | 1.000 | 19 ms |
| hybrid + cross-encoder rerank | 0.515 | 0.669 | 0.876 | 0.976 | 2251 ms |

**Best overall:** hybrid + cross-encoder rerank.

### Per category (best configuration)

| Category | Precision@k | Recall@k | MRR | Hit@k |
|---|---|---|---|---|
| contemporary | 0.500 | 0.833 | 1.000 | 1.000 |
| economics | 0.500 | 0.762 | 0.929 | 1.000 |
| geopolitics | 0.571 | 0.729 | 1.000 | 1.000 |
| hypothetical | 0.389 | 0.667 | 0.611 | 1.000 |
| leadership | 0.250 | 0.350 | 0.583 | 0.750 |
| multi_turn | 0.500 | 0.750 | 0.500 | 1.000 |
| personal_development | 0.417 | 0.667 | 1.000 | 1.000 |
| political_philosophy | 0.586 | 0.526 | 0.893 | 1.000 |
| singapore_history | 0.643 | 0.776 | 1.000 | 1.000 |

**Retrieval misses (no relevant doc in top-k):** lead-02

## 2. Evidence-sufficiency detection

The system flags weak evidence when the best semantic similarity is below `MIN_RELEVANCE`. Accuracy at separating in-scope (labelled) from out-of-scope questions over 45 cases:

- Current threshold 0.55: accuracy **0.9333**
- Best threshold in sweep 0.55: accuracy **0.9333**

| Case | Should be sufficient | Best similarity |
|---|---|---|
| oos-02 | False | 0.530 |
| lead-02 | True | 0.593 |
| phil-04 | True | 0.624 |
| hyp-03 | True | 0.632 |
| econ-04 | True | 0.636 |
| pers-03 | True | 0.637 |
| geo-06 | True | 0.643 |
| phil-02 | True | 0.644 |
| lead-01 | True | 0.654 |
| cont-01 | False | 0.656 |
| lead-05 | True | 0.662 |
| geo-03 | True | 0.674 |
| pers-04 | True | 0.675 |
| lead-03 | True | 0.693 |
| geo-07 | True | 0.702 |
| hyp-02 | True | 0.710 |
| phil-06 | True | 0.718 |
| multi-02 | True | 0.718 |
| oos-01 | False | 0.721 |
| econ-06 | True | 0.721 |
| phil-01 | True | 0.722 |
| geo-05 | True | 0.726 |
| cont-04 | False | 0.727 |
| geo-02 | True | 0.729 |
| geo-01 | True | 0.730 |
| cont-03 | True | 0.730 |
| hist-07 | True | 0.732 |
| hyp-04 | True | 0.739 |
| hist-01 | True | 0.753 |
| econ-07 | True | 0.757 |
| geo-04 | True | 0.761 |
| phil-07 | True | 0.763 |
| cont-05 | True | 0.772 |
| phil-05 | True | 0.772 |
| econ-01 | True | 0.788 |
| hist-06 | True | 0.797 |
| econ-02 | True | 0.798 |
| multi-01 | True | 0.801 |
| econ-03 | True | 0.803 |
| phil-03 | True | 0.812 |
| econ-05 | True | 0.819 |
| hist-02 | True | 0.826 |
| hist-03 | True | 0.848 |
| hist-05 | True | 0.849 |
| hist-04 | True | 0.884 |

## 3. Answer quality, grounding and persona

**Not run.** Skipped (--retrieval-only).

Generation metrics (citation correctness, quotation verification, speculation labelling, post-2015 attribution, LLM-as-judge faithfulness / relevance / persona consistency) require a configured LLM. Set `LLM_PROVIDER` and the matching API key, then run `python scripts/evaluate.py --judge`.

## 4. Methodology and limitations

- Relevance labels were assigned by inspecting document content; they are document-level, so a retrieved chunk from a relevant document counts as relevant even if a different passage would be better.
- Out-of-scope and open-ended questions have no relevance labels and are excluded from retrieval metrics; they are used for sufficiency detection and behaviour checks.
- Rule-based checks (quotations verified verbatim against retrieved text, citation validity, post-2015 attribution patterns, speculation labels) are automatic and provider-independent; subjective persona quality needs the LLM judge and/or human review.
- The corpus favours 1964-1996 speeches available as public PDFs from the National Archives of Singapore; his memoirs are copyrighted and not included.
