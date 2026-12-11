"""
Phase 1 end-to-end verification tests for TRUSTLENS:
- Database initialization (17 tables) & copied FYP assets check
- Auth registration (blocks ADMIN self-registration) & login
- RBAC enforcement (401 unauthenticated, 403 public/cross-org/self-approval)
- Admin review workflow + audit log trail
"""
import asyncio
import os
import sys

import httpx

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import config  # noqa: E402
from backend.app import app  # noqa: E402
from backend.database import REQUIRED_TABLES, init_db, seed_initial_data  # noqa: E402


async def run_tests():
    # Use an isolated test database file so demo trustlens.db stays clean,
    # while also verifying default DB creation & seeding works cleanly.
    init_db()
    seed_initial_data()

    test_db = os.path.join(ROOT_DIR, "tests", "_phase1_test.db")
    if os.path.exists(test_db):
        os.remove(test_db)
    config.DB_PATH = test_db
    init_db(test_db)
    seed_initial_data(test_db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Health check
        r = await client.get("/api/health")
        assert r.status_code == 200, r.text
        h = r.json()
        assert h["status"] == "ok", h
        assert h["missing_tables"] == [], h["missing_tables"]
        assert h["tables_count"] >= len(REQUIRED_TABLES), h
        assert h["yolov10n_present"] is True, "Missing copied YOLOv10n weights"
        assert h["calibration_present"] is True, "Missing copied angle_calibration.json"
        print("[PASS] /api/health verified 17 tables and copied FYP assets")

        # 2. Block self-registration as ADMIN
        r = await client.post(
            "/api/auth/register",
            json={
                "email": "hacker@example.com",
                "full_name": "Fake Admin",
                "password": "Password123!",
                "role": "ADMIN",
            },
        )
        assert r.status_code == 403, f"Expected 403 for ADMIN self-register, got {r.status_code}: {r.text}"
        print("[PASS] Self-registration as ADMIN rejected (403)")

        # 3. Unauthenticated access to admin endpoint -> 401
        r = await client.get("/api/admin/organisations")
        assert r.status_code == 401, f"Expected 401, got {r.status_code}"
        print("[PASS] Unauthenticated access to /api/admin/organisations rejected (401)")

        # 4. Login as PUBLIC user -> 403 on org create and admin orgs
        r = await client.post(
            "/api/auth/login",
            json={"email": "public@trustlens.my", "password": "Public@123"},
        )
        assert r.status_code == 200, r.text
        pub_token = r.json()["token"]
        pub_headers = {"Authorization": f"Bearer {pub_token}"}

        r = await client.post(
            "/api/organisations",
            headers=pub_headers,
            json={
                "name": "Unauthorized Org",
                "org_type": "Club",
                "registration_no": "X-001",
                "contact_phone": "0123456789",
            },
        )
        assert r.status_code == 403, f"Expected 403 for PUBLIC org creation, got {r.status_code}"
        r = await client.get("/api/admin/organisations", headers=pub_headers)
        assert r.status_code == 403, f"Expected 403 for PUBLIC admin list, got {r.status_code}"
        print("[PASS] PUBLIC user blocked from organisation & admin endpoints (403)")

        # 5. Cross-organisation isolation & anti-self-approval
        r = await client.post(
            "/api/auth/login",
            json={"email": "cyberclub@usim.edu.my", "password": "Org@123"},
        )
        assert r.status_code == 200, r.text
        usim_token = r.json()["token"]
        usim_headers = {"Authorization": f"Bearer {usim_token}"}
        usim_orgs = r.json()["organisations"]
        assert len(usim_orgs) == 1
        usim_org_id = usim_orgs[0]["organisation_id"]

        r = await client.post(
            "/api/auth/login",
            json={"email": "amanah@peduliummah.org.my", "password": "Org@123"},
        )
        assert r.status_code == 200, r.text
        ngo_org_id = r.json()["organisations"][0]["organisation_id"]

        # USIM tries to read NGO's private profile -> 403
        r = await client.get(f"/api/organisations/{ngo_org_id}", headers=usim_headers)
        assert r.status_code == 403, f"Expected 403 on cross-org read, got {r.status_code}"

        # USIM tries to self-approve via admin endpoint -> 403
        r = await client.post(
            f"/api/admin/organisations/{usim_org_id}/review",
            headers=usim_headers,
            json={"verification_status": "VERIFIED", "review_notes": "Self approve"},
        )
        assert r.status_code == 403, f"Expected 403 on org calling admin review, got {r.status_code}"

        # USIM tries to alter verification_status directly via PUT -> 403
        r = await client.put(
            f"/api/organisations/{usim_org_id}",
            headers=usim_headers,
            json={"verification_status": "VERIFIED"},
        )
        assert r.status_code == 403, f"Expected 403 on org updating verification_status, got {r.status_code}"
        print("[PASS] Cross-org isolation & self-approval protection verified (403)")

        # 6. Admin reviews Kelab Belia Harapan Nilai -> VERIFIED + Audit Log
        r = await client.post(
            "/api/auth/login",
            json={"email": "admin@trustlens.my", "password": "Admin@123"},
        )
        assert r.status_code == 200, r.text
        admin_token = r.json()["token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        r = await client.get("/api/admin/organisations?status=PENDING_REVIEW", headers=admin_headers)
        assert r.status_code == 200, r.text
        pending = r.json()["organisations"]
        belia = [o for o in pending if "Belia Harapan" in o["name"]]
        assert len(belia) == 1, f"Expected Kelab Belia Harapan Nilai in PENDING_REVIEW, got {pending}"
        belia_id = belia[0]["organisation_id"]

        r = await client.post(
            f"/api/admin/organisations/{belia_id}/review",
            headers=admin_headers,
            json={
                "verification_status": "VERIFIED",
                "review_notes": "Verified ROY registration certificate during Phase 1 test.",
            },
        )
        assert r.status_code == 200, r.text
        reviewed_org = r.json()["organisation"]
        assert reviewed_org["verification_status"] == "VERIFIED", reviewed_org

        # Check audit log entry
        r = await client.get("/api/admin/audit-logs?limit=10", headers=admin_headers)
        assert r.status_code == 200, r.text
        logs = r.json()["items"]
        assert any(
            item["action"] == "ORG_REVIEWED" and item["target_id"] == str(belia_id)
            for item in logs
        ), f"ORG_REVIEWED audit entry missing in {logs}"
        print("[PASS] Admin review transitioned Kelab Belia Harapan Nilai to VERIFIED & logged audit")

    if os.path.exists(test_db):
        os.remove(test_db)
    for suffix in ("-wal", "-shm"):
        if os.path.exists(test_db + suffix):
            os.remove(test_db + suffix)


if __name__ == "__main__":
    asyncio.run(run_tests())
    print("\nALL PHASE 1 TESTS PASSED!")
