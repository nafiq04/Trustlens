"""
Module A: QR Generation and Structural Modification
Generates a standard QR Version-2 code (EC Level H), then produces a second
version with the alignment pattern replaced by data-neutral values.
"""

import qrcode
from qrcode.constants import ERROR_CORRECT_H
from PIL import Image, ImageDraw
import cv2
import numpy as np

# --- Config ---
PAYLOAD = "SN-000123"           # stand-in for a product serial number
VERSION = 2                     # fixed per your thesis scope
BOX_SIZE = 12                   # pixels per module in the output image
BORDER = 4                      # quiet zone, in modules
ALIGNMENT_CENTER = (18, 18)     # (row, col), 0-indexed, ISO/IEC 18004 Annex E
BLOCK_RADIUS = 2                # the 5x5 block is the centre +/- 2 modules
SOURCE_SHIFT = 5                # copy from the 5x5 block directly to the left


def build_matrix(payload, version, ec=ERROR_CORRECT_H):
    """Build the QR module matrix (list of list of bool). True = dark module."""
    qr = qrcode.QRCode(version=version, error_correction=ec, border=0)
    qr.add_data(payload)
    qr.make(fit=False)  # fit=False forces exactly `version`
    return qr.get_matrix()


def remove_alignment_pattern(matrix, center):
    """Overwrite the 5x5 alignment block with data-neutral values copied
    from the adjacent data region (the 5x5 block directly to its left)."""
    modified = [row[:] for row in matrix]
    r0, c0 = center
    for dr in range(-BLOCK_RADIUS, BLOCK_RADIUS + 1):
        for dc in range(-BLOCK_RADIUS, BLOCK_RADIUS + 1):
            modified[r0 + dr][c0 + dc] = matrix[r0 + dr][c0 + dc - SOURCE_SHIFT]
    return modified


def count_changes(original, modified, center):
    """Count modules that differ inside and outside the 5x5 block."""
    r0, c0 = center
    inside = outside = 0
    for r in range(len(original)):
        for c in range(len(original)):
            if original[r][c] != modified[r][c]:
                in_block = (abs(r - r0) <= BLOCK_RADIUS and abs(c - c0) <= BLOCK_RADIUS)
                if in_block:
                    inside += 1
                else:
                    outside += 1
    return inside, outside


def matrix_to_image(matrix, box_size=BOX_SIZE, border=BORDER):
    """Render a module matrix to a black/white PIL image."""
    n = len(matrix)
    size = (n + border * 2) * box_size
    img = Image.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(img)
    for r in range(n):
        for c in range(n):
            if matrix[r][c]:
                x0 = (c + border) * box_size
                y0 = (r + border) * box_size
                draw.rectangle([x0, y0, x0 + box_size - 1, y0 + box_size - 1], fill="black")
    return img


def decode_with_opencv(pil_img):
    """Decode with OpenCV's built-in QR decoder (a standard decoder)."""
    arr = np.array(pil_img.convert("L"))
    data, points, _ = cv2.QRCodeDetector().detectAndDecode(arr)
    return data


if __name__ == "__main__":
    matrix = build_matrix(PAYLOAD, VERSION)
    print(f"Matrix size: {len(matrix)}x{len(matrix)} modules")

    baseline_img = matrix_to_image(matrix)
    baseline_img.save("baseline_qr.png")

    modified_matrix = remove_alignment_pattern(matrix, ALIGNMENT_CENTER)
    modified_img = matrix_to_image(modified_matrix)
    modified_img.save("modified_qr.png")

    inside, outside = count_changes(matrix, modified_matrix, ALIGNMENT_CENTER)
    print("\n--- Integrity check ---")
    print(f"Modules changed inside the 5x5 block : {inside}")
    print(f"Modules changed outside the block    : {outside}  (must be 0)")
    assert outside == 0, "Overwrite touched modules outside the alignment block!"

    print("\n--- Decode test (straight-on, 0 degrees) ---")
    print(f"Baseline QR decoded as : '{decode_with_opencv(baseline_img)}'  (expected: '{PAYLOAD}')")
    print(f"Modified QR decoded as : '{decode_with_opencv(modified_img)}'")