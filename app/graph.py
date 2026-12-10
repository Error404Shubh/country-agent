"""The LangGraph workflow.

    parse_intent ──(country + in scope)──> fetch_country ──> synthesize ──> END
         └────────(otherwise)──────────────────────────────> synthesize

Nodes are built by a factory so the HTTP client and intent parser can be
swapped in tests.
"""
import logging
import time

from langgraph.graph import END, StateGraph

from .answer import build_answer, default_fields, message_for
from .client import CountryClient
from .fields import api_keys_for
from .intent import clean_intent, rule_based_parse
from .state import AgentState, Intent

log = logging.getLogger("countries.graph")


def build_graph(client: CountryClient, llm_parser=None):

    async def parse_intent(state: AgentState) -> AgentState:
        q = state["question"]
        intent, parser = None, "rules"
        if llm_parser is not None:
            try:
                intent, parser = await llm_parser.parse(q), "llm"
            except Exception:
                log.exception("llm intent failed, using rules")
        if intent is None:
            intent = clean_intent(rule_based_parse(q))
        log.info("intent parser=%s country=%r fields=%s in_scope=%s",
                 parser, intent.country, intent.fields, intent.in_scope)
        return {"intent": intent, "parser": parser}

    def route_after_intent(state: AgentState) -> str:
        i: Intent = state["intent"]
        return "fetch_country" if i.in_scope and i.country else "synthesize"

    async def fetch_country(state: AgentState) -> AgentState:
        i = state["intent"]
        keys = api_keys_for(default_fields(i.fields))
        t0 = time.perf_counter()
        res = await client.lookup(i.country, keys)
        log.info("lookup country=%r status=%s ms=%d", i.country, res.status,
                 (time.perf_counter() - t0) * 1000)
        out: AgentState = {"status": res.status}
        if res.record:
            out["record"] = res.record
        if res.candidates:
            out["candidates"] = res.candidates
        return out

    async def synthesize(state: AgentState) -> AgentState:
        i: Intent = state["intent"]
        status = state.get("status")
        if status is None:  # we skipped fetching
            status = "need_country" if i.in_scope else "out_of_scope"
        if status != "ok":
            return {"status": status,
                    "answer": message_for(status, country=i.country, candidates=state.get("candidates")),
                    "data": {}}
        record = state["record"]
        name = record.get("name", {}).get("common") or i.country
        text, data = build_answer(name, record, default_fields(i.fields))
        return {"status": "ok", "answer": text, "data": data}

    g = StateGraph(AgentState)
    g.add_node("parse_intent", parse_intent)
    g.add_node("fetch_country", fetch_country)
    g.add_node("synthesize", synthesize)
    g.set_entry_point("parse_intent")
    g.add_conditional_edges("parse_intent", route_after_intent,
                            {"fetch_country": "fetch_country", "synthesize": "synthesize"})
    g.add_edge("fetch_country", "synthesize")
    g.add_edge("synthesize", END)
    return g.compile()
