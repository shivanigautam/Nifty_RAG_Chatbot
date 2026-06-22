"""FastAPI entrypoint.

Endpoints:
  GET  /health         -> liveness
  POST /run-ingestion  -> trigger the ingestion pipeline (runs in background)
  POST /chat           -> ask the agentic RAG chatbot
  GET  /                -> minimal chat UI
"""
import logging
import os

from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.agent.router import answer
from app.config import settings
from app.ingestion.pipeline import run as run_pipeline

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Nifty 50 RAG Chatbot", version="1.0.0")

_UI_PATH = os.path.join(os.path.dirname(__file__), "ui", "index.html")


class ChatRequest(BaseModel):
    message: str


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/run-ingestion")
def run_ingestion(background: BackgroundTasks) -> dict:
    """Kicks off ingestion in the background so the request returns immediately."""
    background.add_task(run_pipeline, "api")
    return {"status": "started", "detail": "Ingestion running in background. Check /health and logs."}


@app.post("/run-ingestion-sync")
def run_ingestion_sync() -> dict:
    """Runs ingestion synchronously and returns the run summary (handy for demos)."""
    return run_pipeline("api-sync")


@app.post("/chat")
def chat(req: ChatRequest) -> dict:
    import time
    t0 = time.perf_counter()
    result = answer(req.message)
    result["elapsed_seconds"] = round(time.perf_counter() - t0, 2)
    return result


@app.get("/")
def index() -> FileResponse:
    return FileResponse(_UI_PATH)