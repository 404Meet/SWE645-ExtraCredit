"""MCP interface over the same CRUD functions used by the original REST API."""
from datetime import date
from fastmcp import FastMCP
from fastapi import HTTPException
from sqlmodel import Session
from pydantic import BaseModel, ConfigDict
from app.database import engine
from app.models import SurveyCreate, SurveyUpdate, SurveyRead
from app.routes import surveys as crud

mcp = FastMCP("Student Survey Tools")


def serialize(survey):
    return SurveyRead.model_validate(survey).model_dump(mode="json")


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: str | None = None
    last_name: str | None = None
    city: str | None = None
    state: str | None = None
    email: str | None = None
    liked_most: list[str] | None = None
    interest_source: str | None = None
    recommendation: str | None = None
    date_from: date | None = None
    date_to: date | None = None


@mcp.tool
def create_survey(data: SurveyCreate) -> dict:
    """Create a survey with validated fields. Invoke only after the user confirms the complete draft."""
    with Session(engine) as session:
        return {"survey": serialize(crud.create_survey(data, session))}


@mcp.tool
def list_surveys() -> dict:
    """Return all existing surveys, newest ID first, along with the total count."""
    with Session(engine) as session:
        rows = [serialize(row) for row in crud.get_surveys(session)]
        return {"surveys": rows, "count": len(rows)}


@mcp.tool
def get_survey_by_id(survey_id: int) -> dict:
    """Retrieve one exact survey by its numeric ID. Return found=false if it does not exist."""
    with Session(engine) as session:
        try:
            return {"found": True, "survey": serialize(crud.get_survey(survey_id, session))}
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return {"found": False, "survey": None}


@mcp.tool
def search_surveys(filters: SearchFilters) -> dict:
    """Find surveys by name, email, location, preferences, recommendation or inclusive date range. All filters are ANDed; all requested liked options must match."""
    def same(actual, expected):
        return actual is not None and str(actual).casefold() == str(expected).casefold()

    def matches(row):
        for key in ("first_name", "last_name", "city", "state", "email", "interest_source", "recommendation"):
            expected = getattr(filters, key)
            if expected is not None and not same(getattr(row, key), expected):
                return False
        if filters.liked_most and not set(v.casefold() for v in filters.liked_most).issubset(v.casefold() for v in row.liked_most):
            return False
        if filters.date_from and row.survey_date < filters.date_from:
            return False
        if filters.date_to and row.survey_date > filters.date_to:
            return False
        return True

    with Session(engine) as session:
        rows = [serialize(row) for row in crud.get_surveys(session) if matches(row)]
        return {"surveys": rows, "count": len(rows)}


@mcp.tool
def update_survey(survey_id: int, changes: dict, expected: dict) -> dict:
    """Apply only supplied fields to a survey after confirmation. expected is the previously displayed survey snapshot; reject stale records."""
    with Session(engine) as session:
        # Lock the row on MySQL while comparing and writing.
        from sqlmodel import select
        from app.models import Survey
        row = session.exec(select(Survey).where(Survey.id == survey_id).with_for_update()).first()
        if row is None or serialize(row) != expected:
            raise ValueError("Survey changed or no longer exists; search again before updating.")
        if not changes or not set(changes).issubset(SurveyUpdate.model_fields):
            raise ValueError("Provide valid survey fields to update.")
        current = serialize(row)
        current.pop("id")
        data = SurveyUpdate.model_validate({**current, **changes})
        return {"survey": serialize(crud.update_survey(survey_id, data, session))}


@mcp.tool
def delete_survey(survey_id: int, expected: dict) -> dict:
    """Delete the selected survey only after explicit approval. Reject if the confirmed snapshot is stale."""
    with Session(engine) as session:
        from sqlmodel import select
        from app.models import Survey
        row = session.exec(select(Survey).where(Survey.id == survey_id).with_for_update()).first()
        if row is None or serialize(row) != expected:
            raise ValueError("Survey changed or no longer exists; search again before deleting.")
        crud.delete_survey(survey_id, session)
        return {"deleted": True, "survey_id": survey_id}
