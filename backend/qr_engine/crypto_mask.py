"""
TRUSTLENS cryptographic masking and Secure QR bundle generation.
Supports:
  - SHA256_DATA_MASK (256-bit HMAC-SHA256 derived mask over the 359 data modules)
  - LEGACY_FYP_PRNG (31-bit RandomState seed mask for existing printed FYP sheets)
"""
import hashlib
import hmac
import os
import secrets
from typing import Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .generate_and_modify import (
    ALIGNMENT_CENTER,
    build_matrix,
    matrix_to_image,
    remove_alignment_pattern,
)

N = 25
VERSION = 2
MAX_PAYLOAD_BYTES = 14


def function_modules(n: int = N) -> np.ndarray:
    """Boolean mask of the 266 function modules (finders, timing, alignment, format)."""
    f = np.zeros((n, n), dtype=bool)
    f[0:9, 0:9] = True
    f[0:9, 17:25] = True
    f[17:25, 0:9] = True
    f[6, :] = True
    f[:, 6] = True
    f[16:21, 16:21] = True
    return f


_DATA_ONLY_MASK = ~function_modules(N)


def derive_sha256_mask(secret_hex: str, reference_id: str) -> np.ndarray:
    """Derive a deterministic 25x25 data-module XOR mask using HMAC-SHA256."""
    key_bytes = bytes.fromhex(secret_hex)
    chunks = []
    for counter in range(3):  # 3 * 256 = 768 bits >= 625 modules
        msg = f"TRUSTLENS-V2H:{reference_id}:{counter}".encode("utf-8")
        digest = hmac.new(key_bytes, msg, hashlib.sha256).digest()
        chunks.append(digest)
    bits = np.unpackbits(np.frombuffer(b"".join(chunks), dtype=np.uint8))[: N * N]
    mask = bits.reshape((N, N)).astype(bool)
    return mask & _DATA_ONLY_MASK


def derive_legacy_prng_mask(seed: int) -> np.ndarray:
    """Derive the legacy FYP 25x25 data-module XOR mask from a 31-bit RandomState seed."""
    mask = np.random.RandomState(int(seed)).rand(N, N) < 0.5
    return mask & _DATA_ONLY_MASK


def apply_xor_mask(matrix, mask_bool: np.ndarray) -> list[list[bool]]:
    """Apply symmetric XOR mask to the 25x25 matrix."""
    arr = np.array(matrix, dtype=bool) ^ mask_bool
    return arr.tolist()


def _load_font(size: int, bold: bool = False):
    candidates = [
        "C:/Windows/Fonts/segoeui" + ("b.ttf" if bold else ".ttf"),
        "C:/Windows/Fonts/arial" + ("bd.ttf" if bold else ".ttf"),
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = (text or "").split()
    if not words:
        return []
    lines = []
    current = words[0]
    for w in words[1:]:
        trial = f"{current} {w}"
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = trial
        else:
            lines.append(current)
            current = w
    lines.append(current)
    return lines[:3]


def render_poster_card(
    qr_img: Image.Image,
    reference_id: str,
    title: str,
    org_name: str,
    pub_type: str,
    poster_path: str,
    target_angle_deg: float = 45.0,
    tolerance_deg: float = 5.0,
) -> None:
    """Render a clean printable 720x960 TRUSTLENS Verified Poster Card PNG."""
    W, H = 720, 960
    card = Image.new("RGB", (W, H), (245, 248, 252))
    draw = ImageDraw.Draw(card)

    # Top brand header
    draw.rectangle([0, 0, W, 140], fill=(11, 31, 58))
    draw.rectangle([0, 140, W, 148], fill=(16, 185, 129))

    f_brand = _load_font(38, bold=True)
    f_sub = _load_font(18, bold=False)
    f_badge = _load_font(18, bold=True)
    f_title = _load_font(28, bold=True)
    f_org = _load_font(22, bold=False)
    f_ref = _load_font(24, bold=True)
    f_note = _load_font(18, bold=False)

    draw.text((40, 28), "TRUSTLENS", fill=(255, 255, 255), font=f_brand)
    draw.text((42, 82), "Verify Before You Trust  |  Angle-Locked Secure QR", fill=(167, 243, 208), font=f_sub)

    # Publication type badge
    badge_label = pub_type.replace("_", " ").upper()
    badge_color = (16, 185, 129) if "DONATION" in badge_label else (37, 99, 235)
    draw.rounded_rectangle([40, 178, 300, 218], radius=10, fill=badge_color)
    draw.text((56, 187), badge_label, fill=(255, 255, 255), font=f_badge)

    # Title & org
    y = 240
    for line in _wrap_text(draw, title, f_title, W - 80):
        draw.text((40, y), line, fill=(15, 23, 42), font=f_title)
        y += 38
    y += 6
    draw.text((40, y), f"Issued by: {org_name}", fill=(51, 65, 85), font=f_org)

    # White QR frame
    qr_box_size = 400
    qr_resized = qr_img.convert("RGB").resize((qr_box_size, qr_box_size), Image.NEAREST)
    qx0 = (W - qr_box_size) // 2
    qy0 = 385
    draw.rounded_rectangle([qx0 - 20, qy0 - 20, qx0 + qr_box_size + 20, qy0 + qr_box_size + 20],
                           radius=18, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
    card.paste(qr_resized, (qx0, qy0))

    # Reference ID & scanning instructions footer
    ref_text = f"Reference ID: {reference_id}"
    bbox = draw.textbbox((0, 0), ref_text, font=f_ref)
    draw.text(((W - (bbox[2] - bbox[0])) // 2, 825), ref_text, fill=(11, 31, 58), font=f_ref)

    instr = f"Scan at {target_angle_deg:.0f}° ± {tolerance_deg:.0f}° using TRUSTLENS App"
    bbox2 = draw.textbbox((0, 0), instr, font=f_note)
    draw.text(((W - (bbox2[2] - bbox2[0])) // 2, 868), instr, fill=(5, 150, 105), font=f_note)

    warn = "Protected by Alignment-Free XOR Masking — Unreadable by Standard QR Apps"
    bbox3 = draw.textbbox((0, 0), warn, font=f_sub)
    draw.text(((W - (bbox3[2] - bbox3[0])) // 2, 905), warn, fill=(100, 116, 139), font=f_sub)

    os.makedirs(os.path.dirname(poster_path), exist_ok=True)
    card.save(poster_path)


def generate_secure_qr_bundle(
    reference_id: str,
    title: str,
    org_name: str,
    pub_type: str,
    out_dir: str,
    secret_hex: str | None = None,
    legacy_seed: int | None = None,
    target_angle_deg: float = 45.0,
    tolerance_deg: float = 5.0,
) -> dict:
    """
    Generate a Version 2 Level H alignment-free XOR-masked QR PNG + Poster PNG.
    Asserts symmetric unmasking restores the modified matrix and standard OpenCV fails.
    """
    if not (1 <= len(reference_id.encode("utf-8")) <= MAX_PAYLOAD_BYTES):
        raise ValueError(f"Reference ID '{reference_id}' must be 1..{MAX_PAYLOAD_BYTES} UTF-8 bytes.")

    os.makedirs(out_dir, exist_ok=True)
    base_matrix = build_matrix(reference_id, VERSION)
    modified_matrix = remove_alignment_pattern(base_matrix, ALIGNMENT_CENTER)

    if legacy_seed is not None:
        mask_type = "LEGACY_FYP_PRNG"
        mask = derive_legacy_prng_mask(legacy_seed)
        secret_material = str(int(legacy_seed))
    else:
        mask_type = "SHA256_DATA_MASK"
        secret_hex = secret_hex or secrets.token_hex(32)
        mask = derive_sha256_mask(secret_hex, reference_id)
        secret_material = secret_hex

    secured_matrix = apply_xor_mask(modified_matrix, mask)
    restored = apply_xor_mask(secured_matrix, mask)
    if restored != modified_matrix:
        raise RuntimeError("Symmetric XOR unmask self-check failed.")

    flipped_modules = int((np.array(secured_matrix, dtype=bool) != np.array(modified_matrix, dtype=bool)).sum())

    qr_img = matrix_to_image(secured_matrix, box_size=14, border=4)
    qr_path = os.path.join(out_dir, f"{reference_id}_qr.png")
    poster_path = os.path.join(out_dir, f"{reference_id}_poster.png")
    qr_img.save(qr_path)

    # Confirm standard OpenCV QRCodeDetector cannot decode the secured QR
    cv_img = np.array(qr_img.convert("L"))
    std_text, _, _ = cv2.QRCodeDetector().detectAndDecode(cv_img)
    if std_text:
        raise RuntimeError(f"Security check failed: standard OpenCV decoded secured QR as '{std_text}'.")

    render_poster_card(
        qr_img=qr_img,
        reference_id=reference_id,
        title=title,
        org_name=org_name,
        pub_type=pub_type,
        poster_path=poster_path,
        target_angle_deg=target_angle_deg,
        tolerance_deg=tolerance_deg,
    )

    return {
        "reference_id": reference_id,
        "mask_type": mask_type,
        "secret_material": secret_material,
        "qr_path": qr_path,
        "poster_path": poster_path,
        "flipped_modules": flipped_modules,
        "standard_decoder_blocked": True,
    }
