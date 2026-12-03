from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.core.container import Services, get_services
from app.core.security import rate_limit, require_admin
from app.models.schemas import ChatRequest, ConversationCreate, ConversationRename, SearchRequest
from app.services.chat import ChatService, source_payload
from app.services.ingestion.loaders import UnsupportedFormat

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# Magic-byte checks for binary uploads (extension alone is not trusted)
_MAGIC = {".pdf": b"%PDF", ".docx": b"PK\x03\x04"}


def svc_dep() -> Services:
    return get_services()


def _check_question(svc: Services, q: str) -> None:
    if len(q) > svc.settings.max_question_chars:
        raise HTTPException(status_code=413,
                            detail=f"Question too long (max {svc.settings.max_question_chars} characters).")


# --------------------------------------------------------------------------- health
@router.get("/health")
def health(svc: Services = Depends(svc_dep)):
    return {
        "status": "ok",
        "llm": svc.llm.describe(),
        "llm_warning": svc.llm_warning,
        "embedding_model": svc.embedder.model_id,
        "retrieval": {"mode": svc.settings.retrieval_mode, "top_k": svc.settings.top_k,
                      "reranker": svc.settings.use_reranker},
        "knowledge_base": {**svc.db.stats(), "vectors": svc.store.count()},
        "web_search": svc.settings.web_search_provider,
    }


# ----------------------------------------------------------------------------- chat
@router.post("/chat", dependencies=[Depends(rate_limit)])
async def chat_stream(req: ChatRequest, svc: Services = Depends(svc_dep)):
    """Server-Sent Events stream: `meta` (sources), many `token`, then `done` or `error`."""
    _check_question(svc, req.question)
    filters = req.filters.as_dict() if req.filters else None
    chat = ChatService(svc)

    async def gen():
        try:
            async for ev in chat.stream_answer(req.question, req.conversation_id, filters):
                yield f"event: {ev.type}\ndata: {json.dumps(ev.data, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:  # client disconnected
            log.info("Client disconnected during stream")
            raise

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/sync", dependencies=[Depends(rate_limit)])
async def chat_sync(req: ChatRequest, svc: Services = Depends(svc_dep)):
    _check_question(svc, req.question)
    res = await ChatService(svc).answer(req.question, req.conversation_id,
                                        req.filters.as_dict() if req.filters else None)
    if res.get("error"):
        raise HTTPException(status_code=502, detail=res["error"])
    return res


# --------------------------------------------------------------------------- search
@router.post("/search", dependencies=[Depends(rate_limit)])
async def search(req: SearchRequest, svc: Services = Depends(svc_dep)):
    r = await asyncio.to_thread(svc.retriever.retrieve, req.query, req.top_k,
                                req.filters.as_dict() if req.filters else None, req.mode, req.rerank)
    return {"query": r.query, "evidence_sufficient": r.sufficient, "best_similarity": r.best_similarity,
            "timings_ms": r.timings_ms, "results": source_payload(r.chunks)}


# -------------------------------------------------------------------- conversations
@router.get("/conversations")
def list_conversations(svc: Services = Depends(svc_dep)):
    return svc.db.list_conversations()


@router.post("/conversations")
def create_conversation(body: ConversationCreate, svc: Services = Depends(svc_dep)):
    return svc.db.create_conversation(body.title)


@router.get("/conversations/{cid}")
def get_conversation(cid: str, svc: Services = Depends(svc_dep)):
    conv = svc.db.get_conversation(cid)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {**conv, "messages": svc.db.get_messages(cid)}


@router.patch("/conversations/{cid}")
def rename_conversation(cid: str, body: ConversationRename, svc: Services = Depends(svc_dep)):
    if not svc.db.get_conversation(cid):
        raise HTTPException(status_code=404, detail="Conversation not found")
    svc.db.rename_conversation(cid, body.title)
    return svc.db.get_conversation(cid)


@router.post("/conversations/{cid}/clear")
def clear_conversation(cid: str, svc: Services = Depends(svc_dep)):
    if not svc.db.get_conversation(cid):
        raise HTTPException(status_code=404, detail="Conversation not found")
    svc.db.clear_conversation(cid)
    return {"ok": True}


@router.delete("/conversations/{cid}")
def delete_conversation(cid: str, svc: Services = Depends(svc_dep)):
    svc.db.delete_conversation(cid)
    return {"ok": True}


# ------------------------------------------------------------------------ documents
@router.get("/documents")
def list_documents(svc: Services = Depends(svc_dep)):
    return svc.db.list_documents()


@router.get("/documents/{doc_id}")
def get_document(doc_id: str, svc: Services = Depends(svc_dep)):
    d = svc.db.get_document(doc_id)
    if not d:
        raise HTTPException(status_code=404, detail="Document not found")
    d.pop("file_path", None)  # don't leak server paths
    return d


@router.post("/documents/upload", dependencies=[Depends(require_admin), Depends(rate_limit)])
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=2, max_length=300),
    source_kind: str = Form(..., pattern="^(primary|secondary)$"),
    doc_type: str = Form("other", max_length=40),
    date: str | None = Form(None, max_length=10, pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$"),
    author: str | None = Form(None, max_length=200),
    url: str | None = Form(None, max_length=500),
    license: str | None = Form(None, max_length=300),
    publisher: str | None = Form(None, max_length=200),
    layer: str | None = Form(None, pattern="^(historical|contemporary)$"),
    svc: Services = Depends(svc_dep),
):
    s = svc.settings
    name = Path(file.filename or "upload").name
    ext = Path(name).suffix.lower()
    if ext not in s.allowed_ext_set:
        raise HTTPException(status_code=415, detail=f"Unsupported file type {ext}. Allowed: {sorted(s.allowed_ext_set)}")
    limit = s.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File too large (max {s.max_upload_mb} MB).")
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    if ext in _MAGIC and not data.startswith(_MAGIC[ext]):
        raise HTTPException(status_code=415, detail="File content does not match its extension.")

    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem)[:60] or "upload"
    dest_dir = s.raw_dir / "uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{safe_stem}-{uuid.uuid4().hex[:8]}{ext}"
    dest.write_bytes(data)
    meta = {"id": f"upload-{dest.stem}", "title": title, "source_kind": source_kind, "doc_type": doc_type,
            "date": date, "author": author, "url": url, "license": license, "publisher": publisher, "layer": layer}
    meta = {k: v for k, v in meta.items() if v}
    (dest.with_name(dest.name + ".meta.json")).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    try:
        res = await asyncio.to_thread(svc.ingestion.ingest_file, dest, meta, True)
    except UnsupportedFormat as e:
        raise HTTPException(status_code=415, detail=str(e))
    except Exception:
        log.exception("Upload ingestion failed")
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Could not extract text from this file.")
    await asyncio.to_thread(svc.retriever.refresh_keyword_index)
    return {"doc_id": res.doc_id, "title": res.title, "chunks": res.n_chunks, "skipped": res.skipped,
            "reason": res.reason}


@router.delete("/documents/{doc_id}", dependencies=[Depends(require_admin)])
async def delete_document(doc_id: str, svc: Services = Depends(svc_dep)):
    if not svc.db.get_document(doc_id):
        raise HTTPException(status_code=404, detail="Document not found")
    await asyncio.to_thread(svc.ingestion.delete, doc_id)
    await asyncio.to_thread(svc.retriever.refresh_keyword_index)
    return {"ok": True}
