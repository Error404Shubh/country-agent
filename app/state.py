from typing import Literal, TypedDict

from pydantic import BaseModel, Field


class Intent(BaseModel):
    """What the user wants. This is the only thing the LLM is allowed to produce."""
    in_scope: bool = Field(description="True if the question is about a country's facts.")
    country: str | None = Field(default=None, description="Country name as written by the user.")
    fields: list[str] = Field(default_factory=list,
                              description="Requested fields; empty means a general overview.")


Status = Literal["ok", "out_of_scope", "need_country", "invalid", "not_found",
                 "ambiguous", "upstream_error"]


class AgentState(TypedDict, total=False):
    question: str
    intent: Intent
    parser: str            # "llm" | "rules" – which intent path produced `intent`
    status: Status
    record: dict
    candidates: list[str]
    answer: str
    data: dict
