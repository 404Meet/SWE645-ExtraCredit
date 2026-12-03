"""Deterministic graph tests with a fake LLM and fake MCP transport. No API key needed."""
import asyncio
from uuid import uuid4
from app.graph import build_graph
from app.schema import Plan

DRAFT = dict(first_name="Jane", last_name="Smith", street_address="100 Example St", city="Fairfax", state="VA", zip_code="22030", telephone="555-0100", email="jane@example.com", survey_date="2026-12-02", liked_most=["Dorm Rooms", "Sports"], interest_source="Friends", recommendation="Very Likely")


def test_workflow():
    async def run():
        rows = []
        calls = []
        plans = {
            "create": Plan(intent="create", fields={"first_name":"Jane", "last_name":"Smith"}),
            "remaining": Plan(intent="continue", fields=DRAFT),
            "read": Plan(intent="read", filters={"liked_most":["Dorm Rooms"]}),
            "count": Plan(intent="read", count_only=True),
            "update": Plan(intent="update", filters={"first_name":"Jane", "last_name":"Smith"}, fields={"recommendation":"Likely"}),
            "delete": Plan(intent="delete", filters={"first_name":"Jane", "last_name":"Smith"}),
        }
        async def classifier(q, context): return plans[q]
        async def tools(name, args):
            calls.append(name)
            if name == "create_survey":
                row = {"id":len(rows)+1, **args["data"]}; rows.append(row); return {"survey":row}
            if name in ("search_surveys", "list_surveys"): return {"surveys":list(rows), "count":len(rows)}
            if name == "get_survey_by_id":
                row = next((r for r in rows if r["id"] == args["survey_id"]), None); return {"found":bool(row),"survey":row}
            if name == "update_survey":
                row = next(r for r in rows if r["id"] == args["survey_id"]); assert row == args["expected"]
                row = {**row, **args["changes"]}; rows[:] = [row if r["id"] == row["id"] else r for r in rows]; return {"survey":row}
            if name == "delete_survey":
                row = next(r for r in rows if r["id"] == args["survey_id"]); assert row == args["expected"]
                rows.remove(row); return {"deleted":True,"survey_id":row["id"]}
            raise AssertionError(name)
        g = build_graph(classifier, tools)
        cfg = {"configurable":{"thread_id":str(uuid4())}}
        other = {"configurable":{"thread_id":str(uuid4())}}
        async def send(q, config=cfg): return await g.ainvoke({"user_query":q},config)
        assert "still need" in (await send("create"))["reply"] and not calls
        assert (await send("remaining"))["pending"] and not calls
        assert "no action" in (await send("yes",other))["reply"].lower()
        assert "awaiting approval" in (await send("delete"))["reply"] and not calls
        assert "created" in (await send("yes"))["reply"] and len(rows)==1
        assert "no action" in (await send("yes"))["reply"].lower()
        assert "1 matching" in (await send("read"))["reply"]
        assert "1 matching" in (await send("count"))["reply"]
        assert (await send("update"))["pending"] and rows[0]["recommendation"] == "Very Likely"
        assert "Cancelled" in (await send("no"))["reply"] and rows[0]["recommendation"] == "Very Likely"
        assert (await send("update"))["pending"]
        assert "updated" in (await send("yes"))["reply"] and rows[0]["recommendation"] == "Likely"
        # Another record with the same name requires explicit ID selection.
        rows.append({**rows[0], "id":2})
        assert "Multiple" in (await send("delete"))["reply"]
        assert "displayed" in (await send("99"))["reply"]
        assert (await send("2"))["pending"] and len(rows)==2
        assert "deleted" in (await send("yes"))["reply"] and len(rows)==1 and rows[0]["id"]==1
    asyncio.run(run())
