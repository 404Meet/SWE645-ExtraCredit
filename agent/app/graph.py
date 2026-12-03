"""Explicit state machine: classify, select, execute MCP, format result.
Each user turn runs a graph; checkpoints retain drafts and pending approvals.
"""
import logging
import re
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from app.llm import interpret
from app.mcp_client import call_tool
from app.schema import missing_fields

log = logging.getLogger(__name__)
YES = {"yes", "confirm", "approve", "yes please", "yes, confirm"}
NO = {"no", "cancel", "reject", "stop"}

class AgentState(TypedDict, total=False):
    user_query: str
    intent: str
    draft: dict
    filters: dict
    survey_id: int | None
    candidate: dict | None
    matches: list[dict]
    count_only: bool
    confirmation: bool
    pending: dict | None
    tool_name: str | None
    tool_args: dict
    tool_output: dict
    phase: str
    reply: str
    trace: list[str]


def cleared():
    return dict(intent="", draft={}, filters={}, survey_id=None, candidate=None,
                matches=[], count_only=False, confirmation=False, pending=None)


def label(key):
    return key.replace("_", " ").capitalize()


def details(data):
    return "\n".join(f"{label(k)}: {', '.join(map(str,v)) if isinstance(v,list) else v if v is not None else '—'}" for k,v in data.items())


def brief(row):
    return f"#{row['id']} — {row['first_name']} {row['last_name']} | {row['survey_date']} | {row.get('email','')} | {row.get('recommendation') or 'Not selected'}"


def build_graph(classifier=interpret, tool_caller=call_tool, checkpointer=None):
    def input_node(s):
        return {"trace": ["Received user input"], "tool_name": None, "tool_args": {},
                "tool_output": {}, "reply": "", "phase": "", "confirmation": False}

    async def understand(s):
        q = s["user_query"].strip()
        normalized = q.casefold().rstrip(".!?").strip()
        trace = s["trace"]
        if normalized in NO:
            return {**cleared(), "phase": "respond", "reply": "Cancelled. No changes were made.", "trace": trace + ["Cancelled"]}
        if s.get("pending"):
            if normalized in YES:
                return {"confirmation": True, "phase": "approved", "trace": trace + ["Explicit approval received"]}
            return {"phase": "respond", "reply": "A write is awaiting approval. Reply Yes to proceed, or No to cancel. To revise it, cancel and submit a new request.", "trace": trace + ["Approval still required"]}
        if normalized in YES:
            return {"phase": "respond", "reply": "There is no action waiting for confirmation."}
        # When multiple records were found, require an explicit ID from the displayed set.
        if s.get("matches"):
            m = re.fullmatch(r"(?:survey\s+|id\s+|#)?(\d+)", q, re.I)
            if m and int(m[1]) in {r["id"] for r in s["matches"]}:
                return {"survey_id": int(m[1]), "matches": [], "candidate": None, "phase": "plan", "trace": trace + ["Selected displayed survey ID"]}
            return {"phase": "respond", "reply": "Please enter one of the displayed survey IDs, or Cancel.\n" + "\n".join(brief(r) for r in s["matches"][:30])}
        ctx = {k: s.get(k) for k in ("intent", "draft", "filters", "survey_id", "candidate")}
        try:
            p = await classifier(q, ctx)
        except Exception:
            log.warning("Intent classification failed")
            return {"phase": "respond", "reply": "I could not interpret that request. Please check the model configuration or restate the information. No changes were made.", "trace": trace + ["LLM output unavailable or invalid"]}
        if p.clarification:
            return {"phase": "respond", "reply": p.clarification, "trace": trace + ["LLM requested clarification"]}
        if p.intent == "other" or (p.intent == "continue" and not s.get("intent")):
            return {"phase": "respond", "reply": "I can create, list, search, update, or delete student surveys. What would you like to do?"}
        base = {} if p.intent == "continue" else cleared()
        old = {**s, **base}
        intent = old.get("intent") if p.intent == "continue" else p.intent
        fields = p.fields.model_dump(mode="json", exclude_unset=True)
        # Explicit nulls are only meaningful for the optional fields.
        fields = {k:v for k,v in fields.items() if v is not None or k in ("raffle", "comments")}
        filters = p.filters.model_dump(mode="json", exclude_none=True)
        target_changed = bool(filters or p.survey_id)
        return {**base, "intent": intent, "draft": {**old.get("draft", {}), **fields},
                "filters": {**old.get("filters", {}), **filters},
                "survey_id": p.survey_id or old.get("survey_id"),
                "candidate": None if target_changed else old.get("candidate"),
                "count_only": p.count_only or old.get("count_only", False),
                "phase": "plan", "trace": trace + [f"LLM classified intent: {intent}"]}

    def approval(s, name, args, summary):
        return {"pending": {"name": name, "args": args}, "phase": "respond",
                "reply": summary + "\n\nConfirm this action? Reply Yes or No.",
                "trace": s["trace"] + ["Waiting for explicit human confirmation"]}

    def select_tool(s):
        if s["phase"] == "approved":
            return {"tool_name": s["pending"]["name"], "tool_args": s["pending"]["args"], "phase": "execute"}
        action = s.get("intent")
        draft = s.get("draft", {})
        if action == "create":
            missing = missing_fields(draft)
            if missing:
                return {"phase": "respond", "reply": "I have started your survey draft. I still need: " + ", ".join(label(k) for k in missing) + ".", "trace": s["trace"] + ["Validated draft; missing fields"]}
            return approval(s, "create_survey", {"data": draft}, "Create this survey?\n" + details(draft))
        if action in ("read", "update", "delete"):
            if action != "read" and s.get("candidate"):
                row = s["candidate"]
                if action == "update":
                    if not draft:
                        return {"phase": "respond", "reply": "What fields would you like to change for survey #" + str(row["id"]) + "?"}
                    return approval(s, "update_survey", {"survey_id": row["id"], "changes": draft, "expected": row},
                                    "Update this survey?\n" + details(row) + "\n\nProposed changes:\n" + details(draft))
                return approval(s, "delete_survey", {"survey_id": row["id"], "expected": row}, "Delete this survey?\n" + details(row))
            if s.get("survey_id") and not s.get("filters"):
                return {"tool_name": "get_survey_by_id", "tool_args": {"survey_id": s["survey_id"]}, "phase": "execute"}
            if s.get("filters"):
                return {"tool_name": "search_surveys", "tool_args": {"filters": s["filters"]}, "phase": "execute"}
            if action == "read":
                return {"tool_name": "list_surveys", "tool_args": {}, "phase": "execute"}
            return {"phase": "respond", "reply": "Which survey should I " + action + "? Please provide a name or survey ID."}
        return {"phase": "respond", "reply": "Please specify a survey operation."}

    async def execute(s):
        name = s["tool_name"]
        args = s["tool_args"]
        trace = s["trace"] + ["Selected MCP tool: " + name]
        write = name in {"create_survey", "update_survey", "delete_survey"}
        if write and (not s.get("confirmation") or s.get("pending") != {"name": name, "args": args}):
            return {**cleared(), "phase": "respond", "reply": "Write blocked: explicit approval is required.", "trace": trace}
        try:
            output = await tool_caller(name, args)
        except Exception:
            log.warning("MCP operation failed: %s", name)
            # A timeout may happen after a write committed; never automatically retry.
            return {**cleared(), "phase": "respond", "reply": "The tool failed or timed out. " + ("The outcome is uncertain; check the survey list before retrying." if write else "Please try again."), "trace": trace + ["MCP operation failed"]}
        trace += ["MCP tool returned a result"]
        if write:
            return {**cleared(), "tool_output": output, "phase": "write_result", "trace": trace}
        rows = output.get("surveys", []) if name != "get_survey_by_id" else ([output["survey"]] if output.get("found") else [])
        if s.get("survey_id") and name == "search_surveys":
            rows = [r for r in rows if r["id"] == s["survey_id"]]
            output = {"surveys": rows, "count": len(rows)}
        if s["intent"] == "read":
            return {"tool_output": output, "phase": "read_result", "trace": trace}
        if not rows:
            return {"phase": "respond", "survey_id": None, "filters": {}, "candidate": None, "reply": "No matching survey found. Please provide another name or ID.", "trace": trace}
        if len(rows) > 1:
            return {"matches": rows, "phase": "respond", "reply": "Multiple surveys match. Enter the ID of the one you want:\n" + "\n".join(brief(r) for r in rows[:30]), "trace": trace + ["Target is ambiguous"]}
        return {"candidate": rows[0], "survey_id": rows[0]["id"], "phase": "plan", "trace": trace + ["Resolved target record"]}

    def respond(s):
        phase = s["phase"]
        if phase == "read_result":
            out = s["tool_output"]
            rows = out.get("surveys", []) if "surveys" in out else ([out["survey"]] if out.get("found") else [])
            count = len(rows)
            answer = f"Found {count} matching survey(s)."
            if not s.get("count_only"):
                if count == 1:
                    answer += "\n" + details(rows[0])
                elif count:
                    answer += "\n" + "\n".join(brief(r) for r in rows[:50])
                    if count > 50:
                        answer += "\nShowing the first 50. Use a narrower search for more detail."
            return {**cleared(), "reply": answer}
        if phase == "write_result":
            out = s["tool_output"]
            if out.get("deleted"):
                return {"reply": f"Successfully deleted survey #{out['survey_id']}."}
            row = out.get("survey")
            if row:
                verb = "created" if s["tool_name"] == "create_survey" else "updated"
                return {"reply": f"Successfully {verb} survey #{row['id']}.\n" + details(row)}
            return {"reply": "The tool returned an unexpected response. Verify the survey list."}
        return {"reply": s.get("reply") or "Please provide more information."}

    g = StateGraph(AgentState)
    g.add_node("input", input_node)
    g.add_node("understand_intent", understand)
    g.add_node("select_tool", select_tool)
    g.add_node("execute_mcp", execute)
    g.add_node("response", respond)
    g.add_edge(START, "input")
    g.add_edge("input", "understand_intent")
    g.add_conditional_edges("understand_intent", lambda s: "response" if s["phase"] == "respond" else "select_tool", ["response", "select_tool"])
    g.add_conditional_edges("select_tool", lambda s: "execute_mcp" if s["phase"] == "execute" else "response", ["execute_mcp", "response"])
    g.add_conditional_edges("execute_mcp", lambda s: "select_tool" if s["phase"] == "plan" else "response", ["select_tool", "response"])
    g.add_edge("response", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())
