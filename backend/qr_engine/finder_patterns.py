"""
Find a QR code in a photo from its three finder patterns (the big corner squares).

The secret mask never touches the finder patterns, so this works on baseline,
modified AND secured codes, even though no decoder can read the secured ones.

Used for automatic YOLO labeling (Phase 4.2).
"""
import itertools

import cv2
import numpy as np


def finder_candidates(gray):
    """Return (cx, cy, area, contour) for every shape that looks like a finder pattern:
    a dark square containing a light square containing a dark square."""
    out = []
    for block in (31, 51, 81):
        th = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                   cv2.THRESH_BINARY_INV, block, 7)
        cnts, hier = cv2.findContours(th, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:
            continue
        hier = hier[0]
        for i, c in enumerate(cnts):
            area = cv2.contourArea(c)
            if area < 60:
                continue
            child = hier[i][2]
            if child < 0:
                continue
            grandchild = hier[child][2]
            if grandchild < 0:
                continue
            a1, a2 = cv2.contourArea(cnts[child]), cv2.contourArea(cnts[grandchild])
            if a1 <= 0 or a2 <= 0:
                continue
            # ideal ratios: (5x5)/(7x7) = 0.51 and (3x3)/(7x7) = 0.18
            if not (0.3 < a1 / area < 0.75 and 0.08 < a2 / area < 0.35):
                continue
            if area / max(cv2.contourArea(cv2.convexHull(c)), 1) < 0.85:
                continue
            m = cv2.moments(c)
            out.append((m["m10"] / m["m00"], m["m01"] / m["m00"], area, c))
        if len(out) >= 3:
            break
    merged = []                                   # drop duplicates found twice
    for x, y, a, c in sorted(out, key=lambda t: -t[2]):
        if all(np.hypot(x - mx, y - my) > 0.5 * np.sqrt(ma) for mx, my, ma, _ in merged):
            merged.append((x, y, a, c))
    return merged


def pick_three(cands):
    """Choose the 3 finders of similar size that form the most right-angled triangle."""
    best, best_score = None, 1e9
    for trio in itertools.combinations(cands[:8], 3):
        areas = [q[2] for q in trio]
        if max(areas) / min(areas) > 4:
            continue
        P = np.array([[q[0], q[1]] for q in trio])
        d = sorted(np.linalg.norm(P[i] - P[j]) for i, j in ((0, 1), (1, 2), (0, 2)))
        if d[0] < 1.2 * np.sqrt(min(areas)):
            continue
        score = abs(1 - d[2] / np.hypot(d[0], d[1])) + np.std(np.log(areas))
        if score < best_score:
            best_score, best = score, trio
    return best


def qr_box(gray):
    """Return the QR bounding box (x0, y0, x1, y1) in pixels, or None if not found."""
    cands = finder_candidates(gray)
    trio = pick_three(cands) if len(cands) >= 3 else None
    if trio is None:
        return None
    pts = np.vstack([q[3].reshape(-1, 2) for q in trio]).astype(np.float32)
    C = np.array([[q[0], q[1]] for q in trio])
    side = {k: np.linalg.norm(C[i] - C[j]) for k, (i, j) in {0: (1, 2), 1: (0, 2), 2: (0, 1)}.items()}
    corner = max(side, key=side.get)              # finder opposite the longest side
    others = [i for i in range(3) if i != corner]
    fourth = C[others[0]] + C[others[1]] - C[corner]   # estimated 4th corner (no finder there)
    r = np.sqrt(np.mean([q[2] for q in trio])) / 2
    pts = np.vstack([pts, fourth + [[-r, -r], [r, -r], [r, r], [-r, r]]])
    x0, y0 = pts.min(0)
    x1, y1 = pts.max(0)
    return float(x0), float(y0), float(x1), float(y1)
