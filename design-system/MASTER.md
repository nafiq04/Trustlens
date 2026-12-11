# TRUSTLENS Design System v2 — Futuristic Frosted Bento (`design-system/MASTER.md`)

> Updated per **`nextlevelbuilder/ui-ux-pro-max-skill`**, the user's uploaded **Futuristic Soft Bento Reference**, and Color Hunt palette `000000-233d4d-fe7f2d-eaecf0`.

## 1. Visual Direction
- **Style:** Futuristic Frosted Bento / Clean Spatial Minimalism.
- **Canvas:** Soft atmospheric gradient (`#F2F5FB` → `#E6ECF6` with subtle `#233D4D` cool & `#FE7F2D` warm ambient radial glows).
- **Surface Cards:** Frosted translucent white (`rgba(255, 255, 255, 0.82)` with `backdrop-filter: blur(18px)`), `22px` border radius, `1px solid rgba(255, 255, 255, 0.9)`, soft diffused shadow.
- **Navigation:** Floating circular `44px` icon rail on the far left (active circle in `#000000` / `#233D4D`, inactive in frosted `#FFFFFF`) + clean top greeting bar + top-right frosted pill capsule (`Role Switcher`, `Notifications/Demo Guide`, `Account`).
- **Typography ("Follow the font"):** `Plus Jakarta Sans` (geometric futuristic sans-serif) with `Inter, "Segoe UI", system-ui` fallback. Regular/medium weights (`500`/`600`) for large KPI numbers and clean greeting headers, tight `-0.025em` tracking.
- **Signature Accents:** Diagonal-striped futuristic progress bars, `45° ± 5°` angle-strip selector, and `#233D4D` → `#FE7F2D` featured gradient action card.

## 2. Color Tokens
- `--ink-black: #000000` (primary headings, active circular icon, dark pill CTAs)
- `--petrol-900: #233D4D` (structural accents, dark gradient anchor, secondary headings)
- `--tangerine-500: #FE7F2D` (futuristic energy accent, angle needle, primary action highlights)
- `--mist-100: #EAECF0` (subtle tracks, dividers, dropzone surface)
- `--white: #FFFFFF` (frosted bento cards & floating circular buttons)
- Semantic verification states: Emerald `#10B981` (Pass / 45° Green), Amber `#D97706` (Warning / Almost), Crimson `#DC2626` (Denied / Revoked / Suspicious).
