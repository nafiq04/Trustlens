"""
CamScanner live guidance, Secure QR 3-layer verification, and 1-click demo sample routes.
"""
import base64
import os
from typing import Optional

import cv2
import numpy as np
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

import config
from backend.auth import get_current_user
from backend.database import get_connection
from backend.qr_engine.engine import authenticate_secure_qr, guide_frame, simulate_tilted_qr


async def _decode_request_image(request: Request) -> Optional[np.ndarray]:
    """Decode an uploaded image from multipart form-data or JSON base64 payload."""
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
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


async def scan_guide(request: Request):
    """Real-time Red/Yellow/Green CamScanner guidance (uses zero secret keys)."""
    img_bgr = await _decode_request_image(request)
    if img_bgr is None:
        return JSONResponse({"detail": "Valid image file or image_base64 is required."}, status_code=400)
    result = guide_frame(img_bgr, target_theta=config.THETA_DEG, tolerance=config.TOLERANCE_DEG)
    return JSONResponse(result)


async def scan_verify(request: Request):
    """Run full 3-layer TRUSTLENS Secure QR verification on a captured or uploaded photo."""
    img_bgr = await _decode_request_image(request)
    if img_bgr is None:
        return JSONResponse({"detail": "Valid image file or image_base64 is required."}, status_code=400)

    source_mode = request.query_params.get("source_mode") or "upload"
    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        user_id = user["user_id"] if user else None
        result = authenticate_secure_qr(img_bgr, conn, scanner_user_id=user_id, source_mode=source_mode)
        return JSONResponse(result)
    finally:
        conn.close()


async def list_scan_samples(request: Request):
    """List ready-to-run real physical FYP photos and issued TL000xxx simulation targets."""
    physical_presets = [
        {
            "sample_file": "Secure_01_45.jpg",
            "label": "Real Photo: SN-000001 at 45° (Active Event — Expected Grant)",
            "expected": "ACCESS_GRANTED",
        },
        {
            "sample_file": "Secure_01_00.jpg",
            "label": "Real Photo: SN-000001 at 0° (Wrong Angle — Expected Denial)",
            "expected": "WRONG_ANGLE",
        },
        {
            "sample_file": "Secure_01_30.jpg",
            "label": "Real Photo: SN-000001 at 30° (Wrong Angle — Expected Denial)",
            "expected": "WRONG_ANGLE",
        },
        {
            "sample_file": "Secure_01_70.jpg",
            "label": "Real Photo: SN-000001 at 70° (Wrong Angle — Expected Denial)",
            "expected": "WRONG_ANGLE",
        },
        {
            "sample_file": "Secure_02_45.jpg",
            "label": "Real Photo: SN-000002 at 45° (Revoked Campaign — Demo 3)",
            "expected": "QR_REVOKED",
        },
        {
            "sample_file": "Baseline_01_00.jpg",
            "label": "Real Photo: Unprotected Standard QR (No Key — Expected Rejection)",
            "expected": "KEY_AUTHENTICATION_FAILED",
        },
    ]
    available_physical = [
        p for p in physical_presets
        if os.path.exists(os.path.join(config.SAMPLE_SCANS_DIR, p["sample_file"]))
    ]

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT q.reference_id, q.status, q.image_path, p.title, p.type
            FROM qr_registry q
            JOIN publications p ON p.publication_id = q.publication_id
            ORDER BY q.qr_id DESC
            """
        ).fetchall()
    finally:
        conn.close()

    issued_qrs = [
        {
            "reference_id": r["reference_id"],
            "title": r["title"],
            "type": r["type"],
            "status": r["status"],
        }
        for r in rows
        if r["image_path"] and os.path.exists(r["image_path"])
    ]
    return JSONResponse({"physical_samples": available_physical, "issued_qrs": issued_qrs})


async def test_scan_sample(request: Request):
    """Run full 3-layer verification on a bundled physical photo or simulated tilted TL000xxx QR."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body."}, status_code=400)

    sample_file = body.get("sample_file")
    reference_id = body.get("reference_id")
    angle_deg = body.get("angle_deg", 45)

    conn = get_connection()
    try:
        user = get_current_user(request, conn)
        user_id = user["user_id"] if user else None

        if sample_file:
            safe_name = os.path.basename(sample_file)
            path = os.path.join(config.SAMPLE_SCANS_DIR, safe_name)
            if not os.path.exists(path):
                return JSONResponse({"detail": f"Sample file '{safe_name}' not found."}, status_code=404)
            img_bgr = cv2.imread(path)
            result = authenticate_secure_qr(img_bgr, conn, scanner_user_id=user_id, source_mode="sample_photo")
            return JSONResponse(result)

        if reference_id:
            row = conn.execute(
                "SELECT image_path FROM qr_registry WHERE reference_id = ?",
                (reference_id.strip(),),
            ).fetchone()
            if row is None or not row["image_path"] or not os.path.exists(row["image_path"]):
                return JSONResponse({"detail": f"Issued QR image for '{reference_id}' not found."}, status_code=404)
            img_bgr = simulate_tilted_qr(row["image_path"], float(angle_deg))
            result = authenticate_secure_qr(img_bgr, conn, scanner_user_id=user_id, source_mode=f"sim_{angle_deg}deg")
            return JSONResponse(result)

        return JSONResponse({"detail": "Provide either sample_file or reference_id."}, status_code=400)
    finally:
        conn.close()


scan_routes = [
    Route("/api/scan/guide", scan_guide, methods=["POST"]),
    Route("/api/scan/verify", scan_verify, methods=["POST"]),
    Route("/api/scan/samples", list_scan_samples, methods=["GET"]),
    Route("/api/scan/test-sample", test_scan_sample, methods=["POST"]),
]
