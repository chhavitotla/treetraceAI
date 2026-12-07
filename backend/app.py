from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fyp_eta.engine import calculate_event_tree  # noqa: E402
from fyp_eta.ollama_adapter import extract_with_ollama  # noqa: E402
from fyp_eta.textbook_validation import run_all_textbook_validations  # noqa: E402


class AnalyzeRequest(BaseModel):
    scenario: dict[str, Any]


class ExtractRequest(BaseModel):
    text: str = Field(min_length=1)
    model: str = "llama3.2"


app = FastAPI(title="ETA Risk Assessment API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "eta-backend"}


@app.post("/api/analyze")
def analyze(request: AnalyzeRequest) -> dict[str, Any]:
    try:
        return calculate_event_tree(request.scenario)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/extract")
def extract(request: ExtractRequest) -> dict[str, Any]:
    try:
        return extract_with_ollama(request.text, request.model)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/validation")
def validation() -> dict[str, Any]:
    return run_all_textbook_validations()
