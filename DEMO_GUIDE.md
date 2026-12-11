# TRUSTLENS — Live Presentation & Demo Guide

> **Tagline:** *Verify Before You Trust*  
> **App URL:** `http://127.0.0.1:8000` (start via `run_trustlens.bat`)  
> **Production Safety Flag:** `TRUSTLENS_DEMO_MODE=false` disables the 1-Click Role Switcher and `/api/auth/demo-login` (`403`).

---

## 1. Navigation Overview (Role-Separated Left Circular Rail)

Each role has **one** dedicated circular icon rail on the left—no duplicate menus:

| Role | Top-Right Switcher Account | Left Rail Pages |
|---|---|---|
| **Public User** | `Public / Guest View` or `Nurul Huda (Public User)` | `Home`, `Scan`, `Verify`, `Donate`, `Report`, `Learn`, `History` |
| **Organisation** | `USIM Cyber Club (Org)` / `Yayasan Peduli Ummah (NGO)` / `Kelab Belia Harapan (Pending)` | `Home`, `Profile`, `Create`, `Pubs`, `QRs`, `Stats` |
| **System Admin** | `System Admin / Verifier` (`admin@trustlens.my`) | `Home`, `Orgs`, `Pubs`, `QRs`, `Reports`, `Users`, `Audit` |

*(Click **`Guide`** at the bottom of the left rail anytime to open this cheat sheet inside the app.)*

---

## 2. Step-by-Step Live Demo Script (5 Scenarios)

### Demo 1 — Secure QR 45° Angle-Locked Authentication (Route A)
1. Stay in **Public / Guest View** → click **`Scan`** on the left rail.
2. **Valid 45° Scan:** Click **`Demo 45° Grant`** (`Secure_01_45.jpg`) — or hold a printed FYP Secure QR (`SN-000001` or `SN-000003`–`SN-000030`) in front of the live camera using the **Grey → Red → Yellow → Green (`40°–50°`)** guidance overlay.
   - **Result:** `ACCESS_GRANTED` — Layer 1 (YOLOv10n + Canny/Huber + server-side XOR unmask & ownership), Layer 2 (`45° ± 5°`), and Layer 3 (Active QR + Approved Publication + Verified Org) all pass, revealing the approved destination URL.
3. **Wrong Angle Test:** Test `0°` (`Secure_01_00.jpg`), `30°` (`Secure_01_30.jpg`), or `70°` (`Secure_01_70.jpg`).
   - **Result:** `WRONG_ANGLE` — payload and URL remain hidden.
4. **Baseline / Standard QR Test:** Test `Baseline_01_00.jpg`.
   - **Result:** `KEY_AUTHENTICATION_FAILED` (`0%` false accepts).

### Demo 2 — End-to-End Organisation → Admin → Secure QR Issuance
1. In the top-right **Role Switcher**, select **`USIM Cyber Club (Org)`**.
2. Notice the left rail switches strictly to the **6 Organisation pages**.
3. Click **`Create`** → fill in a new Event or Donation Campaign (e.g., destination URL + payment account) → submit (`PENDING_REVIEW`).
4. Switch the Role Switcher to **`System Admin / Verifier`**.
5. Notice the left rail switches strictly to the **7 Admin pages**.
6. Click **`Pubs`** → open the pending submission → verify the URL (and payment destination match if donation) → select **`APPROVED`** + enter an audit reason → confirm.
   - **Result:** Backend automatically generates a new `TL000xxx` Secure QR, registers its 256-bit SHA-256 mask key server-side, and marks it `ACTIVE`.
7. Switch back to **`USIM Cyber Club (Org)`** → click **`QRs`** → preview/download the **QR PNG** or **Printable Poster PNG**.

### Demo 3 — Donation Integrity & Payment Substitution Check
1. Switch to **Public** → click **`Donate`** on the left rail.
2. Select or enter **`TL000101`** (*Tabung Bantuan Makanan Pelajar Asnaf & Bencana 2026*):
   - Enter genuine account **`562263541889`** → returns **`MATCHED`** against the admin-approved record.
   - Enter substituted mule account **`164019882341`** → returns **`MISMATCHED`** warning.

### Demo 4 — Revoked QR Enforcement & General Verify (Route B)
1. **Revoked QR (Layer 3):** In **Public → `Scan`**, click **`Demo Revoked`** (`Secure_02_45.jpg` / `SN-000002`).
   - **Result:** Layer 1 (key) and Layer 2 (`45°`) pass, **but Layer 3 blocks access** with **`QR_REVOKED`** — proving a printed poster can be invalidated remotely.
2. **Ordinary QR / URL Check (Route B):** Click **`Verify`** on the left rail:
   - Check `http://maybank2u-bantuan-claim.xyz/login` → **`SUSPICIOUS_INDICATORS`** (with explanation + Semak Mule / official portal links).
   - Check `https://example.org` → **`UNVERIFIED`** (honest evidence reporting — never a false `SAFE` badge).

### Demo 5 — Public Scam Reporting, Admin Moderation & Awareness Lab
1. In **Public → `Report`**, click **`1-Click Demo Quishing Prefill`** and submit a report.
2. Switch to **`System Admin / Verifier`** → click **`Reports`** → review the report and change status (e.g., `ACTION_TAKEN` or `UNDER_REVIEW`), then click **`Audit`** to show the immutable audit log entry.
3. Switch back to **Public** → click **`Learn`** → complete **Pre-Test → Simulations → Post-Test** to demonstrate measurable awareness score gain.
