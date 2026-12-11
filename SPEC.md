# TRUSTLENS — Engineering & Product Specification (`SPEC.md`)

> Prepared following **`addyosmani/agent-skills`** (`spec-driven-development`) and **`garrytan/gstack`** (`Think → Plan → Build → Review → Test → Ship`).

## 1. Product Goal
Deliver **TRUSTLENS ("Verify Before You Trust")**, a standalone Public Trust & Secure QR Verification Platform located at `C:\Users\nabil\trustlens` (isolated from `C:\Users\nabil\qr-alignment-free-system`), combining:
1. **Route A — Angle-Locked Secure QR Authentication ($45^\circ \pm 5^\circ$):** YOLOv10n detection $\to$ finder-pattern + Canny/Huber corner extraction $\to$ $400\times 400$ perspective rectification $\to$ server-side 256-bit HMAC-SHA256 / legacy 359-module XOR unmasking with ownership binding $\to$ calibrated angle check $\to$ backend QR/publication/organisation lifecycle check.
2. **Route B — Transparent General Public Verification:** Evidence-based inspection of ordinary QR codes, URLs, organisations, bank accounts/phones, and donation campaigns using honest labels (`VERIFIED_RECORD`, `PARTIALLY_VERIFIED`, `UNVERIFIED`, `SUSPICIOUS_INDICATORS`, `NO_MATCH_FOUND`) and official Malaysian portals (PDRM Semak Mule, ROS eROSES, SSM e-Info, JKM).
3. **Governance & Community Pillars:** Role-Based Access Control (`PUBLIC`, `ORGANISATION`, `ADMIN`), immutable audit logs, public reporting & moderation, and interactive Pre-/Post-Test Quishing Awareness Lab.

## 2. Core User Flows & UX Requirements
- **Dual-Rail Workspace Shell (References #1, #2, #3):**
  - Slim `#000000` top announcement strip + far-left `#000000` `64px` icon rail + secondary `#F6F7F9`/`#FFFFFF` navigation sidebar (`248px`) + pure `#FFFFFF` main workspace with breadcrumb navigation.
  - Bottom sidebar card hosts the `45° ± 5°` live engine badge + 1-Click Demo Role Switcher, keeping the main workspace clutter-free.
- **Public Home Hub (CamScanner-Inspired):**
  - Centered `#EAECF0` rounded Hero Dropzone supporting **drag-and-drop**, **`Ctrl+V` clipboard image paste**, and click upload directly into `/api/scan/verify`.
  - Three elevated `#FFFFFF` action buttons: **Smart Scan (45°)**, **Upload QR Image**, and **Check URL / Account**.
  - 8-tile horizontal Quick-Tools Icon Dock (including 1-click Demo 45° Grant & Demo Revoked tests).
  - Live `Recent` activity section with List/Grid view toggle.
- **CamScanner Live Camera Guidance:**
  - Real-time Grey/Red/Yellow/Green polygon overlay (`POST /api/scan/guide` — zero secret keys used) + $0^\circ\text{–}90^\circ$ angle gauge + Auto-Snap / Manual Snap.

## 3. Non-Goals & Strict Boundaries
- Never modify any file in `C:\Users\nabil\qr-alignment-free-system`.
- Never expose `secret_material_protected` or raw bank account numbers in public API responses or client JS.
- Never display universal `SAFE` or `SCAM` verdicts on general checks.
- Do not process, hold, or transfer donation funds.

## 4. Verification Gates (Definition of Done)
1. `node --check` passes on all 5 frontend JS scripts (`app.js`, `public_app.js`, `community.js`, `org_portal.js`, `admin_portal.js`).
2. Automated backend & security regression tests pass (`test_phase1.py`, `test_phase3.py`, `test_phase5.py`).
3. Live server HTTP probe verifies `GET /`, `GET /api/health` (`phase: 5`), and all static assets return `200`.
4. WCAG 4.5:1 text contrast enforced (`#000000` on `#FE7F2D` buttons; `#C8560F` for small orange text on white), native `<dialog>` accessibility maintained, and mobile responsive breakpoint (`<= 900px`) verified.
