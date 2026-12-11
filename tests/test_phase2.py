"""
Phase 2 end-to-end verification tests for TRUSTLENS:
- Seeding & SHA-256 / Legacy Secure QR bundle generation
- Org submission -> Admin approval -> TL000xxx QR issuance (no secret keys leaked)
- Real physical photo at 45° (Secure_01_45.jpg) -> ACCESS_GRANTED
- Real physical photos at 0° & 70° (Secure_01_00.jpg, Secure_01_70.jpg) -> WRONG_ANGLE, payload hidden
- Real physical unprotected Baseline QR (Baseline_01_00.jpg) -> KEY_AUTHENTICATION_FAILED
- Tilted simulation on newly issued SHA-256 TL000xxx at 45° vs 0° -> GRANT vs WRONG_ANGLE
- QR Revocation enforcement (Demo 3): Secure_02_45.jpg (revoked SN-000002) -> QR_REVOKED,
  and live revocation of TL000xxx switches 45° scan from ACCESS_GRANTED to QR_REVOKED
- CamScanner live guidance API (/api/scan/guide): red at 0°, green at 45°
"""
import asyncio
import os
import shutil
import sys

import cv2
import httpx

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import config  # noqa: E402
from backend.app import app  # noqa: E402
from backend.database import init_db, seed_initial_data, seed_phase2_publications  # noqa: E402


async def run_tests():
    # Ensure default demo DB is seeded with Phase 2 data
    init_db()
    seed_initial_data()
    seed_phase2_publications()

    # Run automated tests against isolated temp DB & temp QR folder
    test_db = os.path.join(ROOT_DIR, "tests", "_phase2_test.db")
    test_qrs = os.path.join(ROOT_DIR, "tests", "_phase2_qrs")
    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)
    if os.path.exists(test_qrs):
        shutil.rmtree(test_qrs)

    config.DB_PATH = test_db
    config.QRS_DIR = test_qrs
    init_db(test_db)
    seed_initial_data(test_db)
    seed_phase2_publications(test_db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 0. Health check
        r = await client.get("/api/health")
        assert r.status_code == 200, r.text
        h = r.json()
        assert h["phase"] == 2 and h["active_qrs"] >= 2, h
        print(f"[PASS] /api/health phase={h['phase']}, active_qrs={h['active_qrs']}")

        # Login Org & Admin
        r = await client.post("/api/auth/login", json={"email": "cyberclub@usim.edu.my", "password": "Org@123"})
        assert r.status_code == 200, r.text
        org_headers = {"Authorization": f"Bearer {r.json()['token']}"}

        r = await client.post("/api/auth/login", json={"email": "admin@trustlens.my", "password": "Admin@123"})
        assert r.status_code == 200, r.text
        admin_headers = {"Authorization": f"Bearer {r.json()['token']}"}

        # 1. Org submits a new DONATION_CAMPAIGN -> Admin approves -> TL000xxx issued
        r = await client.post(
            "/api/publications",
            headers=org_headers,
            json={
                "type": "DONATION_CAMPAIGN",
                "title": "Tabung Kebajikan Mahasiswa FST 2026",
                "description": "Student welfare micro-grant fund for FST.",
                "submitted_url": "https://fst.usim.edu.my/tabung-mahasiswa-2026",
                "beneficiary_info": "Pelajar B40 FST USIM",
                "fundraising_target": 15000,
                "payment_destination": {
                    "account_holder_name": "Kelab Keselamatan Siber USIM",
                    "provider": "Bank Islam",
                    "account_reference": "05012010099887",
                    "evidence_notes": "Official club account verification letter.",
                },
            },
        )
        assert r.status_code == 201, r.text
        new_pub_id = r.json()["publication"]["publication_id"]

        r = await client.post(
            f"/api/admin/publications/{new_pub_id}/review",
            headers=admin_headers,
            json={"decision": "APPROVED", "reason": "Verified FST club campaign & Bank Islam details."},
        )
        assert r.status_code == 200, r.text
        approved_pub = r.json()["publication"]
        assert approved_pub["status"] == "ACTIVE", approved_pub
        qr_info = approved_pub["qr"]
        assert qr_info is not None and qr_info["reference_id"].startswith("TL"), qr_info
        new_ref = qr_info["reference_id"]
        new_qr_id = qr_info["qr_id"]
        assert "secret_material_protected" not in str(approved_pub)

        # Verify generated QR PNG exists and standard OpenCV fails on it
        qr_png_path = os.path.join(test_qrs, f"{new_ref}_qr.png")
        poster_png_path = os.path.join(test_qrs, f"{new_ref}_poster.png")
        assert os.path.exists(qr_png_path) and os.path.exists(poster_png_path)
        std_txt, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.imread(qr_png_path, cv2.IMREAD_GRAYSCALE))
        assert std_txt == "", f"Standard OpenCV decoded secured QR as '{std_txt}'"

        # Verify /api/admin/qrs does not leak secret material
        r = await client.get("/api/admin/qrs", headers=admin_headers)
        assert r.status_code == 200 and "secret_material_protected" not in r.text
        print(f"[PASS] Org -> Admin approval issued {new_ref} (SHA-256 mask), OpenCV blocked, zero key leaks")

        # 2. Real physical photo at 45° (Secure_01_45.jpg) -> ACCESS_GRANTED
        with open(os.path.join(config.SAMPLE_SCANS_DIR, "Secure_01_45.jpg"), "rb") as f:
            r = await client.post("/api/scan/verify", files={"file": ("Secure_01_45.jpg", f, "image/jpeg")})
        assert r.status_code == 200, r.text
        res45 = r.json()
        assert res45["granted"] is True and res45["result_state"] == "ACCESS_GRANTED", res45
        assert 40.0 <= res45["measured_angle_deg"] <= 50.0, res45
        assert res45["standard_decoder_read"] == "", res45
        assert res45["approved_url"] == "https://fst.usim.edu.my/cyber-symposium-2026", res45
        print(
            f"[PASS] Real physical 45° photo granted: angle={res45['measured_angle_deg']}°, "
            f"latency={res45['latency_ms']} ms"
        )

        # 3. Real physical photos at 0° and 70° -> WRONG_ANGLE, payload hidden
        for fname in ("Secure_01_00.jpg", "Secure_01_70.jpg"):
            with open(os.path.join(config.SAMPLE_SCANS_DIR, fname), "rb") as f:
                r = await client.post("/api/scan/verify", files={"file": (fname, f, "image/jpeg")})
            assert r.status_code == 200, r.text
            res_bad = r.json()
            assert res_bad["granted"] is False and res_bad["result_state"] == "WRONG_ANGLE", (fname, res_bad)
            assert res_bad["approved_url"] is None and res_bad["payload"] == "hidden (access denied)", res_bad
        print("[PASS] Real physical 0° and 70° photos denied with WRONG_ANGLE & hidden payload")

        # 4. Real physical Baseline unprotected QR -> KEY_AUTHENTICATION_FAILED
        with open(os.path.join(config.SAMPLE_SCANS_DIR, "Baseline_01_00.jpg"), "rb") as f:
            r = await client.post("/api/scan/verify", files={"file": ("Baseline_01_00.jpg", f, "image/jpeg")})
        assert r.status_code == 200, r.text
        res_base = r.json()
        assert res_base["granted"] is False and res_base["result_state"] == "KEY_AUTHENTICATION_FAILED", res_base
        print("[PASS] Unprotected standard Baseline QR rejected with KEY_AUTHENTICATION_FAILED")

        # 5. Tilted simulation on newly issued SHA-256 TL000xxx at 45° vs 0°
        r = await client.post("/api/scan/test-sample", json={"reference_id": new_ref, "angle_deg": 45})
        assert r.status_code == 200, r.text
        sim45 = r.json()
        assert sim45["granted"] is True and sim45["result_state"] == "ACCESS_GRANTED", sim45
        assert sim45["payment_destination"]["provider"] == "Bank Islam", sim45

        r = await client.post("/api/scan/test-sample", json={"reference_id": new_ref, "angle_deg": 0})
        assert r.status_code == 200, r.text
        sim0 = r.json()
        assert sim0["granted"] is False and sim0["result_state"] == "WRONG_ANGLE", sim0
        print(f"[PASS] Newly issued SHA-256 QR {new_ref}: granted at 45° ({sim45['measured_angle_deg']}°), denied at 0°")

        # 6. QR Revocation enforcement (Demo 3): physical Secure_02_45.jpg AND live revoke of new_ref
        r = await client.post("/api/scan/test-sample", json={"sample_file": "Secure_02_45.jpg"})
        assert r.status_code == 200, r.text
        rev_phys = r.json()
        assert rev_phys["granted"] is False and rev_phys["result_state"] == "QR_REVOKED", rev_phys

        r = await client.post(
            f"/api/admin/qrs/{new_qr_id}/status",
            headers=admin_headers,
            json={"status": "REVOKED", "reason": "Revocation test in Phase 2"},
        )
        assert r.status_code == 200, r.text

        r = await client.post("/api/scan/test-sample", json={"reference_id": new_ref, "angle_deg": 45})
        assert r.status_code == 200, r.text
        rev_new = r.json()
        assert rev_new["granted"] is False and rev_new["result_state"] == "QR_REVOKED", rev_new
        print("[PASS] Revocation check blocked both physical Secure_02_45.jpg & newly revoked TL QR at 45°")

        # 7. CamScanner live guidance API (/api/scan/guide)
        with open(os.path.join(config.SAMPLE_SCANS_DIR, "Secure_01_00.jpg"), "rb") as f:
            r = await client.post("/api/scan/guide", files={"file": ("Secure_01_00.jpg", f, "image/jpeg")})
        assert r.status_code == 200, r.text
        g0 = r.json()
        assert g0["status_color"] == "red" and g0["guide_state"] == "TURN_MORE" and g0["ready_to_snap"] is False, g0

        with open(os.path.join(config.SAMPLE_SCANS_DIR, "Secure_01_45.jpg"), "rb") as f:
            r = await client.post("/api/scan/guide", files={"file": ("Secure_01_45.jpg", f, "image/jpeg")})
        assert r.status_code == 200, r.text
        g45_real = r.json()
        assert g45_real["status_color"] in ("yellow", "green") and 40.0 <= g45_real["measured_angle_deg"] <= 50.0, g45_real

        from backend.qr_engine.engine import simulate_tilted_qr
        tl101_bgr = simulate_tilted_qr(os.path.join(ROOT_DIR, "storage", "qrs", "TL000101_qr.png"), 43.0)
        ok, buf = cv2.imencode(".jpg", tl101_bgr)
        assert ok
        r = await client.post("/api/scan/guide", files={"file": ("sim43.jpg", buf.tobytes(), "image/jpeg")})
        assert r.status_code == 200, r.text
        g45_sim = r.json()
        assert g45_sim["status_color"] == "green" and g45_sim["guide_state"] == "LOCKED_45" and g45_sim["ready_to_snap"] is True, g45_sim
        print(
            f"[PASS] CamScanner guidance: 0° -> {g0['status_color']} ({g0['guide_state']}), "
            f"real 45° ({g45_real['measured_angle_deg']}°) -> {g45_real['status_color']}, "
            f"sim 43° ({g45_sim['measured_angle_deg']}°) -> {g45_sim['status_color']} ({g45_sim['guide_state']})"
        )

    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)
    if os.path.exists(test_qrs):
        shutil.rmtree(test_qrs)


if __name__ == "__main__":
    asyncio.run(run_tests())
    print("\nALL PHASE 2 TESTS PASSED!")
