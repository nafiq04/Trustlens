(() => {
  const { esc, showToast, apiFetch, downloadAuthFile, badge, fmtDate, openPosterModal, openReviewModal } = window.TL;

  let activeTab = "dashboard";
  let orgFilter = "ALL";
  let pubFilter = "ALL";
  let reportFilter = "ALL";

  const ADMIN_LABELS = {
    dashboard: "Overview & Analytics",
    orgs: "Organisation Queue",
    pubs: "Publication Queue",
    qrs: "Secure QR Registry",
    reports: "Public Reports",
    users: "Users",
    audit: "Audit Logs",
  };

  function setTab(tab) {
    activeTab = tab;
    window.TL.setActiveRailItem?.(tab);
    window.TL.setBreadcrumb("System Admin", ADMIN_LABELS[tab] || tab);
    render();
  }

  async function render() {
    const root = document.getElementById("admin-content");
    root.innerHTML = `<div class="card"><p class="card-subtitle">Loading admin workspace...</p></div>`;
    try {
      if (activeTab === "dashboard") await renderDashboard(root);
      else if (activeTab === "orgs") await renderOrgQueue(root);
      else if (activeTab === "pubs") await renderPubQueue(root);
      else if (activeTab === "qrs") await renderQrRegistry(root);
      else if (activeTab === "reports") await renderReportsQueue(root);
      else if (activeTab === "users") await renderUsers(root);
      else if (activeTab === "audit") await renderAuditLogs(root);
    } catch (err) {
      root.innerHTML = `<div class="card"><p class="card-subtitle">Error: ${esc(err.message)}</p></div>`;
    }
  }

  async function renderDashboard(root) {
    const data = await apiFetch("/api/admin/analytics");
    const s = data.summary || {};
    const breakdown = data.outcome_breakdown || [];
    const recent = data.recent_scans || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">System Admin &amp; Verifier Overview</h1>
            <p class="card-subtitle">Platform governance, verification queues, Secure QR lifecycle, and live scan telemetry.</p>
          </div>
          <div class="action-row">
            <button type="button" class="btn btn-amber btn-sm" data-goto="orgs">Org Queue (${s.pending_orgs ?? 0})</button>
            <button type="button" class="btn btn-primary btn-sm" data-goto="pubs">Publication Queue (${s.pending_publications ?? 0})</button>
          </div>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Pending Orgs</div>
          <div class="kpi-value">${s.pending_orgs ?? 0}</div>
          <div class="kpi-note">${s.verified_orgs ?? 0} verified total</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Pending Publications</div>
          <div class="kpi-value">${s.pending_publications ?? 0}</div>
          <div class="kpi-note">${s.active_publications ?? 0} active · ${s.donation_campaigns ?? 0} donation</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Active Secure QRs</div>
          <div class="kpi-value">${s.active_qrs ?? 0}</div>
          <div class="kpi-note">${s.revoked_or_suspended_qrs ?? 0} revoked / suspended</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Total Scans</div>
          <div class="kpi-value">${s.total_scans ?? 0}</div>
          <div class="kpi-note">${s.granted_scans ?? 0} granted · Avg ${s.avg_latency_ms ?? 0} ms</div>
        </div>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom:0.75rem;">Scan Outcome Breakdown</h2>
        ${breakdown.length === 0 ? `<p class="card-subtitle">No scans recorded yet.</p>` : `
          <div class="action-row">
            ${breakdown.map((b) => `<div>${badge(b.result_state)} <strong>${b.count}</strong></div>`).join("")}
          </div>
        `}
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom:0.75rem;">Recent Platform Scan Feed</h2>
        ${recent.length === 0 ? `<p class="card-subtitle">No scan logs recorded yet.</p>` : `
          <div class="table-wrap">
            <table>
              <thead><tr><th>Time</th><th>QR Ref</th><th>Publication</th><th>Organisation</th><th>Result</th><th>Angle</th><th>Latency</th></tr></thead>
              <tbody>
                ${recent.map((r) => `
                  <tr>
                    <td>${esc(fmtDate(r.created_at))}</td>
                    <td class="mono">${esc(r.reference_id_detected || "—")}</td>
                    <td>${esc(r.publication_title || "—")}</td>
                    <td>${esc(r.organisation_name || "—")}</td>
                    <td>${badge(r.result_state)}</td>
                    <td>${r.measured_angle_deg !== null ? `${r.measured_angle_deg}°` : "—"}</td>
                    <td>${r.latency_ms} ms</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        `}
      </div>
    `;
    root.querySelectorAll("[data-goto]").forEach((b) => {
      b.addEventListener("click", () => setTab(b.dataset.goto));
    });
  }

  async function renderOrgQueue(root) {
    const query = orgFilter === "ALL" ? "" : `?status=${encodeURIComponent(orgFilter)}`;
    const data = await apiFetch(`/api/admin/organisations${query}`);
    const orgs = data.organisations || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Organisation Verification Queue</h1>
            <p class="card-subtitle">Inspect registration numbers, contact details, and supporting documents before granting publisher status.</p>
          </div>
          <div class="filter-bar">
            ${["ALL", "PENDING_REVIEW", "VERIFIED", "NEEDS_CORRECTION", "SUSPENDED"].map((f) => `
              <button type="button" class="filter-pill ${orgFilter === f ? "active" : ""}" data-org-filter="${f}">${f}</button>
            `).join("")}
          </div>
        </div>

        <div style="display:flex;flex-direction:column;gap:0.85rem;">
          ${orgs.length === 0 ? `<p class="card-subtitle">No organisations match filter ${esc(orgFilter)}.</p>` : orgs.map((o) => `
            <div class="item-card">
              <div class="card-header" style="margin-bottom:0.25rem;">
                <div>
                  <strong>${esc(o.name)}</strong> · <span class="mono">${esc(o.registration_no)}</span>
                  <div class="card-subtitle">${esc(o.org_type)} · Owner: ${esc(o.owner_email)} · ${esc(o.contact_phone)}</div>
                </div>
                <div class="action-row">
                  ${badge(o.verification_status)}
                  <button type="button" class="btn btn-primary btn-sm review-org-btn" data-id="${o.organisation_id}" data-name="${esc(o.name)}" data-status="${esc(o.verification_status)}">Review Decision</button>
                </div>
              </div>
              <div class="card-subtitle">${esc(o.description)}</div>
              ${o.review_notes ? `<div class="card-subtitle"><strong>Notes:</strong> ${esc(o.review_notes)}</div>` : ""}
              <div class="action-row">
                <strong style="font-size:0.82rem;">Documents:</strong>
                ${(o.documents || []).length === 0 ? `<span class="card-subtitle">None</span>` : o.documents.map((d) => `
                  <button type="button" class="btn btn-outline btn-sm doc-dl-btn" data-org="${o.organisation_id}" data-doc="${d.document_id}" data-name="${esc(d.file_name)}">
                    ${esc(d.doc_type)} (${esc(d.file_name)})
                  </button>
                `).join("")}
              </div>
            </div>
          `).join("")}
        </div>
      </div>
    `;

    root.querySelectorAll("[data-org-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        orgFilter = btn.dataset.orgFilter;
        render();
      });
    });

    root.querySelectorAll(".doc-dl-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        downloadAuthFile(`/api/organisations/${btn.dataset.org}/documents/${btn.dataset.doc}/download`, btn.dataset.name);
      });
    });

    root.querySelectorAll(".review-org-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        openReviewModal({
          title: `Review Organisation: ${btn.dataset.name}`,
          summary: `Current status: ${btn.dataset.status}. Approving allows this organisation to submit publications.`,
          options: ["VERIFIED", "NEEDS_CORRECTION", "SUSPENDED", "REVOKED"],
          defaultDecision: "VERIFIED",
          onSubmit: async ({ decision, reason }) => {
            await apiFetch(`/api/admin/organisations/${btn.dataset.id}/review`, {
              method: "POST",
              body: JSON.stringify({ verification_status: decision, review_notes: reason }),
            });
            showToast(`Organisation updated to ${decision}.`);
            await render();
          },
        });
      });
    });
  }

  async function renderPubQueue(root) {
    let query = "";
    if (pubFilter === "DONATION_CAMPAIGN") query = "?type=DONATION_CAMPAIGN";
    else if (pubFilter !== "ALL") query = `?status=${encodeURIComponent(pubFilter)}`;

    const data = await apiFetch(`/api/admin/publications${query}`);
    const pubs = data.publications || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Publication &amp; Donation Campaign Review Queue</h1>
            <p class="card-subtitle">Approving a submission freezes the approved URL and issues an alignment-free SHA-256 Secure QR.</p>
          </div>
          <div class="filter-bar">
            ${["ALL", "PENDING_REVIEW", "ACTIVE", "DONATION_CAMPAIGN", "REVOKED"].map((f) => `
              <button type="button" class="filter-pill ${pubFilter === f ? "active" : ""}" data-pub-filter="${f}">${f}</button>
            `).join("")}
          </div>
        </div>

        <div style="display:flex;flex-direction:column;gap:0.85rem;">
          ${pubs.length === 0 ? `<p class="card-subtitle">No publications match filter ${esc(pubFilter)}.</p>` : pubs.map((p) => `
            <div class="item-card">
              <div class="card-header" style="margin-bottom:0.25rem;">
                <div>
                  <strong>${esc(p.title)}</strong>
                  <div class="card-subtitle">${esc(p.organisation_name)} (${badge(p.organisation_status)}) · ${badge(p.type)} ${badge(p.status)}</div>
                </div>
                <div class="action-row">
                  ${p.qr ? `<button type="button" class="btn btn-outline btn-sm preview-poster-btn" data-ref="${esc(p.qr.reference_id)}" data-title="${esc(p.title)}">Poster (${esc(p.qr.reference_id)})</button>` : ""}
                  <button type="button" class="btn btn-primary btn-sm review-pub-btn"
                          data-id="${p.publication_id}"
                          data-title="${esc(p.title)}"
                          data-url="${esc(p.submitted_url)}"
                          data-is-donation="${p.type === "DONATION_CAMPAIGN" ? "1" : "0"}">
                    Review / Issue QR
                  </button>
                </div>
              </div>
              <div class="card-subtitle">${esc(p.description)}</div>
              <div class="card-subtitle"><strong>Submitted URL:</strong> <span class="mono">${esc(p.submitted_url)}</span></div>
              ${p.approved_url ? `<div class="card-subtitle"><strong>Approved URL:</strong> <span class="mono">${esc(p.approved_url)}</span></div>` : ""}
              ${p.payment_destination ? `
                <div class="donation-box">
                  <strong>Donation Payment Destination Check:</strong>
                  ${esc(p.payment_destination.provider)} · Holder: <strong>${esc(p.payment_destination.account_holder_name)}</strong> ·
                  Account: <span class="mono">${esc(p.payment_destination.account_reference_masked)}</span> ·
                  ${badge(p.payment_destination.matching_status)}
                  ${p.payment_destination.evidence_notes ? `<div class="card-subtitle">Evidence: ${esc(p.payment_destination.evidence_notes)}</div>` : ""}
                </div>
              ` : ""}
            </div>
          `).join("")}
        </div>
      </div>
    `;

    root.querySelectorAll("[data-pub-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        pubFilter = btn.dataset.pubFilter;
        render();
      });
    });

    root.querySelectorAll(".preview-poster-btn").forEach((b) => {
      b.addEventListener("click", () => openPosterModal(b.dataset.ref, b.dataset.title));
    });

    root.querySelectorAll(".review-pub-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const isDonation = btn.dataset.isDonation === "1";
        openReviewModal({
          title: `Review Publication: ${btn.dataset.title}`,
          summary: "Approving freezes the destination URL and immediately generates a 359-module SHA-256 Secure QR.",
          options: ["APPROVED", "NEEDS_CORRECTION", "REJECTED", "SUSPENDED", "REVOKED"],
          defaultDecision: "APPROVED",
          showUrl: true,
          defaultUrl: btn.dataset.url,
          showPaymentMatch: isDonation,
          onSubmit: async ({ decision, reason, approvedUrl, paymentMatched }) => {
            const res = await apiFetch(`/api/admin/publications/${btn.dataset.id}/review`, {
              method: "POST",
              body: JSON.stringify({
                decision,
                reason,
                approved_url: approvedUrl,
                payment_matched: paymentMatched,
              }),
            });
            const qrRef = res.publication?.qr?.reference_id;
            showToast(qrRef ? `Approved & issued Secure QR ${qrRef}!` : `Publication updated to ${decision}.`);
            await render();
          },
        });
      });
    });
  }

  async function renderQrRegistry(root) {
    const data = await apiFetch("/api/admin/qrs");
    const qrs = data.qrs || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Secure QR Registry &amp; Lifecycle Management</h1>
            <p class="card-subtitle">Suspend, revoke, expire, or reactivate issued QR codes in real time. Revoked QRs fail backend verification even at 45°.</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Ref ID</th><th>Publication</th><th>Mask Version</th><th>Angle</th><th>Status</th><th>Scans</th><th>Actions</th></tr>
            </thead>
            <tbody>
              ${qrs.map((q) => `
                <tr>
                  <td class="mono"><strong>${esc(q.reference_id)}</strong></td>
                  <td>
                    <strong>${esc(q.publication_title)}</strong>
                    <div class="card-subtitle">${esc(q.organisation_name)} · ${badge(q.publication_type)}</div>
                    ${q.revoked_reason ? `<div class="card-subtitle" style="color:#991b1b;">Note: ${esc(q.revoked_reason)}</div>` : ""}
                  </td>
                  <td><span class="mono">${esc(q.mask_type || q.qr_format_version)}</span></td>
                  <td>${q.target_angle_deg}° ± ${q.tolerance_deg}°</td>
                  <td>${badge(q.status)}</td>
                  <td>${q.granted_scans} / ${q.total_scans}</td>
                  <td>
                    <div class="action-row">
                      <button type="button" class="btn btn-outline btn-sm preview-poster-btn" data-ref="${esc(q.reference_id)}" data-title="${esc(q.publication_title)}">Poster</button>
                      <button type="button" class="btn btn-danger btn-sm qr-lifecycle-btn" data-id="${q.qr_id}" data-ref="${esc(q.reference_id)}" data-status="${esc(q.status)}">Lifecycle</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    root.querySelectorAll(".preview-poster-btn").forEach((b) => {
      b.addEventListener("click", () => openPosterModal(b.dataset.ref, b.dataset.title));
    });

    root.querySelectorAll(".qr-lifecycle-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        openReviewModal({
          title: `QR Lifecycle: ${btn.dataset.ref}`,
          summary: `Current QR status: ${btn.dataset.status}. Revoking invalidates all printed posters for this QR immediately.`,
          options: ["REVOKED", "SUSPENDED", "EXPIRED", "ACTIVE"],
          defaultDecision: btn.dataset.status === "ACTIVE" ? "REVOKED" : "ACTIVE",
          onSubmit: async ({ decision, reason }) => {
            await apiFetch(`/api/admin/qrs/${btn.dataset.id}/status`, {
              method: "POST",
              body: JSON.stringify({ status: decision, reason }),
            });
            showToast(`QR ${btn.dataset.ref} set to ${decision}.`);
            await render();
          },
        });
      });
    });
  }

  async function renderReportsQueue(root) {
    const query = reportFilter === "ALL" ? "" : `?status=${encodeURIComponent(reportFilter)}`;
    const data = await apiFetch(`/api/admin/reports${query}`);
    const reports = data.reports || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Public Reports &amp; Moderation Queue (Module 9)</h1>
            <p class="card-subtitle">Review user-submitted reports and evidence. Linked TRUSTLENS QRs can be revoked immediately on confirmed abuse.</p>
          </div>
          <div class="filter-bar">
            ${["ALL", "SUBMITTED", "UNDER_REVIEW", "ACTION_TAKEN", "DISMISSED"].map((f) => `
              <button type="button" class="filter-pill ${reportFilter === f ? "active" : ""}" data-rep-filter="${f}">${f}</button>
            `).join("")}
          </div>
        </div>

        <div style="display:flex;flex-direction:column;gap:0.85rem;">
          ${reports.length === 0 ? `<p class="card-subtitle">No reports match filter ${esc(reportFilter)}.</p>` : reports.map((r) => `
            <div class="item-card">
              <div class="card-header" style="margin-bottom:0.25rem;">
                <div>
                  <strong>Report #${r.report_id}</strong> · ${badge(r.target_type)} ${badge(r.category)} ${badge(r.status)}
                  <div class="card-subtitle">Target: <span class="mono">${esc(r.target_reference)}</span> · Reporter: ${esc(r.reporter_email || "Guest")}</div>
                </div>
                <button type="button" class="btn btn-primary btn-sm moderate-rep-btn"
                        data-id="${r.report_id}"
                        data-has-pub="${r.publication_id ? "1" : "0"}"
                        data-ref="${esc(r.qr_reference_id || r.target_reference)}">
                  Moderate Report
                </button>
              </div>
              <div class="card-subtitle">${esc(r.explanation)}</div>
              ${r.publication_title ? `
                <div class="donation-box" style="background:#fffbeb;border-color:#fde68a;">
                  <strong>Linked TRUSTLENS Publication:</strong> ${esc(r.publication_title)}
                  (${badge(r.publication_status)} / QR ${esc(r.qr_reference_id || "—")} ${badge(r.qr_status || "N/A")})
                </div>
              ` : ""}
              ${r.moderator_notes ? `<div class="card-subtitle"><strong>Moderator Notes:</strong> ${esc(r.moderator_notes)}</div>` : ""}
              ${(r.evidence || []).length > 0 ? `
                <div class="action-row">
                  <strong style="font-size:0.82rem;">Evidence:</strong>
                  ${r.evidence.map((ev) => `
                    <button type="button" class="btn btn-outline btn-sm rep-ev-btn" data-rep="${r.report_id}" data-ev="${ev.evidence_id}" data-name="${esc(ev.file_name)}">
                      ${esc(ev.file_name)}
                    </button>
                  `).join("")}
                </div>
              ` : ""}
            </div>
          `).join("")}
        </div>
      </div>
    `;

    root.querySelectorAll("[data-rep-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        reportFilter = btn.dataset.repFilter;
        render();
      });
    });

    root.querySelectorAll(".rep-ev-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        downloadAuthFile(`/api/admin/reports/${btn.dataset.rep}/evidence/${btn.dataset.ev}/download`, btn.dataset.name);
      });
    });

    root.querySelectorAll(".moderate-rep-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const hasPub = btn.dataset.hasPub === "1";
        const options = hasPub
          ? ["ACTION_TAKEN (Revoke Linked QR)", "ACTION_TAKEN (Suspend Publication)", "UNDER_REVIEW", "DISMISSED", "CLOSED"]
          : ["UNDER_REVIEW", "ACTION_TAKEN", "DISMISSED", "CLOSED"];
        openReviewModal({
          title: `Moderate Report #${btn.dataset.id}`,
          summary: `Target: ${btn.dataset.ref}. Recorded decisions update audit logs and optional QR lifecycle status.`,
          options,
          defaultDecision: options[0],
          onSubmit: async ({ decision, reason }) => {
            let status = decision;
            let revokeQr = false;
            let suspendPub = false;
            if (decision === "ACTION_TAKEN (Revoke Linked QR)") {
              status = "ACTION_TAKEN";
              revokeQr = true;
            } else if (decision === "ACTION_TAKEN (Suspend Publication)") {
              status = "ACTION_TAKEN";
              suspendPub = true;
            }
            const res = await apiFetch(`/api/admin/reports/${btn.dataset.id}/moderate`, {
              method: "POST",
              body: JSON.stringify({
                status,
                moderator_notes: reason,
                revoke_qr: revokeQr,
                suspend_publication: suspendPub,
              }),
            });
            showToast(res.qr_action_taken ? `Report updated & linked QR ${res.qr_action_taken}.` : `Report #${btn.dataset.id} marked ${status}.`);
            await render();
          },
        });
      });
    });
  }

  async function renderUsers(root) {
    const data = await apiFetch("/api/admin/users");
    const users = data.users || [];
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">User &amp; Role Management</h1>
            <p class="card-subtitle">Manage platform accounts, roles, and active/suspended states.</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Created</th><th>Action</th></tr></thead>
            <tbody>
              ${users.map((u) => `
                <tr>
                  <td>${u.user_id}</td>
                  <td><strong>${esc(u.full_name)}</strong></td>
                  <td class="mono">${esc(u.email)}</td>
                  <td>${badge(u.role)}</td>
                  <td>${badge(u.account_status)}</td>
                  <td>${esc(fmtDate(u.created_at))}</td>
                  <td>
                    <button type="button" class="btn btn-outline btn-sm toggle-user-btn"
                            data-id="${u.user_id}" data-next="${u.account_status === "ACTIVE" ? "SUSPENDED" : "ACTIVE"}">
                      ${u.account_status === "ACTIVE" ? "Suspend" : "Activate"}
                    </button>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    root.querySelectorAll(".toggle-user-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/admin/users/${btn.dataset.id}/status`, {
            method: "PATCH",
            body: JSON.stringify({ account_status: btn.dataset.next }),
          });
          showToast(`User updated to ${btn.dataset.next}.`);
          await render();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  async function renderAuditLogs(root) {
    const data = await apiFetch("/api/admin/audit-logs?limit=80");
    const items = data.items || [];
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Immutable Audit Logs</h1>
            <p class="card-subtitle">Traceable history of registrations, reviews, QR issuances, and lifecycle revocations (${data.total} total events).</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Timestamp</th><th>Actor</th><th>Role</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
            <tbody>
              ${items.map((a) => `
                <tr>
                  <td>${esc(fmtDate(a.timestamp))}</td>
                  <td class="mono">${esc(a.actor_email || "system")}</td>
                  <td>${badge(a.actor_role || "SYSTEM")}</td>
                  <td><span class="mono"><strong>${esc(a.action)}</strong></span></td>
                  <td class="mono">${esc(a.target_type)} #${esc(a.target_id)}</td>
                  <td class="mono">${esc(JSON.stringify(a.details || {}))}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  window.TLAdmin = { render, setTab };
})();
