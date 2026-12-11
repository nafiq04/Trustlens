"""
TRUSTLENS FastAPI/Starlette ASGI application entrypoint (Phase 3).
"""
import os
import sys
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

# Ensure project root (C:\Users\nabil\trustlens) is importable
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BACKEND_DIR)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import config  # noqa: E402
from backend.database import (  # noqa: E402
    REQUIRED_TABLES,
    get_connection,
    init_db,
    seed_initial_data,
    seed_phase2_publications,
    seed_phase5_community,
)
from backend.routes.analytics_routes import analytics_routes  # noqa: E402
from backend.routes.auth_routes import auth_routes  # noqa: E402
from backend.routes.community_routes import community_routes  # noqa: E402
from backend.routes.org_routes import org_routes  # noqa: E402
from backend.routes.publication_routes import publication_routes  # noqa: E402
from backend.routes.scan_routes import scan_routes  # noqa: E402
from backend.routes.verify_routes import verify_routes  # noqa: E402


async def index(request: Request):
    """Serve the unified TRUSTLENS responsive web application."""
    index_path = os.path.join(config.FRONTEND_DIR, "index.html")
    return FileResponse(index_path, media_type="text/html")


async def manifest(request: Request):
    """Serve the PWA Web App Manifest."""
    manifest_path = os.path.join(config.FRONTEND_DIR, "manifest.webmanifest")
    return FileResponse(manifest_path, media_type="application/manifest+json")


async def health(request: Request):
    """Health check verifying database schema, copied YOLOv10n model, calibration, and active QRs."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        existing_tables = {r["name"] for r in rows}
        missing_tables = [t for t in REQUIRED_TABLES if t not in existing_tables]
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        org_count = conn.execute("SELECT COUNT(*) FROM organisations").fetchone()[0]
        active_qr_count = conn.execute("SELECT COUNT(*) FROM qr_registry WHERE status = 'ACTIVE'").fetchone()[0]
        pub_count = conn.execute("SELECT COUNT(*) FROM publications").fetchone()[0]
    finally:
        conn.close()

    return JSONResponse(
        {
            "status": "ok" if not missing_tables else "degraded",
            "phase": 5,
            "db_ready": os.path.exists(config.DB_PATH),
            "tables_count": len(existing_tables),
            "required_tables_count": len(REQUIRED_TABLES),
            "missing_tables": missing_tables,
            "users_seeded": user_count,
            "organisations_seeded": org_count,
            "publications_count": pub_count,
            "active_qrs": active_qr_count,
            "yolov10n_present": os.path.exists(config.YOLO_WEIGHTS_PATH),
            "calibration_present": os.path.exists(config.CALIBRATION_PATH),
            "legacy_keys_present": os.path.exists(config.LEGACY_KEYS_PATH),
            "configured_angle_deg": config.THETA_DEG,
            "tolerance_deg": config.TOLERANCE_DEG,
            "demo_mode": config.DEMO_MODE,
        }
    )


@asynccontextmanager
async def lifespan(app: Starlette):
    init_db()
    seed_initial_data()
    seed_phase2_publications()
    seed_phase5_community()
    yield


os.makedirs(config.FRONTEND_DIR, exist_ok=True)

routes = [
    Route("/", index, methods=["GET"]),
    Route("/manifest.webmanifest", manifest, methods=["GET"]),
    Route("/api/health", health, methods=["GET"]),
    *auth_routes,
    *org_routes,
    *publication_routes,
    *scan_routes,
    *verify_routes,
    *community_routes,
    *analytics_routes,
    Mount("/static", app=StaticFiles(directory=config.FRONTEND_DIR), name="static"),
]

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self)")
        return response


_allowed_origins = [
    f"http://127.0.0.1:{config.PORT}",
    f"http://localhost:{config.PORT}",
]
if config.RENDER_EXTERNAL_URL:
    _allowed_origins.append(config.RENDER_EXTERNAL_URL)

middleware = [
    Middleware(SecurityHeadersMiddleware),
    Middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    ),
]

app = Starlette(debug=False, routes=routes, middleware=middleware, lifespan=lifespan)
