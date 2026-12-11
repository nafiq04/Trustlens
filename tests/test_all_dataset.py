"""Seed SN-000003..SN-000030 into trustlens.db and run TRUSTLENS over all usable FYP photos."""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2

TRUSTLENS_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TRUSTLENS_ROOT))

import config  # noqa: E402
from backend.database import utc_now_iso  # noqa: E402
from backend.qr_engine.engine import authenticate_secure_qr  # noqa: E402

FYP_ROOT = Path(r"C:\Users\nabil\qr-alignment-free-system")
CUTOFF_CSV = FYP_ROOT / "results" / "cutoff_check.csv"
DATASET_DIR = FYP_ROOT / "datasets" / "simulated_30"


def seed_remaining_fyp_codes(db_path: Path) -> int:
    """Seed SN-000003..SN-000030 into trustlens.db without touching SN-000001/002/TL000101."""
    keys = json.loads(Path(config.LEGACY_KEYS_PATH).read_text(encoding="utf-8"))
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    now = utc_now_iso()
    added = 0
    for idx in range(3, 31):
        ref_id = f"SN-{idx:06d}"
        if ref_id not in keys:
            continue
        exists = conn.execute(
            "SELECT qr_id FROM qr_registry WHERE reference_id = ?", (ref_id,)
        ).fetchone()
        if exists:
            continue
        cur = conn.execute(
            """
            INSERT INTO qr_registry (
                publication_id, reference_id, qr_format_version,
                target_angle_deg, tolerance_deg, image_path, poster_path,
                status, issued_by, issued_at, expires_at, revoked_at, revoked_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                ref_id,
                "V2-H-XOR-LEGACY",
                config.THETA_DEG,
                config.TOLERANCE_DEG,
                str(FYP_ROOT / "datasets" / "codes_30" / "secured" / f"{ref_id}.png"),
                "",
                "ACTIVE",
                1,
                now,
                None,
                None,
                "",
            ),
        )
        qr_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO qr_key_metadata (
                qr_id, reference_id, key_version, mask_type, secret_material_protected, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (qr_id, ref_id, "LEGACY-FYP-v1", "LEGACY_FYP_PRNG", str(keys[ref_id]), now),
        )
        added += 1
    conn.commit()
    conn.close()
    return added


def load_usable_photos() -> list[dict]:
    rows = []
    with open(CUTOFF_CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            angle = int(r["angle"])
            if angle >= 80 or r["status"] == "ok":
                folder = "secured" if r["type"] == "secured" else r["type"]
                path = DATASET_DIR / folder / "Physical" / r["file"]
                if path.exists():
                    rows.append({
                        "file": r["file"],
                        "type": r["type"],
                        "code": int(r["code"]),
                        "angle": angle,
                        "path": path,
                    })
    return rows


def main() -> int:
    added = seed_remaining_fyp_codes(Path(config.DB_PATH))
    print(f"Seeded {added} additional FYP Secure QR codes (SN-000003..SN-000030) into trustlens.db.")

    disk_conn = sqlite3.connect(str(config.DB_PATH))
    mem_conn = sqlite3.connect(":memory:")
    disk_conn.backup(mem_conn)
    disk_conn.close()
    mem_conn.row_factory = sqlite3.Row

    photos = load_usable_photos()
    print(f"Loaded {len(photos)} usable real photos from {DATASET_DIR}")

    by_type = defaultdict(Counter)
    std_decoded = Counter()
    latencies = defaultdict(list)
    secured_by_angle = defaultdict(Counter)
    code30_results = []

    t_start = time.perf_counter()
    for i, item in enumerate(photos, 1):
        img = cv2.imread(str(item["path"]))
        if img is None:
            by_type[item["type"]]["IMAGE_READ_ERROR"] += 1
            continue
        res = authenticate_secure_qr(img, mem_conn, source_mode="batch_eval")
        state = res["result_state"]
        by_type[item["type"]][state] += 1
        latencies[item["type"]].append(res["latency_ms"])
        if res.get("standard_decoder_read"):
            std_decoded[item["type"]] += 1
        if item["type"] == "secured":
            secured_by_angle[item["angle"]][state] += 1
            if item["code"] == 30:
                code30_results.append((item["angle"], state, res.get("measured_angle_deg"), res.get("reference_id")))
        if i % 200 == 0:
            print(f"  Processed {i}/{len(photos)} photos ({time.perf_counter() - t_start:.1f}s)...")

    elapsed = time.perf_counter() - t_start
    print(f"\nCompleted {len(photos)} photos in {elapsed:.1f}s\n")

    for cat in ("baseline", "modified", "secured"):
        total = sum(by_type[cat].values())
        avg_ms = sum(latencies[cat]) / max(1, len(latencies[cat]))
        print(f"=== {cat.upper()} ({total} photos, avg {avg_ms:.1f} ms, standard_decoder_read={std_decoded[cat]}/{total}) ===")
        for state, cnt in sorted(by_type[cat].items()):
            print(f"  {state}: {cnt}")

    print("\n=== SECURED BY ANGLE ===")
    for ang in sorted(secured_by_angle):
        counts = dict(sorted(secured_by_angle[ang].items()))
        print(f"  {ang:2d} deg: {counts}")

    print("\n=== CODE 30 (SN-000030) RESULTS ===")
    for ang, state, meas, ref in sorted(code30_results):
        print(f"  {ang:2d} deg -> {state} (measured={meas}, ref={ref})")

    mem_conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
