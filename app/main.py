import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .client import CountryClient
from .config import load_settings
from .graph import build_graph
from .intent import LLMIntentParser

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("countries.api")
STATIC = Path(__file__).resolve().parent.parent / "static"


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=300)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = load_settings()
    if not s.countries_api_key:
        # REST Countries v5 requires a key. Fail at boot, not on the first request.
        raise RuntimeError("RESTCOUNTRIES_API_KEY is not set (free key: https://restcountries.com/sign-up)")
    client = CountryClient(s)
    parser = LLMIntentParser(s.intent_model, s.anthropic_api_key) if s.anthropic_api_key else None
    if parser is None:
        log.warning("ANTHROPIC_API_KEY not set: using rule-based intent parser")
    app.state.graph = build_graph(client, parser)
    app.state.llm_enabled = parser is not None
    yield
    await client.aclose()


app = FastAPI(title="Country Information Agent", lifespan=lifespan)


@app.get("/healthz")
async def healthz(request: Request):
    return {"ok": True, "intent_parser": "llm" if request.app.state.llm_enabled else "rules"}


@app.post("/ask")
async def ask(body: AskRequest, request: Request):
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "question is empty")
    rid = uuid.uuid4().hex[:8]
    t0 = time.perf_counter()
    try:
        state = await request.app.state.graph.ainvoke({"question": question})
    except Exception:
        log.exception("graph failed rid=%s", rid)
        raise HTTPException(500, "internal error")
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("ask rid=%s status=%s parser=%s ms=%d", rid, state["status"], state["parser"], ms)
    return {"answer": state["answer"], "status": state["status"], "data": state["data"],
            "meta": {"request_id": rid, "intent_parser": state["parser"], "latency_ms": ms}}


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")
