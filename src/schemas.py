from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MatchMethod = Literal[
    "ridgeline_part_number",
    "cross_reference",
    "description",
    "llm",
]


class RFQLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line: int
    as_written: str
    quantity: float | None = None
    unit: str | None = None
    ridgeline_part_number: str | None = None
    match_method: MatchMethod | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    needs_review: bool
    flags: list[str] = Field(default_factory=list)
    note: str | None = None

    @field_validator("line")
    @classmethod
    def positive_integer(cls, value: int) -> int:
        if isinstance(value, bool) or value < 1:
            raise ValueError("line must be a positive integer")
        return value

    @field_validator("as_written")
    @classmethod
    def non_empty_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("as_written must be non-empty")
        return value

    @field_validator("quantity")
    @classmethod
    def numeric_quantity(cls, value: float | None) -> float | None:
        if isinstance(value, bool):
            raise ValueError("quantity must be a number or null")
        return value

    @field_validator("confidence")
    @classmethod
    def numeric_confidence(cls, value: float | None) -> float | None:
        if isinstance(value, bool):
            raise ValueError("confidence must be a number or null")
        return value


class RFQDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rfq_id: str
    customer_id: str | None = None
    customer_name: str | None = None
    lines: list[RFQLine]
    non_item_rows: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def sequential_lines(self) -> "RFQDraft":
        if not self.lines:
            raise ValueError("lines must not be empty")
        for index, line in enumerate(self.lines, start=1):
            if line.line != index:
                raise ValueError("lines must be numbered sequentially")
        return self
