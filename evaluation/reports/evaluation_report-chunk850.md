# LKY-AI Evaluation Report

_Generated 20261203-034344 · 51 test cases · knowledge base: 73 documents (45 primary), 859 chunks · embeddings `local:BAAI/bge-small-en-v1.5` · chunk size 850/170 tokens · top-k 6_

## 1. Retrieval quality

Computed on the 41 cases with labelled relevant documents (document-level relevance; recall normalised by min(|relevant|, k)).

| Configuration | Precision@k | Recall@k | MRR | Hit@k | Mean latency |
|---|---|---|---|---|---|
| keyword (BM25) | 0.415 | 0.588 | 0.679 | 0.951 | 2 ms |
| semantic (bge-small) | 0.510 | 0.668 | 0.866 | 0.927 | 12 ms |
| hybrid (RRF) | 0.545 | 0.711 | 0.821 | 1.000 | 15 ms |
| hybrid + primary boost 1.3 | 0.512 | 0.688 | 0.865 | 1.000 | 18 ms |
| hybrid + cross-encoder rerank | 0.516 | 0.693 | 0.894 | 1.000 | 2752 ms |

**Best overall:** hybrid + cross-encoder rerank.

### Per category (best configuration)

| Category | Precision@k | Recall@k | MRR | Hit@k |
|---|---|---|---|---|
| contemporary | 0.500 | 0.833 | 1.000 | 1.000 |
| economics | 0.500 | 0.762 | 0.929 | 1.000 |
| geopolitics | 0.524 | 0.781 | 0.929 | 1.000 |
| hypothetical | 0.333 | 0.556 | 0.444 | 1.000 |
| leadership | 0.333 | 0.412 | 0.875 | 1.000 |
| multi_turn | 0.417 | 0.750 | 0.750 | 1.000 |
| personal_development | 0.583 | 0.667 | 1.000 | 1.000 |
| political_philosophy | 0.571 | 0.648 | 0.905 | 1.000 |
| singapore_history | 0.667 | 0.752 | 1.000 | 1.000 |

**Retrieval misses (no relevant doc in top-k):** none

## 2. Evidence-sufficiency detection

The system flags weak evidence when the best semantic similarity is below `MIN_RELEVANCE`. Accuracy at separating in-scope (labelled) from out-of-scope questions over 45 cases:

- Current threshold 0.55: accuracy **0.9556**
- Best threshold in sweep 0.55: accuracy **0.9556**

| Case | Should be sufficient | Best similarity |
|---|---|---|
| cont-01 | False | 0.526 |
| oos-02 | False | 0.529 |
| lead-02 | True | 0.590 |
| econ-04 | True | 0.616 |
| phil-04 | True | 0.622 |
| hyp-03 | True | 0.631 |
| pers-03 | True | 0.635 |
| econ-02 | True | 0.641 |
| phil-02 | True | 0.644 |
| lead-01 | True | 0.651 |
| phil-01 | True | 0.653 |
| pers-04 | True | 0.658 |
| cont-04 | False | 0.666 |
| lead-05 | True | 0.672 |
| oos-01 | False | 0.672 |
| geo-03 | True | 0.676 |
| geo-07 | True | 0.692 |
| lead-03 | True | 0.693 |
| geo-06 | True | 0.702 |
| econ-06 | True | 0.706 |
| cont-05 | True | 0.708 |
| geo-01 | True | 0.718 |
| hyp-02 | True | 0.722 |
| multi-02 | True | 0.724 |
| geo-05 | True | 0.726 |
| phil-06 | True | 0.730 |
| cont-03 | True | 0.730 |
| hist-07 | True | 0.730 |
| geo-02 | True | 0.735 |
| econ-07 | True | 0.748 |
| hist-01 | True | 0.759 |
| hyp-04 | True | 0.759 |
| phil-07 | True | 0.763 |
| geo-04 | True | 0.771 |
| phil-05 | True | 0.772 |
| multi-01 | True | 0.781 |
| econ-03 | True | 0.787 |
| econ-01 | True | 0.807 |
| phil-03 | True | 0.812 |
| econ-05 | True | 0.820 |
| hist-06 | True | 0.821 |
| hist-02 | True | 0.830 |
| hist-05 | True | 0.834 |
| hist-03 | True | 0.848 |
| hist-04 | True | 0.884 |

## 3. Answer quality, grounding and persona

**Not run.** Skipped (--retrieval-only).

Generation metrics (citation correctness, quotation verification, speculation labelling, post-2015 attribution, LLM-as-judge faithfulness / relevance / persona consistency) require a configured LLM. Set `LLM_PROVIDER` and the matching API key, then run `python scripts/evaluate.py --judge`.

## 4. Methodology and limitations

- Relevance labels were assigned by inspecting document content; they are document-level, so a retrieved chunk from a relevant document counts as relevant even if a different passage would be better.
- Out-of-scope and open-ended questions have no relevance labels and are excluded from retrieval metrics; they are used for sufficiency detection and behaviour checks.
- Rule-based checks (quotations verified verbatim against retrieved text, citation validity, post-2015 attribution patterns, speculation labels) are automatic and provider-independent; subjective persona quality needs the LLM judge and/or human review.
- The corpus favours 1964-1996 speeches available as public PDFs from the National Archives of Singapore; his memoirs are copyrighted and not included.
