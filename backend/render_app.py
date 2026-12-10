"""Serve the built React application and API on one Render web service."""
import os
import secrets
import base64
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.main import create_app

app = create_app()
dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"

@app.get("/_health", include_in_schema=False)
def health():
    return {"status": "ok", "frontend_built": (dist / "index.html").is_file()}

@app.middleware("http")
async def protect_api(request: Request, call_next):
    # The public UI is accessible before setup; data and paid AI calls are
    # disabled until the operator sets an access password.
    if request.url.path.startswith("/api/") and request.url.path != "/api/v1/health":
        password = os.getenv("WORKSPACE_PASSWORD", "")
        if not password:
            return JSONResponse({"detail": "Cloud workspace is not configured yet."}, status_code=503)
        auth = request.headers.get("authorization", "")
        supplied = ""
        if auth.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth[6:], validate=True).decode("utf-8")
                user, supplied = decoded.split(":", 1)
                if user != "workspace":
                    supplied = ""
            except (ValueError, UnicodeError):
                pass
        if not secrets.compare_digest(supplied.encode("utf-8"), password.encode("utf-8")):
            return JSONResponse({"detail": "Workspace authentication required."}, status_code=401,
                                headers={"WWW-Authenticate": 'Basic realm="GraphRAG"'})
    return await call_next(request)

app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
