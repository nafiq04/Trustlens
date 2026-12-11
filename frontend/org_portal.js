(() => {
  const { esc, showToast, apiFetch, downloadAuthFile, badge, fmtDate, openPosterModal, state } = window.TL;

  let activeTab = "dashboard";
  let cachedOrgs = [];
  let cachedPubs = [];
  let cachedAnalytics = null;

  const ORG_LABELS = {
    dashboard: "Dashboard",
    profile: "Profile & Docs",
    "create-pub": "Create Publication",
    "my-pubs": "My Publications",
    qrs: "Secure QRs & Posters",
    analytics: "Scan Analytics",
  };

  async function setTab(tab) {
    activeTab = tab;
    window.TL.setActiveRailItem?.(tab);
    window.TL.setBreadcrumb("Organisation Portal", ORG_LABELS[tab] || tab);
    await render();
  }

  function resetCache() {
    cachedOrgs = [];
    cachedPubs = [];
    cachedAnalytics = null;
  }

  async function loadAllData() {
    const [orgsRes, pubsRes, analyticsRes] = await Promise.all([
      apiFetch("/api/organisations/my"),
      apiFetch("/api/publications/my"),
      apiFetch("/api/org/analytics"),
    ]);
    cachedOrgs = orgsRes.organisations || [];
    cachedPubs = pubsRes.publications || [];
    cachedAnalytics = analyticsRes;
  }

  async function render() {
    const root = document.getElementById("org-content");
    root.innerHTML = `<div class="card"><p class="card-subtitle">Loading organisation workspace...</p></div>`;
    try {
      await loadAllData();
      renderTab();
    } catch (err) {
      resetCache();
      root.innerHTML = `<div class="card"><p class="card-subtitle">Error: ${esc(err.message)}</p></div>`;
    }
  }

  function renderDashboard(root) {
    const s = cachedAnalytics?.summary || {};
    const primaryOrg = cachedOrgs[0];
    const isVerified = Boolean(primaryOrg && primaryOrg.verification_status === "VERIFIED");
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">${primaryOrg ? esc(primaryOrg.name) : "Organisation Dashboard"}</h1>
            <p class="card-subtitle">
              ${primaryOrg ? `Registration: <span class="mono">${esc(primaryOrg.registration_no)}</span> · Status: ${badge(primaryOrg.verification_status)}` : "No organisation profile registered yet."}
            </p>
          </div>
          <div class="action-row">
            ${isVerified ? `<button type="button" class="btn btn-primary btn-sm" data-goto="create-pub">+ New Publication</button>` : `<button type="button" class="btn btn-outline btn-sm" data-goto="profile">Complete Profile &amp; Docs</button>`}
            ${isVerified ? `<button type="button" class="btn btn-outline btn-sm" data-goto="qrs">View Secure QRs</button>` : ""}
          </div>
        </div>
        ${primaryOrg && primaryOrg.verification_status !== "VERIFIED" ? `
          <div class="donation-box" style="background:#fffbeb;border-color:#fde68a;">
            <strong>Organisation Review Notice:</strong> Your organisation status is <strong>${esc(primaryOrg.verification_status)}</strong>.
            ${primaryOrg.review_notes ? `Reviewer notes: ${esc(primaryOrg.review_notes)}` : "Please wait for System Admin verification before submitting publications."}
          </div>
        ` : ""}
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Publications</div>
          <div class="kpi-value">${s.publications_count ?? 0}</div>
          <div class="kpi-note">Events, notices &amp; campaigns</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Active Secure QRs</div>
          <div class="kpi-value">${s.active_qrs_count ?? 0}</div>
          <div class="kpi-note">Angle-locked at 45° ± 5°</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Total Scans</div>
          <div class="kpi-value">${s.total_scans ?? 0}</div>
          <div class="kpi-note">${s.granted_scans ?? 0} granted · ${s.wrong_angle_scans ?? 0} wrong angle</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Avg Scan Latency</div>
          <div class="kpi-value">${s.avg_latency_ms ?? 0} ms</div>
          <div class="kpi-note">YOLOv10n + Canny + Unmask</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h2 class="card-title">Recent Publications</h2>
          <button type="button" class="btn btn-outline btn-sm" data-goto="my-pubs">View All</button>
        </div>
        ${cachedPubs.length === 0 ? `<p class="card-subtitle">No publications submitted yet.</p>` : `
          <div class="table-wrap">
            <table>
              <thead><tr><th>Title</th><th>Type</th><th>Status</th><th>QR Ref</th><th>Scans</th></tr></thead>
              <tbody>
                ${cachedPubs.slice(0, 5).map((p) => `
                  <tr>
                    <td><strong>${esc(p.title)}</strong></td>
                    <td>${badge(p.type)}</td>
                    <td>${badge(p.status)}</td>
                    <td class="mono">${p.qr ? esc(p.qr.reference_id) : "—"}</td>
                    <td>${p.qr ? `${p.qr.granted_scans} / ${p.qr.total_scans}` : "—"}</td>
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

  function renderProfile(root) {
    const org = cachedOrgs[0];
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">${org ? "Organisation Profile & Supporting Documents" : "Register Organisation Profile"}</h1>
            <p class="card-subtitle">Admin reviews your registration &amp; supporting evidence before Secure QR issuance is enabled.</p>
          </div>
          ${org ? badge(org.verification_status) : ""}
        </div>
        ${org && org.review_notes ? `<p class="card-subtitle" style="margin-bottom:0.85rem;"><strong>Admin Review Notes:</strong> ${esc(org.review_notes)}</p>` : ""}

        <form id="org-profile-form" novalidate>
          <div class="form-grid">
            <div class="field">
              <label for="org-name">Organisation Name</label>
              <input id="org-name" type="text" required value="${esc(org?.name || "")}" data-error="org-name-err">
              <div id="org-name-err" class="error-msg">Error: Organisation name is required.</div>
            </div>
            <div class="field">
              <label for="org-type">Organisation Type</label>
              <input id="org-type" type="text" required placeholder="e.g. Registered NGO, University Society" value="${esc(org?.org_type || "")}" data-error="org-type-err">
              <div id="org-type-err" class="error-msg">Error: Organisation type is required.</div>
            </div>
            <div class="field">
              <label for="org-regno">Registration / Reference No.</label>
              <input id="org-regno" type="text" required placeholder="e.g. PPM-019-10-24052021" value="${esc(org?.registration_no || "")}" data-error="org-reg-err">
              <div id="org-reg-err" class="error-msg">Error: Registration number is required.</div>
            </div>
            <div class="field">
              <label for="org-phone">Contact Phone</label>
              <input id="org-phone" type="text" required value="${esc(org?.contact_phone || "")}" data-error="org-phone-err">
              <div id="org-phone-err" class="error-msg">Error: Contact phone is required.</div>
            </div>
            <div class="field">
              <label for="org-email">Contact Email</label>
              <input id="org-email" type="email" required value="${esc(org?.contact_email || state.user?.email || "")}" data-error="org-email-err">
              <div id="org-email-err" class="error-msg">Error: Valid email required.</div>
            </div>
            <div class="field">
              <label for="org-web">Official Website URL</label>
              <input id="org-web" type="url" placeholder="https://example.org.my" value="${esc(org?.website_url || "")}">
            </div>
            <div class="field full">
              <label for="org-address">Address</label>
              <input id="org-address" type="text" value="${esc(org?.address || "")}">
            </div>
            <div class="field full">
              <label for="org-desc">Description</label>
              <textarea id="org-desc">${esc(org?.description || "")}</textarea>
            </div>
          </div>
          <div class="action-row" style="margin-top:1rem;">
            <button type="submit" class="btn btn-primary">${org ? "Save Profile Changes" : "Submit Organisation for Review"}</button>
          </div>
        </form>
      </div>

      ${org ? `
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Supporting Verification Documents</h2>
              <p class="card-subtitle">Upload ROS/SSM/university approval letters or bank statement headers.</p>
            </div>
          </div>

          <form id="org-doc-form" class="form-grid" style="margin-bottom:1rem;" novalidate>
            <div class="field">
              <label for="doc-type">Document Type</label>
              <input id="doc-type" type="text" required placeholder="e.g. ROS Registration Certificate" data-error="doc-type-err">
              <div id="doc-type-err" class="error-msg">Error: Specify document type.</div>
            </div>
            <div class="field">
              <label for="doc-file">Select Document File</label>
              <input id="doc-file" type="file" required data-error="doc-file-err">
              <div id="doc-file-err" class="error-msg">Error: Choose a file to upload.</div>
            </div>
            <div class="field full">
              <button type="submit" class="btn btn-navy btn-sm" style="width:fit-content;">Upload Document</button>
            </div>
          </form>

          <div class="table-wrap">
            <table>
              <thead><tr><th>Document Type</th><th>File Name</th><th>Review Status</th><th>Uploaded</th><th>Action</th></tr></thead>
              <tbody>
                ${(org.documents || []).length === 0 ? `<tr><td colspan="5">No documents uploaded yet.</td></tr>` : org.documents.map((d) => `
                  <tr>
                    <td>${esc(d.doc_type)}</td>
                    <td class="mono">${esc(d.file_name)}</td>
                    <td>${badge(d.review_status)}</td>
                    <td>${esc(fmtDate(d.uploaded_at))}</td>
                    <td><button type="button" class="btn btn-outline btn-sm doc-dl-btn" data-org="${org.organisation_id}" data-doc="${d.document_id}" data-name="${esc(d.file_name)}">Download</button></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      ` : ""}
    `;

    document.getElementById("org-profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!e.target.reportValidity()) return;
      const payload = {
        name: document.getElementById("org-name").value.trim(),
        org_type: document.getElementById("org-type").value.trim(),
        registration_no: document.getElementById("org-regno").value.trim(),
        contact_phone: document.getElementById("org-phone").value.trim(),
        contact_email: document.getElementById("org-email").value.trim(),
        website_url: document.getElementById("org-web").value.trim(),
        address: document.getElementById("org-address").value.trim(),
        description: document.getElementById("org-desc").value.trim(),
      };
      try {
        if (org) {
          await apiFetch(`/api/organisations/${org.organisation_id}`, { method: "PUT", body: JSON.stringify(payload) });
          showToast("Organisation profile updated.");
        } else {
          await apiFetch("/api/organisations", { method: "POST", body: JSON.stringify(payload) });
          showToast("Organisation profile created and submitted for review.");
        }
        await render();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    const docForm = document.getElementById("org-doc-form");
    if (docForm && org) {
      docForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!e.target.reportValidity()) return;
        const fd = new FormData();
        fd.append("doc_type", document.getElementById("doc-type").value.trim());
        fd.append("file", document.getElementById("doc-file").files[0]);
        try {
          await apiFetch(`/api/organisations/${org.organisation_id}/documents`, { method: "POST", body: fd });
          showToast("Supporting document uploaded.");
          await render();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    }

    root.querySelectorAll(".doc-dl-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        downloadAuthFile(`/api/organisations/${btn.dataset.org}/documents/${btn.dataset.doc}/download`, btn.dataset.name);
      });
    });
  }

  function renderCreatePublication(root) {
    const verifiedOrg = cachedOrgs.find((o) => o.verification_status === "VERIFIED");
    const org = verifiedOrg || cachedOrgs[0];
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Create Publication &amp; Request Secure QR</h1>
            <p class="card-subtitle">Submit an Event, Announcement, or Donation Campaign for Admin approval before Secure QR issuance.</p>
          </div>
          ${org ? badge(org.verification_status) : ""}
        </div>

        ${!org || org.verification_status !== "VERIFIED" ? `
          <div class="donation-box" style="background:#fef2f2;border-color:#fecaca;">
            <strong>Submission Locked:</strong> Only <strong>VERIFIED</strong> organisations can submit publications.
            ${org ? `Current status: <strong>${esc(org.verification_status)}</strong>.` : "Please create your organisation profile first."}
          </div>
        ` : `
          <form id="create-pub-form" novalidate>
            <div class="form-grid">
              <div class="field">
                <label for="pub-type">Publication Type</label>
                <select id="pub-type" required>
                  <option value="EVENT">Programme / Event</option>
                  <option value="ANNOUNCEMENT">Announcement / Public Info</option>
                  <option value="DONATION_CAMPAIGN">Donation / Fundraising Campaign</option>
                </select>
              </div>
              <div class="field">
                <label for="pub-title">Title</label>
                <input id="pub-title" type="text" required minlength="4" placeholder="e.g. Kempen Bantuan Banjir 2026" data-error="pub-title-err">
                <div id="pub-title-err" class="error-msg">Error: Enter a publication title (min 4 chars).</div>
              </div>
              <div class="field full">
                <label for="pub-url">Destination URL (Verified upon Scan)</label>
                <span class="hint">Must start with https:// or http://</span>
                <input id="pub-url" type="url" required placeholder="https://peduliummah.org.my/campaign-2026" data-error="pub-url-err">
                <div id="pub-url-err" class="error-msg">Error: Enter a valid URL starting with https:// or http://.</div>
              </div>
              <div class="field">
                <label for="pub-venue">Venue / Location (Optional)</label>
                <input id="pub-venue" type="text" placeholder="e.g. Dewan Kuliah Pusat 3, USIM">
              </div>
              <div class="field">
                <label for="pub-contact">Public Contact Email / Phone</label>
                <input id="pub-contact" type="text" value="${esc(org.contact_email)}">
              </div>
              <div class="field full">
                <label for="pub-desc">Description</label>
                <textarea id="pub-desc" required minlength="10" placeholder="Describe purpose, schedule, and verification context..." data-error="pub-desc-err"></textarea>
                <div id="pub-desc-err" class="error-msg">Error: Enter at least 10 characters.</div>
              </div>

              <div id="donation-fields" class="field full hidden">
                <div class="donation-box">
                  <strong style="display:block;margin-bottom:0.6rem;">Donation Campaign &amp; Payment Destination Integrity Details</strong>
                  <div class="form-grid">
                    <div class="field">
                      <label for="don-beneficiary">Beneficiary Information</label>
                      <input id="don-beneficiary" type="text" placeholder="e.g. Pelajar Asnaf & Mangsa Banjir">
                    </div>
                    <div class="field">
                      <label for="don-target">Fundraising Target (RM)</label>
                      <input id="don-target" type="number" min="1" step="0.01" placeholder="25000">
                    </div>
                    <div class="field">
                      <label for="don-provider">Bank / Payment Provider</label>
                      <input id="don-provider" type="text" placeholder="e.g. Maybank Islamic / Bank Islam" data-error="don-prov-err">
                      <div id="don-prov-err" class="error-msg">Error: Payment provider is required for donations.</div>
                    </div>
                    <div class="field">
                      <label for="don-holder">Account Holder Name</label>
                      <input id="don-holder" type="text" placeholder="Must match verified organisation name" data-error="don-hold-err">
                      <div id="don-hold-err" class="error-msg">Error: Account holder name is required.</div>
                    </div>
                    <div class="field">
                      <label for="don-account">Account / Payment Reference</label>
                      <span class="hint">Stored protected; public sees masked reference (e.g. 5622-****-1889)</span>
                      <input id="don-account" type="text" placeholder="e.g. 562263541889" data-error="don-acc-err">
                      <div id="don-acc-err" class="error-msg">Error: Account reference is required.</div>
                    </div>
                    <div class="field">
                      <label for="don-notes">Payment Evidence Notes</label>
                      <input id="don-notes" type="text" placeholder="e.g. Official Maybank statement header attached">
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="action-row" style="margin-top:1rem;">
              <button type="submit" class="btn btn-primary">Submit for Admin Review</button>
            </div>
          </form>
        `}
      </div>
    `;

    const pubTypeEl = document.getElementById("pub-type");
    if (!pubTypeEl) return;
    const donWrap = document.getElementById("donation-fields");
    const donRequired = ["don-provider", "don-holder", "don-account"].map((id) => document.getElementById(id));

    pubTypeEl.addEventListener("change", () => {
      const isDon = pubTypeEl.value === "DONATION_CAMPAIGN";
      donWrap.classList.toggle("hidden", !isDon);
      donRequired.forEach((el) => { el.required = isDon; });
    });

    document.getElementById("create-pub-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!e.target.reportValidity()) return;
      const type = pubTypeEl.value;
      const body = {
        organisation_id: org.organisation_id,
        type,
        title: document.getElementById("pub-title").value.trim(),
        submitted_url: document.getElementById("pub-url").value.trim(),
        venue: document.getElementById("pub-venue").value.trim(),
        contact_info: document.getElementById("pub-contact").value.trim(),
        description: document.getElementById("pub-desc").value.trim(),
      };
      if (type === "DONATION_CAMPAIGN") {
        body.beneficiary_info = document.getElementById("don-beneficiary").value.trim();
        body.fundraising_target = document.getElementById("don-target").value;
        body.payment_destination = {
          provider: document.getElementById("don-provider").value.trim(),
          account_holder_name: document.getElementById("don-holder").value.trim(),
          account_reference: document.getElementById("don-account").value.trim(),
          evidence_notes: document.getElementById("don-notes").value.trim(),
        };
      }
      try {
        await apiFetch("/api/publications", { method: "POST", body: JSON.stringify(body) });
        showToast("Publication submitted for System Admin review.");
        await loadAllData();
        setTab("my-pubs");
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  function renderMyPublications(root) {
    const isVerified = cachedOrgs.some((o) => o.verification_status === "VERIFIED");
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">My Publications &amp; Submission Status</h1>
            <p class="card-subtitle">Track Admin approval decisions, approved URLs, and Secure QR issuance.</p>
          </div>
          ${isVerified ? `<button type="button" class="btn btn-primary btn-sm" id="btn-new-pub">+ Submit Publication</button>` : ""}
        </div>
        ${cachedPubs.length === 0 ? `<p class="card-subtitle">No publications found.</p>` : `
          <div style="display:flex;flex-direction:column;gap:0.85rem;">
            ${cachedPubs.map((p) => `
              <div class="item-card">
                <div class="card-header" style="margin-bottom:0.25rem;">
                  <div>
                    <strong>${esc(p.title)}</strong>
                    <div class="card-subtitle">${badge(p.type)} ${badge(p.status)} · Submitted ${esc(fmtDate(p.submitted_at))}</div>
                  </div>
                  <div class="action-row">
                    ${p.qr ? `<button type="button" class="btn btn-outline btn-sm preview-poster-btn" data-ref="${esc(p.qr.reference_id)}" data-title="${esc(p.title)}">Preview Poster (${esc(p.qr.reference_id)})</button>` : ""}
                    ${["ACTIVE", "APPROVED", "PENDING_REVIEW"].includes(p.status) ? `<button type="button" class="btn btn-amber btn-sm cancel-pub-btn" data-id="${p.publication_id}">Request Cancellation</button>` : ""}
                  </div>
                </div>
                <div class="card-subtitle">${esc(p.description)}</div>
                <div class="card-subtitle"><strong>Submitted URL:</strong> <span class="mono">${esc(p.submitted_url)}</span></div>
                ${p.approved_url ? `<div class="card-subtitle"><strong>Approved URL:</strong> <span class="mono">${esc(p.approved_url)}</span></div>` : ""}
                ${p.payment_destination ? `
                  <div class="donation-box">
                    <strong>Payment Destination:</strong> ${esc(p.payment_destination.provider)} ·
                    ${esc(p.payment_destination.account_holder_name)} (<span class="mono">${esc(p.payment_destination.account_reference_masked)}</span>)
                    ${badge(p.payment_destination.matching_status)}
                  </div>
                ` : ""}
                ${(p.reviews || []).length > 0 ? `
                  <div class="card-subtitle"><strong>Latest Review:</strong> ${badge(p.reviews[0].decision)} — ${esc(p.reviews[0].reason)}</div>
                ` : ""}
              </div>
            `).join("")}
          </div>
        `}
      </div>
    `;
    document.getElementById("btn-new-pub")?.addEventListener("click", () => setTab("create-pub"));
    root.querySelectorAll(".preview-poster-btn").forEach((b) => {
      b.addEventListener("click", () => openPosterModal(b.dataset.ref, b.dataset.title));
    });
    root.querySelectorAll(".cancel-pub-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/publications/${b.dataset.id}/request-cancel`, {
            method: "POST",
            body: JSON.stringify({ reason: "Cancelled via Organisation Portal." }),
          });
          showToast("Publication and linked QR suspended.");
          await render();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function renderQrCodes(root) {
    const withQr = cachedPubs.filter((p) => p.qr);
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Issued Secure QR Codes &amp; Printable Posters</h1>
            <p class="card-subtitle">Protected by alignment-free XOR masking.</p>
          </div>
        </div>
        ${withQr.length === 0 ? `<p class="card-subtitle">No Secure QRs issued yet. Submit a publication and await Admin approval.</p>` : `
          <div class="qr-grid">
            ${withQr.map((p) => `
              <div class="qr-card">
                <div class="card-header" style="margin-bottom:0;">
                  <span class="mono"><strong>${esc(p.qr.reference_id)}</strong></span>
                  ${badge(p.qr.status)}
                </div>
                <div class="qr-thumb-box">
                  <img src="${esc(p.qr.image_url)}" alt="Secure QR ${esc(p.qr.reference_id)}">
                </div>
                <div>
                  <strong>${esc(p.title)}</strong>
                  <div class="card-subtitle">${badge(p.type)} · Angle: ${p.qr.target_angle_deg}° ± ${p.qr.tolerance_deg}°</div>
                  <div class="card-subtitle">Scans: ${p.qr.granted_scans} granted / ${p.qr.total_scans} total</div>
                </div>
                <div class="action-row">
                  <button type="button" class="btn btn-primary btn-sm preview-poster-btn" data-ref="${esc(p.qr.reference_id)}" data-title="${esc(p.title)}">Preview Poster</button>
                  <a class="btn btn-outline btn-sm" href="${esc(p.qr.image_url)}" download="${esc(p.qr.reference_id)}_qr.png">QR PNG</a>
                  <a class="btn btn-outline btn-sm" href="${esc(p.qr.poster_url)}" download="${esc(p.qr.reference_id)}_poster.png">Poster PNG</a>
                </div>
              </div>
            `).join("")}
          </div>
        `}
      </div>
    `;
    root.querySelectorAll(".preview-poster-btn").forEach((b) => {
      b.addEventListener("click", () => openPosterModal(b.dataset.ref, b.dataset.title));
    });
  }

  function renderAnalytics(root) {
    const scans = cachedAnalytics?.recent_scans || [];
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Organisation Scan Analytics</h1>
            <p class="card-subtitle">Recent verification attempts across your issued Secure QR codes.</p>
          </div>
        </div>
        ${scans.length === 0 ? `<p class="card-subtitle">No scan attempts recorded yet.</p>` : `
          <div class="table-wrap">
            <table>
              <thead><tr><th>Time</th><th>QR Ref</th><th>Publication</th><th>Outcome</th><th>Measured Angle</th><th>Latency</th><th>Source</th></tr></thead>
              <tbody>
                ${scans.map((s) => `
                  <tr>
                    <td>${esc(fmtDate(s.created_at))}</td>
                    <td class="mono">${esc(s.reference_id_detected || "—")}</td>
                    <td>${esc(s.publication_title || "—")}</td>
                    <td>${badge(s.result_state)}</td>
                    <td>${s.measured_angle_deg !== null ? `${s.measured_angle_deg}°` : "—"}</td>
                    <td>${s.latency_ms} ms</td>
                    <td>${esc(s.source_mode)}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        `}
      </div>
    `;
  }

  function renderTab() {
    const root = document.getElementById("org-content");
    if (activeTab === "dashboard") renderDashboard(root);
    else if (activeTab === "profile") renderProfile(root);
    else if (activeTab === "create-pub") renderCreatePublication(root);
    else if (activeTab === "my-pubs") renderMyPublications(root);
    else if (activeTab === "qrs") renderQrCodes(root);
    else if (activeTab === "analytics") renderAnalytics(root);
  }

  window.TLOrg = { render, setTab, resetCache };
})();
