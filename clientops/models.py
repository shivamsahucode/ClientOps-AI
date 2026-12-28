from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Scenario = (
    Literal["release", "dependency", "thin"] | Annotated[str, Field(pattern=r"^live:[0-9a-f]{32}$")]
)
Verdict = Literal[
    "checkout_failure", "release_config", "shared_dependency", "insufficient_evidence"
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Incident(Strict):
    @field_validator("ticket")
    @classmethod
    def mask_ticket(cls, value):
        from .hardening import redact

        return redact(value)

    scenario: Scenario
    ticket: str = Field(min_length=1, max_length=1500)


class Evidence(Strict):
    id: str = Field(max_length=112)
    source: Literal["obs", "deploy"]
    signal: str = Field(max_length=80)
    detail: str = Field(max_length=500)


class Review(Strict):
    verdict: Verdict
    evidence_ids: list[str] = Field(max_length=10)
    reason: str = Field(max_length=500)
    next_check: str = Field(max_length=500)


class ReviewInput(Strict):
    evidence: list[Evidence] = Field(max_length=20)
    hypothesis: Review


class Report(Strict):
    internal: str
    customer_draft: str
