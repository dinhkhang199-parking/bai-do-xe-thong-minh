"""Read-only ASGI application served exclusively on the customer display port."""

import secrets
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from backend.lane_display import display

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
WEB = Path(__file__).resolve().parents[1] / "frontend" / "web"
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@app.get("/")
def screen():
    return FileResponse(WEB / "customer-display.html", headers=HEADERS)


@app.get("/screen.js")
def script():
    return FileResponse(WEB / "customer-display.js", media_type="text/javascript", headers=HEADERS)


@app.get("/state")
def state(authorization: str = Header(default="")):
    if not display.token or not secrets.compare_digest(
        authorization.encode(), f"Bearer {display.token}".encode()
    ):
        raise HTTPException(403)
    return JSONResponse(display.snapshot(), headers=HEADERS)
