"""Ingest documents into the knowledge base.

  python scripts/ingest.py                       # ingest everything under data/raw (skips unchanged files)
  python scripts/ingest.py --force               # re-process everything
  python scripts/ingest.py --file my.pdf --title "..." --date 1985-10-09 --doc-type speech --source-kind primary
  python scripts/ingest.py --reindex             # re-embed all chunks (after changing EMBEDDING_PROVIDER/model)
  python scripts/ingest.py --list                # list documents in the knowledge base
"""
from __future__ import annotations

import argparse
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.container import build_services  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.services.llm.extractive_provider import ExtractiveProvider  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, help="directory to ingest (default: data/raw)")
    ap.add_argument("--file", type=Path)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--reindex", action="store_true")
    ap.add_argument("--list", action="store_true")
    for f in ("title", "author", "date", "url", "license", "publisher"):
        ap.add_argument(f"--{f}")
    ap.add_argument("--doc-type", dest="doc_type")
    ap.add_argument("--source-kind", dest="source_kind", choices=["primary", "secondary"])
    ap.add_argument("--layer", choices=["historical", "contemporary"])
    args = ap.parse_args()

    setup_logging("WARNING")
    s = get_settings()
    svc = build_services(s, llm=ExtractiveProvider())  # ingestion needs no LLM

    if args.list:
        for d in svc.db.list_documents():
            print(f"{d['id']:55} {d['source_kind']:9} {d['doc_type']:13} {str(d['date'] or ''):10} "
                  f"{d['n_chunks']:4}  {d['title'][:70]}")
        print(svc.db.stats())
        return

    if args.reindex:
        t = time.time()
        n = svc.ingestion.reindex_vectors()
        print(f"Re-embedded {n} chunks with {svc.embedder.model_id} in {time.time() - t:.1f}s")
        return

    t = time.time()
    if args.file:
        meta = {k: v for k, v in vars(args).items()
                if k in ("title", "author", "date", "url", "license", "publisher", "doc_type", "source_kind", "layer")
                and v}
        results = [svc.ingestion.ingest_file(args.file, meta=meta, force=args.force)]
    else:
        results = svc.ingestion.ingest_directory(args.dir or s.raw_dir, force=args.force)
    svc.retriever.refresh_keyword_index()

    done = [r for r in results if not r.skipped]
    skipped = [r for r in results if r.skipped]
    for r in done:
        print(f"  + {r.doc_id:55} {r.n_chunks:4} chunks")
    for r in skipped:
        if r.reason != "unchanged":
            print(f"  ! {r.doc_id}: {r.reason}")
    print(f"\nIngested {len(done)} documents ({sum(r.n_chunks for r in done)} chunks), "
          f"{sum(1 for r in skipped if r.reason == 'unchanged')} unchanged, "
          f"{sum(1 for r in skipped if r.reason != 'unchanged')} failed/empty, in {time.time() - t:.1f}s")
    print("Knowledge base:", svc.db.stats(), "| vectors:", svc.store.count())


if __name__ == "__main__":
    main()
