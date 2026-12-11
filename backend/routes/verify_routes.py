"""
Route B (General Public Verification) & Module 8 (Donation Integrity Verification) routes.
Follows Section 13 transparent evidence-reporting principles: never claims a universal
SAFE or SCAM verdict; always reports checks performed, sources consulted, matched fields,
unverified fields, risk indicators, and official portal links.
"""
import base64
import ipaddress
import json
import re
from typing import Optional
from urllib.parse import urlparse

import cv2
import numpy as np
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from backend.auth import get_current_user
from backend.database import get_connection, utc_now_iso
from backend.qr_engine.engine import guide_frame

try:
    from pyzbar import pyzbar
except Exception:
    pyzbar = None

SHORTENER_DOMAINS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "cutt.ly",
    "is.gd",
    "rb.gy",
    "shorturl.at",
    "goo.gl",
    "ow.ly",
}
SUSPICIOUS_TLDS = {".xyz", ".top", ".click", ".zip", ".tk", ".buzz", ".loan", ".gq", ".ml", ".cf"}
BRAND_KEYWORDS = ("maybank", "cimb", "bankislam", "rhb", "tng", "touchngo", "bantuan", "kwsp", "lhdn", "pdrm", "usim")
OFFICIAL_ALLOW_SUFFIXES = ("usim.edu.my", "maybank2u.com.my", "cimbclicks.com.my", "bankislam.com.my", "gov.my", "peduliummah.org.my")

PORTAL_SEMAK_MULE = {
    "name": "PDRM Semak Mule",
    "url": "https://semakmule.rmp.gov.my",
    "purpose": "Official Royal Malaysia Police check for mule bank accounts and phone numbers",
}
PORTAL_ROS = {
    "name": "JPPM / ROS eROSES",
    "url": "https://eroses.gov.my",
    "purpose": "Official Registrar of Societies Malaysia verification portal",
}
PORTAL_SSM = {
    "name": "SSM e-Info",
    "url": "https://www.ssm-einfo.my",
    "purpose": "Companies Commission of Malaysia business registration check",
}
PORTAL_JKM = {
    "name": "JKM Welfare Portal",
    "url": "https://www.jkm.gov.my",
    "purpose": "Department of Social Welfare Malaysia registered charity reference",
}


def _norm_url(raw: str) -> str:
    return (raw or "").strip().rstrip("/")


def _digits_only(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


def _decode_standard_qr(img_bgr: np.ndarray) -> str:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    det = cv2.QRCodeDetector()
    for candidate in (gray, cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)):
        txt, _, _ = det.detectAndDecode(candidate)
        if txt:
            return txt.strip()
        if pyzbar is not None:
            try:
                res = pyzbar.decode(candidate, symbols=[pyzbar.ZBarSymbol.QRCODE])
                if res:
                    return res[0].data.decode(errors="ignore").strip()
            except Exception:
                pass
    return ""


async def _extract_qr_image(request: Request) -> Optional[np.ndarray]:
    content_type = (request.headers.get("content-type") or "").lower()
    raw_bytes = None
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            raw_bytes = await upload.read()
    else:
        try:
            body = await request.json()
        except Exception:
            return None
        b64 = (body.get("image_base64") or "").strip()
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        if b64:
            try:
                raw_bytes = base64.b64decode(b64)
            except Exception:
                return None
    if not raw_bytes:
        return None
    return cv2.imdecode(np.frombuffer(raw_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)


def _log_general_check(
    conn,
    user_id: Optional[int],
    submitted_type: str,
    submitted_value: str,
    decoded_destination: str,
    result_status: str,
    matched_fields: list,
    unverified_fields: list,
    risk_indicators: list,
    source_summary: str,
) -> tuple[int, str]:
    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO general_verification_checks (
            user_id, submitted_type, submitted_value, decoded_destination,
            result_status, matched_fields_json, unverified_fields_json,
            risk_indicators_json, source_summary, checked_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            submitted_type,
            submitted_value[:500],
            decoded_destination[:500],
            result_status,
            json.dumps(matched_fields),
            json.dumps(unverified_fields),
            json.dumps(risk_indicators),
            source_summary,
            now,
        ),
    )
    conn.commit()
    return cur.lastrowid, now


def inspect_url(url_str: str, conn) -> dict:
    """Inspect URL structure, rule-based phishing indicators, and TRUSTLENS registry records."""
    raw = (url_str or "").strip()
    if not raw:
        return {"error": "URL value is required."}
    if "://" not in raw:
        raw = "https://" + raw

    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    netloc = (parsed.netloc or "").lower()
    host = (parsed.hostname or "").lower()

    checks = [
        "URL scheme and hostname syntax inspection",
        "Rule-based phishing, shortener, and lookalike domain indicator check",
        "TRUSTLENS publication & organisation website registry lookup",
    ]
    sources = ["TRUSTLENS Internal Publication Registry", "Rule-Based URL Risk Inspector"]
    risk_indicators = []
    matched_fields = []
    unverified_fields = []

    if scheme != "https":
        risk_indicators.append(f"Insecure protocol ({scheme or 'unknown'}:// instead of https://).")

    if "@" in netloc:
        risk_indicators.append("Contains '@' authority separator often used to disguise true destination host.")

    try:
        ipaddress.ip_address(host)
        risk_indicators.append("Uses raw IP address instead of an organisational domain name.")
    except ValueError:
        pass

    if host in SHORTENER_DOMAINS:
        risk_indicators.append(f"Uses URL shortener ({host}) which hides the final landing destination.")

    if any(host.endswith(tld) for tld in SUSPICIOUS_TLDS):
        risk_indicators.append(f"Uses high-abuse top-level domain ({os_tld(host)}).")

    if host.startswith("xn--") or ".xn--" in host:
        risk_indicators.append("Uses punycode internationalized domain (possible homograph lookalike).")

    labels = [p for p in host.split(".") if p]
    if len(labels) > 4:
        risk_indicators.append(f"Excessive subdomain depth ({len(labels)} labels).")

    is_official_allow = any(host == s or host.endswith("." + s) for s in OFFICIAL_ALLOW_SUFFIXES)
    if not is_official_allow:
        for kw in BRAND_KEYWORDS:
            if kw in host:
                risk_indicators.append(f"Contains sensitive institution/aid keyword ('{kw}') on an unverified domain '{host}'.")
                break

    # Match against TRUSTLENS publications and organisations
    norm = _norm_url(raw)
    pub_row = conn.execute(
        """
        SELECT p.publication_id, p.title, p.type, p.status, p.approved_url, p.submitted_url,
               o.name AS org_name, o.verification_status AS org_status,
               q.reference_id, q.status AS qr_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        LEFT JOIN qr_registry q ON q.publication_id = p.publication_id
        WHERE rtrim(lower(p.approved_url), '/') = lower(?)
           OR rtrim(lower(p.submitted_url), '/') = lower(?)
        ORDER BY p.publication_id DESC LIMIT 1
        """,
        (norm, norm),
    ).fetchone()

    org_row = conn.execute(
        """
        SELECT organisation_id, name, verification_status, website_url
        FROM organisations
        WHERE rtrim(lower(website_url), '/') = lower(?)
        LIMIT 1
        """,
        (norm,),
    ).fetchone()

    # Check public reports targeting this URL or host
    rep_count = conn.execute(
        """
        SELECT COUNT(*) FROM public_reports
        WHERE lower(target_reference) LIKE ? AND status != 'DISMISSED'
        """,
        (f"%{host}%",) if host else ("",),
    ).fetchone()[0]
    if rep_count > 0:
        risk_indicators.append(f"{rep_count} community report(s) reference this domain in TRUSTLENS.")

    if pub_row is not None:
        matched_fields.append(f"Matched TRUSTLENS publication: {pub_row['title']} ({pub_row['org_name']})")
        matched_fields.append(f"Publication status: {pub_row['status']} · QR status: {pub_row['qr_status'] or 'N/A'}")
        if pub_row["status"] in ("REVOKED", "SUSPENDED") or pub_row["qr_status"] in ("REVOKED", "SUSPENDED"):
            risk_indicators.append(f"Matched TRUSTLENS record is currently {pub_row['qr_status'] or pub_row['status']}.")
            result_status = "SUSPICIOUS_INDICATORS"
            recommended = "Do NOT proceed. This linked TRUSTLENS campaign or QR has been suspended or revoked."
        elif risk_indicators:
            result_status = "SUSPICIOUS_INDICATORS"
            recommended = "Review risk indicators carefully before proceeding."
        else:
            result_status = "VERIFIED_RECORD"
            unverified_fields.append("External third-party site runtime content beyond TRUSTLENS approval timestamp")
            recommended = "Destination matches an active TRUSTLENS-approved publication record."
    elif org_row is not None:
        matched_fields.append(f"Matched TRUSTLENS organisation website: {org_row['name']} ({org_row['verification_status']})")
        if org_row["verification_status"] == "VERIFIED" and not risk_indicators:
            result_status = "VERIFIED_RECORD"
            unverified_fields.append("Specific webpage path content outside TRUSTLENS platform")
            recommended = "Domain matches a verified TRUSTLENS organisation profile."
        else:
            result_status = "SUSPICIOUS_INDICATORS" if risk_indicators else "PARTIALLY_VERIFIED"
            recommended = "Organisation website found, but verify the exact campaign inside TRUSTLENS."
    else:
        unverified_fields.append("Not registered in TRUSTLENS publication registry")
        unverified_fields.append("External webpage content and owner identity not independently audited")
        if risk_indicators:
            result_status = "SUSPICIOUS_INDICATORS"
            recommended = "Risk indicators detected and URL is not in TRUSTLENS. Do not enter credentials or transfer funds."
        else:
            result_status = "UNVERIFIED"
            recommended = "No rule-based phishing flags found, but this URL is NOT in TRUSTLENS. Absence of flags does not prove safety."

    return {
        "submitted_type": "URL",
        "submitted_value": raw,
        "decoded_destination": raw,
        "result_status": result_status,
        "checks_performed": checks,
        "sources_consulted": sources,
        "matched_fields": matched_fields,
        "unverified_fields": unverified_fields,
        "risk_indicators": risk_indicators,
        "official_portals": [PORTAL_SEMAK_MULE, PORTAL_SSM],
        "recommended_action": recommended,
    }


def os_tld(host: str) -> str:
    idx = host.rfind(".")
    return host[idx:] if idx >= 0 else host


async def general_verify(request: Request):
    """Route B General Public Verification for ordinary QR, URL, Organisation, or Bank/Phone."""
    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        user_id = user["user_id"] if user else None
        content_type = (request.headers.get("content-type") or "").lower()

        if "multipart/form-data" in content_type:
            form = await request.form()
            sub_type = (form.get("submitted_type") or "QR").strip().upper()
            value = (form.get("value") or "").strip()
            upload = form.get("file")
            img_bgr = None
            if upload is not None and hasattr(upload, "read"):
                raw_bytes = await upload.read()
                if raw_bytes:
                    img_bgr = cv2.imdecode(np.frombuffer(raw_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
        else:
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)
            sub_type = (body.get("submitted_type") or "").strip().upper()
            value = (body.get("value") or "").strip()
            img_bgr = None
            b64 = (body.get("image_base64") or "").strip()
            if b64:
                if "," in b64 and b64.startswith("data:"):
                    b64 = b64.split(",", 1)[1]
                try:
                    raw_bytes = base64.b64decode(b64)
                    img_bgr = cv2.imdecode(np.frombuffer(raw_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
                except Exception:
                    img_bgr = None

        if sub_type not in ("QR", "URL", "ORGANISATION", "BANK_OR_PHONE"):
            return JSONResponse(
                {"detail": "submitted_type must be QR, URL, ORGANISATION, or BANK_OR_PHONE."},
                status_code=400,
            )

        if sub_type == "URL":
            res = inspect_url(value, conn)
            if "error" in res:
                return JSONResponse({"detail": res["error"]}, status_code=400)

        elif sub_type == "QR":
            if img_bgr is None and not value:
                return JSONResponse({"detail": "Upload a QR image or provide decoded QR text."}, status_code=400)
            decoded = value
            if img_bgr is not None:
                decoded = _decode_standard_qr(img_bgr)
            if not decoded:
                guide = guide_frame(img_bgr)
                if guide["guide_state"] != "NO_QR":
                    res = {
                        "submitted_type": "QR",
                        "submitted_value": "[Uploaded QR Image]",
                        "decoded_destination": "",
                        "result_status": "UNVERIFIED",
                        "checks_performed": [
                            "Standard OpenCV & ZBar QR decode attempt",
                            "YOLOv10n alignment-free QR structure check",
                        ],
                        "sources_consulted": ["Standard QR Decoders", "TRUSTLENS Vision Detector"],
                        "matched_fields": [],
                        "unverified_fields": [
                            "Standard decoders returned no payload (consistent with a masked TRUSTLENS Secure QR)"
                        ],
                        "risk_indicators": [],
                        "official_portals": [PORTAL_SEMAK_MULE],
                        "recommended_action": (
                            f"QR structure detected (angle ~{guide['measured_angle_deg']}°), but payload is protected. "
                            "Switch to 'Scan Secure QR' and scan at 45° ± 5° to authenticate."
                        ),
                    }
                else:
                    return JSONResponse({"detail": "No readable QR code detected in the uploaded image."}, status_code=400)
            elif decoded.lower().startswith(("http://", "https://")) or "." in decoded and " " not in decoded:
                res = inspect_url(decoded, conn)
                res["submitted_type"] = "QR"
                res["submitted_value"] = "[Uploaded QR Image]" if img_bgr is not None else decoded
                res["decoded_destination"] = decoded
                res["checks_performed"].insert(0, "Standard QR payload extraction (link not opened)")
            else:
                # Non-URL string (e.g. SN-000001 or TL000101 from an unmasked copy)
                qr_row = conn.execute(
                    """
                    SELECT q.reference_id, q.status AS qr_status, p.title, o.name AS org_name
                    FROM qr_registry q
                    JOIN publications p ON p.publication_id = q.publication_id
                    JOIN organisations o ON o.organisation_id = p.organisation_id
                    WHERE q.reference_id = ?
                    """,
                    (decoded,),
                ).fetchone()
                if qr_row:
                    res = {
                        "submitted_type": "QR",
                        "submitted_value": "[Uploaded QR Image]" if img_bgr is not None else decoded,
                        "decoded_destination": decoded,
                        "result_status": "SUSPICIOUS_INDICATORS" if qr_row["qr_status"] in ("REVOKED", "SUSPENDED") else "UNVERIFIED",
                        "checks_performed": [
                            "Standard QR decode attempt",
                            "TRUSTLENS QR registry reference lookup",
                        ],
                        "sources_consulted": ["Standard QR Decoders", "TRUSTLENS QR Registry"],
                        "matched_fields": [
                            f"Reference ID {decoded} exists in TRUSTLENS ({qr_row['title']} — {qr_row['org_name']}, status {qr_row['qr_status']})"
                        ],
                        "unverified_fields": [
                            "Decoded by a standard reader without XOR key or 45° angle lock — may be an unmasked copy or baseline test code"
                        ],
                        "risk_indicators": (
                            [f"Reference {decoded} is currently {qr_row['qr_status']}."]
                            if qr_row["qr_status"] in ("REVOKED", "SUSPENDED")
                            else ["Standard reader decoded this payload directly; genuine TRUSTLENS Secure QRs cannot be read by standard readers."]
                        ),
                        "official_portals": [PORTAL_SEMAK_MULE],
                        "recommended_action": "Use 'Scan Secure QR' at 45° ± 5° to verify the genuine protected code.",
                    }
                else:
                    res = {
                        "submitted_type": "QR",
                        "submitted_value": "[Uploaded QR Image]" if img_bgr is not None else decoded,
                        "decoded_destination": decoded,
                        "result_status": "UNVERIFIED",
                        "checks_performed": ["Standard QR payload extraction", "TRUSTLENS QR registry lookup"],
                        "sources_consulted": ["Standard QR Decoders", "TRUSTLENS QR Registry"],
                        "matched_fields": [],
                        "unverified_fields": ["Plaintext QR payload does not match any TRUSTLENS reference ID"],
                        "risk_indicators": [],
                        "official_portals": [PORTAL_SEMAK_MULE],
                        "recommended_action": "Inspect the decoded text carefully before trusting or acting on it.",
                    }

        elif sub_type == "ORGANISATION":
            if not value:
                return JSONResponse({"detail": "Enter an organisation name or registration number."}, status_code=400)
            like = f"%{value}%"
            org_rows = conn.execute(
                """
                SELECT organisation_id, name, org_type, registration_no, verification_status, website_url
                FROM organisations
                WHERE lower(name) LIKE lower(?) OR lower(registration_no) LIKE lower(?)
                ORDER BY organisation_id DESC
                """,
                (like, like),
            ).fetchall()
            ref_rows = conn.execute(
                """
                SELECT entity_name, identifier, source_label, record_status, details_json
                FROM reference_directory
                WHERE category = 'ORGANISATION'
                  AND (lower(entity_name) LIKE lower(?) OR lower(identifier) LIKE lower(?))
                """,
                (like, like),
            ).fetchall()

            matched, unverified, risks = [], [], []
            sources = ["TRUSTLENS Organisation Registry", "Simulated ROS/University Reference Directory (Prototype Demo)"]
            for o in org_rows:
                matched.append(
                    f"TRUSTLENS Org: {o['name']} (Reg: {o['registration_no']}, Status: {o['verification_status']})"
                )
                if o["verification_status"] in ("SUSPENDED", "REVOKED"):
                    risks.append(f"Organisation '{o['name']}' is currently {o['verification_status']} on TRUSTLENS.")
            for rf in ref_rows:
                matched.append(f"{rf['source_label']}: {rf['entity_name']} ({rf['identifier']} — {rf['record_status']})")

            if any(o["verification_status"] in ("SUSPENDED", "REVOKED") for o in org_rows):
                status = "SUSPICIOUS_INDICATORS"
                action = "Organisation record is suspended or revoked on TRUSTLENS. Exercise extreme caution."
            elif any(o["verification_status"] == "VERIFIED" for o in org_rows) or ref_rows:
                status = "VERIFIED_RECORD"
                unverified.append("Note: External ROS/SSM/university portals are simulated in this prototype unless checked directly.")
                action = "Organisation registration matched. Still confirm specific campaign Secure QRs before donating."
            elif org_rows:
                status = "PARTIALLY_VERIFIED"
                unverified.append("Organisation is still PENDING_REVIEW or NEEDS_CORRECTION by System Admin.")
                action = "Organisation submitted profile, but administrative verification is not yet complete."
            else:
                status = "NO_MATCH_FOUND"
                unverified.append("No matching organisation found in TRUSTLENS or prototype reference directory.")
                action = "Check the registration number directly via JPPM/ROS eROSES or SSM e-Info."

            res = {
                "submitted_type": "ORGANISATION",
                "submitted_value": value,
                "decoded_destination": value,
                "result_status": status,
                "checks_performed": [
                    "TRUSTLENS verified organisation name & registration lookup",
                    "Prototype reference directory lookup (clearly labelled simulated data)",
                ],
                "sources_consulted": sources,
                "matched_fields": matched,
                "unverified_fields": unverified,
                "risk_indicators": risks,
                "official_portals": [PORTAL_ROS, PORTAL_SSM, PORTAL_JKM],
                "recommended_action": action,
            }

        else:  # BANK_OR_PHONE
            if not value:
                return JSONResponse({"detail": "Enter a bank account number or phone number."}, status_code=400)
            norm_digits = _digits_only(value)
            if len(norm_digits) < 6:
                return JSONResponse({"detail": "Enter at least 6 digits for bank or phone verification."}, status_code=400)

            pay_rows = conn.execute(
                """
                SELECT d.account_holder_name, d.provider, d.account_reference_masked,
                       d.account_reference_protected, d.matching_status,
                       p.title AS campaign_title, p.status AS pub_status, o.name AS org_name
                FROM payment_destinations d
                JOIN publications p ON p.publication_id = d.publication_id
                JOIN organisations o ON o.organisation_id = p.organisation_id
                """
            ).fetchall()
            matched_pays = [r for r in pay_rows if _digits_only(r["account_reference_protected"]) == norm_digits]

            ref_rows = conn.execute(
                """
                SELECT category, entity_name, identifier, source_label, record_status, details_json
                FROM reference_directory
                WHERE category IN ('BANK_ACCOUNT', 'PHONE')
                """
            ).fetchall()
            matched_refs = [r for r in ref_rows if _digits_only(r["identifier"]) == norm_digits]

            rep_count = conn.execute(
                """
                SELECT COUNT(*) FROM public_reports
                WHERE replace(replace(replace(target_reference, '-', ''), ' ', ''), '+', '') LIKE ?
                  AND status != 'DISMISSED'
                """,
                (f"%{norm_digits}%",),
            ).fetchone()[0]

            matched, unverified, risks = [], [], []
            sources = [
                "TRUSTLENS Approved Campaign Payment Registry",
                "TRUSTLENS Community Reports",
                "Simulated Account/Phone Alert Directory (Prototype Demo)",
            ]
            for mp in matched_pays:
                matched.append(
                    f"TRUSTLENS Campaign '{mp['campaign_title']}' ({mp['org_name']}): "
                    f"{mp['provider']} {mp['account_reference_masked']} [{mp['pub_status']}]"
                )
                if mp["pub_status"] in ("REVOKED", "SUSPENDED"):
                    risks.append(f"Linked TRUSTLENS campaign is {mp['pub_status']}.")

            for mr in matched_refs:
                if mr["record_status"] == "SUSPICIOUS_INDICATORS":
                    risks.append(f"{mr['source_label']}: Flagged as '{mr['entity_name']}'.")
                else:
                    matched.append(f"{mr['source_label']}: {mr['entity_name']}")

            if rep_count > 0:
                risks.append(f"{rep_count} public report(s) submitted against this identifier.")

            if risks:
                status = "SUSPICIOUS_INDICATORS"
                action = "Do NOT transfer funds. Verify on PDRM Semak Mule and report suspicious requests."
            elif matched_pays and any(mp["pub_status"] in ("ACTIVE", "APPROVED") and mp["matching_status"] == "MATCHED" for mp in matched_pays):
                status = "VERIFIED_RECORD"
                unverified.append("Real-time PDRM Semak Mule API is not directly integrated; verify externally if uncertain.")
                action = "Account matches an active, admin-verified TRUSTLENS donation campaign."
            elif matched:
                status = "PARTIALLY_VERIFIED"
                unverified.append("Matched prototype directory record, not an active TRUSTLENS campaign.")
                action = "Confirm directly via official organisation channels and PDRM Semak Mule."
            else:
                status = "NO_MATCH_FOUND"
                unverified.append("Not found in TRUSTLENS approved payment records or prototype alert list.")
                action = (
                    "No matching suspicious-account record found in checked sources. Absence of a report "
                    "does NOT prove an account is safe — check PDRM Semak Mule before transferring money."
                )

            res = {
                "submitted_type": "BANK_OR_PHONE",
                "submitted_value": value,
                "decoded_destination": value,
                "result_status": status,
                "checks_performed": [
                    "TRUSTLENS approved donation payment destination comparison",
                    "Community report index lookup",
                    "Simulated mule/alert directory check (Prototype Demo)",
                ],
                "sources_consulted": sources,
                "matched_fields": matched,
                "unverified_fields": unverified,
                "risk_indicators": risks,
                "official_portals": [PORTAL_SEMAK_MULE, PORTAL_JKM],
                "recommended_action": action,
            }

        check_id, checked_at = _log_general_check(
            conn,
            user_id,
            res["submitted_type"],
            res["submitted_value"],
            res["decoded_destination"],
            res["result_status"],
            res["matched_fields"],
            res["unverified_fields"],
            res["risk_indicators"],
            "; ".join(res["sources_consulted"]),
        )
        res["check_id"] = check_id
        res["checked_at"] = checked_at
        return JSONResponse(res)
    finally:
        conn.close()


async def list_donations(request: Request):
    """Module 8: List TRUSTLENS donation campaigns with masked payment destination records."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT p.publication_id, p.title, p.description, p.beneficiary_info,
                   p.fundraising_target, p.status AS publication_status,
                   p.approved_url, p.start_at, p.end_at,
                   o.name AS organisation_name, o.registration_no, o.verification_status AS organisation_status,
                   q.reference_id, q.status AS qr_status,
                   d.account_holder_name, d.provider, d.account_reference_masked, d.matching_status
            FROM publications p
            JOIN organisations o ON o.organisation_id = p.organisation_id
            LEFT JOIN qr_registry q ON q.publication_id = p.publication_id
            LEFT JOIN payment_destinations d ON d.publication_id = p.publication_id
            WHERE p.type = 'DONATION_CAMPAIGN'
            ORDER BY p.publication_id DESC
            """
        ).fetchall()
        return JSONResponse(
            {
                "disclaimer": (
                    "TRUSTLENS verifies that displayed campaign and payment details match the "
                    "admin-approved record. TRUSTLENS does not process, hold, or guarantee fund transfers."
                ),
                "campaigns": [dict(r) for r in rows],
            }
        )
    finally:
        conn.close()


async def check_donation_integrity(request: Request):
    """Module 8: Compare a presented bank account/recipient against the approved TRUSTLENS campaign record."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    campaign_query = (body.get("campaign_query") or "").strip()
    account_ref = (body.get("account_reference") or "").strip()
    holder_input = (body.get("account_holder_name") or "").strip()

    if not campaign_query or not account_ref:
        return JSONResponse({"detail": "campaign_query and account_reference are required."}, status_code=400)

    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        user_id = user["user_id"] if user else None

        row = conn.execute(
            """
            SELECT p.publication_id, p.title, p.status AS pub_status, p.beneficiary_info,
                   p.approved_url, o.name AS org_name, o.verification_status AS org_status,
                   q.reference_id, q.status AS qr_status,
                   d.account_holder_name, d.provider, d.account_reference_masked,
                   d.account_reference_protected, d.matching_status
            FROM publications p
            JOIN organisations o ON o.organisation_id = p.organisation_id
            LEFT JOIN qr_registry q ON q.publication_id = p.publication_id
            LEFT JOIN payment_destinations d ON d.publication_id = p.publication_id
            WHERE p.type = 'DONATION_CAMPAIGN'
              AND (
                  upper(COALESCE(q.reference_id, '')) = upper(?)
                  OR CAST(p.publication_id AS TEXT) = ?
                  OR lower(p.title) LIKE lower(?)
              )
            ORDER BY p.publication_id DESC LIMIT 1
            """,
            (campaign_query, campaign_query, f"%{campaign_query}%"),
        ).fetchone()

        norm_input = _digits_only(account_ref)
        if row is None:
            res = {
                "result_status": "NO_MATCH_FOUND",
                "campaign_found": False,
                "campaign_active": False,
                "payment_matched": False,
                "matched_fields": [],
                "unverified_fields": ["No matching TRUSTLENS donation campaign record found."],
                "risk_indicators": ["Campaign is not registered on TRUSTLENS."],
                "official_portals": [PORTAL_SEMAK_MULE, PORTAL_ROS, PORTAL_JKM],
                "recommended_action": "Verify organisation registration and check the bank account on PDRM Semak Mule.",
            }
            _log_general_check(
                conn, user_id, "DONATION_CAMPAIGN", f"{campaign_query} | {account_ref}",
                "", res["result_status"], res["matched_fields"], res["unverified_fields"],
                res["risk_indicators"], "TRUSTLENS Donation Campaign Registry",
            )
            return JSONResponse(res)

        campaign_active = (
            row["pub_status"] in ("ACTIVE", "APPROVED")
            and row["qr_status"] == "ACTIVE"
            and row["org_status"] == "VERIFIED"
        )
        expected_digits = _digits_only(row["account_reference_protected"] or "")
        digits_match = bool(norm_input and expected_digits and norm_input == expected_digits)
        holder_match = (
            True
            if not holder_input
            else (holder_input.lower() in (row["account_holder_name"] or "").lower())
        )
        payment_matched = digits_match and holder_match and row["matching_status"] == "MATCHED"

        matched_fields = [
            f"Campaign: {row['title']} ({row['org_name']})",
            f"Approved Provider: {row['provider']} · {row['account_holder_name']} ({row['account_reference_masked']})",
        ]
        risk_indicators = []
        unverified_fields = [
            "TRUSTLENS confirms payment-record matching only; it does not process or guarantee fund usage."
        ]

        if not campaign_active:
            risk_indicators.append(
                f"Campaign is NOT active (Publication: {row['pub_status']}, QR: {row['qr_status'] or 'N/A'})."
            )
        if not digits_match:
            risk_indicators.append(
                f"PAYMENT DESTINATION MISMATCH: Submitted account does NOT match approved {row['provider']} account ({row['account_reference_masked']})."
            )
        if not holder_match:
            risk_indicators.append(
                f"Recipient name '{holder_input}' does not match approved holder '{row['account_holder_name']}'."
            )

        # Check if submitted account matches known suspicious demo mule account
        flagged_match = conn.execute(
            """
            SELECT entity_name, identifier, source_label FROM reference_directory
            WHERE category = 'BANK_ACCOUNT' AND record_status = 'SUSPICIOUS_INDICATORS'
            """
        ).fetchall()
        for fm in flagged_match:
            if _digits_only(fm["identifier"]) == norm_input:
                risk_indicators.append(f"Submitted account matches alert record: {fm['entity_name']} ({fm['source_label']}).")

        if campaign_active and payment_matched and not risk_indicators:
            status = "VERIFIED_RECORD"
            action = "Campaign is active and presented payment details match the admin-approved TRUSTLENS record."
        else:
            status = "SUSPICIOUS_INDICATORS"
            action = "STOP: Do not transfer funds to mismatched or inactive campaign details. Submit a report if this poster is circulating."

        _log_general_check(
            conn,
            user_id,
            "DONATION_CAMPAIGN",
            f"{row['reference_id'] or row['publication_id']} | {account_ref}",
            row["approved_url"] or "",
            status,
            matched_fields,
            unverified_fields,
            risk_indicators,
            "TRUSTLENS Donation Campaign & Payment Destination Registry",
        )
        return JSONResponse(
            {
                "result_status": status,
                "campaign_found": True,
                "campaign_active": campaign_active,
                "payment_matched": payment_matched,
                "campaign": {
                    "publication_id": row["publication_id"],
                    "reference_id": row["reference_id"],
                    "title": row["title"],
                    "organisation_name": row["org_name"],
                    "publication_status": row["pub_status"],
                    "qr_status": row["qr_status"],
                    "approved_url": row["approved_url"] if campaign_active else None,
                    "approved_provider": row["provider"],
                    "approved_account_holder": row["account_holder_name"],
                    "approved_account_masked": row["account_reference_masked"],
                },
                "matched_fields": matched_fields,
                "unverified_fields": unverified_fields,
                "risk_indicators": risk_indicators,
                "official_portals": [PORTAL_SEMAK_MULE, PORTAL_ROS, PORTAL_JKM],
                "recommended_action": action,
            }
        )
    finally:
        conn.close()


async def public_history(request: Request):
    """Return recent public scan logs and general verification checks."""
    conn = get_connection()
    try:
        scans = conn.execute(
            """
            SELECT s.scan_id, s.reference_id_detected, s.result_state, s.measured_angle_deg,
                   s.latency_ms, s.source_mode, s.created_at, p.title AS publication_title
            FROM scan_logs s
            LEFT JOIN qr_registry q ON q.qr_id = s.qr_id
            LEFT JOIN publications p ON p.publication_id = q.publication_id
            ORDER BY s.scan_id DESC LIMIT 15
            """
        ).fetchall()
        checks = conn.execute(
            """
            SELECT check_id, submitted_type, submitted_value, decoded_destination,
                   result_status, source_summary, checked_at
            FROM general_verification_checks
            ORDER BY check_id DESC LIMIT 15
            """
        ).fetchall()
        return JSONResponse(
            {
                "secure_scans": [dict(r) for r in scans],
                "general_checks": [dict(r) for r in checks],
            }
        )
    finally:
        conn.close()


verify_routes = [
    Route("/api/verify/general", general_verify, methods=["POST"]),
    Route("/api/verify/donations", list_donations, methods=["GET"]),
    Route("/api/verify/donation-check", check_donation_integrity, methods=["POST"]),
    Route("/api/verify/history", public_history, methods=["GET"]),
]
