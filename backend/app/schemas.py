"""Pydantic request / response contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

Filiere = Literal[
    "IATD",
    "GED",
    "CIVIL",
    "GEE",
    "GIP",
    "GI-ILSI",
    "GME",
    "GMP",
    "GMS",
    "GM-CISM",
    "UNKNOWN",
]

DocumentStatus = Literal["waiting", "running", "indexed", "error"]
MetadataMode = Literal["auto", "manual"]


# --------------------------------------------------------------------------- #
# Authentication and users
# --------------------------------------------------------------------------- #


class LoginRequest(BaseModel):
    email: str
    password: str


class UserPublic(BaseModel):
    id: int
    name: str
    role: Literal["admin", "user"]
    email: str
    created_at: datetime


class UserCreate(BaseModel):
    name: str
    email: str
    password: str
    role: Literal["admin", "user"] = "user"


class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None
    role: Optional[Literal["admin", "user"]] = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #


class DocumentCreate(BaseModel):
    name: str
    filiere: Filiere
    encadrant: str
    author: str
    year: int
    company: Optional[str] = None
    status: DocumentStatus = "waiting"
    metadata_mode: MetadataMode = "auto"


class DocumentUpdate(BaseModel):
    name: Optional[str] = None
    filiere: Optional[Filiere] = None
    encadrant: Optional[str] = None
    author: Optional[str] = None
    year: Optional[int] = None
    company: Optional[str] = None
    status: Optional[DocumentStatus] = None
    metadata_mode: Optional[MetadataMode] = None


class DocumentMetadataPatch(BaseModel):
    name: Optional[str] = None
    author: Optional[str] = None
    year: Optional[int] = None
    filiere: Optional[str] = None
    encadrant: Optional[str] = None
    company: Optional[str] = None
    keywords: Optional[list[str] | str] = None
    validated: Optional[bool] = None


class DocumentOut(BaseModel):
    id: int
    name: str
    filiere: Filiere
    encadrant: str
    author: str
    year: int
    company: Optional[str] = None
    status: DocumentStatus
    metadata_mode: MetadataMode = "auto"
    uploaded_by: Optional[int] = None
    file_path: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    sha256: Optional[str] = None
    uploaded_at: datetime


# --------------------------------------------------------------------------- #
# Histories and messages
# --------------------------------------------------------------------------- #


class HistoryCreate(BaseModel):
    titre: Optional[str] = None


class HistoryUpdate(BaseModel):
    titre: str


class HistoryOut(BaseModel):
    id: int
    titre: str
    creation_date: datetime
    user_id: int


class CitationOut(BaseModel):
    id: int
    document_id: Optional[int] = None
    document1: str
    filiere: Optional[Filiere] = None
    encadrant: Optional[str] = None
    page: Optional[int] = None


class MessageOut(BaseModel):
    id: int
    id_history: int
    date_creation: datetime
    message: str
    sender: Literal["human", "ai"]
    meta_data: Optional[int] = None
    citation: Optional[CitationOut] = None


class MessageUpdate(BaseModel):
    message: str


# --------------------------------------------------------------------------- #
# Chat
# --------------------------------------------------------------------------- #


class ChatTurn(BaseModel):
    sender: Literal["human", "ai"]
    message: str


class ChatRequest(BaseModel):
    message: str
    history_id: Optional[int] = None
    top_k: int = 6
    history: Optional[list[ChatTurn]] = None
    # "baseline" keeps the pre-decision pipeline, useful for A/B testing.
    mode: Literal["auto", "baseline", "decision"] = "auto"


class RetrievedChunk(BaseModel):
    id: str
    text: str
    metadata: dict = Field(default_factory=dict)
    distance: Optional[float] = None
    score: Optional[float] = None


class ChatAnswerResponse(BaseModel):
    message: str
    answer: str
    top_k: int
    results: list[RetrievedChunk]
    history_id: Optional[int] = None
    model: Optional[str] = None
    user_message: Optional[MessageOut] = None
    answer_message: Optional[MessageOut] = None
    # Decision-layer diagnostics; null on the baseline path.
    route: Optional[str] = None
    standalone_query: Optional[str] = None
    sufficient: Optional[bool] = None
