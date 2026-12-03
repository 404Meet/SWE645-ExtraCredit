"""Validated LLM output and survey data. Matches the Assignment 3 model."""
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field

Liked = Literal["Students", "Location", "Campus", "Atmosphere", "Dorm Rooms", "Sports"]
Interest = Literal["Friends", "Television", "Internet", "Other"]
Recommendation = Literal["Very Likely", "Likely", "Unlikely"]
Intent = Literal["create", "read", "update", "delete", "continue", "other"]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class SurveyFields(StrictModel):
    first_name: str | None = Field(default=None, min_length=1)
    last_name: str | None = Field(default=None, min_length=1)
    street_address: str | None = Field(default=None, min_length=1)
    city: str | None = Field(default=None, min_length=1)
    state: str | None = Field(default=None, min_length=1)
    zip_code: str | None = Field(default=None, min_length=1)
    telephone: str | None = Field(default=None, min_length=1)
    email: EmailStr | None = None
    survey_date: date | None = None
    liked_most: list[Liked] | None = None
    interest_source: Interest | None = None
    recommendation: Recommendation | None = None
    raffle: str | None = None
    comments: str | None = None

REQUIRED = tuple(k for k in SurveyFields.model_fields if k not in ("raffle", "comments"))

class SearchFilters(StrictModel):
    first_name: str | None = None
    last_name: str | None = None
    city: str | None = None
    state: str | None = None
    email: EmailStr | None = None
    liked_most: list[Liked] | None = None
    interest_source: Interest | None = None
    recommendation: Recommendation | None = None
    date_from: date | None = None
    date_to: date | None = None

class Plan(StrictModel):
    intent: Intent
    fields: SurveyFields = Field(default_factory=SurveyFields)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    survey_id: int | None = Field(default=None, gt=0)
    count_only: bool = False
    clarification: str | None = None


def missing_fields(draft):
    return [k for k in REQUIRED if draft.get(k) is None or draft.get(k) == "" or draft.get(k) == []]
