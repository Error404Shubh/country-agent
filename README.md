# Country information agent

Answers questions like *"What currency does Japan use?"* or *"capital and population of Brazil"*
using the public [REST Countries](https://restcountries.com) API. Built with LangGraph + FastAPI.

No auth on the agent itself, and no database, embeddings or RAG, as per the brief.

> **Heads-up on the data source.** The brief points at `restcountries.com/v3.1/name/{country}`.
> That endpoint has been shut down (it now returns a `version_deprecated` error), and its replacement,
> **v5, requires a free API key** (sign up at https://restcountries.com/sign-up). The agent therefore uses v5
> with the key read from `RESTCOUNTRIES_API_KEY`. Callers of *this* service still need no auth.
> The v5 lookup used is `/names.common/{name}` with a fallback to `/name?q={name}`.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # set RESTCOUNTRIES_API_KEY (required); ANTHROPIC_API_KEY is optional
set -a; . ./.env; set +a
uvicorn app.main:app --reload   # http://localhost:8000
pytest
```

```bash
curl -s localhost:8000/ask -H 'content-type: application/json' \
     -d '{"question":"What is the capital and population of Brazil?"}'
```

Deploy: `render.yaml` + `Dockerfile` are included (any container host works; it reads `$PORT`).

## How it works

```
parse_intent ──(in scope + country)──> fetch_country ──> synthesize ──> END
     └──────────(otherwise)──────────────────────────────> synthesize
```

| Node | Job |
|---|---|
| `parse_intent` | Turns the question into `{in_scope, country, fields[]}`. Claude with structured output; keyword rules if there's no key or the call fails. Output is validated against the known field list. |
| `fetch_country` | Looks the country up in REST Countries v5 asking only for the fields needed (`response_fields`). Retries, timeouts, picks the right match among several. |
| `synthesize` | Builds the reply **from the fetched record only**. Also handles every non-happy status. |

The conditional edge exists so that "tell me a joke" or "what's the population?" never reach the network.

### Design decisions

- **The LLM never writes the answer.** It only classifies. Facts come out of the API record via templates, so
  a population figure can't be hallucinated. Cost: replies are plain, not chatty. For this task I think that's the right trade.
- **`app/fields.py` is the single registry** for fields: which API keys, how to extract, how to word it. Adding "demonyms" is one entry.
- **Only needed fields are requested** (`response_fields=`), which also leaves out the huge `names.translations` block.
- **Ambiguity asks, it doesn't guess.** "India" also partially matches "British Indian Ocean Territory"; exact name/code matches win, and several fuzzy matches produce a clarifying question.
- **Partial data is reported, not hidden.** Antarctica has no capital in the dataset; the reply gives the other fields and says that one is missing.
- **Upstream down → say so.** 5xx/timeouts/429 get 2 retries with backoff, then an honest "try again". Never a made-up number.
- **Upstream *refusals* are loud.** 401 (bad key), 403 (quota/frozen) or 410 (version retired) aren't retried and log at ERROR with the response body, because they need a human, not a retry. The user still just sees the "service unavailable" message. This is exactly how the v3.1 shutdown showed up.
- **Fail fast on missing key.** The service refuses to boot without `RESTCOUNTRIES_API_KEY`.
- **LLM down → degraded, not dead.** Falls back to the rule parser (`meta.intent_parser` shows which ran).
- **Input hygiene.** 300-char cap; country names are validated and URL-encoded before they touch a URL; user text is treated as data in the prompt.
- **Cache:** small in-process TTL dict (1h). Country facts barely change. It's per-worker memory, not a database.

### Response shape

```json
{ "answer": "The capital of Brazil is Brasília. The population of Brazil is 212,559,409.",
  "status": "ok",
  "data": { "country": "Brazil", "values": {"capital": ["Brasília"], "population": ["212,559,409"]}, "missing": [] },
  "meta": { "request_id": "…", "intent_parser": "llm", "latency_ms": 412 } }
```
`status` is one of `ok, out_of_scope, need_country, invalid, not_found, ambiguous, upstream_error`.

## In production

What's here: `/healthz`, structured logs with request id/parser/latency, non-root container, timeouts on every outbound call.
What I'd add next: rate limiting at the gateway, metrics (per-status counts, upstream latency, fallback rate),
a shared cache (Redis) if running many replicas, and a nightly check that the REST Countries response shape hasn't changed.

## Known limitations

- **One country per question.** "Compare Spain and Portugal" isn't supported. The graph would need a fan-out node.
- **No follow-ups.** "And its currency?" has no memory; each request is independent (no DB by design).
- **Rule fallback is crude.** It treats leftover words as a country name, so "tell me a joke" becomes a lookup for "joke" and ends as "not found".
- **English only** in the rule parser; the LLM path handles other languages for the question, but answers are English.
- **Depends on a third-party free tier**: monthly quota and a 20 req/10 s edge limit. The 1h cache helps; a paid plan or own mirror would be the next step. The previous API disappearing without notice is itself the argument for the isolated `client.py`.
- **Tests use fixtures** in the v5 shape. One is trimmed from the real v5 demo response (Canada); the rest are hand-written. They never hit the network. Do a live smoke test with your key after deploying.
