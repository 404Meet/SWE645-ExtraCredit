"""Live MCP integration smoke test. Run against a disposable local SQLite database only."""
import asyncio
import os
from uuid import uuid4
from fastmcp import Client

async def main():
    if os.environ.get("ALLOW_TEST_WRITES") != "yes":
        raise SystemExit("Set ALLOW_TEST_WRITES=yes only when using a disposable database.")
    async with Client(os.getenv("MCP_URL", "http://127.0.0.1:8000/mcp/")) as client:
        def unpack(result):
            data = result.structured_content
            assert isinstance(data, dict), result
            return data.get("result", data)
        async def call(name, **kwargs): return unpack(await client.call_tool(name, kwargs))
        names = {t.name for t in await client.list_tools()}
        assert {"create_survey", "list_surveys", "get_survey_by_id", "search_surveys", "update_survey", "delete_survey"} <= names
        email = f"test-{uuid4().hex[:8]}@example.com"
        data = dict(first_name="Test", last_name="Survey", street_address="100 Example St", city="Fairfax", state="VA", zip_code="22030", telephone="555-0100", email=email, survey_date="2026-12-02", liked_most=["Dorm Rooms"], interest_source="Friends", recommendation="Very Likely")
        row = (await call("create_survey", data=data))["survey"]
        sid = row["id"]
        try:
            assert (await call("get_survey_by_id", survey_id=sid))["survey"] == row
            assert (await call("search_surveys", filters={"email":email}))["count"] == 1
            assert any(r["id"] == sid for r in (await call("list_surveys"))["surveys"])
            row = (await call("update_survey", survey_id=sid, changes={"recommendation":"Likely"}, expected=row))["survey"]
            assert row["recommendation"] == "Likely"
        finally:
            current = await call("get_survey_by_id", survey_id=sid)
            if current["found"]: assert (await call("delete_survey", survey_id=sid, expected=current["survey"]))["deleted"]
        assert not (await call("get_survey_by_id", survey_id=sid))["found"]
    print("All six live MCP tools passed")

if __name__ == "__main__": asyncio.run(main())
