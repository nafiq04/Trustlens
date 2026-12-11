"""
Module 9 (Public Reporting & Admin Moderation) and Module 10 (Digital Awareness & Pre-/Post-Quiz) routes.
"""
import json
import os
import uuid
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

import config
from backend.auth import get_client_ip, get_current_user, require_auth, require_roles
from backend.database import get_connection, log_audit, utc_now_iso

ALLOWED_MOD_STATUSES = {"UNDER_REVIEW", "NEEDS_INFORMATION", "ACTION_TAKEN", "DISMISSED", "CLOSED"}


def _enrich_report(conn, r) -> dict:
    item = dict(r)
    ev_rows = conn.execute(
        """
        SELECT evidence_id, report_id, file_name, description, uploaded_at
        FROM report_evidence
        WHERE report_id = ?
        ORDER BY evidence_id DESC
        """,
        (item["report_id"],),
    ).fetchall()
    item["evidence"] = [dict(e) for e in ev_rows]
    return item


async def submit_report(request: Request):
    """Module 9: Submit a suspicious QR, URL, organisation, or campaign report (with optional evidence)."""
    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        user_id = user["user_id"] if user else None
        user_role = user["role"] if user else "PUBLIC_GUEST"
        content_type = (request.headers.get("content-type") or "").lower()

        target_type = ""
        target_reference = ""
        category = ""
        explanation = ""
        evidence_desc = ""
        upload = None

        if "multipart/form-data" in content_type:
            form = await request.form()
            target_type = (form.get("target_type") or "").strip().upper()
            target_reference = (form.get("target_reference") or "").strip()
            category = (form.get("category") or "SUSPICIOUS_ACTIVITY").strip().upper()
            explanation = (form.get("explanation") or "").strip()
            evidence_desc = (form.get("evidence_description") or "").strip()
            upload = form.get("file")
        else:
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)
            target_type = (body.get("target_type") or "").strip().upper()
            target_reference = (body.get("target_reference") or "").strip()
            category = (body.get("category") or "SUSPICIOUS_ACTIVITY").strip().upper()
            explanation = (body.get("explanation") or "").strip()
            evidence_desc = (body.get("evidence_description") or "").strip()

        if not target_type or not target_reference or len(explanation) < 8:
            return JSONResponse(
                {"detail": "target_type, target_reference, and explanation (min 8 chars) are required."},
                status_code=400,
            )

        # Resolve linked publication if target_reference matches a QR ref or publication ID
        pub_id = None
        qr_match = conn.execute(
            "SELECT publication_id FROM qr_registry WHERE upper(reference_id) = upper(?)",
            (target_reference,),
        ).fetchone()
        if qr_match:
            pub_id = qr_match["publication_id"]
        elif target_reference.isdigit():
            pub_match = conn.execute(
                "SELECT publication_id FROM publications WHERE publication_id = ?",
                (int(target_reference),),
            ).fetchone()
            if pub_match:
                pub_id = pub_match["publication_id"]

        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO public_reports (
                reporter_user_id, target_type, target_reference, publication_id,
                category, explanation, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'SUBMITTED', ?, ?)
            """,
            (user_id, target_type, target_reference, pub_id, category, explanation, now, now),
        )
        report_id = cur.lastrowid

        if upload is not None and hasattr(upload, "read"):
            data = await upload.read()
            if data:
                os.makedirs(config.EVIDENCE_DIR, exist_ok=True)
                orig = os.path.basename(upload.filename or "evidence.bin")
                ext = os.path.splitext(orig)[1] or ".bin"
                stored_name = f"rep_{report_id}_{uuid.uuid4().hex[:10]}{ext}"
                stored_path = os.path.join(config.EVIDENCE_DIR, stored_name)
                with open(stored_path, "wb") as fh:
                    fh.write(data)
                conn.execute(
                    """
                    INSERT INTO report_evidence (report_id, file_name, storage_path, description, uploaded_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (report_id, orig, stored_path, evidence_desc or "Reporter-submitted evidence", now),
                )

        log_audit(
            conn,
            user_id,
            user_role,
            "PUBLIC_REPORT_SUBMITTED",
            "public_report",
            report_id,
            {"target_type": target_type, "target_reference": target_reference, "category": category, "publication_id": pub_id},
            get_client_ip(request),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM public_reports WHERE report_id = ?", (report_id,)).fetchone()
        return JSONResponse(
            {
                "report": _enrich_report(conn, row),
                "notice": (
                    "Report received for moderator review. Submitted reports are treated as allegations/signals "
                    "pending verification, not established facts."
                ),
            },
            status_code=201,
        )
    finally:
        conn.close()


@require_auth
async def list_my_reports(request: Request):
    """Return reports submitted by the currently authenticated user."""
    user = request.state.user
    conn = request.state.db
    rows = conn.execute(
        """
        SELECT r.*, p.title AS publication_title
        FROM public_reports r
        LEFT JOIN publications p ON p.publication_id = r.publication_id
        WHERE r.reporter_user_id = ?
        ORDER BY r.report_id DESC
        """,
        (user["user_id"],),
    ).fetchall()
    return JSONResponse({"reports": [_enrich_report(conn, r) for r in rows]})


@require_roles("ADMIN")
async def admin_list_reports(request: Request):
    """Admin moderation queue with optional ?status= filter."""
    conn = request.state.db
    status_filter = (request.query_params.get("status") or "").strip().upper()
    where_sql = "WHERE r.status = ?" if status_filter else ""
    params = (status_filter,) if status_filter else ()
    rows = conn.execute(
        f"""
        SELECT r.*, u.email AS reporter_email, p.title AS publication_title, p.status AS publication_status,
               q.qr_id, q.reference_id AS qr_reference_id, q.status AS qr_status
        FROM public_reports r
        LEFT JOIN users u ON u.user_id = r.reporter_user_id
        LEFT JOIN publications p ON p.publication_id = r.publication_id
        LEFT JOIN qr_registry q ON q.publication_id = r.publication_id
        {where_sql}
        ORDER BY r.report_id DESC
        """,
        params,
    ).fetchall()
    return JSONResponse({"reports": [_enrich_report(conn, r) for r in rows]})


@require_roles("ADMIN")
async def admin_download_evidence(request: Request):
    """Admin download of uploaded report evidence."""
    report_id = int(request.path_params["report_id"])
    evidence_id = int(request.path_params["evidence_id"])
    conn = request.state.db
    ev = conn.execute(
        "SELECT file_name, storage_path FROM report_evidence WHERE evidence_id = ? AND report_id = ?",
        (evidence_id, report_id),
    ).fetchone()
    if ev is None or not ev["storage_path"] or not os.path.exists(ev["storage_path"]):
        return JSONResponse({"detail": "Evidence file not found."}, status_code=404)
    return FileResponse(ev["storage_path"], filename=ev["file_name"])


@require_roles("ADMIN")
async def admin_moderate_report(request: Request):
    """Admin moderation action; can optionally revoke or suspend a linked TRUSTLENS QR/publication."""
    report_id = int(request.path_params["report_id"])
    admin = request.state.user
    conn = request.state.db

    rep = conn.execute("SELECT * FROM public_reports WHERE report_id = ?", (report_id,)).fetchone()
    if rep is None:
        return JSONResponse({"detail": "Report not found."}, status_code=404)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    new_status = (body.get("status") or "").strip().upper()
    notes = (body.get("moderator_notes") or "").strip()
    revoke_qr = bool(body.get("revoke_qr", False))
    suspend_pub = bool(body.get("suspend_publication", False))

    if new_status not in ALLOWED_MOD_STATUSES:
        return JSONResponse({"detail": f"status must be one of {sorted(ALLOWED_MOD_STATUSES)}."}, status_code=400)
    if not notes:
        return JSONResponse({"detail": "moderator_notes is required."}, status_code=400)

    now = utc_now_iso()
    conn.execute(
        """
        UPDATE public_reports
        SET status = ?, moderator_id = ?, moderator_notes = ?, updated_at = ?
        WHERE report_id = ?
        """,
        (new_status, admin["user_id"], notes, now, report_id),
    )

    pub_id = rep["publication_id"]
    if pub_id is None and rep["target_reference"]:
        qr_match = conn.execute(
            "SELECT publication_id FROM qr_registry WHERE upper(reference_id) = upper(?)",
            (rep["target_reference"],),
        ).fetchone()
        if qr_match:
            pub_id = qr_match["publication_id"]
            conn.execute("UPDATE public_reports SET publication_id = ? WHERE report_id = ?", (pub_id, report_id))

    qr_action_taken = None
    if pub_id is not None and (revoke_qr or suspend_pub):
        target_qr_status = "REVOKED" if revoke_qr else "SUSPENDED"
        qr_rows = conn.execute("SELECT qr_id, reference_id, status FROM qr_registry WHERE publication_id = ?", (pub_id,)).fetchall()
        conn.execute(
            """
            UPDATE qr_registry
            SET status = ?, revoked_at = ?, revoked_reason = ?
            WHERE publication_id = ?
            """,
            (target_qr_status, now if target_qr_status == "REVOKED" else None, notes, pub_id),
        )
        conn.execute("UPDATE publications SET status = ? WHERE publication_id = ?", (target_qr_status, pub_id))
        for q in qr_rows:
            log_audit(
                conn,
                admin["user_id"],
                admin["role"],
                "QR_STATUS_CHANGED",
                "qr_registry",
                q["qr_id"],
                {
                    "reference_id": q["reference_id"],
                    "old_status": q["status"],
                    "new_status": target_qr_status,
                    "reason": f"Triggered from report #{report_id}: {notes}",
                },
                get_client_ip(request),
            )
        qr_action_taken = target_qr_status

    log_audit(
        conn,
        admin["user_id"],
        admin["role"],
        "REPORT_MODERATED",
        "public_report",
        report_id,
        {"old_status": rep["status"], "new_status": new_status, "notes": notes, "qr_action": qr_action_taken},
        get_client_ip(request),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM public_reports WHERE report_id = ?", (report_id,)).fetchone()
    return JSONResponse({"report": _enrich_report(conn, updated), "qr_action_taken": qr_action_taken})


async def list_awareness_modules(request: Request):
    """Module 10: Return active awareness modules with simulations and quiz questions (answers omitted)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT module_id, slug, title, module_type, description, content_json, display_order
            FROM awareness_modules
            WHERE status = 'ACTIVE'
            ORDER BY display_order ASC, module_id ASC
            """
        ).fetchall()
        modules = []
        for r in rows:
            content = json.loads(r["content_json"])
            safe_questions = [
                {"index": i, "prompt": q["prompt"], "options": q["options"]}
                for i, q in enumerate(content.get("questions", []))
            ]
            modules.append(
                {
                    "module_id": r["module_id"],
                    "slug": r["slug"],
                    "title": r["title"],
                    "module_type": r["module_type"],
                    "description": r["description"],
                    "simulations": content.get("simulations", []),
                    "checklist": content.get("checklist", []),
                    "questions": safe_questions,
                    "max_score": len(safe_questions),
                }
            )
        return JSONResponse({"modules": modules})
    finally:
        conn.close()


async def submit_awareness_quiz(request: Request):
    """Module 10 (Demo 5): Grade PRE or POST test answers and record paired pre/post scores."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    module_id = body.get("module_id")
    stage = (body.get("stage") or "").strip().upper()
    answers = body.get("answers") or {}
    session_token = (body.get("session_token") or "").strip() or uuid.uuid4().hex[:16]

    if stage not in ("PRE", "POST") or not module_id:
        return JSONResponse({"detail": "module_id and stage ('PRE' or 'POST') are required."}, status_code=400)

    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        user_id = user["user_id"] if user else None

        mod = conn.execute(
            "SELECT * FROM awareness_modules WHERE module_id = ? AND status = 'ACTIVE'",
            (int(module_id),),
        ).fetchone()
        if mod is None:
            return JSONResponse({"detail": "Awareness module not found."}, status_code=404)

        content = json.loads(mod["content_json"])
        questions = content.get("questions", [])
        max_score = len(questions)
        score = 0
        feedback = []
        for idx, q in enumerate(questions):
            chosen = answers.get(str(idx), answers.get(idx))
            try:
                chosen_int = int(chosen) if chosen is not None else -1
            except (TypeError, ValueError):
                chosen_int = -1
            correct_idx = int(q["correct_index"])
            is_correct = chosen_int == correct_idx
            if is_correct:
                score += 1
            feedback.append(
                {
                    "index": idx,
                    "chosen_index": chosen_int,
                    "correct_index": correct_idx,
                    "is_correct": is_correct,
                    "explanation": q["explanation"],
                }
            )

        now = utc_now_iso()
        existing = conn.execute(
            """
            SELECT * FROM awareness_results
            WHERE module_id = ? AND session_token = ?
            ORDER BY result_id DESC LIMIT 1
            """,
            (int(module_id), session_token),
        ).fetchone()

        if existing is None:
            pre_val = score if stage == "PRE" else None
            post_val = score if stage == "POST" else None
            cur = conn.execute(
                """
                INSERT INTO awareness_results (
                    user_id, session_token, module_id, pre_score, post_score,
                    max_score, answers_json, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, session_token, int(module_id), pre_val, post_val, max_score, json.dumps({stage: answers}), now),
            )
            result_id = cur.lastrowid
        else:
            result_id = existing["result_id"]
            prev_ans = json.loads(existing["answers_json"] or "{}")
            prev_ans[stage] = answers
            if stage == "PRE":
                conn.execute(
                    """
                    UPDATE awareness_results
                    SET pre_score = ?, user_id = COALESCE(user_id, ?), answers_json = ?, completed_at = ?
                    WHERE result_id = ?
                    """,
                    (score, user_id, json.dumps(prev_ans), now, result_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE awareness_results
                    SET post_score = ?, user_id = COALESCE(user_id, ?), answers_json = ?, completed_at = ?
                    WHERE result_id = ?
                    """,
                    (score, user_id, json.dumps(prev_ans), now, result_id),
                )

        conn.commit()
        saved = dict(conn.execute("SELECT * FROM awareness_results WHERE result_id = ?", (result_id,)).fetchone())
        pct = round((score / max_score) * 100, 1) if max_score else 0.0
        return JSONResponse(
            {
                "result_id": result_id,
                "session_token": session_token,
                "module_id": int(module_id),
                "stage": stage,
                "score": score,
                "max_score": max_score,
                "pct": pct,
                "pre_score": saved["pre_score"],
                "post_score": saved["post_score"],
                "feedback": feedback,
            }
        )
    finally:
        conn.close()


async def awareness_summary(request: Request):
    """Return session-level Pre/Post scores and aggregate platform learning improvement metrics."""
    session_token = (request.query_params.get("session_token") or "").strip()
    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        all_rows = conn.execute(
            """
            SELECT r.*, m.title AS module_title
            FROM awareness_results r
            JOIN awareness_modules m ON m.module_id = r.module_id
            ORDER BY r.result_id DESC
            """
        ).fetchall()

        paired = [r for r in all_rows if r["pre_score"] is not None and r["post_score"] is not None and r["max_score"] > 0]
        avg_pre = round(sum((r["pre_score"] / r["max_score"]) * 100 for r in paired) / len(paired), 1) if paired else 0.0
        avg_post = round(sum((r["post_score"] / r["max_score"]) * 100 for r in paired) / len(paired), 1) if paired else 0.0
        avg_gain = round(avg_post - avg_pre, 1) if paired else 0.0

        my_results = []
        for r in all_rows:
            if (session_token and r["session_token"] == session_token) or (user and r["user_id"] == user["user_id"]):
                my_results.append(dict(r))

        return JSONResponse(
            {
                "aggregate": {
                    "total_attempts": len(all_rows),
                    "completed_pairs": len(paired),
                    "avg_pre_pct": avg_pre,
                    "avg_post_pct": avg_post,
                    "avg_gain_pct": avg_gain,
                },
                "my_results": my_results,
            }
        )
    finally:
        conn.close()


community_routes = [
    Route("/api/reports", submit_report, methods=["POST"]),
    Route("/api/reports/my", list_my_reports, methods=["GET"]),
    Route("/api/admin/reports", admin_list_reports, methods=["GET"]),
    Route("/api/admin/reports/{report_id:int}/evidence/{evidence_id:int}/download", admin_download_evidence, methods=["GET"]),
    Route("/api/admin/reports/{report_id:int}/moderate", admin_moderate_report, methods=["POST"]),
    Route("/api/awareness/modules", list_awareness_modules, methods=["GET"]),
    Route("/api/awareness/submit", submit_awareness_quiz, methods=["POST"]),
    Route("/api/awareness/summary", awareness_summary, methods=["GET"]),
]
