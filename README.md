# TRUSTLENS — Public Trust & Secure QR Verification Platform

> **Tagline:** *Verify Before You Trust*  
> **Standalone Prototype Location:** `C:\Users\nabil\trustlens` (fully separated from `C:\Users\nabil\qr-alignment-free-system`)  
> **Tech Stack:** Python 3.11 + Starlette/Uvicorn + SQLite (`trustlens.db`) + YOLOv10n GPU + Canny/Huber Corners + 256-bit SHA-256 XOR Masking + Responsive Web App / CamScanner Guided UI

---

## Quick Launch

Double-click **`run_trustlens.bat`** or run from `C:\Users\nabil\trustlens`:

```powershell
.\venv\Scripts\python.exe -m uvicorn backend.app:app --host 0.0.0.0 --port 8000
```

Then open **`http://localhost:8000`** in your browser.

---

## Demo Accounts (1-Click Demo Switcher in Top Bar)

| Role | Email | Password | Purpose |
|---|---|---|---|
| **Public / Guest** | `public@trustlens.my` | `Public@123` | Scan Secure QRs, General Verify, Donation Check, Report Scam, Awareness Lab |
| **Organisation (Verified)** | `cyberclub@usim.edu.my` | `Org@123` | Submit campus events (`SN-000001` active symposium + 1 pending workshop) |
| **Organisation (NGO, Verified)** | `amanah@peduliummah.org.my` | `Org@123` | Manage donation campaigns (`TL000101` active + `SN-000002` revoked) |
| **Organisation (Pending)** | `events@beliaharapan.my` | `Org@123` | Pending verification queue demo |
| **System Admin / Verifier** | `admin@trustlens.my` | `Admin@123` | Approve orgs & publications, issue/revoke QRs, moderate reports, view audit logs |

---

## Live Presentation Walkthrough (5 Core Scenarios)

1. **Demo 1 — Approved University Event (`SN-000001` / New `TL000xxx`):**
   - Switch to **USIM Cyber Club** → view *My Publications* / submit a new event → switch to **System Admin** → approve in *Publication Queue* (auto-issues a SHA-256 Secure QR & printable poster).
   - Switch to **Public / Guest** → **Scan Secure QR** → use **Live Camera** (CamScanner Red/Yellow/Green angle guide) or click **`Secure_01_45.jpg` (45°)** / **`Sim 45°`**. All 3 layers pass (`ACCESS_GRANTED`) and reveal the approved URL, whereas **`0°`**, **`30°`**, **`70°`**, or **`Baseline_01_00.jpg`** are denied with payload hidden.
2. **Demo 2 — Donation Integrity & Payment Substitution (`TL000101`):**
   - Open **Donation Check** → click **Demo 2A: Genuine Account** (`562263541889`) → `VERIFIED_RECORD`.
   - Click **Demo 2B: Substituted Mule Account** (`164019882341`) → `SUSPICIOUS_INDICATORS` (payment destination mismatch alert).
3. **Demo 3 — Revoked QR (`SN-000002` / Live Revoke):**
   - In **Scan Secure QR**, click **`Secure_02_45.jpg` (45°)** → key and 45° angle pass, **but** Layer 3 backend lifecycle blocks access with `QR_REVOKED`.
   - You can also revoke `TL000101` live from **Admin → Secure QR Registry** and watch `Sim 45°` switch immediately from `ACCESS_GRANTED` to `QR_REVOKED`.
4. **Demo 4 — Ordinary QR & URL General Verification (Route B):**
   - Open **General Verify** → test *Suspicious Quishing URL* (`http://maybank2u-bantuan-claim.xyz/login`) → `SUSPICIOUS_INDICATORS`; test *Unlisted External URL* (`https://example.org`) → `UNVERIFIED` (never misleadingly labelled `SAFE`); test *Flagged Mule Account* (`164019882341`) with direct **PDRM Semak Mule** portal link.
5. **Demo 5 — Public Reporting & Digital Awareness Lab (Modules 9 & 10):**
   - Open **Report Scam** to submit a suspicious poster/link (visible immediately in **Admin → Public Reports** where moderators can download evidence or revoke linked QRs).
   - Open **Awareness Lab** → complete **Pre-Test → Scam Simulations → Post-Test** → view side-by-side score improvement delta.

---

## Running Automated Verification Tests

```powershell
.\venv\Scripts\python.exe .\tests\test_phase1.py
.\venv\Scripts\python.exe .\tests\test_phase2.py
.\venv\Scripts\python.exe .\tests\test_phase3.py
.\venv\Scripts\python.exe .\tests\test_phase4.py
.\venv\Scripts\python.exe .\tests\test_phase5.py
```
