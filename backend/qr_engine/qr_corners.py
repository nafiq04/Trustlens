"""
Phase 4.4: find the four corners of the QR symbol inside YOLO's box.

Steps (Module C, after YOLOv10):
  1. Inside the YOLO box, find the three finder patterns (corner squares).
     They tell us where top-left (TL), top-right (TR) and bottom-left (BL) are.
  2. Take each finder's outer corner. Estimate the 4th corner (BR, which has no
     finder) where the right edge of TR and the bottom edge of BL meet.
  3. Refine all four edges with Canny edge detection: collect the edge pixels
     along each side and fit a straight line through them (cv2.fitLine).
     The refined corners are where neighbouring lines cross.

find_corners(gray, box) returns a 4x2 array TL, TR, BR, BL in image pixels, or None.
"""
import cv2
import numpy as np

try:
    from .finder_patterns import finder_candidates, pick_three
except ImportError:
    from finder_patterns import finder_candidates, pick_three

PAD = 0.15                     # look a little outside YOLO's box


def _quad(contour):
    """Approximate a finder contour by 4 points."""
    hull = cv2.convexHull(contour)
    peri = cv2.arcLength(hull, True)
    for eps in (0.02, 0.04, 0.06, 0.08, 0.1):
        approx = cv2.approxPolyDP(hull, eps * peri, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype(np.float64)
    return cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float64)


def _intersect(p1, p2, p3, p4):
    """Intersection of line p1-p2 with line p3-p4."""
    d1, d2 = p2 - p1, p4 - p3
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9:
        return None
    t = ((p3[0] - p1[0]) * d2[1] - (p3[1] - p1[1]) * d2[0]) / den
    return p1 + t * d1


def rough_corners(gray):
    """Corners from the finder patterns only. Returns (TL, TR, BR, BL), module size."""
    cands = finder_candidates(gray)
    trio = pick_three(cands) if len(cands) >= 3 else None
    if trio is None:
        return None, None
    C = np.array([[q[0], q[1]] for q in trio])
    side = {k: np.linalg.norm(C[i] - C[j]) for k, (i, j) in {0: (1, 2), 1: (0, 2), 2: (0, 1)}.items()}
    tl = max(side, key=side.get)                         # finder opposite the longest side
    a, b = [i for i in range(3) if i != tl]
    u, v = C[a] - C[tl], C[b] - C[tl]
    if u[0] * v[1] - u[1] * v[0] < 0:                   # make a = TR, b = BL (y points down)
        a, b = b, a
        u, v = v, u
    u, v = u / np.linalg.norm(u), v / np.linalg.norm(v)
    q_tl, q_tr, q_bl = (_quad(trio[k][3]) for k in (tl, a, b))
    pick = lambda q, su, sv: q[np.argmax(q @ (su * u + sv * v))]
    TL = pick(q_tl, -1, -1)
    TR = pick(q_tr, 1, -1)
    TR_in = pick(q_tr, 1, 1)                             # TR finder's lower-right corner
    BL = pick(q_bl, -1, 1)
    BL_in = pick(q_bl, 1, 1)                             # BL finder's lower-right corner
    BR = _intersect(TR, TR_in, BL, BL_in)
    if BR is None:
        return None, None
    module = np.sqrt(np.mean([q[2] for q in trio])) / 7
    return np.array([TL, TR, BR, BL]), module


def refine_with_canny(gray, corners, module):
    """Fit each side to Canny edge pixels near it; return the refined corners."""
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 50, 150)
    ys, xs = np.nonzero(edges)
    pts = np.stack([xs, ys], 1).astype(np.float64)
    lines = []
    for i in range(4):
        p, q = corners[i], corners[(i + 1) % 4]
        d = q - p
        L = np.linalg.norm(d)
        d = d / L
        n = np.array([-d[1], d[0]])
        rel = pts - p
        along, across = rel @ d, rel @ n
        band = (np.abs(across) < 0.6 * module) & (along > 0.1 * L) & (along < 0.9 * L)
        if band.sum() < 20:
            lines.append((p, q))                         # not enough edge pixels: keep rough side
            continue
        vx, vy, x0, y0 = cv2.fitLine(pts[band].astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        c = np.array([x0, y0], dtype=np.float64)
        dv = np.array([vx, vy], dtype=np.float64)
        if abs(dv @ d) < np.cos(np.radians(4)):          # fitted line turned too far: keep rough side
            lines.append((p, q))
            continue
        lines.append((c, c + dv))
    out = []
    for i in range(4):                                   # corner i = side (i-1) x side i
        x = _intersect(*lines[i - 1], *lines[i])
        if x is None or np.linalg.norm(x - corners[i]) > 0.75 * module:
            return corners                               # refinement unreliable: keep all rough corners
        out.append(x)
    return np.array(out)


def find_corners(gray, box=None, refine=True):
    """gray: whole photo (grayscale). box: (x0, y0, x1, y1) from YOLO, or None for the whole photo.
    Returns 4x2 float array TL, TR, BR, BL in photo pixels, or None if not found."""
    h, w = gray.shape
    if box is not None:
        x0, y0, x1, y1 = box
        px, py = PAD * (x1 - x0), PAD * (y1 - y0)
        x0, y0 = int(max(0, x0 - px)), int(max(0, y0 - py))
        x1, y1 = int(min(w, x1 + px)), int(min(h, y1 + py))
        crop = gray[y0:y1, x0:x1]
    else:
        x0 = y0 = 0
        crop = gray
    corners, module = rough_corners(crop)
    if corners is None:
        return None
    if refine:
        corners = refine_with_canny(crop, corners, module)
    return corners + np.array([x0, y0], dtype=np.float64)
