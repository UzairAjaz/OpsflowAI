from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class MemoryStatusRead(BaseModel):
    environment_enabled: bool
    global_enabled: bool
    global_effective: bool
    tenant_enabled: bool | None = None
    enabled: bool
    shadow_mode: bool
    embedding_backend: str
    embedding_model: str
    queue_name: str
    max_results: int
    max_context_chars: int
    postmortem_use_llm: bool


class MemorySwitchUpdate(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=1000)


class MemoryEntryRead(BaseModel):
    memory_id: UUID
    tenant_id: str
    mapping_id: UUID | None = None
    service: str | None = None
    source_type: str
    source_id: str
    title: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    outcome_score: float = 0.0
    status: str = "active"
    similarity: float | None = None
    score: float | None = None
    created_at: datetime
    updated_at: datetime


class MemorySearchResponse(BaseModel):
    items: list[MemoryEntryRead] = Field(default_factory=list)
    total: int = 0


class MemoryRetrievalRead(BaseModel):
    retrieval_id: UUID
    tenant_id: str
    mapping_id: UUID | None = None
    service: str | None = None
    target_type: str
    target_id: str
    query: str
    memory_ids: list[str] = Field(default_factory=list)
    used_in_prompt: bool
    shadow_mode: bool
    created_at: datetime
    memories: list[MemoryEntryRead] = Field(default_factory=list)


class PostmortemRead(BaseModel):
    thread_id: str
    memory_id: UUID
    title: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    generated_at: datetime
    updated_at: datetime


__all__ = [
    "MemoryEntryRead",
    "MemoryRetrievalRead",
    "MemorySearchResponse",
    "MemoryStatusRead",
    "MemorySwitchUpdate",
    "PostmortemRead",
]
