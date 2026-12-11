"""
Authentication, registration, 1-click demo login, user administration, and audit-log endpoints.
"""
import json
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

import config
from backend.auth import (
    create_access_token,
    get_client_ip,
    hash_password,
    require_auth,
    require_roles,
    verify_password,
)
from backend.database import get_connection, log_audit, utc_now_iso

DEMO_ACCOUNTS = {
    "admin@trustlens.my",
    "cyberclub@usim.edu.my",
    "amanah@peduliummah.org.my",
    "events@beliaharapan.my",
    "public@trustlens.my",
}


def _fetch_user_organisations(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT DISTINCT o.organisation_id, o.name, o.org_type, o.registration_no,
                        o.verification_status, o.created_at
        FROM organisations o
        LEFT JOIN organisation_members m ON m.organisation_id = o.organisation_id
        WHERE o.owner_user_id = ? OR m.user_id = ?
        ORDER BY o.organisation_id ASC
        """,
        (user_id, user_id),
    ).fetchall()
    return [dict(r) for r in rows]


async def register(request: Request):
    """Register a PUBLIC or ORGANISATION account. Self-registering as ADMIN is rejected."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    email = (body.get("email") or "").strip().lower()
    full_name = (body.get("full_name") or "").strip()
    password = body.get("password") or ""
    role = (body.get("role") or "PUBLIC").strip().upper()

    if not email or "@" not in email:
        return JSONResponse({"detail": "Valid email is required."}, status_code=400)
    if not full_name:
        return JSONResponse({"detail": "Full name is required."}, status_code=400)
    if len(password) < 6:
        return JSONResponse({"detail": "Password must be at least 6 characters."}, status_code=400)
    if role not in ("PUBLIC", "ORGANISATION"):
        return JSONResponse(
            {"detail": "Self-registration is allowed only for PUBLIC or ORGANISATION roles."},
            status_code=403,
        )

    conn = get_connection()
    try:
        existing = conn.execute("SELECT user_id FROM users WHERE email = ?", (email,)).fetchone()
        if existing is not None:
            return JSONResponse({"detail": "An account with this email already exists."}, status_code=409)

        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO users (email, full_name, password_hash, role, account_status, created_at)
            VALUES (?, ?, ?, ?, 'ACTIVE', ?)
            """,
            (email, full_name, hash_password(password), role, now),
        )
        user_id = cur.lastrowid
        user = {
            "user_id": user_id,
            "email": email,
            "full_name": full_name,
            "role": role,
            "account_status": "ACTIVE",
            "created_at": now,
        }
        log_audit(
            conn,
            user_id,
            role,
            "USER_REGISTERED",
            "user",
            user_id,
            {"email": email, "role": role},
            get_client_ip(request),
        )
        conn.commit()
        token = create_access_token(user)
        return JSONResponse(
            {"token": token, "user": user, "organisations": []},
            status_code=201,
        )
    finally:
        conn.close()


async def login(request: Request):
    """Authenticate by email and password, returning a signed bearer token."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    if not email or not password:
        return JSONResponse({"detail": "Email and password are required."}, status_code=400)

    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT user_id, email, full_name, password_hash, role, account_status, created_at
            FROM users WHERE email = ?
            """,
            (email,),
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return JSONResponse({"detail": "Invalid email or password."}, status_code=401)
        if row["account_status"] != "ACTIVE":
            return JSONResponse({"detail": "Account is suspended."}, status_code=403)

        user = {k: row[k] for k in ("user_id", "email", "full_name", "role", "account_status", "created_at")}
        token = create_access_token(user)
        orgs = _fetch_user_organisations(conn, user["user_id"])
        log_audit(
            conn,
            user["user_id"],
            user["role"],
            "USER_LOGIN",
            "user",
            user["user_id"],
            {"method": "password"},
            get_client_ip(request),
        )
        conn.commit()
        return JSONResponse({"token": token, "user": user, "organisations": orgs})
    finally:
        conn.close()


async def demo_login(request: Request):
    """1-click login helper restricted strictly to seeded demo accounts when DEMO_MODE is enabled."""
    if not config.DEMO_MODE:
        return JSONResponse({"detail": "Demo role switcher is disabled in production mode."}, status_code=403)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    email = (body.get("email") or "").strip().lower()
    if email not in DEMO_ACCOUNTS:
        return JSONResponse({"detail": "Unknown demo account."}, status_code=400)

    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT user_id, email, full_name, role, account_status, created_at
            FROM users WHERE email = ?
            """,
            (email,),
        ).fetchone()
        if row is None:
            return JSONResponse({"detail": "Demo account not seeded."}, status_code=404)
        if row["account_status"] != "ACTIVE":
            return JSONResponse({"detail": "Demo account is currently suspended."}, status_code=403)
        user = dict(row)
        token = create_access_token(user)
        orgs = _fetch_user_organisations(conn, user["user_id"])
        log_audit(
            conn,
            user["user_id"],
            user["role"],
            "USER_LOGIN",
            "user",
            user["user_id"],
            {"method": "demo_switcher"},
            get_client_ip(request),
        )
        conn.commit()
        return JSONResponse({"token": token, "user": user, "organisations": orgs})
    finally:
        conn.close()


@require_auth
async def get_me(request: Request):
    """Return the authenticated user profile and linked organisations."""
    user = request.state.user
    conn = request.state.db
    orgs = _fetch_user_organisations(conn, user["user_id"])
    return JSONResponse({"user": user, "organisations": orgs})


@require_roles("ADMIN")
async def list_users(request: Request):
    """Admin-only user directory."""
    conn = request.state.db
    rows = conn.execute(
        """
        SELECT user_id, email, full_name, role, account_status, created_at
        FROM users
        ORDER BY user_id ASC
        """
    ).fetchall()
    return JSONResponse({"users": [dict(r) for r in rows]})


@require_roles("ADMIN")
async def update_user_status(request: Request):
    """Admin-only account activation or suspension (prevents self-suspension)."""
    user_id = int(request.path_params["user_id"])
    actor = request.state.user
    conn = request.state.db

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    new_status = (body.get("account_status") or "").strip().upper()
    if new_status not in ("ACTIVE", "SUSPENDED"):
        return JSONResponse({"detail": "account_status must be ACTIVE or SUSPENDED."}, status_code=400)
    if user_id == actor["user_id"] and new_status == "SUSPENDED":
        return JSONResponse({"detail": "Admin cannot suspend their own active account."}, status_code=400)

    target = conn.execute("SELECT user_id, email, account_status FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if target is None:
        return JSONResponse({"detail": "User not found."}, status_code=404)

    conn.execute("UPDATE users SET account_status = ? WHERE user_id = ?", (new_status, user_id))
    log_audit(
        conn,
        actor["user_id"],
        actor["role"],
        "USER_STATUS_CHANGED",
        "user",
        user_id,
        {"old_status": target["account_status"], "new_status": new_status, "email": target["email"]},
        get_client_ip(request),
    )
    conn.commit()
    return JSONResponse({"user_id": user_id, "account_status": new_status})


@require_roles("ADMIN")
async def list_audit_logs(request: Request):
    """Admin-only paginated audit trail."""
    conn = request.state.db
    try:
        limit = min(max(int(request.query_params.get("limit", "50")), 1), 200)
        offset = max(int(request.query_params.get("offset", "0")), 0)
    except ValueError:
        return JSONResponse({"detail": "Invalid pagination parameter."}, status_code=400)

    rows = conn.execute(
        """
        SELECT a.audit_id, a.actor_user_id, u.email AS actor_email, a.actor_role,
               a.action, a.target_type, a.target_id, a.details_json, a.ip_address, a.timestamp
        FROM audit_logs a
        LEFT JOIN users u ON u.user_id = a.actor_user_id
        ORDER BY a.audit_id DESC
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    ).fetchall()
    total = conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
    items = []
    for r in rows:
        item = dict(r)
        try:
            item["details"] = json.loads(item.pop("details_json") or "{}")
        except json.JSONDecodeError:
            item["details"] = {}
        items.append(item)
    return JSONResponse({"total": total, "limit": limit, "offset": offset, "items": items})


auth_routes = [
    Route("/api/auth/register", register, methods=["POST"]),
    Route("/api/auth/login", login, methods=["POST"]),
    Route("/api/auth/demo-login", demo_login, methods=["POST"]),
    Route("/api/auth/me", get_me, methods=["GET"]),
    Route("/api/admin/users", list_users, methods=["GET"]),
    Route("/api/admin/users/{user_id:int}/status", update_user_status, methods=["PATCH"]),
    Route("/api/admin/audit-logs", list_audit_logs, methods=["GET"]),
]
