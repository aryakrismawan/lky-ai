from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SearchFilters(BaseModel):
    source_kind: list[Literal["primary", "secondary"]] | None = None
    doc_type: list[str] | None = None
    layer: list[Literal["historical", "contemporary"]] | None = None
    year_from: int | None = Field(default=None, ge=1900, le=2100)
    year_to: int | None = Field(default=None, ge=1900, le=2100)

    def as_dict(self) -> dict | None:
        d = {k: v for k, v in self.model_dump().items() if v not in (None, [], "")}
        return d or None


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    conversation_id: str | None = Field(default=None, max_length=64)
    filters: SearchFilters | None = None

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.replace("\x00", "").strip()
        if not v:
            raise ValueError("question must not be empty")
        return v


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=6, ge=1, le=30)
    mode: Literal["hybrid", "semantic", "keyword"] | None = None
    rerank: bool | None = None
    filters: SearchFilters | None = None


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=120)


class ConversationRename(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
