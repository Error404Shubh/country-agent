"""Answer synthesis. Text is built only from the fetched record, never from
model memory, so every number in a reply can be traced to the API response."""
from .fields import FIELDS, OVERVIEW


def build_answer(country: str, record: dict, field_names: list[str]) -> tuple[str, dict]:
    values: dict[str, list[str]] = {}
    missing: list[str] = []
    sentences: list[str] = []

    for name in field_names:
        f = FIELDS[name]
        vals = f.extract(record)
        if not vals:
            missing.append(name)
            continue
        values[name] = vals
        label = f.plural if len(vals) > 1 else f.singular
        verb = "are" if len(vals) > 1 else "is"
        sentences.append(f"The {label} of {country} {verb} {_join(vals)}.")

    for name in missing:
        sentences.append(f"The data source has no {FIELDS[name].singular} listed for {country}.")

    return " ".join(sentences), {"country": country, "values": values, "missing": missing}


def _join(vals: list[str]) -> str:
    if len(vals) <= 2:
        return " and ".join(vals)
    return ", ".join(vals[:-1]) + ", and " + vals[-1]


HELP = ("I answer factual questions about countries: capital, population, currency, "
        "languages, region, area, time zones, borders and calling code. "
        "For example: \"What currency does Japan use?\"")


def message_for(status: str, *, country: str | None = None, candidates: list[str] | None = None) -> str:
    if status == "out_of_scope":
        return HELP
    if status == "need_country":
        return "Which country do you mean?"
    if status == "invalid":
        return "That doesn't look like a country name. Could you check the spelling?"
    if status == "not_found":
        return (f"I couldn't find a country called \"{country}\". "
                "Check the spelling, or try the full English name.")
    if status == "ambiguous":
        return f"\"{country}\" matches more than one place: {', '.join(candidates or [])}. Which one do you mean?"
    if status == "upstream_error":
        return ("The country data service isn't responding right now, and I won't guess. "
                "Please try again in a moment.")
    raise ValueError(status)


def default_fields(requested: list[str]) -> list[str]:
    return requested or list(OVERVIEW)
