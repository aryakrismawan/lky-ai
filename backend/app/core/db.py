"""SQLite persistence for documents, chunks and conversations.

Chunk text is stored here (source of truth, used for BM25 keyword search and
for re-building the vector index); vectors live in ChromaDB.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id            TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    author        TEXT,
    date          TEXT,             -- ISO date (YYYY or YYYY-MM-DD) when known
    year          INTEGER,
    doc_type      TEXT,             -- speech | interview | encyclopedia | article | book | other
    source_kind   TEXT,             -- primary (his own words) | secondary (third-party)
    layer         TEXT,             -- historical | contemporary
    url           TEXT,
    license       TEXT,
    publisher     TEXT,
    file_path     TEXT,
    checksum      TEXT,
    n_chunks      INTEGER DEFAULT 0,
    extra         TEXT,             -- JSON
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id          TEXT PRIMARY KEY,
    doc_id      TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    idx         INTEGER NOT NULL,
    text        TEXT NOT NULL,
    section     TEXT,
    page_start  INTEGER,
    page_end    INTEGER,
    n_tokens    INTEGER
);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id               TEXT PRIMARY KEY,
    conversation_id  TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role             TEXT NOT NULL,      -- user | assistant
    content          TEXT NOT NULL,
    meta             TEXT,               -- JSON: sources, mode, grounding report
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_messages_conv ON messages(conversation_id, created_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def query(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------ documents
    def upsert_document(self, doc: dict[str, Any], chunks: list[dict[str, Any]]) -> None:
        extra = json.dumps(doc.get("extra") or {}, ensure_ascii=False)
        with self.tx() as c:
            c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc["id"],))
            c.execute("DELETE FROM documents WHERE id = ?", (doc["id"],))
            c.execute(
                """INSERT INTO documents (id,title,author,date,year,doc_type,source_kind,layer,url,license,
                   publisher,file_path,checksum,n_chunks,extra,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    doc["id"], doc["title"], doc.get("author"), doc.get("date"), doc.get("year"),
                    doc.get("doc_type"), doc.get("source_kind"), doc.get("layer"), doc.get("url"),
                    doc.get("license"), doc.get("publisher"), doc.get("file_path"), doc.get("checksum"),
                    len(chunks), extra, now_iso(),
                ),
            )
            c.executemany(
                """INSERT INTO chunks (id,doc_id,idx,text,section,page_start,page_end,n_tokens)
                   VALUES (?,?,?,?,?,?,?,?)""",
                [
                    (ch["id"], doc["id"], ch["idx"], ch["text"], ch.get("section"),
                     ch.get("page_start"), ch.get("page_end"), ch.get("n_tokens"))
                    for ch in chunks
                ],
            )

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        rows = self.query("SELECT * FROM documents WHERE id = ?", (doc_id,))
        return rows[0] if rows else None

    def document_checksum(self, doc_id: str) -> str | None:
        d = self.get_document(doc_id)
        return d["checksum"] if d else None

    def list_documents(self) -> list[dict[str, Any]]:
        return self.query(
            "SELECT id,title,author,date,year,doc_type,source_kind,layer,url,license,publisher,n_chunks "
            "FROM documents ORDER BY year, title"
        )

    def delete_document(self, doc_id: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM documents WHERE id = ?", (doc_id,))

    def all_chunks(self) -> list[dict[str, Any]]:
        return self.query(
            """SELECT c.id, c.doc_id, c.idx, c.text, c.section, c.page_start, c.page_end,
                      d.title, d.date, d.year, d.doc_type, d.source_kind, d.layer, d.url, d.author
               FROM chunks c JOIN documents d ON d.id = c.doc_id"""
        )

    def get_chunks(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        if not ids:
            return {}
        ph = ",".join("?" for _ in ids)
        rows = self.query(
            f"""SELECT c.id, c.doc_id, c.idx, c.text, c.section, c.page_start, c.page_end,
                       d.title, d.date, d.year, d.doc_type, d.source_kind, d.layer, d.url, d.author
                FROM chunks c JOIN documents d ON d.id = c.doc_id WHERE c.id IN ({ph})""",
            ids,
        )
        return {r["id"]: r for r in rows}

    def stats(self) -> dict[str, Any]:
        d = self.query(
            "SELECT COUNT(*) n, SUM(source_kind='primary') prim, SUM(source_kind='secondary') sec FROM documents"
        )[0]
        c = self.query("SELECT COUNT(*) n FROM chunks")[0]
        return {"documents": d["n"] or 0, "primary_documents": d["prim"] or 0,
                "secondary_documents": d["sec"] or 0, "chunks": c["n"] or 0}

    # -------------------------------------------------------------- conversations
    def create_conversation(self, title: str = "New conversation") -> dict[str, Any]:
        cid, ts = str(uuid.uuid4()), now_iso()
        with self.tx() as c:
            c.execute("INSERT INTO conversations (id,title,created_at,updated_at) VALUES (?,?,?,?)",
                      (cid, title, ts, ts))
        return {"id": cid, "title": title, "created_at": ts, "updated_at": ts}

    def get_conversation(self, cid: str) -> dict[str, Any] | None:
        rows = self.query("SELECT * FROM conversations WHERE id = ?", (cid,))
        return rows[0] if rows else None

    def list_conversations(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,))

    def rename_conversation(self, cid: str, title: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?", (title, now_iso(), cid))

    def delete_conversation(self, cid: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM conversations WHERE id = ?", (cid,))

    def clear_conversation(self, cid: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM messages WHERE conversation_id = ?", (cid,))
            c.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now_iso(), cid))

    def add_message(self, cid: str, role: str, content: str, meta: dict | None = None) -> dict[str, Any]:
        mid, ts = str(uuid.uuid4()), now_iso()
        with self.tx() as c:
            c.execute(
                "INSERT INTO messages (id,conversation_id,role,content,meta,created_at) VALUES (?,?,?,?,?,?)",
                (mid, cid, role, content, json.dumps(meta or {}, ensure_ascii=False), ts),
            )
            c.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (ts, cid))
        return {"id": mid, "role": role, "content": content, "meta": meta or {}, "created_at": ts}

    def get_messages(self, cid: str) -> list[dict[str, Any]]:
        rows = self.query(
            "SELECT id, role, content, meta, created_at FROM messages WHERE conversation_id = ? "
            "ORDER BY created_at, rowid",
            (cid,),
        )
        for r in rows:
            r["meta"] = json.loads(r["meta"] or "{}")
        return rows
