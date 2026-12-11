"""
Phase 3 verification tests for TRUSTLENS:
- Static frontend HTML shell & asset serving (/ and /static/*)
- Native <dialog> accessibility check (no redundant role="dialog" or aria-modal)
- Organisation analytics isolation & RBAC
- Admin platform analytics & RBAC
- Supporting document download access control (owner/ADMIN allowed, cross-org forbidden)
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
from backend.database import init_db, seed_initial_data, seed_phase2_publications  # noqa: E402


async def run_tests():
    init_db()
    seed_initial_data()
    seed_phase2_publications()

    test_db = os.path.join(ROOT_DIR, "tests", "_phase3_test.db")
    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)

    config.DB_PATH = test_db
    init_db(test_db)
    seed_initial_data(test_db)
    seed_phase2_publications(test_db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Frontend HTML shell & static assets
        r = await client.get("/")
        assert r.status_code == 200 and "TRUSTLENS" in r.text, r.status_code
        assert "<dialog" in r.text
        assert 'aria-modal=' not in r.text and 'role="dialog"' not in r.text
        for static_path in ("/static/styles.css", "/static/app.js", "/static/org_portal.js", "/static/admin_portal.js"):
            sr = await client.get(static_path)
            assert sr.status_code == 200, f"{static_path} -> {sr.status_code}"
        print("[PASS] Frontend shell / and all static assets served (200) with compliant native <dialog>")

        # 2. Logins
        r_pub = await client.post("/api/auth/login", json={"email": "public@trustlens.my", "password": "Public@123"})
        pub_headers = {"Authorization": f"Bearer {r_pub.json()['token']}"}

        r_usim = await client.post("/api/auth/login", json={"email": "cyberclub@usim.edu.my", "password": "Org@123"})
        usim_headers = {"Authorization": f"Bearer {r_usim.json()['token']}"}
        usim_org_id = r_usim.json()["organisations"][0]["organisation_id"]

        r_ngo = await client.post("/api/auth/login", json={"email": "amanah@peduliummah.org.my", "password": "Org@123"})
        ngo_headers = {"Authorization": f"Bearer {r_ngo.json()['token']}"}
        ngo_org_id = r_ngo.json()["organisations"][0]["organisation_id"]

        r_admin = await client.post("/api/auth/login", json={"email": "admin@trustlens.my", "password": "Admin@123"})
        admin_headers = {"Authorization": f"Bearer {r_admin.json()['token']}"}

        # 3. Org Analytics RBAC & Isolation
        r = await client.get("/api/org/analytics", headers=pub_headers)
        assert r.status_code == 403, r.status_code
        r = await client.get("/api/org/analytics", headers=usim_headers)
        assert r.status_code == 200, r.text
        org_sum = r.json()["summary"]
        assert org_sum["organisations_count"] == 1 and org_sum["active_qrs_count"] >= 1, org_sum
        print(f"[PASS] /api/org/analytics isolated for USIM org (active_qrs={org_sum['active_qrs_count']})")

        # 4. Admin Analytics RBAC
        r = await client.get("/api/admin/analytics", headers=usim_headers)
        assert r.status_code == 403, r.status_code
        r = await client.get("/api/admin/analytics", headers=admin_headers)
        assert r.status_code == 200, r.text
        adm_sum = r.json()["summary"]
        assert adm_sum["verified_orgs"] >= 2 and adm_sum["pending_orgs"] >= 1 and adm_sum["active_qrs"] >= 2, adm_sum
        print(f"[PASS] /api/admin/analytics verified (orgs: {adm_sum['verified_orgs']} verified, {adm_sum['pending_orgs']} pending)")

        # 5. Document download isolation
        r_ngo_org = await client.get(f"/api/organisations/{ngo_org_id}", headers=ngo_headers)
        ngo_doc_id = r_ngo_org.json()["organisation"]["documents"][0]["document_id"]

        r = await client.get(f"/api/organisations/{ngo_org_id}/documents/{ngo_doc_id}/download", headers=usim_headers)
        assert r.status_code == 403, f"Expected 403 for cross-org doc download, got {r.status_code}"
        r = await client.get(f"/api/organisations/{ngo_org_id}/documents/{ngo_doc_id}/download", headers=ngo_headers)
        assert r.status_code == 200, r.status_code
        r = await client.get(f"/api/organisations/{ngo_org_id}/documents/{ngo_doc_id}/download", headers=admin_headers)
        assert r.status_code == 200, r.status_code
        print("[PASS] Supporting document download enforces owner/ADMIN isolation")

    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)


if __name__ == "__main__":
    asyncio.run(run_tests())
    print("\nALL PHASE 3 TESTS PASSED!")
