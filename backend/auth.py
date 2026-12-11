"""
Authentication, password hashing, signed bearer tokens, and RBAC enforcement.
"""
import hashlib
import hmac
import os
from functools import wraps
from typing import Iterable, Optional

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from starlette.requests import Request
from starlette.responses import JSONResponse

import config

_PBKDF2_ITERATIONS = 120_000
_serializer = URLSafeTimedSerializer(config.APP_SECRET_KEY, salt="trustlens-auth-v1")


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        _PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${dk}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iter_str, salt, expected_dk = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except (ValueError, AttributeError):
        return False
    actual_dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        iterations,
    ).hex()
    return hmac.compare_digest(actual_dk, expected_dk)


def create_access_token(user: dict) -> str:
    """Create a signed, timed session token for an authenticated user."""
    payload = {
        "uid": int(user["user_id"]),
        "email": user["email"],
        "role": user["role"],
    }
    return _serializer.dumps(payload)


def verify_access_token(token: str) -> Optional[dict]:
    """Verify and decode a session token; returns None if invalid or expired."""
    if not token:
        return None
    try:
        return _serializer.loads(token, max_age=config.TOKEN_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None


def extract_token(request: Request) -> Optional[str]:
    """Extract bearer token from Authorization header or trustlens_token cookie."""
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    cookie_token = request.cookies.get("trustlens_token")
    if cookie_token:
        return cookie_token.strip()
    return None


def get_current_user(request: Request, conn) -> Optional[dict]:
    """Resolve authenticated, ACTIVE user record from the request, or None."""
    token = extract_token(request)
    if not token:
        return None
    data = verify_access_token(token)
    if not data:
        return None
    row = conn.execute(
        """
        SELECT user_id, email, full_name, role, account_status, created_at
        FROM users
        WHERE user_id = ?
        """,
        (data.get("uid"),),
    ).fetchone()
    if row is None or row["account_status"] != "ACTIVE":
        return None
    return dict(row)


def require_roles(*allowed_roles: str):
    """Decorator for Starlette route handlers enforcing authentication and RBAC roles."""
    allowed = set(allowed_roles)

    def decorator(handler):
        @wraps(handler)
        async def wrapper(request: Request):
            from backend.database import get_connection

            conn = get_connection()
            try:
                user = get_current_user(request, conn)
                if user is None:
                    return JSONResponse(
                        {"detail": "Authentication required."},
                        status_code=401,
                    )
                if allowed and user["role"] not in allowed:
                    return JSONResponse(
                        {
                            "detail": (
                                f"Forbidden: requires role in {sorted(allowed)}, "
                                f"current role is {user['role']}."
                            )
                        },
                        status_code=403,
                    )
                request.state.user = user
                request.state.db = conn
                return await handler(request)
            finally:
                conn.close()

        return wrapper

    return decorator


def require_auth(handler):
    """Decorator requiring any authenticated ACTIVE user."""
    return require_roles()(handler)


def is_org_member(conn, user_id: int, organisation_id: int) -> bool:
    """Return True if user_id is the owner or an active member of organisation_id."""
    row = conn.execute(
        """
        SELECT 1 FROM organisation_members
        WHERE organisation_id = ? AND user_id = ?
        UNION
        SELECT 1 FROM organisations
        WHERE organisation_id = ? AND owner_user_id = ?
        LIMIT 1
        """,
        (organisation_id, user_id, organisation_id, user_id),
    ).fetchone()
    return row is not None


def require_org_access(conn, user: dict, organisation_id: int, allow_admin: bool = True) -> Optional[JSONResponse]:
    """Return a 403 JSONResponse if user is neither an org member nor (optionally) ADMIN."""
    if allow_admin and user["role"] == "ADMIN":
        return None
    if is_org_member(conn, user["user_id"], organisation_id):
        return None
    return JSONResponse(
        {"detail": "Forbidden: you do not have access to this organisation."},
        status_code=403,
    )


def get_client_ip(request: Request) -> str:
    """Best-effort client IP extraction for audit logs."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"
