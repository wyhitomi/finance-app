"""Background tasks. Real jobs arrive in later phases (imports, reports)."""

from app.worker.app import app


@app.task(name="ping")
async def ping() -> str:
    return "pong"
