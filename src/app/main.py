"""FastAPI entry point for the appliance repair assistant."""

from __future__ import annotations

import os
import httpx
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from neo4j.exceptions import Neo4jError, ServiceUnavailable
from openai import APIError
from pydantic import BaseModel, Field
from typing import Literal

from src.generation.answer import AnswerGenerationError, generate_answer
from src.generation.guardrails import assess_intake
from src.generation.scope import choose_manual
from src.retrieval.hybrid import HybridRetriever, Neo4jGraph, ROOT
from src.retrieval.local_graph import LocalGraph
from src.app.identification import identify_models, needs_identification


STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Appliance Repair Assistant", version="0.1.0")


class AssistRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    model: str | None = Field(default=None, max_length=120)
    symptom: str | None = Field(default=None, max_length=500)
    observed_test: str | None = Field(default=None, max_length=500)
    mode: Literal["vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid"] = "hybrid"
    limit: int = Field(default=8, ge=1, le=10)
    generate: bool = True


def graph_source() -> str:
    source = os.environ.get("GRAPH_SOURCE")
    if source:
        if source not in {"csv", "neo4j"}:
            raise ValueError("GRAPH_SOURCE must be csv or neo4j")
        return source
    return "neo4j" if os.environ.get("NEO4J_PASSWORD") else "csv"


def llm_provider() -> str | None:
    provider = os.environ.get("LLM_PROVIDER")
    if provider:
        if provider not in {"ollama", "openai"}:
            raise ValueError("LLM_PROVIDER must be ollama or openai")
        return provider
    return "openai" if os.environ.get("OPENAI_API_KEY") else None


@lru_cache(maxsize=1)
def get_retriever() -> HybridRetriever:
    graph = Neo4jGraph.from_environment() if graph_source() == "neo4j" else LocalGraph()
    return HybridRetriever(graph=graph)


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/app.css")
def css():
    return FileResponse(STATIC / "app.css", media_type="text/css")


@app.get("/app.js")
def javascript():
    return FileResponse(STATIC / "app.js", media_type="text/javascript")


@app.get("/api/health")
def health():
    return {"status": "ok", "graph_source": graph_source(),
            "llm_configured": llm_provider() is not None,
            "llm_provider": llm_provider(),
            "index_available": (ROOT / "data/vector_dataset/index.faiss").exists()}


@app.post("/api/assist")
def assist(request: AssistRequest):
    search_question = " ".join(filter(None, (request.model, request.symptom, request.question)))
    try:
        hits = get_retriever().search(search_question, mode=request.mode, limit=request.limit)
    except (ValueError, OSError, Neo4jError, ServiceUnavailable) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    hits = choose_manual(hits, request.question, request.model or "")
    answer = None
    answer_status = "skipped"
    answer_error = None
    intake = assess_intake(request.model, request.symptom, request.observed_test,
                           hits[0] if hits else None)
    if needs_identification(request.model, get_retriever().metadata):
        intake = {**intake, "status": "needs_details",
                  "message": "Please identify the appliance model before requesting "
                             "model-specific repair steps. Candidate models are shown below."}
    identification = None
    if intake["status"] != "ready":
        identification = identify_models(request.model, get_retriever().metadata)
    if request.generate:
        if intake["status"] != "ready":
            answer_status = intake["status"]
            answer_error = intake["message"]
        elif llm_provider() is None:
            answer_status = "unconfigured"
        else:
            try:
                answer_hits = get_retriever().answer_context(
                    hits, expand_manual=True)
                seen = {hit["graph_step_id"] for hit in hits}
                hits = hits + [hit for hit in answer_hits if hit["graph_step_id"] not in seen]
                answer = generate_answer(request.question, answer_hits,
                                         provider=llm_provider(), intake=intake)
                answer_status = answer.get("status", "generated")
            except (httpx.ConnectError, httpx.TimeoutException):
                answer_status = "llm_unavailable"
                answer_error = "The local LLM service is unavailable. Start Ollama and retry; manual evidence is shown below."
            except (AnswerGenerationError, APIError, httpx.HTTPError):
                answer_status = "failed"
                answer_error = "The LLM did not produce a validated answer. Manual evidence is shown below."
    return {"question": request.question, "mode": request.mode,
            "graph_source": graph_source(), "answer_status": answer_status,
            "answer_error": answer_error, "answer": answer, "sources": hits,
            "intake": intake, "model_identification": identification}
