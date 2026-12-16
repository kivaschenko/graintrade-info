from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl


class PipelineTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID = Field(default_factory=uuid4)
    task_type: Literal["marketplace.tripoli.collect"]
    schema_version: int = Field(default=1, ge=1)
    source: Literal["tripoli.land"]
    scheduled_at: AwareDatetime
    parameters: dict[str, Any] = Field(default_factory=dict)


class TripoliOffer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=300)
    source_url: HttpUrl
    title: str = Field(min_length=1)
    seller: str | None = None
    location: str | None = None
    quantity_text: str | None = None
    price_amount: Decimal | None = Field(default=None, ge=0)
    price_currency: str | None = None
    published_at_text: str | None = None
    extracted_at: datetime
