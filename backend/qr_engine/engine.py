"""
TRUSTLENS Secure QR Runtime Engine:
  1. guide_frame(img_bgr)               -> CamScanner Red/Yellow/Green live guidance (no secret keys used)
  2. authenticate_secure_qr(img_bgr)    -> Full 3-layer verification (Crypto + Angle + Backend Lifecycle)
  3. simulate_tilted_qr(qr_path, angle) -> Pinhole tilt simulation for testing issued TL000xxx QRs
"""
import base64
import json
import os
import time
from typing import Optional

import cv2
import numpy as np

import config
from backend.database import utc_now_iso
from .crypto_mask import apply_xor_mask, derive_legacy_prng_mask, derive_sha256_mask
from .finder_patterns import qr_box
from .generate_and_modify import matrix_to_image
from .qr_corners import find_corners
from .tilt_sim import tilt as pinhole_tilt

N = 25
M = 16
WARP_SIZE = N * M  # 400 x 400 px
SQUARE = np.float32([[0, 0], [WARP_SIZE, 0], [WARP_SIZE, WARP_SIZE], [0, WARP_SIZE]])
MAX_SIDE = 1280

# Fast known-corner decode geometry (skips OpenCV detection step)
DRAW_BOX, DRAW_PAD, DRAW_BORDER = 8, 40, 4
_O = DRAW_PAD + DRAW_BORDER * DRAW_BOX
_E = DRAW_PAD + (DRAW_BORDER + N) * DRAW_BOX
DRAW_CORNERS = np.float32([[_O, _O], [_E, _O], [_E, _E], [_O, _E]]).reshape(1, 4, 2)

# CamScanner guidance thresholds (adapted from live_scanner.py)
MIN_HEIGHT = 180
MAX_HEIGHT = 680
FRAME_MARGIN = 0.02
EDGE_DEG = 1.5

_yolo_model = None
_calib_cache = None
_qr_detector = cv2.QRCodeDetector()


def _get_yolo():
    global _yolo_model
    if _yolo_model is None and os.path.exists(config.YOLO_WEIGHTS_PATH):
        try:
            from ultralytics import YOLO

            _yolo_model = YOLO(config.YOLO_WEIGHTS_PATH)
        except Exception:
            _yolo_model = False
    return _yolo_model if _yolo_model not in (None, False) else None


def get_calibration() -> tuple[np.ndarray, np.ndarray]:
    """Load and cache the width-ratio -> viewing-angle calibration curve."""
    global _calib_cache
    if _calib_cache is None:
        with open(config.CALIBRATION_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        _calib_cache = (
            np.array(data["ratios"], dtype=float),
            np.array(data["angles"], dtype=float),
        )
    return _calib_cache


def prepare_image(img_bgr: np.ndarray) -> np.ndarray:
    """Resize image so its longest side is at most 1,280 px (matching YOLO training)."""
    h, w = img_bgr.shape[:2]
    k = MAX_SIDE / max(h, w)
    if k < 1.0:
        img_bgr = cv2.resize(img_bgr, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
    return img_bgr


def detect_box(img_bgr: np.ndarray, use_yolo: bool = True) -> tuple[Optional[tuple], str]:
    """Locate QR bounding box via YOLOv10n, falling back to finder-pattern box if needed."""
    if use_yolo:
        model = _get_yolo()
        if model is not None:
            r = model(img_bgr, verbose=False, conf=0.25)[0]
            if len(r.boxes) == 0:
                return None, "yolo"
            best = int(r.boxes.conf.argmax())
            return tuple(float(v) for v in r.boxes.xyxy[best].tolist()), "yolo"
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    return qr_box(gray), "finder"


def width_ratio(corners: np.ndarray) -> float:
    """Ratio of horizontal width to vertical height (~1.0 face-on, smaller as angle grows)."""
    tl, tr, br, bl = corners
    width = np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)
    height = np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)
    return float(width / max(height, 1e-6))


def estimate_angle(ratio: float, calib: tuple[np.ndarray, np.ndarray]) -> float:
    """Interpolate viewing angle (degrees) from width ratio."""
    ratios, angles = calib
    order = np.argsort(ratios)
    return float(np.interp(ratio, ratios[order], angles[order]))


def code_height(corners: np.ndarray) -> float:
    tl, tr, br, bl = corners
    return float((np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2.0)


def read_grid(gray: np.ndarray, corners: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Warp corners to 400x400 px, threshold with Otsu, and sample the 25x25 module grid."""
    H = cv2.getPerspectiveTransform(np.float32(corners), SQUARE)
    flat = cv2.warpPerspective(gray, H, (WARP_SIZE, WARP_SIZE), flags=cv2.INTER_LINEAR, borderValue=255)
    t, _ = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    grid = np.zeros((N, N), dtype=bool)
    for r in range(N):
        for c in range(N):
            cy, cx = int((r + 0.5) * M), int((c + 0.5) * M)
            grid[r, c] = flat[cy - 3 : cy + 4, cx - 3 : cx + 4].mean() < t
    return grid, flat


def decode_unmasked_grid(clean_matrix: list[list[bool]]) -> str:
    """Redraw a clean QR image with known pixel corners and run fast OpenCV decode."""
    img = np.array(matrix_to_image(clean_matrix, box_size=DRAW_BOX, border=DRAW_BORDER).convert("L"))
    img = cv2.copyMakeBorder(img, DRAW_PAD, DRAW_PAD, DRAW_PAD, DRAW_PAD, cv2.BORDER_CONSTANT, value=255)
    data, _ = _qr_detector.decode(img, DRAW_CORNERS)
    return data or ""


def _standard_decoder_check(gray: np.ndarray) -> str:
    """Check whether standard OpenCV QRCodeDetector can read the raw image."""
    for candidate in (gray, cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)):
        txt, _, _ = _qr_detector.detectAndDecode(candidate)
        if txt:
            return txt
    return ""


def _encode_png_b64(img: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        return ""
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _encode_jpg_b64(img: np.ndarray, quality: int = 82) -> str:
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _render_annotated_preview(
    img_bgr: np.ndarray,
    box: Optional[tuple],
    corners: Optional[np.ndarray],
    granted: bool,
) -> str:
    vis = img_bgr.copy()
    color = (16, 185, 129) if granted else (0, 68, 239)
    if box is not None:
        x0, y0, x1, y1 = map(int, box)
        cv2.rectangle(vis, (x0, y0), (x1, y1), (34, 197, 94), 3)
        cv2.putText(vis, "YOLOv10n", (x0, max(24, y0 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (34, 197, 94), 2)
    if corners is not None:
        pts = corners.astype(int)
        cv2.polylines(vis, [pts.reshape(-1, 1, 2)], True, color, 3)
        for (x, y), name in zip(pts, ("TL", "TR", "BR", "BL")):
            cv2.circle(vis, (int(x), int(y)), 7, color, -1)
            cv2.putText(vis, name, (int(x) + 8, int(y) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    h, w = vis.shape[:2]
    if max(h, w) > 640:
        scale = 640.0 / max(h, w)
        vis = cv2.resize(vis, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return _encode_jpg_b64(vis)


def guide_frame(
    img_bgr: np.ndarray,
    target_theta: float = config.THETA_DEG,
    tolerance: float = config.TOLERANCE_DEG,
) -> dict:
    """
    Real-time CamScanner-style Red/Yellow/Green guidance for the live camera.
    Uses ONLY outer geometry (YOLOv10n + finder/Canny corners); never touches secret keys.
    """
    t0 = time.perf_counter()
    frame = prepare_image(img_bgr)
    h, w = frame.shape[:2]
    calib = get_calibration()
    low, high = target_theta - tolerance, target_theta + tolerance

    box, detector = detect_box(frame)
    if box is None:
        return {
            "status_color": "grey",
            "guide_state": "NO_QR",
            "message": "Point camera at a TRUSTLENS Secure QR",
            "ready_to_snap": False,
            "measured_angle_deg": None,
            "target_min_deg": low,
            "target_max_deg": high,
            "detector": detector,
            "frame_size": [w, h],
            "box_norm": None,
            "corners_norm": None,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    box_norm = [
        round(box[0] / w, 4),
        round(box[1] / h, 4),
        round(box[2] / w, 4),
        round(box[3] / h, 4),
    ]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners = find_corners(gray, box)
    if corners is None:
        return {
            "status_color": "yellow",
            "guide_state": "HOLD_STEADY",
            "message": "QR detected — hold steady and keep all corners in view",
            "ready_to_snap": False,
            "measured_angle_deg": None,
            "target_min_deg": low,
            "target_max_deg": high,
            "detector": detector,
            "frame_size": [w, h],
            "box_norm": box_norm,
            "corners_norm": None,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    corners_norm = [[round(float(x) / w, 4), round(float(y) / h, 4)] for x, y in corners]
    inside = (
        corners[:, 0].min() > FRAME_MARGIN * w
        and corners[:, 0].max() < (1 - FRAME_MARGIN) * w
        and corners[:, 1].min() > FRAME_MARGIN * h
        and corners[:, 1].max() < (1 - FRAME_MARGIN) * h
    )
    height = code_height(corners)
    angle = estimate_angle(width_ratio(corners), calib)
    ready = False

    if not inside or height > MAX_HEIGHT:
        color, state = "yellow", "MOVE_BACK"
        msg = "Move camera BACK slightly — keep full QR inside frame"
    elif height < MIN_HEIGHT:
        pct = int(100 * height / MIN_HEIGHT)
        color, state = "yellow", "MOVE_CLOSER"
        msg = f"Move CLOSER to QR ({pct}% of needed size)"
    elif angle < low:
        color, state = "red", "TURN_MORE"
        msg = f"Tilt QR MORE ({angle:.1f}° — need {low:.0f}° to {high:.0f}°)"
    elif angle > high:
        color, state = "red", "TURN_BACK"
        msg = f"Tilt QR BACK ({angle:.1f}° — need {low:.0f}° to {high:.0f}°)"
    elif angle < low + EDGE_DEG or angle > high - EDGE_DEG:
        color, state = "yellow", "ALMOST_THERE"
        msg = f"Almost there ({angle:.1f}°) — hold near {target_theta:.0f}°"
    else:
        color, state = "green", "LOCKED_45"
        msg = f"Good angle ({angle:.1f}°) — Ready to SNAP!"
        ready = True

    return {
        "status_color": color,
        "guide_state": state,
        "message": msg,
        "ready_to_snap": ready,
        "measured_angle_deg": round(angle, 1),
        "target_min_deg": low,
        "target_max_deg": high,
        "detector": detector,
        "frame_size": [w, h],
        "box_norm": box_norm,
        "corners_norm": corners_norm,
        "ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def _record_scan_log(
    conn,
    qr_id: Optional[int],
    reference_id_detected: str,
    scanner_user_id: Optional[int],
    result_state: str,
    measured_angle_deg: Optional[float],
    angle_passed: bool,
    key_passed: bool,
    lifecycle_passed: bool,
    latency_ms: float,
    source_mode: str,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO scan_logs (
            qr_id, reference_id_detected, scanner_user_id, result_state,
            measured_angle_deg, angle_passed, key_passed, lifecycle_passed,
            latency_ms, source_mode, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            qr_id,
            reference_id_detected,
            scanner_user_id,
            result_state,
            round(measured_angle_deg, 2) if measured_angle_deg is not None else None,
            1 if angle_passed else 0,
            1 if key_passed else 0,
            1 if lifecycle_passed else 0,
            round(latency_ms, 1),
            source_mode,
            utc_now_iso(),
        ),
    )
    conn.commit()
    return cur.lastrowid


def authenticate_secure_qr(
    img_bgr: np.ndarray,
    conn,
    scanner_user_id: Optional[int] = None,
    source_mode: str = "upload",
) -> dict:
    """
    Full 3-layer TRUSTLENS Secure QR authentication:
      Layer 1: Vision + Secret Key Mask Unmasking & Ownership Check
      Layer 2: Measured Viewing Angle within configured [theta - tol, theta + tol]
      Layer 3: Backend QR Registry, Publication & Organisation Lifecycle + Approved Destination
    """
    t0 = time.perf_counter()
    frame = prepare_image(img_bgr)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    calib = get_calibration()

    standard_read = _standard_decoder_check(gray)
    box, detector = detect_box(frame)
    if box is None:
        ms = (time.perf_counter() - t0) * 1000
        scan_id = _record_scan_log(
            conn, None, "", scanner_user_id, "QR_DETECTION_FAILED", None, False, False, False, ms, source_mode
        )
        return {
            "scan_id": scan_id,
            "granted": False,
            "result_state": "QR_DETECTION_FAILED",
            "reason": "No QR code detected in the image.",
            "reference_id": None,
            "payload": "hidden (access denied)",
            "approved_url": None,
            "measured_angle_deg": None,
            "target_angle_deg": config.THETA_DEG,
            "tolerance_deg": config.TOLERANCE_DEG,
            "key_passed": False,
            "angle_passed": False,
            "lifecycle_passed": False,
            "standard_decoder_read": standard_read,
            "detector": detector,
            "latency_ms": round(ms, 1),
            "publication": None,
            "organisation": None,
            "payment_destination": None,
            "annotated_preview": _render_annotated_preview(frame, None, None, False),
            "straightened_preview": None,
        }

    corners = find_corners(gray, box)
    if corners is None:
        ms = (time.perf_counter() - t0) * 1000
        scan_id = _record_scan_log(
            conn, None, "", scanner_user_id, "QR_DETECTION_FAILED", None, False, False, False, ms, source_mode
        )
        return {
            "scan_id": scan_id,
            "granted": False,
            "result_state": "QR_DETECTION_FAILED",
            "reason": "QR detected, but the four outer corners could not be resolved.",
            "reference_id": None,
            "payload": "hidden (access denied)",
            "approved_url": None,
            "measured_angle_deg": None,
            "target_angle_deg": config.THETA_DEG,
            "tolerance_deg": config.TOLERANCE_DEG,
            "key_passed": False,
            "angle_passed": False,
            "lifecycle_passed": False,
            "standard_decoder_read": standard_read,
            "detector": detector,
            "latency_ms": round(ms, 1),
            "publication": None,
            "organisation": None,
            "payment_destination": None,
            "annotated_preview": _render_annotated_preview(frame, box, None, False),
            "straightened_preview": None,
        }

    measured_angle = estimate_angle(width_ratio(corners), calib)
    grid, flat_img = read_grid(gray, corners)
    straightened_b64 = _encode_png_b64(flat_img)

    # Layer 1: Try registered secret keys from server-side store (never leaked in API responses)
    key_rows = conn.execute(
        """
        SELECT k.qr_id, k.reference_id, k.mask_type, k.secret_material_protected,
               q.target_angle_deg, q.tolerance_deg, q.status AS qr_status,
               q.expires_at, q.revoked_reason, q.publication_id
        FROM qr_key_metadata k
        JOIN qr_registry q ON q.qr_id = k.qr_id
        ORDER BY k.key_id DESC
        """
    ).fetchall()

    matched_row = None
    for row in key_rows:
        ref = row["reference_id"]
        if row["mask_type"] == "LEGACY_FYP_PRNG":
            mask = derive_legacy_prng_mask(int(row["secret_material_protected"]))
        else:
            mask = derive_sha256_mask(row["secret_material_protected"], ref)
        unmasked = apply_xor_mask(grid.tolist(), mask)
        decoded = decode_unmasked_grid(unmasked)
        # Strict ownership check: decoded payload MUST match the key's own reference_id
        if decoded and decoded == ref:
            matched_row = row
            break

    if matched_row is None:
        ms = (time.perf_counter() - t0) * 1000
        scan_id = _record_scan_log(
            conn, None, "", scanner_user_id, "KEY_AUTHENTICATION_FAILED",
            measured_angle, False, False, False, ms, source_mode,
        )
        return {
            "scan_id": scan_id,
            "granted": False,
            "result_state": "KEY_AUTHENTICATION_FAILED",
            "reason": "No registered TRUSTLENS secret key unlocked this QR code.",
            "reference_id": None,
            "payload": "hidden (access denied)",
            "approved_url": None,
            "measured_angle_deg": round(measured_angle, 1),
            "target_angle_deg": config.THETA_DEG,
            "tolerance_deg": config.TOLERANCE_DEG,
            "key_passed": False,
            "angle_passed": False,
            "lifecycle_passed": False,
            "standard_decoder_read": standard_read,
            "detector": detector,
            "latency_ms": round(ms, 1),
            "publication": None,
            "organisation": None,
            "payment_destination": None,
            "annotated_preview": _render_annotated_preview(frame, box, corners, False),
            "straightened_preview": straightened_b64,
        }

    qr_id = matched_row["qr_id"]
    ref_id = matched_row["reference_id"]
    target_angle = float(matched_row["target_angle_deg"])
    tolerance = float(matched_row["tolerance_deg"])
    angle_ok = abs(measured_angle - target_angle) <= tolerance

    # Layer 2: Fixed-Angle Access Condition (do NOT reveal payload/URL if outside window)
    if not angle_ok:
        ms = (time.perf_counter() - t0) * 1000
        scan_id = _record_scan_log(
            conn, qr_id, ref_id, scanner_user_id, "WRONG_ANGLE",
            measured_angle, False, True, False, ms, source_mode,
        )
        return {
            "scan_id": scan_id,
            "granted": False,
            "result_state": "WRONG_ANGLE",
            "reason": (
                f"Measured angle {measured_angle:.1f}° is outside the allowed "
                f"{target_angle:.0f}° ± {tolerance:.0f}° window."
            ),
            "reference_id": None,
            "payload": "hidden (access denied)",
            "approved_url": None,
            "measured_angle_deg": round(measured_angle, 1),
            "target_angle_deg": target_angle,
            "tolerance_deg": tolerance,
            "key_passed": True,
            "angle_passed": False,
            "lifecycle_passed": False,
            "standard_decoder_read": standard_read,
            "detector": detector,
            "latency_ms": round(ms, 1),
            "publication": None,
            "organisation": None,
            "payment_destination": None,
            "annotated_preview": _render_annotated_preview(frame, box, corners, False),
            "straightened_preview": straightened_b64,
        }

    # Layer 3: Backend QR Registry, Publication & Organisation Lifecycle Check
    pub_row = conn.execute(
        """
        SELECT p.*, o.name AS org_name, o.org_type, o.registration_no,
               o.verification_status AS org_status
        FROM publications p
        JOIN organisations o ON o.organisation_id = p.organisation_id
        WHERE p.publication_id = ?
        """,
        (matched_row["publication_id"],),
    ).fetchone()

    if pub_row is None:
        ms = (time.perf_counter() - t0) * 1000
        scan_id = _record_scan_log(
            conn, qr_id, ref_id, scanner_user_id, "QR_NOT_REGISTERED",
            measured_angle, True, True, False, ms, source_mode,
        )
        return {
            "scan_id": scan_id,
            "granted": False,
            "result_state": "QR_NOT_REGISTERED",
            "reason": "QR reference has no linked publication record.",
            "reference_id": ref_id,
            "payload": "hidden (access denied)",
            "approved_url": None,
            "measured_angle_deg": round(measured_angle, 1),
            "target_angle_deg": target_angle,
            "tolerance_deg": tolerance,
            "key_passed": True,
            "angle_passed": True,
            "lifecycle_passed": False,
            "standard_decoder_read": standard_read,
            "detector": detector,
            "latency_ms": round(ms, 1),
            "publication": None,
            "organisation": None,
            "payment_destination": None,
            "annotated_preview": _render_annotated_preview(frame, box, corners, False),
            "straightened_preview": straightened_b64,
        }

    qr_status = matched_row["qr_status"]
    pub_status = pub_row["status"]
    org_status = pub_row["org_status"]
    expires_at = matched_row["expires_at"]
    now_iso = utc_now_iso()

    denial_state = None
    denial_reason = None

    if qr_status == "REVOKED" or pub_status == "REVOKED" or org_status == "REVOKED":
        denial_state = "QR_REVOKED"
        extra = matched_row["revoked_reason"] or "Revoked by System Administrator."
        denial_reason = f"This Secure QR has been revoked ({extra})"
    elif qr_status == "SUSPENDED" or pub_status == "SUSPENDED" or org_status == "SUSPENDED":
        denial_state = "QR_SUSPENDED" if qr_status == "SUSPENDED" else "PUBLICATION_SUSPENDED"
        denial_reason = "This publication or QR code is temporarily suspended pending review."
    elif qr_status == "EXPIRED" or pub_status == "EXPIRED" or (expires_at and expires_at < now_iso):
        denial_state = "QR_EXPIRED"
        denial_reason = "This Secure QR validity period has expired."
    elif qr_status != "ACTIVE" or pub_status not in ("APPROVED", "ACTIVE") or org_status != "VERIFIED":
        denial_state = "PUBLICATION_NOT_APPROVED"
        denial_reason = f"Publication is not active/approved (QR={qr_status}, Pub={pub_status}, Org={org_status})."
    elif not pub_row["approved_url"]:
        denial_state = "DESTINATION_MISMATCH"
        denial_reason = "No admin-approved destination URL is bound to this record."

    if denial_state is not None:
        ms = (time.perf_counter() - t0) * 1000
        scan_id = _record_scan_log(
            conn, qr_id, ref_id, scanner_user_id, denial_state,
            measured_angle, True, True, False, ms, source_mode,
        )
        return {
            "scan_id": scan_id,
            "granted": False,
            "result_state": denial_state,
            "reason": denial_reason,
            "reference_id": ref_id,
            "payload": "hidden (access denied)",
            "approved_url": None,
            "measured_angle_deg": round(measured_angle, 1),
            "target_angle_deg": target_angle,
            "tolerance_deg": tolerance,
            "key_passed": True,
            "angle_passed": True,
            "lifecycle_passed": False,
            "standard_decoder_read": standard_read,
            "detector": detector,
            "latency_ms": round(ms, 1),
            "publication": {
                "publication_id": pub_row["publication_id"],
                "title": pub_row["title"],
                "type": pub_row["type"],
                "status": pub_status,
                "qr_status": qr_status,
            },
            "organisation": {
                "organisation_id": pub_row["organisation_id"],
                "name": pub_row["org_name"],
                "verification_status": org_status,
            },
            "payment_destination": None,
            "annotated_preview": _render_annotated_preview(frame, box, corners, False),
            "straightened_preview": straightened_b64,
        }

    # All 3 security layers passed -> ACCESS GRANTED
    pay_row = conn.execute(
        """
        SELECT destination_id, account_holder_name, provider,
               account_reference_masked, matching_status, verified_at
        FROM payment_destinations
        WHERE publication_id = ?
        """,
        (pub_row["publication_id"],),
    ).fetchone()

    ms = (time.perf_counter() - t0) * 1000
    scan_id = _record_scan_log(
        conn, qr_id, ref_id, scanner_user_id, "ACCESS_GRANTED",
        measured_angle, True, True, True, ms, source_mode,
    )

    return {
        "scan_id": scan_id,
        "granted": True,
        "result_state": "ACCESS_GRANTED",
        "reason": "Secure QR authenticated, viewing angle verified, and publication active.",
        "reference_id": ref_id,
        "payload": ref_id,
        "approved_url": pub_row["approved_url"],
        "measured_angle_deg": round(measured_angle, 1),
        "target_angle_deg": target_angle,
        "tolerance_deg": tolerance,
        "key_passed": True,
        "angle_passed": True,
        "lifecycle_passed": True,
        "standard_decoder_read": standard_read,
        "detector": detector,
        "latency_ms": round(ms, 1),
        "publication": {
            "publication_id": pub_row["publication_id"],
            "title": pub_row["title"],
            "type": pub_row["type"],
            "description": pub_row["description"],
            "venue": pub_row["venue"],
            "contact_info": pub_row["contact_info"],
            "beneficiary_info": pub_row["beneficiary_info"],
            "fundraising_target": pub_row["fundraising_target"],
            "start_at": pub_row["start_at"],
            "end_at": pub_row["end_at"],
            "status": pub_status,
            "qr_status": qr_status,
            "approved_at": pub_row["approved_at"],
        },
        "organisation": {
            "organisation_id": pub_row["organisation_id"],
            "name": pub_row["org_name"],
            "org_type": pub_row["org_type"],
            "registration_no": pub_row["registration_no"],
            "verification_status": org_status,
        },
        "payment_destination": dict(pay_row) if pay_row is not None else None,
        "annotated_preview": _render_annotated_preview(frame, box, corners, True),
        "straightened_preview": straightened_b64,
    }


def simulate_tilted_qr(qr_png_path: str, angle_deg: float) -> np.ndarray:
    """Create a pinhole-tilted BGR test image from a generated Secure QR PNG."""
    gray = cv2.imread(qr_png_path, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise FileNotFoundError(f"QR image not found: {qr_png_path}")
    tilted_gray, _ = pinhole_tilt(gray, float(angle_deg))
    return cv2.cvtColor(tilted_gray, cv2.COLOR_GRAY2BGR)
