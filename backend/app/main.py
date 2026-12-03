
# Starts the FastAPI application and initializes the SQLModel database tables.

from contextlib import asynccontextmanager
from fastapi import FastAPI
from sqlmodel import SQLModel

from app.database import engine
from app.models import Survey
from app.routes.surveys import router
from app.mcp_tools import mcp

# Mount the MCP ASGI app at /mcp without a duplicate /mcp prefix.
mcp_app = mcp.http_app(path="/", stateless_http=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    SQLModel.metadata.create_all(engine)
    async with mcp_app.lifespan(app):
        yield


app = FastAPI(
    title="SWE 645 Student Survey API",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(router)


@app.get("/health")
def health():
    return {"status": "ok"}


app.mount("/mcp", mcp_app)
