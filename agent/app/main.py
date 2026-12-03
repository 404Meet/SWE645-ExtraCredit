"""HTTP entrypoint for the React conversational UI."""
import asyncio
from uuid import UUID
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from app.graph import build_graph

app = FastAPI(title="Student Survey Agent")
graph = build_graph()
locks: dict[str, asyncio.Lock] = {}

class Query(BaseModel):
    session_id: UUID
    query: str = Field(min_length=1, max_length=5000)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/agent/query")
async def query(request: Query):
    if not request.query.strip():
        raise HTTPException(422, "Enter a message")
    session_id = str(request.session_id)
    # Single worker/replica for this in-memory classroom implementation.
    async with locks.setdefault(session_id, asyncio.Lock()):
        state = await graph.ainvoke({"user_query": request.query}, {"configurable": {"thread_id": session_id}})
    return {"session_id": session_id, "response": state["reply"],
            "requires_confirmation": bool(state.get("pending")), "trace": state.get("trace", [])}
