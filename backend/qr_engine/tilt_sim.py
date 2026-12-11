"""
Simulate photographing a flat QR image whose board is rotated by a given angle
(a simple pinhole-camera model).

AXIS = "vertical"   -> the board turns about a vertical axis through the QR centre
                       (a turntable rig: the camera stays put, the board rotates).
AXIS = "horizontal" -> the board tilts back about a horizontal axis (earlier version).
"""
import numpy as np
import cv2

AXIS = "vertical"
F, D, W = 900, 1000, 900      # focal length, camera distance, canvas size (pixels)


def tilt(img, deg, border_modules=4, box=12, n_modules=25):
    """Return (tilted_image, corners).
    corners is a 4x2 array: TL, TR, BR, BL of the 25x25 symbol (quiet zone excluded)."""
    h, w = img.shape
    a = np.radians(deg)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = []
    for x, y in src:
        X, Y = x - w / 2, y - h / 2
        if AXIS == "vertical":
            Z, Xr, Yr = X * np.sin(a), X * np.cos(a), Y
        else:
            Z, Xr, Yr = Y * np.sin(a), X, Y * np.cos(a)
        dst.append([W / 2 + F * Xr / (Z + D), W / 2 + F * Yr / (Z + D)])
    P = cv2.getPerspectiveTransform(src, np.float32(dst))
    out = cv2.warpPerspective(img, P, (W, W), flags=cv2.INTER_LINEAR, borderValue=255)
    o = border_modules * box
    e = (n_modules + border_modules) * box
    sym = np.float32([[o, o], [e, o], [e, e], [o, e]]).reshape(-1, 1, 2)
    corners = cv2.perspectiveTransform(sym, P).reshape(4, 2)
    return out, corners