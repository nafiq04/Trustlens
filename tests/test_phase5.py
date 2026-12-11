"""
Phase 5 end-to-end verification tests for TRUSTLENS:
- Health phase=5 & frontend static community.js serving
- Module 9: Public Report multipart submission (with evidence) -> Admin download evidence ->
  Admin moderate ACTION_TAKEN + revoke_qr=True -> 45° scan of TL000101 returns QR_REVOKED ->
  Audit logs contain REPORT_MODERATED and QR_STATUS_CHANGED
- Module 10 (Demo 5): Awareness modules -> PRE quiz (partial) -> POST quiz (full) ->
  /api/awareness/summary shows post_score > pre_score and positive avg_gain_pct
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
from backend.database import (  # noqa: E402
    init_db,
    seed_initial_data,
    seed_phase2_publications,
    seed_phase5_community,
)


async def run_tests():
    init_db()
    seed_initial_data()
    seed_phase2_publications()
    seed_phase5_community()

    test_db = os.path.join(ROOT_DIR, "tests", "_phase5_test.db")
    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)

    config.DB_PATH = test_db
    init_db(test_db)
    seed_initial_data(test_db)
    seed_phase2_publications(test_db)
    seed_phase5_community(test_db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Health & frontend shell
        r = await client.get("/api/health")
        assert r.status_code == 200 and r.json()["phase"] == 5, r.text
        r = await client.get("/")
        assert r.status_code == 200 and "community.js" in r.text
        r = await client.get("/static/community.js")
        assert r.status_code == 200
        print("[PASS] Phase 5 /api/health (phase=5) and community.js served (200)")

        # Logins
        r_pub = await client.post("/api/auth/login", json={"email": "public@trustlens.my", "password": "Public@123"})
        pub_headers = {"Authorization": f"Bearer {r_pub.json()['token']}"}

        r_admin = await client.post("/api/auth/login", json={"email": "admin@trustlens.my", "password": "Admin@123"})
        admin_headers = {"Authorization": f"Bearer {r_admin.json()['token']}"}

        # 2. Module 9: Public submits report with evidence referencing TL000101 -> Admin revokes QR
        r = await client.post(
            "/api/reports",
            headers=pub_headers,
            data={
                "target_type": "QR",
                "target_reference": "TL000101",
                "category": "PAYMENT_SUBSTITUTION",
                "explanation": "Printed poster spotted with altered bank account sticker over TL000101.",
                "evidence_description": "Photo evidence placeholder",
            },
            files={"file": ("evidence_note.txt", b"Observed tampered poster at Nilai.", "text/plain")},
        )
        assert r.status_code == 201, r.text
        rep = r.json()["report"]
        rep_id = rep["report_id"]
        assert rep["publication_id"] is not None and len(rep["evidence"]) == 1, rep
        ev_id = rep["evidence"][0]["evidence_id"]

        # Public user can track own report
        r = await client.get("/api/reports/my", headers=pub_headers)
        assert r.status_code == 200 and any(x["report_id"] == rep_id for x in r.json()["reports"])

        # Admin lists reports & downloads evidence
        r = await client.get("/api/admin/reports?status=SUBMITTED", headers=admin_headers)
        assert r.status_code == 200 and any(x["report_id"] == rep_id for x in r.json()["reports"])

        r = await client.get(f"/api/admin/reports/{rep_id}/evidence/{ev_id}/download", headers=admin_headers)
        assert r.status_code == 200 and b"tampered poster" in r.content

        # Admin moderates report with revoke_qr=True
        r = await client.post(
            f"/api/admin/reports/{rep_id}/moderate",
            headers=admin_headers,
            json={
                "status": "ACTION_TAKEN",
                "moderator_notes": "Confirmed tampered poster; revoking TL000101 batch.",
                "revoke_qr": True,
            },
        )
        assert r.status_code == 200 and r.json()["qr_action_taken"] == "REVOKED", r.text

        # Verify TL000101 at 45° is now QR_REVOKED
        r = await client.post("/api/scan/test-sample", json={"reference_id": "TL000101", "angle_deg": 45})
        assert r.status_code == 200 and r.json()["result_state"] == "QR_REVOKED", r.text

        # Verify audit logs
        r = await client.get("/api/admin/audit-logs?limit=20", headers=admin_headers)
        actions = [a["action"] for a in r.json()["items"]]
        assert "REPORT_MODERATED" in actions and "QR_STATUS_CHANGED" in actions, actions
        print("[PASS] Module 9 E2E: Report + Evidence -> Admin Revoke -> TL000101 returns QR_REVOKED + Audit logged")

        # 3. Module 10 (Demo 5): Awareness Modules + Pre/Post Quiz Improvement
        r = await client.get("/api/awareness/modules")
        assert r.status_code == 200
        mods = r.json()["modules"]
        assert len(mods) >= 2 and "correct_index" not in str(mods)
        m1 = mods[0]

        sess = "phase5_test_sess"
        # Submit PRE test (partial score: only Q0 right = 1, rest 0)
        r = await client.post(
            "/api/awareness/submit",
            headers=pub_headers,
            json={
                "module_id": m1["module_id"],
                "stage": "PRE",
                "session_token": sess,
                "answers": {"0": 1, "1": 0, "2": 0, "3": 1},
            },
        )
        assert r.status_code == 200, r.text
        pre = r.json()
        assert pre["score"] == 1 and pre["max_score"] == 4, pre

        # Submit POST test (all 4 correct: [1, 1, 2, 0])
        r = await client.post(
            "/api/awareness/submit",
            headers=pub_headers,
            json={
                "module_id": m1["module_id"],
                "stage": "POST",
                "session_token": sess,
                "answers": {"0": 1, "1": 1, "2": 2, "3": 0},
            },
        )
        assert r.status_code == 200, r.text
        post = r.json()
        assert post["score"] == 4 and post["pre_score"] == 1 and post["post_score"] == 4, post

        r = await client.get(f"/api/awareness/summary?session_token={sess}", headers=pub_headers)
        assert r.status_code == 200, r.text
        summ = r.json()
        assert summ["aggregate"]["avg_gain_pct"] > 0, summ
        assert summ["my_results"][0]["post_score"] > summ["my_results"][0]["pre_score"], summ
        print(
            f"[PASS] Module 10 E2E: Pre={pre['score']}/{pre['max_score']} -> Post={post['score']}/{post['max_score']} "
            f"(+{summ['aggregate']['avg_gain_pct']}% gain)"
        )

    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)


if __name__ == "__main__":
    asyncio.run(run_tests())
    print("\nALL PHASE 5 TESTS PASSED!")
