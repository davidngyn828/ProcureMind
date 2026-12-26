import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class WeightsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: Decimal = Field(Decimal("0.60"), ge=0, le=1)
    delivery: Decimal = Field(Decimal("0.20"), ge=0, le=1)
    warranty: Decimal = Field(Decimal("0.10"), ge=0, le=1)
    payment: Decimal = Field(Decimal("0.10"), ge=0, le=1)

    @model_validator(mode="after")
    def sums_to_one(self):
        if self.price + self.delivery + self.warranty + self.payment != 1:
            raise ValueError("Weights must add up to 1")
        return self

    def as_json(self) -> dict[str, str]:
        return {k: str(v) for k, v in self.model_dump().items()}


class RequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0, le=1_000_000)
    min_ram_gb: int = Field(ge=0, le=100_000)
    min_storage_gb: int = Field(ge=0, le=1_000_000)
    min_warranty_months: int = Field(ge=0, le=1200)
    budget_per_unit: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    # The currencies parsing.parse_currency can read from a quote.
    currency: str = Field(pattern="^(?i:usd|eur|gbp)$")
    max_delivery_days: int | None = Field(None, gt=0, le=3650)
    weights: WeightsIn = Field(default_factory=WeightsIn)

    @field_validator("currency")
    @classmethod
    def upper(cls, value: str) -> str:
        return value.upper()

    def columns(self) -> dict:
        data = self.model_dump(exclude={"weights"})
        return {**data, "weights": self.weights.as_json()}


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    pages: int


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    created_at: datetime


class RequestOut(BaseModel):
    id: uuid.UUID
    created_by: uuid.UUID
    status: str
    title: str
    quantity: int
    min_ram_gb: int
    min_storage_gb: int
    min_warranty_months: int
    budget_per_unit: Decimal
    currency: str
    max_delivery_days: int | None
    weights: dict[str, str]
    documents: list[DocumentOut]
    runs: list[RunSummary]
