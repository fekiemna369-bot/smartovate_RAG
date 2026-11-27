"""FastAPI backend exposing the RAG engine.

Routes are prefixed with ``/api`` so that, in AWS, the load balancer can
send ``/api/*`` to this service and everything else to the Streamlit UI.

    GET  /api/health   liveness probe (no AWS call)
    POST /api/search   semantic search only (US 3.1)
    POST /api/chat     full RAG answer with sources (US 3.2)
"""

import logging
import time
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import get_settings
from .errors import ConfigurationError, UpstreamTimeoutError, UpstreamUnavailableError
from .logging_config import configure_logging
from .rag import RagService

configure_logging(get_settings().log_level)
logger = logging.getLogger("smartovate_rag.api")


# --- schemas ----------------------------------------------------------------
class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=10_000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=50)
    top_k: int | None = Field(default=None, ge=1, le=20)


class SourceOut(BaseModel):
    id: int
    filename: str
    source: str
    url: str
    snippet: str
    score: float
    cited: bool


class ChatResponse(BaseModel):
    answer: str
    answered_from_context: bool
    sources: list[SourceOut]
    model_id: str
    latency_ms: int


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    top_k: int | None = Field(default=None, ge=1, le=20)


class SearchHit(BaseModel):
    text: str
    source: str
    filename: str
    chunk_index: int
    score: float


class SearchResponse(BaseModel):
    hits: list[SearchHit]
    latency_ms: int


# --- dependencies -------------------------------------------------------------
@lru_cache
def get_rag_service() -> RagService:
    """Build the service once per process (clients are reused)."""
    from .factory import build_rag_service

    return build_rag_service(get_settings())


# --- application --------------------------------------------------------------
app = FastAPI(
    title="Smartovate RAG API",
    version=__version__,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
router = APIRouter(prefix="/api")


@app.exception_handler(UpstreamTimeoutError)
async def timeout_handler(_: Request, exc: UpstreamTimeoutError) -> JSONResponse:
    logger.error("Upstream timeout: %s", exc)
    return JSONResponse(
        status_code=504,
        content={"detail": "Le service de recherche a mis trop de temps à répondre."},
    )


@app.exception_handler(UpstreamUnavailableError)
async def unavailable_handler(_: Request, exc: UpstreamUnavailableError) -> JSONResponse:
    logger.error("Upstream unavailable: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Service temporairement surchargé, réessayez."},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(ConfigurationError)
async def configuration_handler(_: Request, exc: ConfigurationError) -> JSONResponse:
    logger.error("Configuration error: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": f"Service mal configuré : {exc}"},
    )


@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    if request.url.path != "/api/health":
        logger.info(
            "%s %s -> %d (%.0f ms)",
            request.method, request.url.path, response.status_code, elapsed_ms,
        )
    return response


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.post("/search", response_model=SearchResponse)
def search(
    request: SearchRequest, service: RagService = Depends(get_rag_service)
) -> SearchResponse:
    started = time.perf_counter()
    chunks = service.retrieve(request.question, request.top_k)
    return SearchResponse(
        hits=[SearchHit(**chunk.__dict__) for chunk in chunks],
        latency_ms=int((time.perf_counter() - started) * 1000),
    )


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest, service: RagService = Depends(get_rag_service)
) -> ChatResponse:
    started = time.perf_counter()
    result = service.answer(
        request.question,
        history=[message.model_dump() for message in request.history],
        top_k=request.top_k,
    )
    return ChatResponse(
        answer=result.answer,
        answered_from_context=result.answered_from_context,
        sources=[SourceOut(**source.__dict__) for source in result.sources],
        model_id=result.model_id,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )


app.include_router(router)
