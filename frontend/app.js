(() => {
  const TOKEN_KEY = "trustlens_token";

  const state = {
    token: localStorage.getItem(TOKEN_KEY) || "",
    user: null,
    organisations: [],
    activeOrgTab: "dashboard",
    activeAdminTab: "dashboard",
  };

  let toastTimer = null;

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function showToast(message, isError = false) {
    const el = document.getElementById("toast");
    el.textContent = message;
    el.classList.toggle("error", isError);
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 4200);
  }

  function setToken(token) {
    state.token = token || "";
    if (state.token) {
      localStorage.setItem(TOKEN_KEY, state.token);
      document.cookie = `trustlens_token=${encodeURIComponent(state.token)}; path=/; SameSite=Lax`;
    } else {
      localStorage.removeItem(TOKEN_KEY);
      document.cookie = "trustlens_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
    }
  }

  async function apiFetch(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) {
      headers.set("Authorization", `Bearer ${state.token}`);
    }
    const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
    if (!isFormData && options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const resp = await fetch(path, { ...options, headers });
    const contentType = resp.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await resp.json()
      : await resp.text();
    if (!resp.ok) {
      const detail = typeof payload === "object" && payload?.detail ? payload.detail : `Request failed (${resp.status})`;
      throw new Error(detail);
    }
    return payload;
  }

  async function downloadAuthFile(url, filename) {
    try {
      const headers = state.token ? { Authorization: `Bearer ${state.token}` } : {};
      const resp = await fetch(url, { headers });
      if (!resp.ok) throw new Error(`Download failed (${resp.status})`);
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = filename || "download";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function badge(status) {
    const s = String(status || "").toUpperCase();
    let cls = "badge-slate";
    if (["VERIFIED", "ACTIVE", "APPROVED", "ACCESS_GRANTED", "MATCHED", "REVIEWED", "VERIFIED_RECORD"].includes(s)) {
      cls = "badge-green";
    } else if (["PENDING_REVIEW", "PENDING", "NEEDS_CORRECTION", "PENDING_ISSUANCE", "UNDER_REVIEW", "PARTIALLY_VERIFIED", "ALMOST_THERE", "UNVERIFIED", "NO_MATCH_FOUND"].includes(s)) {
      cls = "badge-amber";
    } else if (["REVOKED", "SUSPENDED", "REJECTED", "EXPIRED", "FLAGGED", "MISMATCHED", "WRONG_ANGLE", "QR_REVOKED", "KEY_AUTHENTICATION_FAILED", "SUSPICIOUS_INDICATORS"].includes(s)) {
      cls = "badge-red";
    } else if (["EVENT", "ANNOUNCEMENT", "DONATION_CAMPAIGN", "ORGANISATION", "ADMIN"].includes(s)) {
      cls = "badge-blue";
    }
    return `<span class="badge ${cls}">${esc(s)}</span>`;
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString();
    } catch {
      return iso;
    }
  }

  // Native <dialog> helpers following modern-web-guidance
  function openModal(dialog) {
    if (!dialog.open) dialog.showModal();
  }

  function closeModal(dialog, returnValue = "") {
    if (dialog.open) dialog.close(returnValue);
  }

  function setupDialogs() {
    for (const dlg of document.querySelectorAll("dialog")) {
      dlg.addEventListener("close", () => {
        dlg.returnValue = "";
      });
    }
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e, dlg) => {
        const r = dlg.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
        let pressedOutside = false;
        dlg.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dlg); });
        dlg.addEventListener("pointerup", (e) => {
          if (pressedOutside && outside(e, dlg)) dlg.close();
        });
      }
    }
  }

  // :user-invalid ARIA sync & fallback
  function setupFormValidation(root = document) {
    const dirtyState = new WeakMap();
    const supportsUserInvalid = CSS.supports("selector(:user-invalid)");

    const linkError = (el, shown) => {
      const errorId = el.dataset?.error;
      if (!errorId) return;
      const ids = (el.getAttribute("aria-describedby") || "").split(/\s+/).filter((id) => id && id !== errorId);
      if (shown) ids.push(errorId);
      if (ids.length) el.setAttribute("aria-describedby", ids.join(" "));
      else el.removeAttribute("aria-describedby");
    };

    const syncEl = (el) => {
      if (!el.matches?.("input, select, textarea")) return;
      const invalid = supportsUserInvalid ? el.matches(":user-invalid") : el.classList.contains("user-invalid-fallback");
      el.setAttribute("aria-invalid", invalid ? "true" : "false");
      linkError(el, invalid);
    };

    root.querySelectorAll("input, select, textarea").forEach((el) => {
      if (!el.hasAttribute("aria-invalid")) el.setAttribute("aria-invalid", "false");
    });

    root.addEventListener("blur", (e) => {
      const el = e.target;
      if (!el.checkValidity) return;
      if (!supportsUserInvalid) {
        const st = dirtyState.get(el) || { hasInteracted: false, hasBlurred: false };
        st.hasBlurred = true;
        dirtyState.set(el, st);
        if (st.hasInteracted) {
          el.classList.toggle("user-invalid-fallback", !el.validity.valid);
        }
      }
      syncEl(el);
    }, true);

    root.addEventListener("input", (e) => {
      const el = e.target;
      if (!el.checkValidity) return;
      if (!supportsUserInvalid) {
        const st = dirtyState.get(el) || { hasInteracted: false, hasBlurred: false };
        st.hasInteracted = true;
        dirtyState.set(el, st);
        if (st.hasBlurred) {
          el.classList.toggle("user-invalid-fallback", !el.validity.valid);
        }
      }
      if (el.hasAttribute("aria-invalid")) syncEl(el);
    });

    root.addEventListener("invalid", (e) => {
      const el = e.target;
      if (!supportsUserInvalid) {
        dirtyState.set(el, { hasInteracted: true, hasBlurred: true });
        el.classList.toggle("user-invalid-fallback", !el.validity.valid);
      }
      syncEl(el);
    }, true);

    root.addEventListener("reset", (e) => {
      setTimeout(() => {
        for (const el of e.target.elements || []) {
          dirtyState.delete(el);
          el.classList.remove("user-invalid-fallback");
          if (el.matches?.("input, select, textarea")) {
            el.setAttribute("aria-invalid", "false");
            linkError(el, false);
          }
        }
      });
    }, true);
  }

  function openPosterModal(referenceId, title = "") {
    const dlg = document.getElementById("poster-dialog");
    document.getElementById("poster-meta").textContent = `${referenceId}${title ? " — " + title : ""} · Scan at 45° ± 5°`;
    document.getElementById("poster-preview-img").src = `/api/qrs/${encodeURIComponent(referenceId)}/poster?t=${Date.now()}`;
    const dlQr = document.getElementById("poster-dl-qr");
    const dlCard = document.getElementById("poster-dl-card");
    dlQr.href = `/api/qrs/${encodeURIComponent(referenceId)}/image`;
    dlQr.download = `${referenceId}_qr.png`;
    dlCard.href = `/api/qrs/${encodeURIComponent(referenceId)}/poster`;
    dlCard.download = `${referenceId}_poster.png`;
    openModal(dlg);
  }

  let currentReviewHandler = null;

  function openReviewModal({
    title,
    summary,
    options,
    defaultDecision,
    showUrl = false,
    defaultUrl = "",
    showPaymentMatch = false,
    onSubmit,
  }) {
    const dlg = document.getElementById("review-dialog");
    const form = document.getElementById("review-form");
    form.reset();
    document.getElementById("review-dialog-title").textContent = title || "Verification Decision";
    document.getElementById("review-summary").textContent = summary || "";

    const select = document.getElementById("review-decision");
    select.innerHTML = options.map((opt) => `<option value="${esc(opt)}">${esc(opt)}</option>`).join("");
    if (defaultDecision) select.value = defaultDecision;

    const urlWrap = document.getElementById("review-url-wrap");
    const urlInput = document.getElementById("review-approved-url");
    urlWrap.classList.toggle("hidden", !showUrl);
    urlInput.required = showUrl;
    urlInput.value = defaultUrl || "";

    const payWrap = document.getElementById("review-payment-wrap");
    payWrap.classList.toggle("hidden", !showPaymentMatch);
    document.getElementById("review-payment-matched").checked = true;

    currentReviewHandler = onSubmit;
    openModal(dlg);
  }

  function setBreadcrumb(section, page) {
    const el = document.getElementById("breadcrumb-trail");
    if (el) el.innerHTML = `${esc(section)} / <strong>${esc(page)}</strong> · 45° ± 5° Angle-Locked Secure QR`;
  }

  function _setGreeting(user) {
    const g = document.getElementById("greeting-heading");
    if (!g) return;
    if (!user) {
      g.textContent = "Hey, Guest! Verify Before You Trust";
    } else {
      const first = (user.full_name || "User").split(/\s+/)[0];
      g.textContent = `Hey, ${first}! Glad to have you back`;
    }
  }

  function _initials(name) {
    const parts = (name || "Guest").trim().split(/\s+/);
    return ((parts[0]?.[0] || "G") + (parts[1]?.[0] || parts[0]?.[1] || "U")).toUpperCase();
  }

  const ROLE_RAIL_MENUS = {
    PUBLIC: [
      { tab: "home", label: "Home", title: "Home Dashboard", svg: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>' },
      { tab: "scan", label: "Scan", title: "Smart Scan (45°)", svg: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><rect x="8" y="8" width="8" height="8" rx="1"/>' },
      { tab: "verify", label: "Verify", title: "General Verify", svg: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>' },
      { tab: "donations", label: "Donate", title: "Donation Integrity Check", svg: '<path d="M12 21s-7-4.35-9-9a5.5 5.5 0 0 1 9-6 5.5 5.5 0 0 1 9 6c-2 4.65-9 9-9 9z"/>' },
      { tab: "report", label: "Report", title: "Report Suspicious QR / Scam", svg: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>' },
      { tab: "awareness", label: "Learn", title: "Awareness Lab", svg: '<path d="M12 3 2 8l10 5 10-5-10-5z"/><path d="M6 10.5V16c0 1.7 2.7 3 6 3s6-1.3 6-3v-5.5"/>' },
      { tab: "history", label: "History", title: "Recent Activity", svg: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>' },
    ],
    ORGANISATION: [
      { tab: "dashboard", label: "Home", title: "Organisation Dashboard", svg: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>' },
      { tab: "profile", label: "Profile", title: "Profile & Supporting Docs", svg: '<path d="M3 21h18"/><path d="M5 21V7l7-4 7 4v14"/><path d="M9 9h1M14 9h1M9 13h1M14 13h1"/>' },
      { tab: "create-pub", label: "Create", title: "Create Publication", svg: '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>' },
      { tab: "my-pubs", label: "Pubs", title: "My Publications", svg: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>' },
      { tab: "qrs", label: "QRs", title: "Secure QRs & Posters", svg: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM19 14v7M14 21h7"/>' },
      { tab: "analytics", label: "Stats", title: "Scan Analytics", svg: '<path d="M3 3v18h18"/><path d="M7 15v-4M12 15V8M17 15v-7"/>' },
    ],
    ADMIN: [
      { tab: "dashboard", label: "Home", title: "Overview & Analytics", svg: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>' },
      { tab: "orgs", label: "Orgs", title: "Organisation Queue", svg: '<path d="M3 21h18"/><path d="M5 21V7l7-4 7 4v14"/><path d="M9 12l2 2 4-4"/>' },
      { tab: "pubs", label: "Pubs", title: "Publication Queue", svg: '<path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="M9 13l2 2 4-4"/>' },
      { tab: "qrs", label: "QRs", title: "Secure QR Registry", svg: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM19 14v7M14 21h7"/>' },
      { tab: "reports", label: "Reports", title: "Public Reports", svg: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>' },
      { tab: "users", label: "Users", title: "User Management", svg: '<circle cx="9" cy="8" r="4"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 11a3 3 0 1 0 0-6M21 20c0-2.5-1.6-4.6-3.8-5.5"/>' },
      { tab: "audit", label: "Audit", title: "Immutable Audit Logs", svg: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M9 12l2 2 4-4"/>' },
    ],
  };

  function setActiveRailItem(tab) {
    document.querySelectorAll("#rail-primary [data-rail-tab]").forEach((b) => {
      const isActive = b.dataset.railTab === tab;
      b.classList.toggle("active", isActive);
      if (isActive) {
        b.setAttribute("aria-current", "page");
        try {
          b.scrollIntoView?.({ block: "nearest", inline: "center", behavior: "smooth" });
        } catch {
          // ignore scrollIntoView unsupported options
        }
      } else {
        b.removeAttribute("aria-current");
      }
    });
  }

  function setMobileDrawer(open) {
    const rail = document.getElementById("icon-rail");
    const backdrop = document.getElementById("mobile-drawer-backdrop");
    const menuBtn = document.getElementById("mobile-menu-btn");
    rail?.classList.toggle("drawer-open", open);
    backdrop?.classList.toggle("open", open);
    menuBtn?.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function renderRoleRail(role, activeTab) {
    const rail = document.getElementById("rail-primary");
    if (!rail) return;
    const items = ROLE_RAIL_MENUS[role] || ROLE_RAIL_MENUS.PUBLIC;
    rail.innerHTML = items.map((item) => `
      <button type="button" class="circle-btn${item.tab === activeTab ? " active" : ""}"
              data-rail-tab="${esc(item.tab)}" data-rail-role="${esc(role)}"
              title="${esc(item.title)}" aria-label="${esc(item.title)}"
              ${item.tab === activeTab ? 'aria-current="page"' : ""}>
        <span class="rail-orb"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">${item.svg}</svg></span>
        <span class="rail-label">${esc(item.label)}</span>
      </button>
    `).join("");

    rail.querySelectorAll("[data-rail-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setMobileDrawer(false);
        const targetTab = btn.dataset.railTab;
        const targetRole = btn.dataset.railRole;
        if (targetRole === "ADMIN") {
          window.TLAdmin?.setTab(targetTab);
        } else if (targetRole === "ORGANISATION") {
          window.TLOrg?.setTab(targetTab);
        } else {
          window.TLPublic?.setTab(targetTab);
        }
      });
    });
  }

  function renderWorkspaceShell() {
    const pubWs = document.getElementById("public-workspace");
    const orgWs = document.getElementById("org-workspace");
    const adminWs = document.getElementById("admin-workspace");
    const nameLabel = document.getElementById("user-name-label");
    const roleChip = document.getElementById("user-role-chip");
    const railAvatar = document.getElementById("rail-user-btn");
    const openAuthBtn = document.getElementById("open-auth-btn");
    const logoutBtn = document.getElementById("logout-btn");
    const switcher = document.getElementById("demo-role-select");

    pubWs.classList.add("hidden");
    orgWs.classList.add("hidden");
    adminWs.classList.add("hidden");
    window.TLOrg?.resetCache?.();

    if (!state.user) {
      nameLabel.textContent = "Guest User";
      roleChip.textContent = "PUBLIC";
      if (railAvatar) railAvatar.textContent = "GU";
      _setGreeting(null);
      openAuthBtn.classList.remove("hidden");
      logoutBtn.classList.add("hidden");
      switcher.value = "";
      renderRoleRail("PUBLIC", "home");
      pubWs.classList.remove("hidden");
      setBreadcrumb("TRUSTLENS", "Home");
      if (window.TLPublic?.setTab) window.TLPublic.setTab("home");
      return;
    }

    nameLabel.textContent = state.user.full_name;
    roleChip.textContent = state.user.role;
    if (railAvatar) railAvatar.textContent = _initials(state.user.full_name);
    _setGreeting(state.user);
    openAuthBtn.classList.add("hidden");
    logoutBtn.classList.remove("hidden");

    const optExists = [...switcher.options].some((o) => o.value === state.user.email);
    switcher.value = optExists ? state.user.email : "";

    if (state.user.role === "ORGANISATION") {
      window.TLPublic?.stopCamera();
      renderRoleRail("ORGANISATION", "dashboard");
      orgWs.classList.remove("hidden");
      setBreadcrumb("Organisation Portal", "Dashboard");
      if (window.TLOrg?.setTab) window.TLOrg.setTab("dashboard");
    } else if (state.user.role === "ADMIN") {
      window.TLPublic?.stopCamera();
      renderRoleRail("ADMIN", "dashboard");
      adminWs.classList.remove("hidden");
      setBreadcrumb("System Admin", "Overview & Analytics");
      if (window.TLAdmin?.setTab) window.TLAdmin.setTab("dashboard");
    } else {
      renderRoleRail("PUBLIC", "home");
      pubWs.classList.remove("hidden");
      setBreadcrumb("TRUSTLENS", "Home");
      if (window.TLPublic?.setTab) window.TLPublic.setTab("home");
    }
  }

  async function syncDemoModeVisibility() {
    try {
      const h = await apiFetch("/api/health");
      const switcher = document.getElementById("demo-role-select");
      if (switcher && h && h.demo_mode === false) {
        switcher.classList.add("hidden");
      }
    } catch {
      // ignore health probe error
    }
  }

  async function refreshSession() {
    if (!state.token) {
      state.user = null;
      state.organisations = [];
      renderWorkspaceShell();
      return;
    }
    try {
      const data = await apiFetch("/api/auth/me");
      state.user = data.user;
      state.organisations = data.organisations || [];
    } catch {
      setToken("");
      state.user = null;
      state.organisations = [];
    }
    renderWorkspaceShell();
  }

  function wireGlobalEvents() {
    const authDlg = document.getElementById("auth-dialog");
    const posterDlg = document.getElementById("poster-dialog");
    const reviewDlg = document.getElementById("review-dialog");
    const demoDlg = document.getElementById("demo-guide-dialog");

    document.getElementById("open-auth-btn").addEventListener("click", () => openModal(authDlg));
    document.getElementById("rail-user-btn")?.addEventListener("click", () => openModal(authDlg));
    document.getElementById("auth-close-btn").addEventListener("click", () => closeModal(authDlg));
    document.getElementById("poster-close-btn").addEventListener("click", () => closeModal(posterDlg));
    document.getElementById("review-cancel-btn").addEventListener("click", () => closeModal(reviewDlg));
    document.getElementById("review-cancel-footer").addEventListener("click", () => closeModal(reviewDlg));
    document.getElementById("open-demo-guide-fab")?.addEventListener("click", () => {
      setMobileDrawer(false);
      openModal(demoDlg);
    });
    document.getElementById("demo-guide-close")?.addEventListener("click", () => closeModal(demoDlg));
    document.getElementById("mobile-menu-btn")?.addEventListener("click", () => setMobileDrawer(true));
    document.getElementById("mobile-rail-close")?.addEventListener("click", () => setMobileDrawer(false));
    document.getElementById("mobile-drawer-backdrop")?.addEventListener("click", () => setMobileDrawer(false));

    document.getElementById("logout-btn").addEventListener("click", () => {
      setToken("");
      state.user = null;
      state.organisations = [];
      showToast("Signed out.");
      renderWorkspaceShell();
    });

    // Auth modal tabs
    for (const btn of document.querySelectorAll("[data-auth-mode]")) {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-auth-mode]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const mode = btn.dataset.authMode;
        document.getElementById("login-form").classList.toggle("hidden", mode !== "login");
        document.getElementById("register-form").classList.toggle("hidden", mode !== "register");
      });
    }

    // Login form
    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!e.target.reportValidity()) return;
      try {
        const data = await apiFetch("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            email: document.getElementById("login-email").value.trim(),
            password: document.getElementById("login-password").value,
          }),
        });
        setToken(data.token);
        state.user = data.user;
        state.organisations = data.organisations || [];
        closeModal(authDlg);
        showToast(`Welcome, ${data.user.full_name}`);
        renderWorkspaceShell();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Register form
    document.getElementById("register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!e.target.reportValidity()) return;
      try {
        const data = await apiFetch("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            full_name: document.getElementById("reg-name").value.trim(),
            email: document.getElementById("reg-email").value.trim(),
            password: document.getElementById("reg-password").value,
            role: document.getElementById("reg-role").value,
          }),
        });
        setToken(data.token);
        state.user = data.user;
        state.organisations = data.organisations || [];
        closeModal(authDlg);
        showToast(`Account created (${data.user.role}).`);
        renderWorkspaceShell();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // 1-Click Demo Role Switcher
    document.getElementById("demo-role-select").addEventListener("change", async (e) => {
      const email = e.target.value;
      if (!email) {
        setToken("");
        state.user = null;
        state.organisations = [];
        renderWorkspaceShell();
        showToast("Switched to Public / Guest view.");
        return;
      }
      try {
        const data = await apiFetch("/api/auth/demo-login", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        setToken(data.token);
        state.user = data.user;
        state.organisations = data.organisations || [];
        showToast(`Switched to ${data.user.full_name} (${data.user.role})`);
        renderWorkspaceShell();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Review form submit
    document.getElementById("review-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!e.target.reportValidity()) return;
      if (!currentReviewHandler) return;
      const decision = document.getElementById("review-decision").value;
      const reason = document.getElementById("review-reason").value.trim();
      const approvedUrl = document.getElementById("review-approved-url").value.trim();
      const paymentMatched = document.getElementById("review-payment-matched").checked;
      try {
        await currentReviewHandler({ decision, reason, approvedUrl, paymentMatched });
        closeModal(reviewDlg);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  window.TL = {
    state,
    esc,
    showToast,
    apiFetch,
    downloadAuthFile,
    badge,
    fmtDate,
    openModal,
    closeModal,
    openPosterModal,
    openReviewModal,
    setBreadcrumb,
    setActiveRailItem,
    refreshSession,
    renderWorkspaceShell,
  };

  document.addEventListener("DOMContentLoaded", () => {
    setupDialogs();
    setupFormValidation(document);
    wireGlobalEvents();
    syncDemoModeVisibility();
    refreshSession();
  });
})();
