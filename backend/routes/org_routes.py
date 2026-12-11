"""
Organisation onboarding, document upload, and Admin verification/review endpoints.
Enforces strict RBAC and per-organisation ownership isolation.
"""
import os
import uuid
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

import config
from backend.auth import get_client_ip, require_auth, require_org_access, require_roles
from backend.database import log_audit, utc_now_iso

ALLOWED_REVIEW_STATUSES = {"VERIFIED", "NEEDS_CORRECTION", "UNVERIFIED", "SUSPENDED", "REVOKED"}


def _get_org_documents(conn, org_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT document_id, organisation_id, doc_type, file_name, review_status, uploaded_at
        FROM organisation_documents
        WHERE organisation_id = ?
        ORDER BY document_id DESC
        """,
        (org_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@require_roles("ORGANISATION")
async def create_organisation(request: Request):
    """Create a new organisation profile in PENDING_REVIEW and bind creator as OWNER."""
    user = request.state.user
    conn = request.state.db
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    name = (body.get("name") or "").strip()
    org_type = (body.get("org_type") or "").strip()
    registration_no = (body.get("registration_no") or "").strip()
    contact_email = (body.get("contact_email") or user["email"]).strip()
    contact_phone = (body.get("contact_phone") or "").strip()
    website_url = (body.get("website_url") or "").strip()
    address = (body.get("address") or "").strip()
    description = (body.get("description") or "").strip()

    if not name or not org_type or not registration_no or not contact_phone:
        return JSONResponse(
            {"detail": "name, org_type, registration_no, and contact_phone are required."},
            status_code=400,
        )

    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO organisations (
            owner_user_id, name, org_type, registration_no, contact_email, contact_phone,
            website_url, address, description, verification_status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_REVIEW', ?)
        """,
        (
            user["user_id"],
            name,
            org_type,
            registration_no,
            contact_email,
            contact_phone,
            website_url,
            address,
            description,
            now,
        ),
    )
    org_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO organisation_members (organisation_id, user_id, member_role, created_at)
        VALUES (?, ?, 'OWNER', ?)
        """,
        (org_id, user["user_id"], now),
    )
    log_audit(
        conn,
        user["user_id"],
        user["role"],
        "ORG_CREATED",
        "organisation",
        org_id,
        {"name": name, "registration_no": registration_no},
        get_client_ip(request),
    )
    conn.commit()
    org = dict(conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone())
    org["documents"] = []
    return JSONResponse({"organisation": org}, status_code=201)


@require_roles("ORGANISATION")
async def list_my_organisations(request: Request):
    """Return organisations owned by or linked to the authenticated organisation user."""
    user = request.state.user
    conn = request.state.db
    rows = conn.execute(
        """
        SELECT DISTINCT o.*
        FROM organisations o
        LEFT JOIN organisation_members m ON m.organisation_id = o.organisation_id
        WHERE o.owner_user_id = ? OR m.user_id = ?
        ORDER BY o.organisation_id DESC
        """,
        (user["user_id"], user["user_id"]),
    ).fetchall()
    orgs = []
    for r in rows:
        item = dict(r)
        item["documents"] = _get_org_documents(conn, item["organisation_id"])
        orgs.append(item)
    return JSONResponse({"organisations": orgs})


@require_auth
async def get_organisation(request: Request):
    """Get private organisation profile & documents (strictly org members or ADMIN only)."""
    org_id = int(request.path_params["org_id"])
    user = request.state.user
    conn = request.state.db

    org_row = conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone()
    if org_row is None:
        return JSONResponse({"detail": "Organisation not found."}, status_code=404)

    denied = require_org_access(conn, user, org_id, allow_admin=True)
    if denied is not None:
        return denied

    org = dict(org_row)
    org["documents"] = _get_org_documents(conn, org_id)
    return JSONResponse({"organisation": org})


@require_roles("ORGANISATION")
async def update_organisation(request: Request):
    """Update own organisation details. Cannot directly change verification_status."""
    org_id = int(request.path_params["org_id"])
    user = request.state.user
    conn = request.state.db

    org_row = conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone()
    if org_row is None:
        return JSONResponse({"detail": "Organisation not found."}, status_code=404)

    denied = require_org_access(conn, user, org_id, allow_admin=False)
    if denied is not None:
        return denied

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    if "verification_status" in body:
        return JSONResponse(
            {"detail": "Organisations cannot alter their own verification_status."},
            status_code=403,
        )

    updatable = (
        "name",
        "org_type",
        "registration_no",
        "contact_email",
        "contact_phone",
        "website_url",
        "address",
        "description",
    )
    fields = {k: (body[k].strip() if isinstance(body[k], str) else body[k]) for k in updatable if k in body}
    if not fields:
        return JSONResponse({"detail": "No updatable fields provided."}, status_code=400)

    current_status = org_row["verification_status"]
    if current_status in ("NEEDS_CORRECTION", "UNVERIFIED"):
        fields["verification_status"] = "PENDING_REVIEW"

    set_clause = ", ".join(f"{col} = ?" for col in fields)
    values = list(fields.values()) + [org_id]
    conn.execute(f"UPDATE organisations SET {set_clause} WHERE organisation_id = ?", values)

    log_audit(
        conn,
        user["user_id"],
        user["role"],
        "ORG_UPDATED",
        "organisation",
        org_id,
        {"updated_fields": list(fields.keys())},
        get_client_ip(request),
    )
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone())
    updated["documents"] = _get_org_documents(conn, org_id)
    return JSONResponse({"organisation": updated})


@require_roles("ORGANISATION")
async def upload_org_document(request: Request):
    """Attach supporting document (multipart upload or JSON metadata) for own organisation."""
    org_id = int(request.path_params["org_id"])
    user = request.state.user
    conn = request.state.db

    org_row = conn.execute("SELECT organisation_id FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone()
    if org_row is None:
        return JSONResponse({"detail": "Organisation not found."}, status_code=404)

    denied = require_org_access(conn, user, org_id, allow_admin=False)
    if denied is not None:
        return denied

    os.makedirs(config.DOCS_DIR, exist_ok=True)
    content_type = (request.headers.get("content-type") or "").lower()
    now = utc_now_iso()

    if "multipart/form-data" in content_type:
        form = await request.form()
        doc_type = (form.get("doc_type") or "Supporting Document").strip()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"detail": "Multipart field 'file' is required."}, status_code=400)
        original_name = os.path.basename(upload.filename or "document.bin")
        ext = os.path.splitext(original_name)[1] or ".bin"
        stored_name = f"org_{org_id}_{uuid.uuid4().hex[:12]}{ext}"
        stored_path = os.path.join(config.DOCS_DIR, stored_name)
        data = await upload.read()
        with open(stored_path, "wb") as fh:
            fh.write(data)
    else:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"detail": "Expected multipart/form-data or JSON body."}, status_code=400)
        doc_type = (body.get("doc_type") or "Supporting Document").strip()
        original_name = os.path.basename((body.get("file_name") or "supporting_doc.txt").strip())
        stored_name = f"org_{org_id}_{uuid.uuid4().hex[:12]}_{original_name}"
        stored_path = os.path.join(config.DOCS_DIR, stored_name)
        notes = body.get("notes") or f"Document reference submitted for {original_name}"
        with open(stored_path, "w", encoding="utf-8") as fh:
            fh.write(notes)

    cur = conn.execute(
        """
        INSERT INTO organisation_documents (
            organisation_id, doc_type, file_name, storage_path, review_status, uploaded_at
        ) VALUES (?, ?, ?, ?, 'PENDING', ?)
        """,
        (org_id, doc_type, original_name, stored_path, now),
    )
    doc_id = cur.lastrowid
    log_audit(
        conn,
        user["user_id"],
        user["role"],
        "ORG_DOCUMENT_UPLOADED",
        "organisation_document",
        doc_id,
        {"organisation_id": org_id, "doc_type": doc_type, "file_name": original_name},
        get_client_ip(request),
    )
    conn.commit()
    doc = dict(
        conn.execute(
            "SELECT document_id, organisation_id, doc_type, file_name, review_status, uploaded_at "
            "FROM organisation_documents WHERE document_id = ?",
            (doc_id,),
        ).fetchone()
    )
    return JSONResponse({"document": doc}, status_code=201)


@require_roles("ADMIN")
async def admin_list_organisations(request: Request):
    """Admin-only organisation review queue (supports optional ?status= filter)."""
    conn = request.state.db
    status_filter = (request.query_params.get("status") or "").strip().upper()
    if status_filter:
        rows = conn.execute(
            """
            SELECT o.*, u.email AS owner_email, u.full_name AS owner_name
            FROM organisations o
            JOIN users u ON u.user_id = o.owner_user_id
            WHERE o.verification_status = ?
            ORDER BY o.organisation_id DESC
            """,
            (status_filter,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT o.*, u.email AS owner_email, u.full_name AS owner_name
            FROM organisations o
            JOIN users u ON u.user_id = o.owner_user_id
            ORDER BY o.organisation_id DESC
            """
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        item["documents"] = _get_org_documents(conn, item["organisation_id"])
        items.append(item)
    return JSONResponse({"organisations": items})


@require_roles("ADMIN")
async def admin_review_organisation(request: Request):
    """Admin-only decision endpoint to verify, request corrections, suspend, or revoke an org."""
    org_id = int(request.path_params["org_id"])
    admin = request.state.user
    conn = request.state.db

    org_row = conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone()
    if org_row is None:
        return JSONResponse({"detail": "Organisation not found."}, status_code=404)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    new_status = (body.get("verification_status") or "").strip().upper()
    review_notes = (body.get("review_notes") or "").strip()
    if new_status not in ALLOWED_REVIEW_STATUSES:
        return JSONResponse(
            {"detail": f"verification_status must be one of {sorted(ALLOWED_REVIEW_STATUSES)}."},
            status_code=400,
        )
    if not review_notes:
        return JSONResponse({"detail": "review_notes is required for auditability."}, status_code=400)

    now = utc_now_iso()
    conn.execute(
        """
        UPDATE organisations
        SET verification_status = ?, review_notes = ?, reviewed_by = ?, reviewed_at = ?
        WHERE organisation_id = ?
        """,
        (new_status, review_notes, admin["user_id"], now, org_id),
    )
    if new_status == "VERIFIED":
        conn.execute(
            "UPDATE organisation_documents SET review_status = 'REVIEWED' WHERE organisation_id = ?",
            (org_id,),
        )
    elif new_status in ("SUSPENDED", "REVOKED"):
        conn.execute(
            "UPDATE organisation_documents SET review_status = 'FLAGGED' WHERE organisation_id = ?",
            (org_id,),
        )

    log_audit(
        conn,
        admin["user_id"],
        admin["role"],
        "ORG_REVIEWED",
        "organisation",
        org_id,
        {
            "old_status": org_row["verification_status"],
            "new_status": new_status,
            "review_notes": review_notes,
        },
        get_client_ip(request),
    )
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone())
    updated["documents"] = _get_org_documents(conn, org_id)
    return JSONResponse({"organisation": updated})


@require_auth
async def download_org_document(request: Request):
    """Download/inspect an organisation's uploaded supporting document (member or ADMIN only)."""
    org_id = int(request.path_params["org_id"])
    doc_id = int(request.path_params["doc_id"])
    user = request.state.user
    conn = request.state.db

    denied = require_org_access(conn, user, org_id, allow_admin=True)
    if denied is not None:
        return denied

    doc = conn.execute(
        """
        SELECT file_name, storage_path FROM organisation_documents
        WHERE document_id = ? AND organisation_id = ?
        """,
        (doc_id, org_id),
    ).fetchone()
    if doc is None or not doc["storage_path"] or not os.path.exists(doc["storage_path"]):
        return JSONResponse({"detail": "Document file not found."}, status_code=404)
    return FileResponse(doc["storage_path"], filename=doc["file_name"])


org_routes = [
    Route("/api/organisations", create_organisation, methods=["POST"]),
    Route("/api/organisations/my", list_my_organisations, methods=["GET"]),
    Route("/api/organisations/{org_id:int}", get_organisation, methods=["GET"]),
    Route("/api/organisations/{org_id:int}", update_organisation, methods=["PUT"]),
    Route("/api/organisations/{org_id:int}/documents", upload_org_document, methods=["POST"]),
    Route("/api/organisations/{org_id:int}/documents/{doc_id:int}/download", download_org_document, methods=["GET"]),
    Route("/api/admin/organisations", admin_list_organisations, methods=["GET"]),
    Route("/api/admin/organisations/{org_id:int}/review", admin_review_organisation, methods=["POST"]),
]
