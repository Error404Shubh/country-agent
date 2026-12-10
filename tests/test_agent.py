import httpx
import pytest
import respx

from app.client import CountryClient
from app.config import Settings
from app.graph import build_graph
from tests import fixtures as fx

BASE = "https://restcountries.test/countries/v5"
SETTINGS = Settings(base_url=BASE, countries_api_key="test-key", retries=1, cache_ttl_s=60)


@pytest.fixture
def mock():
    with respx.mock(assert_all_called=False) as m:
        yield m


@pytest.fixture
def graph():
    return build_graph(CountryClient(SETTINGS), llm_parser=None)


async def ask(graph, q):
    return await graph.ainvoke({"question": q})


def exact(mock, name):
    return mock.get(host="restcountries.test", path=f"/countries/v5/names.common/{name}")


def search(mock):
    return mock.get(host="restcountries.test", path="/countries/v5/name")


def body(*records):
    return httpx.Response(200, json={"data": {"objects": list(records), "meta": {"total": len(records)}}})


def serve(mock, name, *records):
    exact(mock, name).mock(return_value=body(*records))


def everything_404(mock):
    mock.get(host="restcountries.test").mock(return_value=httpx.Response(404, json={"errors": []}))


async def test_population(graph, mock):
    serve(mock, "Germany", fx.GERMANY)
    s = await ask(graph, "What is the population of Germany?")
    assert s["status"] == "ok"
    assert s["answer"] == "The population of Germany is 83,240,525."


async def test_currency(graph, mock):
    serve(mock, "Japan", fx.JAPAN)
    s = await ask(graph, "What currency does Japan use?")
    assert "Japanese yen (¥, JPY)" in s["answer"]


async def test_two_fields(graph, mock):
    serve(mock, "Brazil", fx.BRAZIL)
    s = await ask(graph, "What is the capital and population of Brazil?")
    assert s["data"]["values"] == {"capital": ["Brasília"], "population": ["212,559,409"]}
    assert "Brasília" in s["answer"] and "212,559,409" in s["answer"]


async def test_only_requested_keys_are_requested(graph, mock):
    route = exact(mock, "Brazil").mock(return_value=body(fx.BRAZIL))
    await ask(graph, "capital of Brazil")
    sent = route.calls[0].request.url.params["response_fields"].split(",")
    assert "capitals" in sent and "currencies" not in sent
    assert route.calls[0].request.headers["authorization"] == "Bearer test-key"


async def test_overview_when_no_field(graph, mock):
    serve(mock, "Japan", fx.JAPAN)
    s = await ask(graph, "Tell me about Japan")
    assert set(s["data"]["values"]) == {"capital", "population", "region", "currency", "languages"}


async def test_partial_data(graph, mock):
    serve(mock, "Antarctica", fx.ANTARCTICA)
    s = await ask(graph, "capital and population of Antarctica")
    assert "1,000" in s["answer"]
    assert s["data"]["missing"] == ["capital"]
    assert "no capital listed" in s["answer"]


async def test_multiple_capitals(graph, mock):
    serve(mock, "South Africa", fx.SOUTH_AFRICA)
    s = await ask(graph, "capital of South Africa")
    assert s["answer"] == "The capitals of South Africa are Pretoria, Bloemfontein, and Cape Town."


async def test_unknown_country(graph, mock):
    everything_404(mock)
    s = await ask(graph, "population of Atlantis")
    assert s["status"] == "not_found" and "Atlantis" in s["answer"]


async def test_exact_match_beats_partial(graph, mock):
    exact(mock, "India").mock(return_value=body())          # 200 with no objects also counts as a miss
    search(mock).mock(return_value=body(fx.BIOT, fx.INDIA))
    s = await ask(graph, "capital of India")
    assert "New Delhi" in s["answer"]


async def test_ambiguous_asks_instead_of_guessing(graph, mock):
    exact(mock, "Guine").mock(return_value=httpx.Response(404))
    search(mock).mock(return_value=body(*fx.GUINEAS))
    s = await ask(graph, "capital of Guine")
    assert s["status"] == "ambiguous"
    assert "Guinea-Bissau" in s["answer"]


async def test_upstream_down_does_not_invent_answer(graph, mock):
    mock.get(host="restcountries.test").mock(return_value=httpx.Response(503))
    s = await ask(graph, "population of Germany")
    assert s["status"] == "upstream_error"
    assert "83" not in s["answer"]


async def test_timeout_then_success_is_retried(graph, mock):
    route = exact(mock, "Japan")
    route.side_effect = [httpx.ConnectTimeout("slow"), body(fx.JAPAN)]
    s = await ask(graph, "capital of Japan")
    assert "Tokyo" in s["answer"]


async def test_out_of_scope(graph, mock):
    s = await ask(graph, "Write me a poem about the sea and sailing ships at dawn")
    assert s["status"] == "out_of_scope"


async def test_no_country(graph, mock):
    s = await ask(graph, "what is the population")
    assert s["status"] == "need_country"


@pytest.mark.parametrize("bad", ["../../etc/passwd", "a/b", "Germany?fields=x", "x" * 200, "12345", ""])
async def test_client_rejects_names_that_could_alter_the_url(mock, bad):
    res = await CountryClient(SETTINGS).lookup(bad, ["name"])
    assert res.status == "invalid"
    assert not mock.calls


async def test_path_characters_in_question_cannot_escape(graph, mock):
    everything_404(mock)
    s = await ask(graph, "population of ../../etc/passwd")
    assert s["status"] == "not_found"
    assert all("/etc/" not in str(c.request.url) for c in mock.calls)


async def test_cache_avoids_second_call(graph, mock):
    route = exact(mock, "Germany").mock(return_value=body(fx.GERMANY))
    await ask(graph, "capital of Germany")
    await ask(graph, "capital of Germany")
    assert route.call_count == 1


class BrokenLLM:
    async def parse(self, q):
        raise RuntimeError("api down")


async def test_llm_failure_falls_back_to_rules(mock):
    g = build_graph(CountryClient(SETTINGS), llm_parser=BrokenLLM())
    serve(mock, "Japan", fx.JAPAN)
    s = await ask(g, "capital of Japan")
    assert s["parser"] == "rules" and "Tokyo" in s["answer"]


async def test_bad_key_is_upstream_error_not_not_found(graph, mock):
    mock.get(host="restcountries.test").mock(return_value=httpx.Response(401, json={"errors": [{"code": "auth.invalid"}]}))
    s = await ask(graph, "capital of Japan")
    assert s["status"] == "upstream_error"


async def test_retired_version_is_upstream_error(graph, mock):
    mock.get(host="restcountries.test").mock(return_value=httpx.Response(410))
    s = await ask(graph, "capital of Japan")
    assert s["status"] == "upstream_error"


async def test_unexpected_body_shape_is_upstream_error(graph, mock):
    mock.get(host="restcountries.test").mock(return_value=httpx.Response(200, json={"success": False, "data": None}))
    s = await ask(graph, "capital of Japan")
    assert s["status"] == "upstream_error"


async def test_calling_code_and_area(graph, mock):
    serve(mock, "Germany", fx.GERMANY)
    s = await ask(graph, "calling code and area of Germany")
    assert "+49" in s["answer"] and "357,114 km²" in s["answer"]


# Trimmed from the real v5 demo-key response for Canada (https://api.restcountries.com, key rc_live_demo).
CANADA_REAL = {
    "names": {"alternates": [], "common": "Canada", "official": "Canada"},
    "codes": {"alpha_2": "CA", "alpha_3": "CAN"},
    "capitals": [{"attributes": {"primary": True}, "coordinates": {"lat": 45.42, "lng": -75.7}, "name": "Ottawa"}],
    "region": "Americas", "subregion": "North America",
    "area": {"kilometers": 9984670, "miles": 3855101.1}, "borders": ["USA"], "calling_codes": ["1"],
    "currencies": [{"code": "CAD", "name": "Canadian dollar", "symbol": "$"}],
    "languages": [{"bcp47": "en", "iso639_3": "eng", "name": "English", "native_name": "English"},
                  {"bcp47": "fr", "iso639_3": "fra", "name": "French", "native_name": "français"}],
}


async def test_real_v5_demo_shape(graph, mock):
    serve(mock, "Canada", CANADA_REAL)
    s = await ask(graph, "Tell me about Canada")
    assert "Ottawa" in s["answer"]
    assert "Canadian dollar ($, CAD)" in s["answer"]
    assert "English and French" in s["answer"]


async def test_verb_agrees_with_count(graph, mock):
    serve(mock, "Germany", fx.GERMANY)
    s = await ask(graph, "languages of Germany")
    assert s["answer"] == "The language of Germany is German."
    serve(mock, "Canada", CANADA_REAL)
    s = await ask(graph, "languages of Canada")
    assert s["answer"] == "The languages of Canada are English and French."
