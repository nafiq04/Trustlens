"""
Phase 4 end-to-end verification tests for TRUSTLENS:
- Frontend static serving of public_app.js and updated index.html
- Route B General Public Verification (QR, URL, Organisation, Bank/Phone)
- Transparent evidence statuses (never misleading SAFE / SCAM labels)
- Module 8 Donation Integrity Check (Demo 2 match vs substitution mismatch + Demo 3 revoked)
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

    test_db = os.path.join(ROOT_DIR, "tests", "_phase4_test.db")
    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)

    config.DB_PATH = test_db
    init_db(test_db)
    seed_initial_data(test_db)
    seed_phase2_publications(test_db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Frontend routes & health
        r = await client.get("/api/health")
        assert r.status_code == 200 and r.json()["phase"] == 4
        r = await client.get("/")
        assert r.status_code == 200 and "public_app.js" in r.text
        r = await client.get("/static/public_app.js")
        assert r.status_code == 200
        print("[PASS] Phase 4 frontend shell & public_app.js served (200)")

        # 2. General Verify: QR (Baseline unprotected vs Secure masked)
        with open(os.path.join(config.SAMPLE_SCANS_DIR, "Baseline_01_00.jpg"), "rb") as f:
            r = await client.post(
                "/api/verify/general",
                data={"submitted_type": "QR"},
                files={"file": ("Baseline_01_00.jpg", f, "image/jpeg")},
            )
        assert r.status_code == 200, r.text
        qr_base = r.json()
        assert qr_base["decoded_destination"] == "SN-000001" and qr_base["result_status"] == "UNVERIFIED", qr_base

        with open(os.path.join(config.SAMPLE_SCANS_DIR, "Secure_01_45.jpg"), "rb") as f:
            r = await client.post(
                "/api/verify/general",
                data={"submitted_type": "QR"},
                files={"file": ("Secure_01_45.jpg", f, "image/jpeg")},
            )
        assert r.status_code == 200, r.text
        qr_sec = r.json()
        assert qr_sec["result_status"] == "UNVERIFIED" and "Scan Secure QR" in qr_sec["recommended_action"], qr_sec
        print("[PASS] General Verify QR handled both standard Baseline QR and masked Secure QR")

        # 3. General Verify: URL (verified, suspicious quishing, unlisted external)
        r = await client.post(
            "/api/verify/general",
            json={"submitted_type": "URL", "value": "https://fst.usim.edu.my/cyber-symposium-2026"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "VERIFIED_RECORD", r.text

        r = await client.post(
            "/api/verify/general",
            json={"submitted_type": "URL", "value": "http://maybank2u-bantuan-claim.xyz/login"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "SUSPICIOUS_INDICATORS", r.text
        assert len(r.json()["risk_indicators"]) >= 2

        r = await client.post(
            "/api/verify/general",
            json={"submitted_type": "URL", "value": "https://example.org"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "UNVERIFIED", r.text
        assert r.json()["result_status"] not in ("SAFE", "SCAM")
        print("[PASS] General Verify URL returned VERIFIED_RECORD, SUSPICIOUS_INDICATORS, and UNVERIFIED")

        # 4. General Verify: Organisation & Bank/Phone
        r = await client.post(
            "/api/verify/general",
            json={"submitted_type": "ORGANISATION", "value": "PPM-019-10-24052021"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "VERIFIED_RECORD", r.text

        r = await client.post(
            "/api/verify/general",
            json={"submitted_type": "BANK_OR_PHONE", "value": "164019882341"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "SUSPICIOUS_INDICATORS", r.text

        r = await client.post(
            "/api/verify/general",
            json={"submitted_type": "BANK_OR_PHONE", "value": "998877665544"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "NO_MATCH_FOUND", r.text
        assert any("semakmule" in p["url"] for p in r.json()["official_portals"])
        print("[PASS] General Verify Org & Bank/Phone checks verified with PDRM Semak Mule portal link")

        # 5. Module 8 Donation Integrity Check (Demo 2 match vs substitution mismatch + Demo 3 revoked)
        r = await client.get("/api/verify/donations")
        assert r.status_code == 200 and len(r.json()["campaigns"]) >= 2

        r = await client.post(
            "/api/verify/donation-check",
            json={"campaign_query": "TL000101", "account_reference": "562263541889"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "VERIFIED_RECORD" and r.json()["payment_matched"] is True, r.text

        r = await client.post(
            "/api/verify/donation-check",
            json={"campaign_query": "TL000101", "account_reference": "164019882341"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "SUSPICIOUS_INDICATORS" and r.json()["payment_matched"] is False, r.text

        r = await client.post(
            "/api/verify/donation-check",
            json={"campaign_query": "SN-000002", "account_reference": "562263541889"},
        )
        assert r.status_code == 200 and r.json()["result_status"] == "SUSPICIOUS_INDICATORS" and r.json()["campaign_active"] is False, r.text
        print("[PASS] Module 8 Donation Integrity caught substituted mule account & revoked campaign")

        # 6. Public history endpoint
        r = await client.get("/api/verify/history")
        assert r.status_code == 200 and len(r.json()["general_checks"]) >= 6
        print("[PASS] /api/verify/history returned logged general verification checks")

    for p in (test_db, test_db + "-wal", test_db + "-shm"):
        if os.path.exists(p):
            os.remove(p)


if __name__ == "__main__":
    asyncio.run(run_tests())
    print("\nALL PHASE 4 TESTS PASSED!")
