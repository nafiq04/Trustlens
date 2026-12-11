"""End-to-end verification of all TRUSTLENS roles, workflows, UI contracts, and security."""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Use an isolated temporary copy of trustlens.db so demo data is never polluted
_TMP_DIR = tempfile.mkdtemp(prefix="trustlens_e2e_")
_TMP_DB = os.path.join(_TMP_DIR, "trustlens_test.db")

import config  # noqa: E402
if os.path.exists(config.DB_PATH):
    shutil.copy2(config.DB_PATH, _TMP_DB)
config.DB_PATH = _TMP_DB

from starlette.testclient import TestClient  # noqa: E402
from backend.app import app  # noqa: E402


def main() -> int:
    try:
        # 0. Verify frontend text fix & JS contracts
        org_js = (ROOT / "frontend" / "org_portal.js").read_text(encoding="utf-8")
        assert "Protected by alignment-free XOR masking.</p>" in org_js, "XOR masking text not updated"
        assert "(359 data modules). Secret keys remain strictly on the server." not in org_js, "Old XOR text still present"
        assert "await render();" in org_js, "org_portal.js setTab must reload fresh data"
        print("[PASS] 0. Frontend text fix & fresh-reload contract verified")

        with TestClient(app) as client:
            # 1. Security headers & health
            rh = client.get("/api/health")
            assert rh.status_code == 200
            assert rh.headers.get("x-content-type-options") == "nosniff"
            assert rh.headers.get("x-frame-options") == "DENY"
            assert "db_path" not in rh.json()
            print("[PASS] 1. Health endpoint & security headers verified")

            # 2. Unverified Organisation CANNOT request/submit a publication for QR
            reg = client.post(
                "/api/auth/register",
                json={
                    "full_name": "E2E Org Rep",
                    "email": "e2e_org@usim.edu.my",
                    "password": "Password123!",
                    "role": "ORGANISATION",
                },
            )
            assert reg.status_code == 201, reg.text
            tok_org = reg.json()["token"]
            hdr_org = {"Authorization": f"Bearer {tok_org}"}

            org_create = client.post(
                "/api/organisations",
                headers=hdr_org,
                json={
                    "name": "Pertubuhan E2E Test Malaysia",
                    "org_type": "NGO",
                    "registration_no": "PPM-E2E-9999",
                    "contact_email": "e2e_org@usim.edu.my",
                    "contact_phone": "012-9998888",
                    "website_url": "https://e2e-test.org.my",
                    "description": "End-to-end test organisation for verification flow.",
                },
            )
            assert org_create.status_code == 201, org_create.text
            org_id = org_create.json()["organisation"]["organisation_id"]
            assert org_create.json()["organisation"]["verification_status"] == "PENDING_REVIEW"

            # Upload supporting doc
            up = client.post(
                f"/api/organisations/{org_id}/documents",
                headers=hdr_org,
                data={"doc_type": "ROS_CERTIFICATE"},
                files={"file": ("ros_cert.txt", io.BytesIO(b"ROS Registration Certificate E2E"), "text/plain")},
            )
            assert up.status_code == 201, up.text
            doc_id = up.json()["document"]["document_id"]

            # Attempt to submit publication while PENDING_REVIEW -> MUST BE REJECTED (400)
            blocked_pub = client.post(
                "/api/publications",
                headers=hdr_org,
                json={
                    "organisation_id": org_id,
                    "type": "EVENT",
                    "title": "Blocked Unverified Event",
                    "description": "Should fail because org is still PENDING_REVIEW.",
                    "submitted_url": "https://e2e-test.org.my/event",
                },
            )
            assert blocked_pub.status_code == 400, f"Expected 400, got {blocked_pub.status_code}: {blocked_pub.text}"
            print("[PASS] 2. Unverified organisation blocked from submitting publication / requesting QR (400)")

            # 3. Admin approves Organisation -> Org status aligns immediately to VERIFIED
            tok_admin = client.post("/api/auth/demo-login", json={"email": "admin@trustlens.my"}).json()["token"]
            hdr_admin = {"Authorization": f"Bearer {tok_admin}"}

            dl_doc = client.get(f"/api/organisations/{org_id}/documents/{doc_id}/download", headers=hdr_admin)
            assert dl_doc.status_code == 200

            rev_org = client.post(
                f"/api/admin/organisations/{org_id}/review",
                headers=hdr_admin,
                json={"verification_status": "VERIFIED", "review_notes": "ROS certificate verified in E2E test."},
            )
            assert rev_org.status_code == 200, rev_org.text

            my_orgs = client.get("/api/organisations/my", headers=hdr_org).json()["organisations"]
            assert my_orgs[0]["verification_status"] == "VERIFIED", my_orgs
            print("[PASS] 3. Admin org approval immediately aligns organisation status to VERIFIED")

            # 4. Verified Org submits Donation Campaign -> Admin approves -> Status aligns to ACTIVE + QR generated
            pub_res = client.post(
                "/api/publications",
                headers=hdr_org,
                json={
                    "organisation_id": org_id,
                    "type": "DONATION_CAMPAIGN",
                    "title": "E2E Verified Charity Campaign",
                    "description": "End-to-end verified donation campaign for status alignment check.",
                    "submitted_url": "https://e2e-test.org.my/donate",
                    "beneficiary_info": "Pelajar Asnaf",
                    "fundraising_target": 15000,
                    "payment_destination": {
                        "provider": "Maybank Islamic",
                        "account_holder_name": "Pertubuhan E2E Test Malaysia",
                        "account_reference": "562211223344",
                        "evidence_notes": "Official bank statement attached",
                    },
                },
            )
            assert pub_res.status_code == 201, pub_res.text
            pub_id = pub_res.json()["publication"]["publication_id"]
            assert pub_res.json()["publication"]["status"] == "PENDING_REVIEW"

            rev_pub = client.post(
                f"/api/admin/publications/{pub_id}/review",
                headers=hdr_admin,
                json={
                    "decision": "APPROVED",
                    "reason": "URL and payment destination verified.",
                    "approved_url": "https://e2e-test.org.my/donate",
                    "payment_matched": True,
                },
            )
            assert rev_pub.status_code == 200, rev_pub.text
            approved_pub = rev_pub.json()["publication"]
            assert approved_pub["status"] == "ACTIVE", f"Expected ACTIVE, got {approved_pub['status']}"
            assert approved_pub["qr"] is not None and approved_pub["qr"]["status"] == "ACTIVE"
            ref_id = approved_pub["qr"]["reference_id"]
            qr_id = approved_pub["qr"]["qr_id"]

            # Re-fetch from Organisation portal -> MUST be ACTIVE (not PENDING_REVIEW!) with QR & Poster
            my_pubs = client.get("/api/publications/my", headers=hdr_org).json()["publications"]
            matched = [p for p in my_pubs if p["publication_id"] == pub_id][0]
            assert matched["status"] == "ACTIVE", f"Org portal status mismatch: {matched['status']}"
            assert matched["qr"]["reference_id"] == ref_id
            assert matched["qr"]["status"] == "ACTIVE"
            assert client.get(matched["qr"]["image_url"]).status_code == 200
            assert client.get(matched["qr"]["poster_url"]).status_code == 200
            print(f"[PASS] 4. Admin approval & QR issuance ({ref_id}) aligns Org portal status to ACTIVE + poster 200")

            # 5. Admin revokes QR -> Org portal immediately sees REVOKED
            rvk = client.post(
                f"/api/admin/qrs/{qr_id}/status",
                headers=hdr_admin,
                json={"status": "REVOKED", "reason": "E2E revocation test"},
            )
            assert rvk.status_code == 200, rvk.text
            my_pubs_after = client.get("/api/publications/my", headers=hdr_org).json()["publications"]
            matched_after = [p for p in my_pubs_after if p["publication_id"] == pub_id][0]
            assert matched_after["qr"]["status"] == "REVOKED"
            print("[PASS] 5. Admin QR revocation aligns Org portal QR status to REVOKED")

            # 6. Route A sample scans (45 deg GRANT, 0 deg WRONG_ANGLE, Revoked QR_REVOKED)
            s_ok = client.post("/api/scan/test-sample", json={"sample_file": "Secure_01_45.jpg"}).json()
            assert s_ok["result_state"] == "ACCESS_GRANTED" and s_ok["approved_url"]
            s_ang = client.post("/api/scan/test-sample", json={"sample_file": "Secure_01_00.jpg"}).json()
            assert s_ang["result_state"] == "WRONG_ANGLE" and s_ang["approved_url"] is None
            s_rev = client.post("/api/scan/test-sample", json={"sample_file": "Secure_02_45.jpg"}).json()
            assert s_rev["result_state"] == "QR_REVOKED" and s_rev["approved_url"] is None
            print("[PASS] 6. Route A Secure QR 3-layer enforcement (GRANT / WRONG_ANGLE / QR_REVOKED)")

            # 7. Route B General Verify & Donation Integrity
            gv_susp = client.post("/api/verify/general", json={"submitted_type": "URL", "value": "http://maybank2u-bantuan-claim.xyz/login"}).json()
            assert gv_susp["result_status"] == "SUSPICIOUS_INDICATORS"
            gv_unv = client.post("/api/verify/general", json={"submitted_type": "URL", "value": "https://example.org"}).json()
            assert gv_unv["result_status"] == "UNVERIFIED"
            don_ok = client.post("/api/verify/donation-check", json={"campaign_query": "TL000101", "account_reference": "562263541889"}).json()
            assert don_ok["payment_matched"] is True and don_ok["result_status"] == "VERIFIED_RECORD"
            don_bad = client.post("/api/verify/donation-check", json={"campaign_query": "TL000101", "account_reference": "164019882341"}).json()
            assert don_bad["payment_matched"] is False and don_bad["result_status"] == "SUSPICIOUS_INDICATORS"
            print("[PASS] 7. Route B General Verify & Donation Integrity Matching verified")

            # 8. RBAC & Self-Registration Protection
            bad_admin = client.post(
                "/api/auth/register",
                json={"full_name": "Evil", "email": "evil_admin@test.my", "password": "Password123!", "role": "ADMIN"},
            )
            assert bad_admin.status_code == 403
            assert client.get("/api/admin/organisations", headers=hdr_org).status_code == 403
            assert client.get("/api/organisations/1", headers=hdr_org).status_code == 403
            print("[PASS] 8. RBAC, IDOR, and Admin self-registration protection verified")

        print("\nALL E2E WORKFLOWS, UI CONTRACTS & SECURITY CHECKS PASSED!")
        return 0
    finally:
        shutil.rmtree(_TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
