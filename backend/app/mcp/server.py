"""MCP server stub. The real Model Context Protocol server arrives in a later phase."""

from fastapi import FastAPI

app = FastAPI(title="finapp-mcp", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "component": "mcp-stub"}
