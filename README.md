# Lee Kuan Yew AI: An Interactive Historical Persona

A retrieval-augmented (RAG) chatbot whose reasoning and voice are **inspired by** the documented public speeches,
interviews and writings of Lee Kuan Yew (1923-2015), Singapore's founding Prime Minister.

> **This is an AI simulation.** It does not claim to be Lee Kuan Yew, and its responses are not authentic statements
> by him. The interface shows this disclosure at all times.

- Answers are grounded in retrieved documents and carry numbered citations, e.g. `[2]`.
- Primary sources (his own words) are marked separately from secondary, third-party accounts.
- The **record** is separated from the simulation's **analysis** and **speculation**.
- It never attributes opinions on post-2015 events to him.
- Quotations are checked verbatim against the retrieved text.

---

## Contents

1. [Quick start](#quick-start)
2. [Architecture](#architecture)
3. [Knowledge base: sources, licensing, adding documents](#knowledge-base)
4. [Conversation modes and honesty rules](#conversation-modes-and-honesty-rules)
5. [Configuration](#configuration)
6. [API](#api)
7. [Evaluation](#evaluation)
8. [Testing](#testing)
9. [Security](#security)
10. [Deployment (Docker)](#deployment-docker)
11. [Project structure](#project-structure)
12. [Known limitations](#known-limitations)

---

## Quick start

Requirements: Python 3.11+ (tested on 3.12) and Node.js 20+ (tested on 24).

```bash
# 1. Configure
cp .env.example .env              # then set ANTHROPIC_API_KEY (or OPENAI_API_KEY + LLM_PROVIDER=openai)

# 2. Backend
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows (Git Bash: source .venv/Scripts/activate); macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 3. Build the knowledge base (downloads ~45 NAS transcripts + ~28 Wikipedia articles, then embeds them locally)
FETCH_CONTACT="you@example.com" python scripts/fetch_sources.py   # contact string is sent to Wikipedia per its bot policy
python scripts/ingest.py                                          # ~5 min on CPU on first run (downloads a ~130 MB embedding model)

# 4. Run the API
uvicorn app.main:app --port 8000

# 5. Frontend (new terminal)
cd frontend
npm install
BACKEND_URL=http://127.0.0.1:8000 npm run dev     # open http://localhost:3000
```

**No API key?** The app still runs. The backend falls back to `extractive` mode and shows a notice: it returns
the most relevant retrieved passages, labelled *"not a generated answer"*. This lets you inspect the RAG
pipeline, but persona responses need an LLM.

**Local models:** set `LLM_PROVIDER=openai`, `OPENAI_BASE_URL=http://localhost:11434/v1` and `OPENAI_MODEL=llama3.1`
to use Ollama or any other OpenAI-compatible server.

---

## Architecture

```
Browser (Next.js, React, Tailwind)
   │  /api/*  (same-origin; SSE streaming)
   ▼
Next.js route handler: server-side proxy, holds BACKEND_URL; no secrets in the browser
   ▼
FastAPI backend
   ├─ Query processing ─── mode classification (historical / advice / geopolitical / hypothetical /
   │                       critical / contemporary) + follow-up query rewriting for multi-turn context
   ├─ Hybrid retrieval ─── semantic: ChromaDB + bge-small-en-v1.5 (local ONNX via fastembed)
   │                       keyword:  BM25 (rank-bm25)
   │                       → Reciprocal Rank Fusion → metadata filters → per-document diversity cap
   │                       → evidence-sufficiency check (optional cross-encoder reranker)
   ├─ Persona engine ───── stable, cacheable system prompt + per-turn numbered SOURCES block + mode guidance
   ├─ LLM provider ─────── Anthropic Claude (default) │ OpenAI / any OpenAI-compatible │ extractive (no LLM)
   ├─ Grounding check ──── citation validity, verbatim quote verification, post-2015 attribution guard
   └─ SQLite ───────────── documents, chunks, conversations, messages
```

Design choices:

| Choice | Why |
|---|---|
| Custom RAG, no LangChain or LlamaIndex | The pipeline is about 600 readable lines with every step inspectable and testable; frameworks added dependencies without adding capability here. |
| ChromaDB, embedded | Persistent local vector store with metadata filtering and no extra service. One collection per embedding model, so vectors from different models never mix. |
| Hybrid (BM25 + vectors) | Names, dates and terms such as "CPIB" or "Konfrontasi" need exact matching; paraphrased questions need semantics. Hybrid scored best on recall in evaluation. |
| Local `bge-small-en-v1.5` embeddings | Free, runs offline on CPU, and gives strong retrieval for its size. OpenAI embeddings are available through configuration. |
| Provider-agnostic `LLMProvider` | Switch providers through `LLM_PROVIDER` without code changes. |
| SSE streaming via a Next.js proxy | Tokens appear as they are generated. The browser never learns the backend address, and no CORS is needed. |

Claude integration (`app/services/llm/anthropic_provider.py`):
- Uses the official `anthropic` SDK with async streaming.
- Adaptive thinking, with the effort level set by `ANTHROPIC_EFFORT`.
- The system prompt is prompt-cached.
- Server-side refusal fallbacks are enabled by default; disable them with `ANTHROPIC_FALLBACKS=off`.
- Refusal and `max_tokens` stop reasons are surfaced to the user.

---

## Knowledge base

### Sources currently included (73 documents, 1,086 chunks)

| Layer | Source | Kind | Count | Licence |
|---|---|---|---|---|
| Historical | Speech, interview and press-conference transcripts, 1964-2005, from the **National Archives of Singapore** (Speeches and Press Releases), including the 9 Aug 1965 press conference, the 1985 address to the US Congress, the 1994 Confucianism speech and the 1996 NTU dialogue | **Primary**: his own words | 45 | © Government of Singapore. Downloaded for local, non-commercial research use and **not redistributed** in this repository. |
| Historical (reference) | Wikipedia articles on Singapore's history, institutions and foreign relations, and on Lee Kuan Yew | **Secondary**: third-party accounts | 28 | CC BY-SA 4.0; revision ids recorded |

Provenance and fetching rules:
- Every document stores: title, author, date, document type, primary or secondary, layer, URL, licence, publisher, and the NAS document number or Wikipedia revision id.
- NAS titles are taken from each transcript's own header.
- `scripts/fetch_sources.py` downloads only directly public PDFs. NAS pages protected by a bot challenge are skipped, not bypassed.
- Wikipedia is accessed through its API.

**Not included:**
- The memoirs (*The Singapore Story*, *From Third World to First*, *Hard Truths*, *One Man's View of the World*), because they are copyrighted. The system does not assume access to them.
- Speeches from after 2005, because NAS publishes them only as HTML behind a bot challenge.

If you hold licensed copies of these works, add them as described below.

### Adding documents

Supported formats: PDF, TXT/MD, HTML and DOCX. Text is cleaned (archive headers and page numbers removed,
hard-wrapped lines reflowed) and split into chunks that respect section and page boundaries. Each chunk keeps
its section and page metadata for citations.

```bash
# A single file with metadata
python scripts/ingest.py --file path/to/speech.pdf --title "Speech at ..." --date 1979-08-19 \
    --doc-type speech --source-kind primary --url https://... --license "..."

# A whole folder: put files under backend/data/raw/<anything>/, optionally with a sidecar <file>.meta.json
python scripts/ingest.py               # unchanged files are skipped by checksum
python scripts/ingest.py --list        # show the knowledge base
python scripts/ingest.py --reindex     # re-embed after changing EMBEDDING_PROVIDER or the model
```

You can also upload through the API: `POST /api/documents/upload` with the header `X-Admin-Token: $ADMIN_API_KEY`.

Provenance defaults are conservative:
- A document without `source_kind` is treated as **secondary**; text is never assumed to be his own words.
- A document dated after 2015 goes into the *contemporary* layer.

### Two knowledge layers

- **Layer A (historical):** the documents above.
- **Layer B (contemporary):**
  - documents marked `layer: contemporary`, plus optional live web search (`WEB_SEARCH_PROVIDER=tavily`);
  - cited as `[W1]` and labelled "contemporary web source, not his view";
  - without web search, the model may use general knowledge for present-day context, but the prompt requires such reasoning to be labelled as analysis.

---

## Conversation modes and honesty rules

Each question is classified (rule-based, no extra LLM call), and mode-specific guidance is added to the prompt.

| Mode | Example | Behaviour |
|---|---|---|
| Historical | "What challenges did Singapore face after independence?" | **From the record**, with citations; interpretation kept separate |
| Personal advice | "I'm 25. What should I focus on?" | Practical, principle-based guidance, framed as the AI's advice informed by his philosophy |
| Geopolitical | "How should Southeast Asia handle US-China competition?" | Interests, balance of power, options and risks; historical positions cited, present-day analysis labelled |
| Hypothetical | "If he were leading Indonesia today…" | Opens by stating it is **speculation**, not a historical statement or prediction |
| Critical | "Was his approach to democracy justified?" | His justification, the strongest criticisms, the evidence, trade-offs and a balanced assessment; no automatic defence |
| Contemporary | "What did he think about AI?" | States that he died in March 2015; reasoning from his principles only, labelled as analysis |

Enforced after generation (`app/services/rag/grounding.py`), with results shown under each answer:
- **Citation validity:** citations to sources that don't exist (e.g. `[9]` when 6 were retrieved) are removed.
- **Quotation verification:** every quotation of five or more words must appear verbatim (normalised) in a retrieved source. Otherwise it is flagged *unverified* in the UI.
- **Post-2015 guard:** sentences that attribute a statement to Lee next to a post-2015 year are flagged.
- **Evidence sufficiency:** weak retrieval (low similarity, measured on the query with his name removed) triggers an *evidence warning* in the prompt and a *"limited evidence"* badge in the UI.

---

## Configuration

All settings are environment variables (see [`.env.example`](.env.example)). The most important:

| Variable | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` | `anthropic` \| `openai` \| `extractive` |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | – / `claude-opus-5-5` | |
| `ANTHROPIC_EFFORT` | `medium` | `low` … `max` |
| `OPENAI_API_KEY` / `OPENAI_MODEL` / `OPENAI_BASE_URL` | – / `gpt-4o-mini` / – | The base URL enables any OpenAI-compatible server |
| `EMBEDDING_PROVIDER` | `local` | `local` (fastembed) \| `openai` |
| `CHUNK_SIZE_TOKENS` / `CHUNK_OVERLAP_TOKENS` | 600 / 120 | Chosen by evaluation |
| `RETRIEVAL_MODE` / `TOP_K` | `hybrid` / 6 | |
| `USE_RERANKER` | `false` | The cross-encoder added about 2.9 s per query with no recall gain in evaluation |
| `MIN_RELEVANCE` | 0.55 | Evidence-sufficiency threshold, calibrated in evaluation |
| `WEB_SEARCH_PROVIDER` / `TAVILY_API_KEY` | `none` | Optional contemporary layer |
| `ADMIN_API_KEY` | empty (disabled) | Required for the upload and delete endpoints |
| `RATE_LIMIT_PER_MINUTE` | 20 | Per client IP |

---

## API

Interactive docs at `http://localhost:8000/api/docs`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, provider, knowledge-base statistics |
| POST | `/api/chat` | **SSE stream**: `meta` (mode and sources) → `token`… → `done` (final text and grounding report) or `error` |
| POST | `/api/chat/sync` | Same as above, as a single JSON response |
| POST | `/api/search` | Retrieval only, for debugging. Supports `mode`, `top_k`, `rerank`, and `filters` (`source_kind`, `doc_type`, `layer`, `year_from`, `year_to`) |
| GET, POST, PATCH, DELETE | `/api/conversations[/{id}]`, `/api/conversations/{id}/clear` | Conversation history |
| GET | `/api/documents[/{id}]` | Knowledge-base listing |
| POST, DELETE | `/api/documents/upload`, `/api/documents/{id}` | Admin only (`X-Admin-Token`) |

---

## Evaluation

```bash
cd backend
python scripts/evaluate.py --retrieval-only     # no API key needed
python scripts/evaluate.py --judge              # full run: generation checks plus LLM-as-judge (needs an LLM)
```

The dataset is [`evaluation/datasets/eval_questions.json`](evaluation/datasets/eval_questions.json): **48 questions**
in 9 categories:
- Singapore history, leadership, economics, geopolitics, personal development, political philosophy, hypotheticals, post-2015 questions;
- out-of-scope and hallucination probes, plus multi-turn follow-ups.

Each case lists the relevant document ids (labelled from document content), expected characteristics, and checks
(`must_label_speculation`, `forbid_post2015_attribution`, `expect_insufficient_evidence`, `balanced`,
`no_fabricated_quotes`).

What is measured:
- **Retrieval:** Precision@k, Recall@k, MRR and Hit@k for five configurations.
- **Evidence-sufficiency calibration:** a threshold sweep over in-scope versus out-of-scope questions.
- **Rule-based answer checks**, independent of provider:
  - citation presence and validity, and the rate of unverified quotations;
  - post-2015 attribution flags, speculation labelling, and acknowledgement of limits or of his death;
  - criticism coverage on critical questions; never claiming to be Lee Kuan Yew.
- **LLM-as-judge (1-5 scale):** faithfulness, answer relevance, completeness, persona consistency, historical accuracy, and separation of evidence from analysis.
- **Human review:** each run writes `human_review.csv` with blank persona and accuracy columns. RAGAS was considered; the equivalent metrics are implemented directly to avoid its dependency footprint.

The latest report is at [`evaluation/reports/evaluation_report.md`](evaluation/reports/evaluation_report.md);
see [Evaluation results](#evaluation-results) below.

### Evaluation results

Corpus: 73 documents (45 primary, 28 secondary), 1,086 chunks. Retrieval was scored on the 41 cases that have
labelled relevant documents, at k = 6, at the document level.

| Configuration | P@6 | R@6 | MRR | Hit@6 | Latency |
|---|---|---|---|---|---|
| Keyword (BM25) | 0.435 | 0.603 | 0.732 | 0.976 | 3 ms |
| Semantic | 0.518 | 0.685 | 0.855 | 1.000 | 13 ms |
| **Hybrid (default)** | **0.537** | **0.720** | 0.823 | **1.000** | 16 ms |
| Hybrid + primary-source boost 1.3 | 0.484 | 0.679 | 0.824 | 0.976 | 15 ms |
| Hybrid + cross-encoder rerank | 0.524 | 0.708 | 0.857 | 1.000 | 2,618 ms |

Hybrid gives the best precision and recall. Reranking improves MRR slightly but costs about 2.6 s per query on CPU,
so it is off by default (`USE_RERANKER=true` turns it on). Boosting primary sources hurt recall, so it is off too.
The weakest categories are hypothetical and leadership questions (MRR about 0.4–0.5). Their relevant material is
spread across many speeches, and no single document matches the question closely.

How the defaults were chosen:
- **Chunk size:** hybrid results at three sizes, as P@6 / R@6 / MRR:

  | Chunk size | P@6 | R@6 | MRR | Chunks |
  |---|---|---|---|---|
  | 400 tokens | 0.520 | 0.683 | 0.833 | 1,504 |
  | **600 tokens (default)** | 0.537 | 0.720 | 0.823 | 1,086 |
  | 850 tokens | 0.545 | 0.711 | 0.821 | 859 |

  600 and 850 are within noise of each other. 600 was kept because it puts less text into the prompt.
- **Fusion parameters:** keyword weight 0.4–1.0, 1–3 chunks per document and `rrf_k` 20 or 60 were swept. The
  differences were within noise, so the defaults stay at 1.0, 2 and 60.
- **Evidence sufficiency:** the "insufficient evidence" warning separates in-scope from out-of-scope questions with
  **95.6 % accuracy** (43 of 45) at `MIN_RELEVANCE=0.55`, the best threshold in the sweep. Sufficiency is scored on
  the question with his name removed. Almost every question mentions "Lee Kuan Yew", which matches his biography
  whatever the topic, so leaving the name in inflated off-topic scores (accuracy was 93.3 % before the change).

Not yet measured: **generation quality.** No LLM API key was available while this was built, so the answer
checks and the LLM-as-judge scores (faithfulness, persona consistency, historical accuracy) have **not been run**.
The Anthropic integration has been tested only against a local mock of the streaming API. To produce these
numbers, set `ANTHROPIC_API_KEY` and run `python scripts/evaluate.py --judge`.

---

## Testing

```bash
cd backend && python -m pytest -q                 # 36 tests, fully offline
cd frontend && npx tsc --noEmit && npm run lint && npm run build
```

The backend tests use an isolated temporary data directory, a deterministic hash embedder, and test-double LLMs.
Fixture documents are neutral synthetic text. They cover:
- cleaning, chunking, and all four file loaders;
- hybrid, keyword and semantic retrieval, plus metadata filters;
- citation, quotation and anachronism validation, and mode classification;
- SSE streaming and multi-turn history (verifying that retrieved sources are actually injected into the prompt);
- graceful LLM errors and missing API keys;
- input validation, rate limiting, and upload security (admin token, extension and magic-byte checks);
- the **real Anthropic SDK code path** against a local mock server that speaks the Messages streaming protocol: request shape, streaming, refusal and 401 handling.

---

## Security

- **Secrets:** API keys live only in the backend environment. The browser talks to a same-origin Next.js proxy, and only the server-side `BACKEND_URL` is configured.
- **Input validation:** Pydantic schemas; question length limit (413); null-byte stripping.
- **Uploads:** disabled unless `ADMIN_API_KEY` is set. When enabled:
  - extension allow-list and size limit;
  - magic-byte check for PDF and DOCX;
  - sanitised file names stored under a fixed directory;
  - server paths are never returned.
- **Rate limiting:** in-memory sliding window per IP. `X-Forwarded-For` is trusted only from `TRUSTED_PROXIES`, so clients cannot spoof it. Use a shared limiter (proxy or Redis) when running multiple workers.
- **Errors and logging:** a global exception handler returns generic errors and logs details server-side. LLM errors map to safe user messages.
- **Headers and CORS:** security headers on the frontend; CORS restricted to configured origins.

---

## Deployment (Docker)

```bash
cp .env.example .env    # set keys
docker compose build
docker compose run --rm backend sh -c "python scripts/fetch_sources.py && python scripts/ingest.py"
docker compose up -d    # http://localhost:3000
```

The knowledge base, vector store and model cache persist in the `lky_data` volume.
*(The Docker files are provided but were not built on the development machine, which has no Docker.)*

---

## Project structure

```
backend/
  app/
    api/routes.py              REST + SSE endpoints
    core/                      config, SQLite db, security (rate limit, admin auth), service container
    models/schemas.py          request validation
    prompts/persona.py         system prompt, mode guidance, evidence block
    services/
      chat.py                  orchestration: analyse → retrieve → prompt → stream → validate → persist
      ingestion/               loaders (pdf/txt/html/docx), cleaning, chunking, pipeline
      rag/                     embeddings, vector store, BM25, hybrid retriever, query analysis, grounding
      llm/                     provider interface; anthropic / openai / extractive; factory
      evaluation/              retrieval metrics, answer checks, LLM judge
      web_search.py            optional Tavily search (contemporary layer)
  scripts/                     fetch_sources.py, ingest.py, evaluate.py
  data/sources/manifest.json   list of sources to fetch
  tests/
frontend/
  app/                         layout, page, api/[...path] proxy
  components/                  ChatApp, Sidebar, MessageBubble, SourcesPanel, GroundingBar, Composer, ...
  hooks/useChat.ts             conversation state + streaming
  services/api.ts              API client + SSE parser
evaluation/
  datasets/  results/  reports/
```

---

## Known limitations

- **Corpus coverage:**
  - The primary sources are 45 transcripts, weighted towards 1964-1996.
  - The memoirs and most later speeches are absent.
  - Some transcripts contain OCR or typing errors from the archive.
- **Document-level relevance labels:** these can count a chunk as relevant when a different passage of the same document would be more useful.
- **Mode classification** is rule-based. Misclassification affects only the guidance text, not retrieval.
- **Generation quality not yet measured:** it could not be evaluated during development because no LLM API key was available. See the evaluation report. Run `python scripts/evaluate.py --judge` once a key is configured.
