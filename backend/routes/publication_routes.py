"""
Publication submission, admin approval, Secure QR issuance, and QR lifecycle management routes.
"""
import os
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

import config
from backend.auth import get_client_ip, is_org_member, require_auth, require_org_access, require_roles
from backend.database import get_connection, log_audit, utc_now_iso
from backend.qr_engine.crypto_mask import generate_secure_qr_bundle

PUB_TYPES = {"EVENT", "ANNOUNCEMENT", "DONATION_CAMPAIGN"}
ADMIN_PUB_DECISIONS = {"APPROVED", "REJECTED", "NEEDS_CORRECTION", "SUSPENDED", "REVOKED"}
ALLOWED_QR_STATUSES = {"ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED"}


def _mask_account_ref(raw_ref: str) -> str:
    clean = (raw_ref or "").strip()
    if len(clean) <= 6:
        return "*" * max(len(clean) - 2, 1) + clean[-2:]
    return f"{clean[:4]}-****-{clean[-4:]}"


def _next_tl_reference(conn) -> str:
    rows = conn.execute("SELECT reference_id FROM qr_registry WHERE reference_id LIKE 'TL%'").fetchall()
    max_num = 100
    for r in rows:
        suffix = r["reference_id"][2:]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return f"TL{max_num + 1:06d}"


def _enrich_publication(conn, pub_row) -> dict:
    pub = dict(pub_row)
    qr_row = conn.execute(
        """
        SELECT qr_id, publication_id, reference_id, qr_format_version,
               target_angle_deg, tolerance_deg, status, issued_by, issued_at,
               expires_at, revoked_at, revoked_reason
        FROM qr_registry
        WHERE publication_id = ?
        ORDER BY qr_id DESC LIMIT 1
        """,
        (pub["publication_id"],),
    ).fetchone()
    if qr_row:
        qr = dict(qr_row)
        stats = conn.execute(
            """
            SELECT COUNT(*) AS total_scans,
                   SUM(CASE WHEN result_state = 'ACCESS_GRANTED' THEN 1 ELSE 0 END) AS granted_scans
            FROM scan_logs WHERE qr_id = ?
            """,
            (qr["qr_id"],),
        ).fetchone()
        qr["total_scans"] = int(stats["total_scans"] or 0)
        qr["granted_scans"] = int(stats["granted_scans"] or 0)
        qr["image_url"] = f"/api/qrs/{qr['reference_id']}/image"
        qr["poster_url"] = f"/api/qrs/{qr['reference_id']}/poster"
        pub["qr"] = qr
    else:
        pub["qr"] = None

    pay_row = conn.execute(
        """
        SELECT destination_id, account_holder_name, provider,
               account_reference_masked, evidence_notes, matching_status, verified_at
        FROM payment_destinations
        WHERE publication_id = ?
        """,
        (pub["publication_id"],),
    ).fetchone()
    pub["payment_destination"] = dict(pay_row) if pay_row else None

    reviews = conn.execute(
        """
        SELECT r.review_id, r.decision, r.reason, r.reviewed_at, u.full_name AS reviewer_name
        FROM publication_reviews r
        LEFT JOIN users u ON u.user_id = r.reviewer_id
        WHERE r.publication_id = ?
        ORDER BY r.review_id DESC
        """,
        (pub["publication_id"],),
    ).fetchall()
    pub["reviews"] = [dict(rv) for rv in reviews]
    return pub


@require_roles("ORGANISATION")
async def create_publication(request: Request):
    """Submit a new EVENT, ANNOUNCEMENT, or DONATION_CAMPAIGN for admin review."""
    user = request.state.user
    conn = request.state.db
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    org_id = body.get("organisation_id")
    if org_id is None:
        own_org = conn.execute(
            """
            SELECT o.organisation_id FROM organisations o
            LEFT JOIN organisation_members m ON m.organisation_id = o.organisation_id
            WHERE o.owner_user_id = ? OR m.user_id = ?
            ORDER BY o.organisation_id ASC LIMIT 1
            """,
            (user["user_id"], user["user_id"]),
        ).fetchone()
        if own_org is None:
            return JSONResponse({"detail": "Create an organisation profile first."}, status_code=400)
        org_id = own_org["organisation_id"]
    else:
        org_id = int(org_id)

    denied = require_org_access(conn, user, org_id, allow_admin=False)
    if denied is not None:
        return denied

    org_row = conn.execute("SELECT * FROM organisations WHERE organisation_id = ?", (org_id,)).fetchone()
    if org_row is None:
        return JSONResponse({"detail": "Organisation not found."}, status_code=404)
    if org_row["verification_status"] != "VERIFIED":
        return JSONResponse(
            {"detail": f"Organisation must be VERIFIED before submitting publications (current: {org_row['verification_status']})."},
            status_code=400,
        )

    pub_type = (body.get("type") or "").strip().upper()
    title = (body.get("title") or "").strip()
    description = (body.get("description") or "").strip()
    submitted_url = (body.get("submitted_url") or "").strip()
    if pub_type not in PUB_TYPES:
        return JSONResponse({"detail": f"type must be one of {sorted(PUB_TYPES)}."}, status_code=400)
    if not title or not description or not submitted_url:
        return JSONResponse({"detail": "title, description, and submitted_url are required."}, status_code=400)
    if not (submitted_url.startswith("http://") or submitted_url.startswith("https://")):
        return JSONResponse({"detail": "submitted_url must start with http:// or https://."}, status_code=400)

    pay = body.get("payment_destination") or {}
    if pub_type == "DONATION_CAMPAIGN":
        acc_holder = (pay.get("account_holder_name") or "").strip()
        provider = (pay.get("provider") or "").strip()
        acc_ref = (pay.get("account_reference") or "").strip()
        if not acc_holder or not provider or not acc_ref:
            return JSONResponse(
                {"detail": "DONATION_CAMPAIGN requires payment_destination (account_holder_name, provider, account_reference)."},
                status_code=400,
            )

    now = utc_now_iso()
    target_val = body.get("fundraising_target")
    try:
        fundraising_target = float(target_val) if target_val not in (None, "") else None
    except (TypeError, ValueError):
        return JSONResponse({"detail": "fundraising_target must be numeric."}, status_code=400)

    cur = conn.execute(
        """
        INSERT INTO publications (
            organisation_id, created_by_user_id, type, title, description, venue,
            submitted_url, contact_info, beneficiary_info, fundraising_target,
            status, start_at, end_at, submitted_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_REVIEW', ?, ?, ?, ?)
        """,
        (
            org_id,
            user["user_id"],
            pub_type,
            title,
            description,
            (body.get("venue") or "").strip(),
            submitted_url,
            (body.get("contact_info") or org_row["contact_email"]).strip(),
            (body.get("beneficiary_info") or "").strip(),
            fundraising_target,
            (body.get("start_at") or "").strip(),
            (body.get("end_at") or "").strip(),
            now,
            now,
        ),
    )
    pub_id = cur.lastrowid

    if pub_type == "DONATION_CAMPAIGN":
        acc_ref = (pay.get("account_reference") or "").strip()
        conn.execute(
            """
            INSERT INTO payment_destinations (
                publication_id, account_holder_name, provider,
                account_reference_masked, account_reference_protected,
                evidence_notes, matching_status
            ) VALUES (?, ?, ?, ?, ?, ?, 'PENDING')
            """,
            (
                pub_id,
                pay["account_holder_name"].strip(),
                pay["provider"].strip(),
                _mask_account_ref(acc_ref),
                acc_ref,
                (pay.get("evidence_notes") or "").strip(),
            ),
        )

    log_audit(
        conn,
        user["user_id"],
        user["role"],
        "PUBLICATION_SUBMITTED",
        "publication",
        pub_id,
        {"organisation_id": org_id, "type": pub_type, "title": title},
        get_client_ip(request),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT p.*, o.name AS organisation_name, o.verification_status AS organisation_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        WHERE p.publication_id = ?
        """,
        (pub_id,),
    ).fetchone()
    return JSONResponse({"publication": _enrich_publication(conn, row)}, status_code=201)


@require_roles("ORGANISATION")
async def list_my_publications(request: Request):
    """List all publications belonging to the authenticated organisation user."""
    user = request.state.user
    conn = request.state.db
    rows = conn.execute(
        """
        SELECT DISTINCT p.*, o.name AS organisation_name, o.verification_status AS organisation_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        LEFT JOIN organisation_members m ON m.organisation_id = o.organisation_id
        WHERE o.owner_user_id = ? OR m.user_id = ?
        ORDER BY p.publication_id DESC
        """,
        (user["user_id"], user["user_id"]),
    ).fetchall()
    return JSONResponse({"publications": [_enrich_publication(conn, r) for r in rows]})


@require_auth
async def get_publication(request: Request):
    """Return single publication details (org member or ADMIN only)."""
    pub_id = int(request.path_params["pub_id"])
    user = request.state.user
    conn = request.state.db
    row = conn.execute(
        """
        SELECT p.*, o.name AS organisation_name, o.verification_status AS organisation_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        WHERE p.publication_id = ?
        """,
        (pub_id,),
    ).fetchone()
    if row is None:
        return JSONResponse({"detail": "Publication not found."}, status_code=404)
    if user["role"] != "ADMIN" and not is_org_member(conn, user["user_id"], row["organisation_id"]):
        return JSONResponse({"detail": "Forbidden."}, status_code=403)
    return JSONResponse({"publication": _enrich_publication(conn, row)})


@require_roles("ORGANISATION")
async def request_cancel_publication(request: Request):
    """Allow an organisation to request cancellation / suspend its own publication."""
    pub_id = int(request.path_params["pub_id"])
    user = request.state.user
    conn = request.state.db
    row = conn.execute("SELECT * FROM publications WHERE publication_id = ?", (pub_id,)).fetchone()
    if row is None:
        return JSONResponse({"detail": "Publication not found."}, status_code=404)
    denied = require_org_access(conn, user, row["organisation_id"], allow_admin=False)
    if denied is not None:
        return denied

    try:
        body = await request.json()
    except Exception:
        body = {}
    reason = (body.get("reason") or "Cancellation requested by organisation.").strip()

    now = utc_now_iso()
    conn.execute("UPDATE publications SET status = 'SUSPENDED' WHERE publication_id = ?", (pub_id,))
    conn.execute(
        """
        UPDATE qr_registry SET status = 'SUSPENDED', revoked_reason = ?
        WHERE publication_id = ? AND status = 'ACTIVE'
        """,
        (reason, pub_id),
    )
    log_audit(
        conn,
        user["user_id"],
        user["role"],
        "ORG_CANCELLATION_REQUESTED",
        "publication",
        pub_id,
        {"reason": reason},
        get_client_ip(request),
    )
    conn.commit()
    return JSONResponse({"publication_id": pub_id, "status": "SUSPENDED", "reason": reason, "updated_at": now})


@require_roles("ADMIN")
async def admin_list_publications(request: Request):
    """Admin-only publication review queue with optional status/type filters."""
    conn = request.state.db
    status_filter = (request.query_params.get("status") or "").strip().upper()
    type_filter = (request.query_params.get("type") or "").strip().upper()

    clauses = []
    params = []
    if status_filter:
        clauses.append("p.status = ?")
        params.append(status_filter)
    if type_filter:
        clauses.append("p.type = ?")
        params.append(type_filter)
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

    rows = conn.execute(
        f"""
        SELECT p.*, o.name AS organisation_name, o.registration_no,
               o.verification_status AS organisation_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        {where_sql}
        ORDER BY p.publication_id DESC
        """,
        params,
    ).fetchall()
    return JSONResponse({"publications": [_enrich_publication(conn, r) for r in rows]})


@require_roles("ADMIN")
async def admin_review_publication(request: Request):
    """
    Admin approval/rejection endpoint.
    On APPROVED: freezes approved_url, marks payment matched (for donations),
    issues a unique TL000xxx Secure QR (SHA-256 359-module mask), and registers it.
    """
    pub_id = int(request.path_params["pub_id"])
    admin = request.state.user
    conn = request.state.db

    pub_row = conn.execute(
        """
        SELECT p.*, o.name AS org_name, o.verification_status AS org_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        WHERE p.publication_id = ?
        """,
        (pub_id,),
    ).fetchone()
    if pub_row is None:
        return JSONResponse({"detail": "Publication not found."}, status_code=404)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    decision = (body.get("decision") or "").strip().upper()
    reason = (body.get("reason") or "").strip()
    if decision not in ADMIN_PUB_DECISIONS:
        return JSONResponse({"detail": f"decision must be one of {sorted(ADMIN_PUB_DECISIONS)}."}, status_code=400)
    if not reason:
        return JSONResponse({"detail": "reason is required."}, status_code=400)

    now = utc_now_iso()
    if decision == "APPROVED":
        if pub_row["org_status"] != "VERIFIED":
            return JSONResponse(
                {"detail": f"Cannot approve publication: parent organisation is {pub_row['org_status']}."},
                status_code=400,
            )
        approved_url = (body.get("approved_url") or pub_row["submitted_url"]).strip()
        conn.execute(
            """
            UPDATE publications
            SET status = 'ACTIVE', approved_url = ?, approved_at = ?
            WHERE publication_id = ?
            """,
            (approved_url, now, pub_id),
        )
        if pub_row["type"] == "DONATION_CAMPAIGN":
            pay_match = "MATCHED" if body.get("payment_matched", True) else "MISMATCHED"
            conn.execute(
                """
                UPDATE payment_destinations
                SET matching_status = ?, verified_by = ?, verified_at = ?
                WHERE publication_id = ?
                """,
                (pay_match, admin["user_id"], now, pub_id),
            )

        existing_qr = conn.execute(
            "SELECT * FROM qr_registry WHERE publication_id = ? AND status = 'ACTIVE'",
            (pub_id,),
        ).fetchone()

        if existing_qr is None:
            ref_id = _next_tl_reference(conn)
            bundle = generate_secure_qr_bundle(
                reference_id=ref_id,
                title=pub_row["title"],
                org_name=pub_row["org_name"],
                pub_type=pub_row["type"],
                out_dir=config.QRS_DIR,
                target_angle_deg=config.THETA_DEG,
                tolerance_deg=config.TOLERANCE_DEG,
            )
            cur_qr = conn.execute(
                """
                INSERT INTO qr_registry (
                    publication_id, reference_id, qr_format_version,
                    target_angle_deg, tolerance_deg, image_path, poster_path,
                    status, issued_by, issued_at
                ) VALUES (?, ?, 'V2-H-XOR-SHA256', ?, ?, ?, ?, 'ACTIVE', ?, ?)
                """,
                (
                    pub_id,
                    ref_id,
                    config.THETA_DEG,
                    config.TOLERANCE_DEG,
                    bundle["qr_path"],
                    bundle["poster_path"],
                    admin["user_id"],
                    now,
                ),
            )
            qr_id = cur_qr.lastrowid
            conn.execute(
                """
                INSERT INTO qr_key_metadata (
                    qr_id, reference_id, key_version, mask_type, secret_material_protected, created_at
                ) VALUES (?, ?, 'SHA256-359MOD-v1', 'SHA256_DATA_MASK', ?, ?)
                """,
                (qr_id, ref_id, bundle["secret_material"], now),
            )
            log_audit(
                conn,
                admin["user_id"],
                admin["role"],
                "SECURE_QR_ISSUED",
                "qr_registry",
                qr_id,
                {
                    "publication_id": pub_id,
                    "reference_id": ref_id,
                    "flipped_modules": bundle["flipped_modules"],
                    "standard_decoder_blocked": bundle["standard_decoder_blocked"],
                },
                get_client_ip(request),
            )
    else:
        conn.execute("UPDATE publications SET status = ? WHERE publication_id = ?", (decision, pub_id))
        if decision in ("SUSPENDED", "REVOKED"):
            conn.execute(
                """
                UPDATE qr_registry
                SET status = ?, revoked_at = ?, revoked_reason = ?
                WHERE publication_id = ?
                """,
                (decision, now if decision == "REVOKED" else None, reason, pub_id),
            )

    conn.execute(
        """
        INSERT INTO publication_reviews (publication_id, reviewer_id, decision, reason, reviewed_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (pub_id, admin["user_id"], decision, reason, now),
    )
    log_audit(
        conn,
        admin["user_id"],
        admin["role"],
        "PUBLICATION_REVIEWED",
        "publication",
        pub_id,
        {"decision": decision, "reason": reason},
        get_client_ip(request),
    )
    conn.commit()
    updated = conn.execute(
        """
        SELECT p.*, o.name AS organisation_name, o.verification_status AS organisation_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        WHERE p.publication_id = ?
        """,
        (pub_id,),
    ).fetchone()
    return JSONResponse({"publication": _enrich_publication(conn, updated)})


@require_roles("ADMIN")
async def admin_list_qrs(request: Request):
    """Admin-only Secure QR Registry view (never exposes secret keys)."""
    conn = request.state.db
    rows = conn.execute(
        """
        SELECT q.qr_id, q.publication_id, q.reference_id, q.qr_format_version,
               q.target_angle_deg, q.tolerance_deg, q.status, q.issued_at,
               q.expires_at, q.revoked_at, q.revoked_reason,
               k.mask_type, k.key_version,
               p.title AS publication_title, p.type AS publication_type, p.approved_url,
               o.name AS organisation_name,
               (SELECT COUNT(*) FROM scan_logs s WHERE s.qr_id = q.qr_id) AS total_scans,
               (SELECT COUNT(*) FROM scan_logs s WHERE s.qr_id = q.qr_id AND s.result_state = 'ACCESS_GRANTED') AS granted_scans
        FROM qr_registry q
        LEFT JOIN qr_key_metadata k ON k.qr_id = q.qr_id
        JOIN publications p ON p.publication_id = q.publication_id
        JOIN organisations o ON o.organisation_id = p.organisation_id
        ORDER BY q.qr_id DESC
        """
    ).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        item["image_url"] = f"/api/qrs/{item['reference_id']}/image"
        item["poster_url"] = f"/api/qrs/{item['reference_id']}/poster"
        items.append(item)
    return JSONResponse({"qrs": items})


@require_roles("ADMIN")
async def admin_update_qr_status(request: Request):
    """Admin lifecycle endpoint to activate, suspend, revoke, or expire a Secure QR."""
    qr_id = int(request.path_params["qr_id"])
    admin = request.state.user
    conn = request.state.db

    qr_row = conn.execute("SELECT * FROM qr_registry WHERE qr_id = ?", (qr_id,)).fetchone()
    if qr_row is None:
        return JSONResponse({"detail": "QR record not found."}, status_code=404)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    new_status = (body.get("status") or "").strip().upper()
    reason = (body.get("reason") or "").strip()
    if new_status not in ALLOWED_QR_STATUSES:
        return JSONResponse({"detail": f"status must be one of {sorted(ALLOWED_QR_STATUSES)}."}, status_code=400)
    if not reason:
        return JSONResponse({"detail": "reason is required for auditability."}, status_code=400)

    now = utc_now_iso()
    revoked_at = now if new_status == "REVOKED" else qr_row["revoked_at"]
    conn.execute(
        """
        UPDATE qr_registry
        SET status = ?, revoked_at = ?, revoked_reason = ?
        WHERE qr_id = ?
        """,
        (new_status, revoked_at, reason, qr_id),
    )
    conn.execute(
        "UPDATE publications SET status = ? WHERE publication_id = ?",
        (new_status, qr_row["publication_id"]),
    )
    log_audit(
        conn,
        admin["user_id"],
        admin["role"],
        "QR_STATUS_CHANGED",
        "qr_registry",
        qr_id,
        {
            "reference_id": qr_row["reference_id"],
            "old_status": qr_row["status"],
            "new_status": new_status,
            "reason": reason,
        },
        get_client_ip(request),
    )
    conn.commit()
    return JSONResponse(
        {
            "qr_id": qr_id,
            "reference_id": qr_row["reference_id"],
            "status": new_status,
            "reason": reason,
            "updated_at": now,
        }
    )


async def serve_qr_image(request: Request):
    ref_id = request.path_params["reference_id"]
    conn = get_connection()
    try:
        row = conn.execute("SELECT image_path FROM qr_registry WHERE reference_id = ?", (ref_id,)).fetchone()
    finally:
        conn.close()
    if row is None or not row["image_path"] or not os.path.exists(row["image_path"]):
        return JSONResponse({"detail": "QR image not found."}, status_code=404)
    return FileResponse(row["image_path"], media_type="image/png", filename=f"{ref_id}_qr.png")


async def serve_qr_poster(request: Request):
    ref_id = request.path_params["reference_id"]
    conn = get_connection()
    try:
        row = conn.execute("SELECT poster_path FROM qr_registry WHERE reference_id = ?", (ref_id,)).fetchone()
    finally:
        conn.close()
    if row is None or not row["poster_path"] or not os.path.exists(row["poster_path"]):
        return JSONResponse({"detail": "QR poster not found."}, status_code=404)
    return FileResponse(row["poster_path"], media_type="image/png", filename=f"{ref_id}_poster.png")


publication_routes = [
    Route("/api/publications", create_publication, methods=["POST"]),
    Route("/api/publications/my", list_my_publications, methods=["GET"]),
    Route("/api/publications/{pub_id:int}", get_publication, methods=["GET"]),
    Route("/api/publications/{pub_id:int}/request-cancel", request_cancel_publication, methods=["POST"]),
    Route("/api/admin/publications", admin_list_publications, methods=["GET"]),
    Route("/api/admin/publications/{pub_id:int}/review", admin_review_publication, methods=["POST"]),
    Route("/api/admin/qrs", admin_list_qrs, methods=["GET"]),
    Route("/api/admin/qrs/{qr_id:int}/status", admin_update_qr_status, methods=["POST"]),
    Route("/api/qrs/{reference_id}/image", serve_qr_image, methods=["GET"]),
    Route("/api/qrs/{reference_id}/poster", serve_qr_poster, methods=["GET"]),
]
