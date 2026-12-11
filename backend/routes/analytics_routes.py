"""
Organisation and Admin analytics & live scan-feed endpoints.
"""
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from backend.auth import require_roles


@require_roles("ORGANISATION")
async def org_analytics(request: Request):
    """Return isolated analytics and scan logs for the authenticated user's organisations."""
    user = request.state.user
    conn = request.state.db

    org_rows = conn.execute(
        """
        SELECT DISTINCT o.organisation_id, o.verification_status
        FROM organisations o
        LEFT JOIN organisation_members m ON m.organisation_id = o.organisation_id
        WHERE o.owner_user_id = ? OR m.user_id = ?
        """,
        (user["user_id"], user["user_id"]),
    ).fetchall()
    org_ids = [r["organisation_id"] for r in org_rows]
    if not org_ids:
        return JSONResponse(
            {
                "summary": {
                    "organisations_count": 0,
                    "verified_orgs_count": 0,
                    "publications_count": 0,
                    "active_qrs_count": 0,
                    "total_scans": 0,
                    "granted_scans": 0,
                    "wrong_angle_scans": 0,
                    "revoked_scans": 0,
                    "avg_latency_ms": 0.0,
                },
                "recent_scans": [],
            }
        )

    placeholders = ",".join("?" for _ in org_ids)
    pub_count = conn.execute(
        f"SELECT COUNT(*) FROM publications WHERE organisation_id IN ({placeholders})",
        org_ids,
    ).fetchone()[0]
    active_qr_count = conn.execute(
        f"""
        SELECT COUNT(*) FROM qr_registry q
        JOIN publications p ON p.publication_id = q.publication_id
        WHERE p.organisation_id IN ({placeholders}) AND q.status = 'ACTIVE'
        """,
        org_ids,
    ).fetchone()[0]

    scan_agg = conn.execute(
        f"""
        SELECT
            COUNT(*) AS total_scans,
            SUM(CASE WHEN s.result_state = 'ACCESS_GRANTED' THEN 1 ELSE 0 END) AS granted_scans,
            SUM(CASE WHEN s.result_state = 'WRONG_ANGLE' THEN 1 ELSE 0 END) AS wrong_angle_scans,
            SUM(CASE WHEN s.result_state = 'QR_REVOKED' THEN 1 ELSE 0 END) AS revoked_scans,
            AVG(s.latency_ms) AS avg_latency_ms
        FROM scan_logs s
        JOIN qr_registry q ON q.qr_id = s.qr_id
        JOIN publications p ON p.publication_id = q.publication_id
        WHERE p.organisation_id IN ({placeholders})
        """,
        org_ids,
    ).fetchone()

    recent_rows = conn.execute(
        f"""
        SELECT s.scan_id, s.reference_id_detected, s.result_state, s.measured_angle_deg,
               s.angle_passed, s.key_passed, s.lifecycle_passed, s.latency_ms,
               s.source_mode, s.created_at, p.title AS publication_title, p.type AS publication_type
        FROM scan_logs s
        JOIN qr_registry q ON q.qr_id = s.qr_id
        JOIN publications p ON p.publication_id = q.publication_id
        WHERE p.organisation_id IN ({placeholders})
        ORDER BY s.scan_id DESC
        LIMIT 30
        """,
        org_ids,
    ).fetchall()

    return JSONResponse(
        {
            "summary": {
                "organisations_count": len(org_rows),
                "verified_orgs_count": sum(1 for r in org_rows if r["verification_status"] == "VERIFIED"),
                "publications_count": int(pub_count or 0),
                "active_qrs_count": int(active_qr_count or 0),
                "total_scans": int(scan_agg["total_scans"] or 0),
                "granted_scans": int(scan_agg["granted_scans"] or 0),
                "wrong_angle_scans": int(scan_agg["wrong_angle_scans"] or 0),
                "revoked_scans": int(scan_agg["revoked_scans"] or 0),
                "avg_latency_ms": round(float(scan_agg["avg_latency_ms"] or 0.0), 1),
            },
            "recent_scans": [dict(r) for r in recent_rows],
        }
    )


@require_roles("ADMIN")
async def admin_analytics(request: Request):
    """Return platform-wide KPI summary, scan outcome breakdown, and recent scan log feed."""
    conn = request.state.db

    users_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    pending_orgs = conn.execute("SELECT COUNT(*) FROM organisations WHERE verification_status = 'PENDING_REVIEW'").fetchone()[0]
    verified_orgs = conn.execute("SELECT COUNT(*) FROM organisations WHERE verification_status = 'VERIFIED'").fetchone()[0]
    pending_pubs = conn.execute("SELECT COUNT(*) FROM publications WHERE status = 'PENDING_REVIEW'").fetchone()[0]
    active_pubs = conn.execute("SELECT COUNT(*) FROM publications WHERE status IN ('APPROVED', 'ACTIVE')").fetchone()[0]
    donation_campaigns = conn.execute("SELECT COUNT(*) FROM publications WHERE type = 'DONATION_CAMPAIGN'").fetchone()[0]
    active_qrs = conn.execute("SELECT COUNT(*) FROM qr_registry WHERE status = 'ACTIVE'").fetchone()[0]
    revoked_qrs = conn.execute("SELECT COUNT(*) FROM qr_registry WHERE status IN ('REVOKED', 'SUSPENDED')").fetchone()[0]
    pending_reports = conn.execute(
        "SELECT COUNT(*) FROM public_reports WHERE status IN ('SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION')"
    ).fetchone()[0]

    scan_agg = conn.execute(
        """
        SELECT
            COUNT(*) AS total_scans,
            SUM(CASE WHEN result_state = 'ACCESS_GRANTED' THEN 1 ELSE 0 END) AS granted_scans,
            SUM(CASE WHEN result_state != 'ACCESS_GRANTED' THEN 1 ELSE 0 END) AS denied_scans,
            AVG(latency_ms) AS avg_latency_ms
        FROM scan_logs
        """
    ).fetchone()

    breakdown_rows = conn.execute(
        """
        SELECT result_state, COUNT(*) AS count
        FROM scan_logs
        GROUP BY result_state
        ORDER BY count DESC
        """
    ).fetchall()

    recent_rows = conn.execute(
        """
        SELECT s.scan_id, s.reference_id_detected, s.result_state, s.measured_angle_deg,
               s.angle_passed, s.key_passed, s.lifecycle_passed, s.latency_ms,
               s.source_mode, s.created_at,
               p.title AS publication_title, p.type AS publication_type,
               o.name AS organisation_name
        FROM scan_logs s
        LEFT JOIN qr_registry q ON q.qr_id = s.qr_id
        LEFT JOIN publications p ON p.publication_id = q.publication_id
        LEFT JOIN organisations o ON o.organisation_id = p.organisation_id
        ORDER BY s.scan_id DESC
        LIMIT 40
        """
    ).fetchall()

    return JSONResponse(
        {
            "summary": {
                "users_count": int(users_count or 0),
                "pending_orgs": int(pending_orgs or 0),
                "verified_orgs": int(verified_orgs or 0),
                "pending_publications": int(pending_pubs or 0),
                "active_publications": int(active_pubs or 0),
                "donation_campaigns": int(donation_campaigns or 0),
                "active_qrs": int(active_qrs or 0),
                "revoked_or_suspended_qrs": int(revoked_qrs or 0),
                "total_scans": int(scan_agg["total_scans"] or 0),
                "granted_scans": int(scan_agg["granted_scans"] or 0),
                "denied_scans": int(scan_agg["denied_scans"] or 0),
                "pending_reports": int(pending_reports or 0),
                "avg_latency_ms": round(float(scan_agg["avg_latency_ms"] or 0.0), 1),
            },
            "outcome_breakdown": [dict(r) for r in breakdown_rows],
            "recent_scans": [dict(r) for r in recent_rows],
        }
    )


analytics_routes = [
    Route("/api/org/analytics", org_analytics, methods=["GET"]),
    Route("/api/admin/analytics", admin_analytics, methods=["GET"]),
]
