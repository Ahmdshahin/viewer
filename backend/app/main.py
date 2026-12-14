import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.core.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Self-heal desynced id sequences (explicit-id restores/imports) on every
    # boot. Must never break startup: failures only log.
    try:
        from app.db.init_db import ensure_sequences
        ensure_sequences()
    except Exception as e:
        print(f"Sequence check skipped: {e}")
    # Due-check thread for scheduled database backups (admin-configured).
    try:
        from app.api.backup import start_scheduler
        start_scheduler()
    except Exception as e:
        print(f"Backup scheduler skipped: {e}")
    yield
from app.api import auth, layers, upload, analysis, users, processor, point_processor, migrate, dbadmin, export, tiles, search, features, prefs, update_geometry, requests, mudryia_requests, lookups, notifications, reports, backup

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, restrict this
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- Production prefix stripper ----
# The React build (served from frontend/dist on this same port) calls
# /api/v1/... while backend routes are registered at root level (/auth, /layers,
# /prefs, ...). Strip the /api/v1 prefix so production requests reach the
# correct routers without changing frontend code.
@app.middleware("http")
async def strip_api_v1_prefix(request, call_next):
    path = request.scope.get("path", "")
    if path.startswith("/api/v1/"):
        request.scope["path"] = "/" + path[len("/api/v1/"):]
    elif path == "/api/v1":
        request.scope["path"] = "/"
    return await call_next(request)

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(layers.router, prefix="/layers", tags=["layers"])
app.include_router(tiles.router, prefix="/layers", tags=["tiles"])
app.include_router(upload.router, prefix="/upload", tags=["upload"])
app.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
app.include_router(users.router, prefix="/users", tags=["users"])
app.include_router(processor.router, prefix="/processor", tags=["processor"])
app.include_router(point_processor.router, prefix="/point", tags=["point"])
app.include_router(migrate.router, prefix="/processor/migrate", tags=["migrate"])
app.include_router(dbadmin.router, prefix="/admin/db", tags=["db-admin"])
app.include_router(backup.router, prefix="/admin/db", tags=["db-backup"])
app.include_router(export.router, prefix="/export", tags=["export"])
app.include_router(search.router, prefix="/search", tags=["search"])
app.include_router(features.router, prefix="/features", tags=["features"])
app.include_router(prefs.router, prefix="/prefs", tags=["prefs"])
app.include_router(update_geometry.router, prefix="/update", tags=["update"])
app.include_router(requests.router, prefix="/requests", tags=["requests"])
app.include_router(mudryia_requests.router, prefix="/mudryia-requests", tags=["mudryia-requests"])
app.include_router(lookups.router, prefix="/lookups", tags=["lookups"])
app.include_router(notifications.router, prefix="/notifications", tags=["notifications"])
app.include_router(reports.router, prefix="/reports", tags=["reports"])

@app.get("/")
def root():
    index = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.isdir(FRONTEND_DIST) and os.path.isfile(index):
        return FileResponse(index)
    return {"message": "Welcome to GeoPortal API"}


# ---- Single-port production serving ----
# When frontend/dist exists (npm run build), serve the built app from the
# same backend port so the server needs only one open port + no dev server.
FRONTEND_DIST = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "frontend", "dist"
)
if os.path.isdir(FRONTEND_DIST):
    assets_dir = os.path.join(FRONTEND_DIST, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    # API route prefixes that must NOT be intercepted by the SPA fallback.
    _API_PREFIXES = (
        "auth", "layers", "upload", "analysis", "users", "processor", "point",
        "admin", "export", "search", "features", "prefs", "update", "requests",
        "mudryia-requests", "lookups", "notifications", "reports",
    )

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        first = full_path.split("/", 1)[0] if full_path else ""
        if first in _API_PREFIXES or full_path in ("docs", "redoc", "openapi.json"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404)
        candidate = os.path.join(FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))
