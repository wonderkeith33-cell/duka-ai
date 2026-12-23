"""Duka AI - WhatsApp assistant for small businesses in Kenya."""

import hmac
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request

load_dotenv()

import jobs
from webhook import router as webhook_router


@asynccontextmanager
async def lifespan(app):
    jobs.start_scheduler()
    try:
        yield
    finally:
        jobs.stop_scheduler()


app = FastAPI(title="Duka AI", version="0.4.0", lifespan=lifespan)

app.include_router(webhook_router)


@app.get("/")
def hello() -> dict:
    return {"message": "Hello from Duka AI!"}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/jobs/run")
async def run_jobs(request: Request) -> dict:
    """Run due daily summaries and booking reminders. Used by an external cron."""
    expected = os.getenv("JOBS_RUN_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Jobs run token not configured")
    provided = request.headers.get("X-Jobs-Token", "")
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Invalid jobs token")
    return await jobs.run_due_jobs()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
