"""Duka AI - WhatsApp assistant for small businesses in Kenya."""

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

from webhook import router as webhook_router

app = FastAPI(title="Duka AI", version="0.2.0")

app.include_router(webhook_router)


@app.get("/")
def hello() -> dict:
    return {"message": "Hello from Duka AI!"}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
