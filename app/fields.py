"""The one place that knows what a "field" is.

Each entry says which REST Countries keys it needs, how to pull display
strings out of the raw record, and how to word the answer. Intent parsing,
the API call (`fields=` query param) and answer text all read from here, so
adding a field is a one-entry change.
"""
from dataclasses import dataclass
from typing import Callable

Record = dict


@dataclass(frozen=True)
class Field:
    name: str
    api_keys: tuple[str, ...]
    singular: str          # "capital"
    plural: str            # "capitals"
    extract: Callable[[Record], list[str]]
    keywords: tuple[str, ...]  # used by the rule-based fallback parser


def _capital(r):
    caps = [c for c in r.get("capitals") or [] if isinstance(c, dict) and c.get("name")]
    caps.sort(key=lambda c: not (c.get("attributes") or {}).get("primary", False))  # stable
    return [c["name"] for c in caps]


def _population(r):
    p = r.get("population")
    return [f"{p:,.0f}"] if isinstance(p, (int, float)) and not isinstance(p, bool) else []


def _currencies(r):
    out = []
    for c in r.get("currencies") or []:
        if not isinstance(c, dict):
            continue
        name, code, sym = c.get("name"), c.get("code"), c.get("symbol")
        if name and sym and code:
            out.append(f"{name} ({sym}, {code})")
        elif name and code:
            out.append(f"{name} ({code})")
        elif name or code:
            out.append(name or code)
    return out


def _languages(r):
    return sorted(l["name"] for l in r.get("languages") or [] if isinstance(l, dict) and l.get("name"))


def _region(r):
    return [r["region"]] if r.get("region") else []


def _subregion(r):
    return [r["subregion"]] if r.get("subregion") else []


def _area(r):
    a = (r.get("area") or {}).get("kilometers")
    return [f"{a:,.0f} km²"] if isinstance(a, (int, float)) else []


def _timezones(r):
    return list(r.get("timezones") or [])


def _borders(r):
    return list(r.get("borders") or [])


def _calling_code(r):
    return [f"+{c}" for c in r.get("calling_codes") or [] if c]


FIELDS: dict[str, Field] = {f.name: f for f in [
    Field("capital", ("capitals",), "capital", "capitals", _capital, ("capital",)),
    Field("population", ("population",), "population", "population", _population,
          ("population", "people", "inhabitants", "populous")),
    Field("currency", ("currencies",), "currency", "currencies", _currencies,
          ("currency", "currencies", "money")),
    Field("languages", ("languages",), "language", "languages", _languages,
          ("language", "languages", "speak", "spoken")),
    Field("region", ("region",), "region", "region", _region,
          ("region", "continent")),
    Field("subregion", ("subregion",), "subregion", "subregion", _subregion,
          ("subregion",)),
    Field("area", ("area.kilometers",), "area", "area", _area,
          ("area", "size", "big", "large")),
    Field("timezones", ("timezones",), "timezone", "timezones", _timezones,
          ("timezone", "timezones", "time zone", "time zones")),
    Field("borders", ("borders",), "neighbouring country (code)",
          "neighbouring countries (codes)", _borders,
          ("border", "borders", "neighbour", "neighbours", "neighbor", "neighbors")),
    Field("calling_code", ("calling_codes",), "calling code", "calling codes", _calling_code,
          ("calling code", "dial", "dialing", "phone code")),
]}

# Asked about a country with no specific field ("tell me about Chile").
OVERVIEW = ("capital", "population", "region", "currency", "languages")

FieldName = str


def api_keys_for(field_names: list[str]) -> list[str]:
    """`response_fields` allowlist: identity keys (to pick the right match) plus what was asked."""
    keys = {"names.common", "names.official", "names.alternates", "codes.alpha_2", "codes.alpha_3"}
    for n in field_names:
        keys.update(FIELDS[n].api_keys)
    return sorted(keys)
