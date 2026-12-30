from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchInput(StrictModel):
    origin: str = Field(pattern=r"^[A-Z]{3}$")
    destination: str = Field(pattern=r"^[A-Z]{3}$")
    departure_date: str
    passengers: int = Field(ge=1, le=6)

    @model_validator(mode="after")
    def valid_route(self):
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if date.fromisoformat(self.departure_date) <= date.today():
            raise ValueError("departure_date must be a future ISO date")
        return self


class Offer(StrictModel):
    offer_id: str
    origin: str
    destination: str
    departure_date: str
    passengers: int
    total_minor: int = Field(ge=0)
    currency: Literal["EUR"]
    version: int
    fare_brand: str
    cabin_bag_kg: int
    checked_bag_kg: int
    self_transfer: bool
    connection_minutes: int | None
    refundable: bool
    warnings: list[str]


class ToolResult(StrictModel):
    status: Literal["ok", "error"]
    data: dict = Field(default_factory=dict)
    code: str | None = None
    message: str | None = None
    retryable: bool = False


class DomainError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        self.code, self.message, self.retryable = code, message, retryable
        super().__init__(message)

