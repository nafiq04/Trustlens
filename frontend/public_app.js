(() => {
  const { esc, showToast, apiFetch, badge, fmtDate } = window.TL;

  let activeTab = "home";
  let stream = null;
  let currentFacingMode = "environment";
  let guideTimer = null;
  let guideBusy = false;
  let greenStreak = 0;
  let lastGuide = null;
  let lastScanResult = null;
  let lastGeneralResult = null;
  let lastDonationResult = null;
  let cachedSamples = null;
  let cachedDonations = null;
  let recentViewMode = "list";
  const TAB_LABELS = {
    home: "Home",
    scan: "Smart Scan (45°)",
    verify: "General Verify",
    donations: "Donation Check",
    history: "Recent Activity",
    report: "Report Scam",
    awareness: "Awareness Lab",
  };

  function stopCamera() {
    if (guideTimer) {
      clearInterval(guideTimer);
      guideTimer = null;
    }
    guideBusy = false;
    greenStreak = 0;
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
  }

  function setTab(tab) {
    if (tab !== "scan") stopCamera();
    activeTab = tab;
    window.TL.setActiveRailItem?.(tab);
    window.TL.setBreadcrumb("TRUSTLENS", TAB_LABELS[tab] || tab);
    render();
  }

  async function render() {
    const root = document.getElementById("public-content");
    if (!root) return;
    if (activeTab === "home") await renderHome(root);
    else if (activeTab === "scan") await renderScanTab(root);
    else if (activeTab === "verify") renderGeneralVerifyTab(root);
    else if (activeTab === "donations") await renderDonationTab(root);
    else if (activeTab === "history") await renderHistoryTab(root);
    else if (window.TLCommunity?.renderTab) {
      await window.TLCommunity.renderTab(activeTab, root);
    }
  }

  async function verifyDroppedOrUploadedFile(file) {
    if (!file) return;
    showToast("Authenticating QR image through 3-layer Secure QR Engine...");
    const fd = new FormData();
    fd.append("file", file, file.name || "pasted_qr.jpg");
    try {
      lastScanResult = await apiFetch("/api/scan/verify?source_mode=dropzone", { method: "POST", body: fd });
      setTab("scan");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function renderHome(root) {
    let donationsCount = 0;
    let activeQrsCount = 0;
    let historyData = { secure_scans: [], general_checks: [] };
    try {
      const [don, samp, hist] = await Promise.all([
        apiFetch("/api/verify/donations"),
        apiFetch("/api/scan/samples"),
        apiFetch("/api/verify/history"),
      ]);
      cachedDonations = don;
      cachedSamples = samp;
      historyData = hist;
      donationsCount = (don.campaigns || []).filter((c) => c.publication_status === "ACTIVE").length;
      activeQrsCount = (samp.issued_qrs || []).filter((q) => q.status === "ACTIVE").length;
    } catch {
      // keep defaults
    }

    const barMeta = (status) => {
      const s = String(status || "").toUpperCase();
      if (["VERIFIED", "ACTIVE", "APPROVED", "ACCESS_GRANTED", "MATCHED", "REVIEWED", "VERIFIED_RECORD"].includes(s)) {
        return { pct: 100, tone: "fill-green" };
      }
      if (["PENDING_REVIEW", "PENDING", "NEEDS_CORRECTION", "PENDING_ISSUANCE", "UNDER_REVIEW", "PARTIALLY_VERIFIED", "ALMOST_THERE", "UNVERIFIED", "NO_MATCH_FOUND"].includes(s)) {
        return { pct: 50, tone: "fill-amber" };
      }
      return { pct: 25, tone: "fill-red" };
    };

    const recentScans = historyData.secure_scans || [];
    const recentChecks = historyData.general_checks || [];
    const totalActivity = recentScans.length + recentChecks.length;
    const recentItems = [
      ...recentScans.slice(0, 4).map((s) => ({
        kind: "SECURE QR",
        title: s.publication_title || s.reference_id_detected || "Secure QR Scan",
        status: s.result_state,
        ...barMeta(s.result_state),
        meta: s.measured_angle_deg !== null ? `${s.measured_angle_deg}° · ${s.latency_ms} ms` : `${s.latency_ms} ms`,
        time: s.created_at,
      })),
      ...recentChecks.slice(0, 4).map((c) => ({
        kind: c.submitted_type,
        title: c.submitted_value,
        status: c.result_status,
        ...barMeta(c.result_status),
        meta: c.source_summary,
        time: c.checked_at,
      })),
    ].slice(0, 5);

    root.innerHTML = `
      <div class="bento-home">
        <!-- Left 2/3 Bento Column -->
        <div class="bento-left">
          <!-- Top 3 Metric Bento Cards (Matching Reference) -->
          <div class="bento-top-3">
            <div class="bento-card">
              <div class="bento-label">Active Secure QRs</div>
              <div class="bento-metric-row">
                <span class="bento-number">${activeQrsCount}</span>
                <span class="delta-pill orange">45° ± 5°</span>
              </div>
              <div class="card-subtitle">Protected by 359-module XOR mask</div>
            </div>

            <div class="bento-card">
              <div class="bento-label">Verified Campaigns</div>
              <div class="bento-metric-row">
                <span class="bento-number">${donationsCount}</span>
                <span class="delta-pill petrol">SHA-256</span>
              </div>
              <div class="mini-check-list">
                <div class="mini-check-item"><span class="mini-check-dot">✓</span><span>Payment destination matched</span></div>
                <div class="mini-check-item"><span class="mini-check-dot">✓</span><span>Admin lifecycle enforced</span></div>
              </div>
            </div>

            <div class="bento-card">
              <div class="bento-label">Verification Activity</div>
              <div class="bento-metric-row">
                <span class="bento-number">${totalActivity}</span>
                <span class="delta-pill">YOLOv10n</span>
              </div>
              <div class="card-subtitle">Recent scans &amp; public checks</div>
            </div>
          </div>

          <!-- Middle Row: Dropzone Card (1 button) + Featured Glow Accent Card (1 CTA) -->
          <div class="bento-mid-2">
            <div class="bento-card">
              <div class="card-header" style="margin-bottom:0.65rem;">
                <div>
                  <h2 class="card-title">Instant QR Dropzone</h2>
                  <p class="card-subtitle">Drop, paste (Ctrl+V), or upload any QR photo</p>
                </div>
                <span class="badge badge-slate">3-Layer Check</span>
              </div>
              <div id="home-dropzone" class="dropzone-card">
                <svg width="42" height="38" viewBox="0 0 76 68" fill="none" aria-hidden="true">
                  <rect x="6" y="10" width="52" height="44" rx="10" fill="#FFFFFF" stroke="#233D4D" stroke-width="3"/>
                  <rect x="16" y="20" width="12" height="12" rx="2" fill="#233D4D"/>
                  <rect x="36" y="20" width="12" height="12" rx="2" fill="#233D4D"/>
                  <rect x="16" y="36" width="12" height="10" rx="2" fill="#233D4D"/>
                  <circle cx="58" cy="48" r="14" fill="#FE7F2D"/>
                  <path d="M58 42v12M52 48h12" stroke="#000000" stroke-width="3" stroke-linecap="round"/>
                </svg>
                <p class="dropzone-caption">Drag &amp; drop a QR image here to authenticate immediately</p>
                <input id="home-file-input" type="file" accept="image/*" class="hidden">
                <div class="dropzone-actions">
                  <button type="button" id="home-btn-upload" class="hero-pill-btn">Choose QR Image</button>
                </div>
              </div>
            </div>

            <!-- Featured Glowing Gradient Card (1 Primary Scan CTA) -->
            <div class="glow-accent-card">
              <div>
                <h2>Angle-Locked Scanner</h2>
                <p>Real-time Red / Yellow / Green corner guidance helps you lock the 45° ± 5° viewing angle before authenticating.</p>
              </div>
              <button type="button" id="glow-start-scan-btn" class="glass-cta-btn">Launch 45° Live Scanner →</button>
            </div>
          </div>

          <!-- Bottom Wide Card: Recent Verifications -->
          <div class="bento-card">
            <div class="card-header">
              <div>
                <h2 class="card-title">Recent Verifications</h2>
                <p class="card-subtitle">Latest Secure QR authentications and Route B evidence checks</p>
              </div>
              <button type="button" class="btn btn-outline btn-sm" data-jump="history">View all →</button>
            </div>
            ${recentItems.length === 0 ? `
              <p class="card-subtitle">No scans yet — run <strong>Demo 1: Active Event</strong> on the right to test immediately.</p>
            ` : recentItems.map((it) => `
              <div class="clean-row">
                <div class="clean-row-left" style="flex:1.4;">
                  <span class="row-icon-orb ${it.kind === "SECURE QR" ? "orange" : ""}">${it.kind === "SECURE QR" ? "QR" : "CHK"}</span>
                  <div style="min-width:0;">
                    <div style="font-weight:600;font-size:0.86rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(it.title)}</div>
                    <div class="card-subtitle" style="font-size:0.74rem;">${esc(it.meta)}</div>
                  </div>
                </div>
                <div style="width:120px;flex-shrink:0;" class="hidden-mobile">
                  <div class="futuristic-bar" style="height:10px;margin:0;"><div class="futuristic-bar-fill ${it.tone}" style="width:${it.pct}%;"></div></div>
                </div>
                <div style="min-width:175px;text-align:right;flex-shrink:0;">${badge(it.status)}</div>
              </div>
            `).join("")}
          </div>
        </div>

        <!-- Right 1/3 Bento Column: Angle Window & 3 Distinct Demos + Engine Details -->
        <div class="bento-right">
          <div class="bento-card">
            <div class="card-header" style="margin-bottom:0.35rem;">
              <h2 class="card-title">Angle Window &amp; Live Demos</h2>
              <span class="badge badge-slate">θ = 45° ± 5°</span>
            </div>
            <div class="angle-strip" aria-label="Calibrated viewing angles">
              <div class="angle-chip">0°</div>
              <div class="angle-chip">20°</div>
              <div class="angle-chip">35°</div>
              <div class="angle-chip active">45°</div>
              <div class="angle-chip">50°</div>
              <div class="angle-chip">70°</div>
              <div class="angle-chip">85°</div>
            </div>

            <div class="clean-row">
              <div class="clean-row-left">
                <span class="row-icon-orb orange">45°</span>
                <div>
                  <div style="font-weight:600;font-size:0.84rem;">Demo 1 · Active Event Grant</div>
                  <div class="card-subtitle" style="font-size:0.74rem;">Physical photo Secure_01_45</div>
                </div>
              </div>
              <button type="button" id="tool-demo-grant" class="btn btn-primary btn-sm">Run</button>
            </div>

            <div class="clean-row">
              <div class="clean-row-left">
                <span class="row-icon-orb">REV</span>
                <div>
                  <div style="font-weight:600;font-size:0.84rem;">Demo 3 · Revoked QR Denial</div>
                  <div class="card-subtitle" style="font-size:0.74rem;">45° blocked by backend registry</div>
                </div>
              </div>
              <button type="button" id="tool-demo-revoked" class="btn btn-outline btn-sm">Run</button>
            </div>

            <div class="clean-row">
              <div class="clean-row-left">
                <span class="row-icon-orb">RM</span>
                <div>
                  <div style="font-weight:600;font-size:0.84rem;">Demo 2 · Donation Mismatch</div>
                  <div class="card-subtitle" style="font-size:0.74rem;">Test substituted mule account</div>
                </div>
              </div>
              <button type="button" class="btn btn-outline btn-sm" data-jump="donations">Test</button>
            </div>
          </div>

          <div class="bento-card">
            <h2 class="card-title">Engine &amp; Security Specs</h2>
            <p class="card-subtitle" style="margin-bottom:0.65rem;">Verified FYP + TRUSTLENS architecture</p>

            <div class="clean-row">
              <span class="card-subtitle">Object Detector</span>
              <strong style="font-size:0.82rem;">YOLOv10n GPU (3.8 ms)</strong>
            </div>
            <div class="clean-row">
              <span class="card-subtitle">Corner Extraction</span>
              <strong style="font-size:0.82rem;">Finder + Canny Huber</strong>
            </div>
            <div class="clean-row">
              <span class="card-subtitle">Data Module Mask</span>
              <strong style="font-size:0.82rem;">256-bit HMAC-SHA256</strong>
            </div>
            <div class="clean-row">
              <span class="card-subtitle">Standard Readers</span>
              <span class="badge badge-green">0% Read Rate</span>
            </div>
          </div>
        </div>
      </div>
    `;

    const dz = document.getElementById("home-dropzone");
    const fileInput = document.getElementById("home-file-input");
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      const file = e.dataTransfer?.files?.[0];
      if (file) verifyDroppedOrUploadedFile(file);
    });
    fileInput.addEventListener("change", () => {
      const file = fileInput.files?.[0];
      if (file) verifyDroppedOrUploadedFile(file);
    });

    document.getElementById("glow-start-scan-btn").addEventListener("click", () => setTab("scan"));
    document.getElementById("home-btn-upload").addEventListener("click", () => fileInput.click());

    document.getElementById("tool-demo-grant").addEventListener("click", async () => {
      try {
        lastScanResult = await apiFetch("/api/scan/test-sample", {
          method: "POST",
          body: JSON.stringify({ sample_file: "Secure_01_45.jpg" }),
        });
        setTab("scan");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    document.getElementById("tool-demo-revoked").addEventListener("click", async () => {
      try {
        lastScanResult = await apiFetch("/api/scan/test-sample", {
          method: "POST",
          body: JSON.stringify({ sample_file: "Secure_02_45.jpg" }),
        });
        setTab("scan");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    root.querySelectorAll("[data-jump]").forEach((b) => {
      b.addEventListener("click", () => setTab(b.dataset.jump));
    });
  }

  function renderScanResultHtml(res) {
    if (!res) return "";
    const granted = Boolean(res.granted);
    const l1 = res.key_passed;
    const l2 = res.angle_passed;
    const l3 = res.lifecycle_passed;

    return `
      <div class="card" style="border-left: 5px solid ${granted ? "#059669" : "#dc2626"};">
        <div class="card-header">
          <div>
            <h2 class="card-title">${granted ? "ACCESS GRANTED — TRUSTLENS Verified" : "ACCESS DENIED"}</h2>
            <p class="card-subtitle">${esc(res.reason)}</p>
          </div>
          <div class="action-row">
            ${badge(res.result_state)}
            <span class="badge badge-slate">${res.latency_ms} ms</span>
          </div>
        </div>

        <div class="layers-grid">
          <div class="layer-box ${l1 ? "pass" : "fail"}">
            <strong>Layer 1 · Secret Key &amp; Ownership</strong>
            <div class="card-subtitle">${l1 ? "PASSED (Server key unlocked & verified ID)" : "FAILED (No registered key unlocked QR)"}</div>
            <div class="card-subtitle">Standard OpenCV Reader: <strong>${res.standard_decoder_read ? esc(res.standard_decoder_read) : "0% / Blocked"}</strong></div>
          </div>
          <div class="layer-box ${l2 ? "pass" : "fail"}">
            <strong>Layer 2 · Angle Lock (${res.target_angle_deg}° ± ${res.tolerance_deg}°)</strong>
            <div class="card-subtitle">Measured Angle: <strong>${res.measured_angle_deg !== null ? `${res.measured_angle_deg}°` : "N/A"}</strong></div>
            <div class="card-subtitle">${l2 ? "PASSED (Within allowed 40°–50° window)" : "FAILED (Outside 40°–50° window)"}</div>
          </div>
          <div class="layer-box ${l3 ? "pass" : "fail"}">
            <strong>Layer 3 · Backend Registry &amp; Lifecycle</strong>
            <div class="card-subtitle">${l3 ? "PASSED (QR, Publication &amp; Org ACTIVE)" : `FAILED (${esc(res.result_state)})`}</div>
            <div class="card-subtitle">Payload: <span class="mono">${esc(res.payload)}</span></div>
          </div>
        </div>

        ${granted && res.publication ? `
          <div class="donation-box">
            <div class="card-header" style="margin-bottom:0.4rem;">
              <div>
                <strong>${esc(res.publication.title)}</strong>
                <div class="card-subtitle">${esc(res.organisation?.name)} (${esc(res.organisation?.registration_no)}) · ${badge(res.publication.type)}</div>
              </div>
              <span class="mono"><strong>${esc(res.reference_id)}</strong></span>
            </div>
            <p class="card-subtitle" style="margin-bottom:0.5rem;">${esc(res.publication.description)}</p>
            ${res.payment_destination ? `
              <div style="margin-bottom:0.6rem;">
                <strong>Verified Payment Destination:</strong> ${esc(res.payment_destination.provider)} ·
                ${esc(res.payment_destination.account_holder_name)} (<span class="mono">${esc(res.payment_destination.account_reference_masked)}</span>)
                ${badge(res.payment_destination.matching_status)}
              </div>
            ` : ""}
            <div class="action-row">
              <a class="btn btn-primary btn-sm" href="${esc(res.approved_url)}" target="_blank" rel="noopener noreferrer">
                Open Approved Destination URL ↗
              </a>
              <span class="mono">${esc(res.approved_url)}</span>
            </div>
          </div>
        ` : `
          <div class="donation-box" style="background:#fef2f2;border-color:#fecaca;">
            <strong>Protected Payload Withheld:</strong> Destination URL and publication details are hidden unless all 3 security checks pass.
            ${res.publication ? `<div class="card-subtitle" style="margin-top:0.25rem;">Registry Status: ${badge(res.publication.qr_status)} (${esc(res.publication.title)})</div>` : ""}
          </div>
        `}

        ${(res.annotated_preview || res.straightened_preview) ? `
          <div class="vision-grid">
            ${res.annotated_preview ? `
              <div class="vision-frame">
                <div class="card-subtitle" style="margin-bottom:0.35rem;"><strong>YOLOv10n Box + Canny Corners</strong></div>
                <img src="${res.annotated_preview}" alt="Detected QR box and corners">
              </div>
            ` : ""}
            ${res.straightened_preview ? `
              <div class="vision-frame">
                <div class="card-subtitle" style="margin-bottom:0.35rem;"><strong>Perspective Straightened 25×25 Grid</strong></div>
                <img src="${res.straightened_preview}" alt="Perspective rectified QR grid">
              </div>
            ` : ""}
          </div>
        ` : ""}
      </div>
    `;
  }

  function updateGuideOverlay(guide) {
    lastGuide = guide;
    const stage = document.getElementById("cam-stage");
    const banner = document.getElementById("cam-banner-text");
    const dot = document.getElementById("cam-guide-dot");
    const angleTxt = document.getElementById("cam-angle-badge");
    const needle = document.getElementById("angle-needle");
    const holdFill = document.getElementById("hold-progress-fill");
    const canvas = document.getElementById("cam-overlay");
    if (!stage || !canvas) return;

    const color = guide.status_color || "grey";
    stage.className = `cam-stage guide-${color}`;
    if (dot) dot.className = `guide-dot ${color}`;
    if (banner) banner.textContent = guide.message || "Scanning...";
    if (angleTxt) angleTxt.textContent = guide.measured_angle_deg !== null ? `${guide.measured_angle_deg}°` : "—";

    if (needle) {
      if (guide.measured_angle_deg !== null) {
        const pct = Math.max(0, Math.min(100, (guide.measured_angle_deg / 90.0) * 100));
        needle.style.left = `${pct}%`;
        needle.style.display = "block";
      } else {
        needle.style.display = "none";
      }
    }

    const ctx = canvas.getContext("2d");
    const video = document.getElementById("cam-video");
    const cw = (canvas.width = video?.clientWidth || 640);
    const ch = (canvas.height = video?.clientHeight || 480);
    ctx.clearRect(0, 0, cw, ch);

    const strokeMap = { grey: "#94a3b8", red: "#ef4444", yellow: "#f59e0b", green: "#10b981" };
    const stroke = strokeMap[color] || "#94a3b8";

    if (guide.corners_norm && guide.corners_norm.length === 4) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 4;
      ctx.beginPath();
      guide.corners_norm.forEach(([nx, ny], idx) => {
        const px = nx * cw;
        const py = ny * ch;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();
      ctx.stroke();

      const names = ["TL", "TR", "BR", "BL"];
      ctx.font = "bold 13px sans-serif";
      guide.corners_norm.forEach(([nx, ny], idx) => {
        const px = nx * cw;
        const py = ny * ch;
        ctx.fillStyle = stroke;
        ctx.beginPath();
        ctx.arc(px, py, 6, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillText(names[idx], px + 8, py - 6);
      });
    } else if (guide.box_norm) {
      const [x0, y0, x1, y1] = guide.box_norm;
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 3;
      ctx.strokeRect(x0 * cw, y0 * ch, (x1 - x0) * cw, (y1 - y0) * ch);
    }

    if (guide.ready_to_snap) greenStreak += 1;
    else greenStreak = 0;

    if (holdFill) {
      holdFill.style.width = `${Math.min(100, (greenStreak / 3) * 100)}%`;
    }

    const autoSnap = document.getElementById("auto-snap-toggle")?.checked;
    if (autoSnap && greenStreak >= 3) {
      greenStreak = 0;
      snapAndVerify();
    }
  }

  function captureVideoBlob() {
    const video = document.getElementById("cam-video");
    if (!video || !video.videoWidth) return Promise.resolve(null);
    const off = document.createElement("canvas");
    off.width = video.videoWidth;
    off.height = video.videoHeight;
    off.getContext("2d").drawImage(video, 0, 0, off.width, off.height);
    return new Promise((resolve) => off.toBlob(resolve, "image/jpeg", 0.88));
  }

  async function runGuideTick() {
    if (guideBusy || !stream) return;
    guideBusy = true;
    try {
      const blob = await captureVideoBlob();
      if (!blob) return;
      const fd = new FormData();
      fd.append("file", blob, "frame.jpg");
      const guide = await apiFetch("/api/scan/guide", { method: "POST", body: fd });
      updateGuideOverlay(guide);
    } catch {
      // ignore transient frame error
    } finally {
      guideBusy = false;
    }
  }

  async function snapAndVerify() {
    const blob = await captureVideoBlob();
    if (!blob) {
      showToast("Start the camera first, or use Upload / 1-Click Demo Samples.", true);
      return;
    }
    stopCamera();
    const out = document.getElementById("scan-result-slot");
    if (out) out.innerHTML = `<div class="card"><p class="card-subtitle">Authenticating QR with YOLOv10n + Secret Key Store...</p></div>`;
    try {
      const fd = new FormData();
      fd.append("file", blob, "snap.jpg");
      lastScanResult = await apiFetch("/api/scan/verify?source_mode=live_camera", { method: "POST", body: fd });
      render();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function startLiveCamera(facing = currentFacingMode) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("Live stream requires HTTPS or localhost. Tap 'Phone Camera Snap' to capture directly with your phone camera!", true);
      return;
    }
    try {
      stopCamera();
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: facing }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
      } catch {
        stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }
      currentFacingMode = facing;
      const video = document.getElementById("cam-video");
      if (!video) return;
      video.srcObject = stream;
      await video.play();
      guideTimer = setInterval(runGuideTick, 320);
      showToast(`Live CamScanner guidance active (${facing === "environment" ? "Rear" : "Front"} camera).`);
    } catch (err) {
      showToast(`Camera unavailable: ${err.message}. Tap 'Phone Camera Snap' or Upload Photo.`, true);
    }
  }

  async function renderScanTab(root) {
    try {
      cachedSamples = await apiFetch("/api/scan/samples");
    } catch {
      cachedSamples = cachedSamples || { physical_samples: [], issued_qrs: [] };
    }
    const phys = cachedSamples.physical_samples || [];
    const issued = cachedSamples.issued_qrs || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">CamScanner Guided Secure QR Scanner (45° ± 5°)</h1>
            <p class="card-subtitle">
              Red/Yellow/Green guidance uses only outer finder/Canny geometry. Secret keys never leave the server.
            </p>
          </div>
          <div class="action-row">
            <button type="button" id="btn-start-cam" class="btn btn-primary btn-sm">Start Live Camera</button>
            <button type="button" id="btn-flip-cam" class="btn btn-outline btn-sm" title="Switch Front / Rear Camera">Flip Camera</button>
            <button type="button" id="btn-stop-cam" class="btn btn-outline btn-sm">Stop Camera</button>
            <button type="button" id="btn-snap-now" class="btn btn-navy btn-sm">SNAP &amp; VERIFY</button>
            <button type="button" id="btn-native-cam" class="btn btn-outline btn-sm">Phone Camera Snap</button>
            <input id="native-cam-input" class="visually-hidden" type="file" accept="image/*" capture="environment">
          </div>
        </div>

        <div id="cam-stage" class="cam-stage guide-${esc(lastGuide?.status_color || "grey")}">
          <video id="cam-video" autoplay playsinline muted></video>
          <canvas id="cam-overlay"></canvas>
          <div class="cam-banner">
            <span style="display:flex;align-items:center;gap:0.5rem;">
              <span id="cam-guide-dot" class="guide-dot ${esc(lastGuide?.status_color || "grey")}"></span>
              <span id="cam-banner-text">${esc(lastGuide?.message || "Click 'Start Live Camera' or use Upload / Stage Demo Samples below")}</span>
            </span>
            <span id="cam-angle-badge" class="badge badge-slate">${lastGuide?.measured_angle_deg ?? "—"}</span>
          </div>
        </div>

        <div class="angle-gauge-wrap">
          <div style="display:flex;justify-content:space-between;align-items:center;font-size:0.8rem;">
            <span>Viewing Angle Lock Window: <strong>40° to 50°</strong> (Target 45°)</span>
            <label style="display:flex;align-items:center;gap:0.35rem;cursor:pointer;">
              <input id="auto-snap-toggle" type="checkbox" checked> Auto-Snap when Green
            </label>
          </div>
          <div class="angle-track">
            <div class="angle-green-zone" title="Allowed 40°–50° window"></div>
            <div id="angle-needle" class="angle-needle" style="display:none;"></div>
          </div>
          <div class="angle-scale"><span>0°</span><span>15°</span><span>30°</span><span>45°</span><span>60°</span><span>75°</span><span>90°</span></div>
          <div class="hold-progress-wrap"><div id="hold-progress-fill" class="hold-progress-fill"></div></div>
        </div>
      </div>

      <div class="route-split">
        <div class="card">
          <h2 class="card-title" style="margin-bottom:0.5rem;">Upload QR Photo</h2>
          <p class="card-subtitle" style="margin-bottom:0.75rem;">Upload a smartphone photo of any printed TRUSTLENS or standard QR code.</p>
          <form id="upload-scan-form" class="action-row">
            <input id="scan-file-input" type="file" accept="image/*" required style="max-width:100%;flex:1 1 180px;min-width:0;">
            <button type="submit" class="btn btn-primary btn-sm">Verify Photo</button>
          </form>
        </div>

        <div class="card">
          <h2 class="card-title" style="margin-bottom:0.5rem;">1-Click Stage Demo Samples (Real &amp; Simulated)</h2>
          <div class="action-row" style="margin-bottom:0.65rem;">
            ${phys.map((p) => `
              <button type="button" class="btn btn-outline btn-sm phys-sample-btn" data-file="${esc(p.sample_file)}" title="${esc(p.label)}">
                ${esc(p.sample_file.replace(".jpg", ""))} (${esc(p.expected)})
              </button>
            `).join("")}
          </div>
          ${issued.length > 0 ? `
            <div class="action-row">
              <select id="sim-qr-select" style="padding:0.4rem 0.55rem;border:1px solid #cbd5e1;border-radius:8px;max-width:100%;flex:1 1 200px;min-width:0;">
                ${issued.map((q) => `<option value="${esc(q.reference_id)}">${esc(q.reference_id)} (${esc(q.status)}) — ${esc(q.title.slice(0, 32))}</option>`).join("")}
              </select>
              ${[0, 30, 45, 70].map((ang) => `
                <button type="button" class="btn ${ang === 45 ? "btn-primary" : "btn-outline"} btn-sm sim-angle-btn" data-angle="${ang}">Sim ${ang}°</button>
              `).join("")}
            </div>
          ` : ""}
        </div>
      </div>

      <div id="scan-result-slot">${renderScanResultHtml(lastScanResult)}</div>
    `;

    document.getElementById("btn-start-cam").addEventListener("click", () => startLiveCamera(currentFacingMode));

    document.getElementById("btn-flip-cam").addEventListener("click", () => {
      const nextFacing = currentFacingMode === "environment" ? "user" : "environment";
      startLiveCamera(nextFacing);
    });

    document.getElementById("btn-stop-cam").addEventListener("click", () => {
      stopCamera();
      showToast("Camera stopped.");
    });

    document.getElementById("btn-snap-now").addEventListener("click", snapAndVerify);

    const nativeCamInput = document.getElementById("native-cam-input");
    document.getElementById("btn-native-cam").addEventListener("click", () => nativeCamInput?.click());
    nativeCamInput?.addEventListener("change", async () => {
      const file = nativeCamInput.files?.[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      showToast("Authenticating mobile camera capture...");
      try {
        lastScanResult = await apiFetch("/api/scan/verify?source_mode=mobile_camera", { method: "POST", body: fd });
        render();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    document.getElementById("upload-scan-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const file = document.getElementById("scan-file-input").files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      try {
        lastScanResult = await apiFetch("/api/scan/verify?source_mode=upload", { method: "POST", body: fd });
        render();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    root.querySelectorAll(".phys-sample-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          lastScanResult = await apiFetch("/api/scan/test-sample", {
            method: "POST",
            body: JSON.stringify({ sample_file: btn.dataset.file }),
          });
          render();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });

    root.querySelectorAll(".sim-angle-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ref = document.getElementById("sim-qr-select")?.value;
        if (!ref) return;
        try {
          lastScanResult = await apiFetch("/api/scan/test-sample", {
            method: "POST",
            body: JSON.stringify({ reference_id: ref, angle_deg: Number(btn.dataset.angle) }),
          });
          render();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function renderEvidenceResultHtml(res) {
    if (!res) return "";
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Verification Evidence Report</h2>
            <p class="card-subtitle">Type: <strong>${esc(res.submitted_type)}</strong> · Checked ${esc(fmtDate(res.checked_at))}</p>
          </div>
          ${badge(res.result_status)}
        </div>
        ${res.decoded_destination ? `<p class="card-subtitle"><strong>Inspected Target / Decoded Destination (Not Opened):</strong> <span class="mono">${esc(res.decoded_destination)}</span></p>` : ""}
        <div class="donation-box" style="margin-top:0.65rem; background:#f8fafc; border-color:#cbd5e1;">
          <strong>Recommended Action:</strong> ${esc(res.recommended_action)}
        </div>

        <div class="evidence-grid">
          <div class="evidence-box">
            <strong>Matched Fields (${(res.matched_fields || []).length})</strong>
            <ul>${(res.matched_fields || []).length ? res.matched_fields.map((m) => `<li>${esc(m)}</li>`).join("") : "<li>None</li>"}</ul>
          </div>
          <div class="evidence-box">
            <strong>Risk Indicators (${(res.risk_indicators || []).length})</strong>
            <ul>${(res.risk_indicators || []).length ? res.risk_indicators.map((r) => `<li style="color:#991b1b;">${esc(r)}</li>`).join("") : "<li>None detected by defined rules</li>"}</ul>
          </div>
          <div class="evidence-box">
            <strong>Unverified Fields &amp; Scope Limits</strong>
            <ul>${(res.unverified_fields || []).length ? res.unverified_fields.map((u) => `<li>${esc(u)}</li>`).join("") : "<li>None</li>"}</ul>
          </div>
          <div class="evidence-box">
            <strong>Checks &amp; Sources Consulted</strong>
            <ul>${[...(res.checks_performed || []), ...(res.sources_consulted || [])].map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
          </div>
        </div>

        ${(res.official_portals || []).length ? `
          <div class="action-row" style="margin-top:0.85rem;">
            <strong style="font-size:0.82rem;">Verify Manually on Official Portals:</strong>
            ${res.official_portals.map((p) => `<a class="btn btn-outline btn-sm" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.name)} ↗</a>`).join("")}
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderGeneralVerifyTab(root) {
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">General Public Verification (Route B)</h1>
            <p class="card-subtitle">
              Inspect ordinary QR codes, URLs, organisations, or bank/phone numbers. Results report exact evidence and limitations — never misleading "SAFE" badges.
            </p>
          </div>
        </div>

        <form id="general-verify-form" novalidate>
          <div class="form-grid">
            <div class="field">
              <label for="gv-type">Verification Category</label>
              <select id="gv-type">
                <option value="URL">URL / Website Link</option>
                <option value="ORGANISATION">Organisation / Registration No.</option>
                <option value="BANK_OR_PHONE">Bank Account / Phone Number</option>
                <option value="QR">Ordinary QR Image Upload</option>
              </select>
            </div>
            <div class="field" id="gv-value-wrap">
              <label for="gv-value">Enter URL, Organisation, or Account/Phone</label>
              <input id="gv-value" type="text" placeholder="e.g. https://fst.usim.edu.my/cyber-symposium-2026">
            </div>
            <div class="field hidden" id="gv-file-wrap">
              <label for="gv-file">Upload Ordinary QR Image</label>
              <input id="gv-file" type="file" accept="image/*">
            </div>
          </div>
          <div class="action-row" style="margin-top:0.85rem;">
            <button type="submit" class="btn btn-primary">Run Evidence Check</button>
          </div>
        </form>

        <div class="action-row" style="margin-top:1rem; padding-top:0.75rem; border-top:1px solid #e2e8f0;">
          <strong style="font-size:0.8rem;">1-Click Demo Presets:</strong>
          <button type="button" class="btn btn-outline btn-sm gv-preset" data-type="URL" data-val="https://fst.usim.edu.my/cyber-symposium-2026">Verified USIM URL</button>
          <button type="button" class="btn btn-outline btn-sm gv-preset" data-type="URL" data-val="http://maybank2u-bantuan-claim.xyz/login">Suspicious Quishing URL</button>
          <button type="button" class="btn btn-outline btn-sm gv-preset" data-type="URL" data-val="https://example.org">Unlisted External URL</button>
          <button type="button" class="btn btn-outline btn-sm gv-preset" data-type="ORGANISATION" data-val="PPM-019-10-24052021">Peduli Ummah ROS No.</button>
          <button type="button" class="btn btn-outline btn-sm gv-preset" data-type="BANK_OR_PHONE" data-val="164019882341">Flagged Mule Account</button>
          <button type="button" class="btn btn-outline btn-sm gv-preset" data-type="BANK_OR_PHONE" data-val="998877665544">Unlisted Account</button>
        </div>
      </div>

      ${renderEvidenceResultHtml(lastGeneralResult)}
    `;

    const typeSel = document.getElementById("gv-type");
    const valWrap = document.getElementById("gv-value-wrap");
    const fileWrap = document.getElementById("gv-file-wrap");
    typeSel.addEventListener("change", () => {
      const isQr = typeSel.value === "QR";
      valWrap.classList.toggle("hidden", isQr);
      fileWrap.classList.toggle("hidden", !isQr);
    });

    document.getElementById("general-verify-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const t = typeSel.value;
      try {
        if (t === "QR") {
          const file = document.getElementById("gv-file").files[0];
          if (!file) return showToast("Choose an image file first.", true);
          const fd = new FormData();
          fd.append("submitted_type", "QR");
          fd.append("file", file);
          lastGeneralResult = await apiFetch("/api/verify/general", { method: "POST", body: fd });
        } else {
          const val = document.getElementById("gv-value").value.trim();
          if (!val) return showToast("Enter a value to check.", true);
          lastGeneralResult = await apiFetch("/api/verify/general", {
            method: "POST",
            body: JSON.stringify({ submitted_type: t, value: val }),
          });
        }
        render();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    root.querySelectorAll(".gv-preset").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          lastGeneralResult = await apiFetch("/api/verify/general", {
            method: "POST",
            body: JSON.stringify({ submitted_type: btn.dataset.type, value: btn.dataset.val }),
          });
          render();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  async function renderDonationTab(root) {
    try {
      cachedDonations = await apiFetch("/api/verify/donations");
    } catch {
      cachedDonations = cachedDonations || { disclaimer: "", campaigns: [] };
    }
    const campaigns = cachedDonations.campaigns || [];

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Donation Campaign &amp; Payment Destination Integrity Check</h1>
            <p class="card-subtitle">${esc(cachedDonations.disclaimer)}</p>
          </div>
        </div>

        <form id="don-check-form" novalidate>
          <div class="form-grid">
            <div class="field">
              <label for="dc-query">Campaign Reference ID or Title</label>
              <input id="dc-query" type="text" required placeholder="e.g. TL000101" value="TL000101">
            </div>
            <div class="field">
              <label for="dc-acc">Bank Account / Payment Reference Shown on Poster</label>
              <input id="dc-acc" type="text" required placeholder="e.g. 562263541889" value="562263541889">
            </div>
            <div class="field">
              <label for="dc-holder">Account Holder Name (Optional)</label>
              <input id="dc-holder" type="text" placeholder="e.g. Yayasan Peduli Ummah Malaysia">
            </div>
          </div>
          <div class="action-row" style="margin-top:0.85rem;">
            <button type="submit" class="btn btn-primary">Verify Payment Destination Match</button>
            <button type="button" class="btn btn-outline btn-sm dc-preset" data-q="TL000101" data-acc="562263541889">Demo 2A: Genuine Account</button>
            <button type="button" class="btn btn-danger btn-sm dc-preset" data-q="TL000101" data-acc="164019882341">Demo 2B: Substituted Mule Account</button>
            <button type="button" class="btn btn-outline btn-sm dc-preset" data-q="SN-000002" data-acc="562263541889">Demo 3: Revoked Campaign</button>
          </div>
        </form>
      </div>

      ${lastDonationResult ? renderEvidenceResultHtml({
        submitted_type: "DONATION_CAMPAIGN",
        decoded_destination: lastDonationResult.campaign?.approved_url || "",
        checked_at: new Date().toISOString(),
        ...lastDonationResult,
      }) : ""}

      <div class="card">
        <h2 class="card-title" style="margin-bottom:0.75rem;">Registered TRUSTLENS Donation Campaigns</h2>
        <div style="display:flex;flex-direction:column;gap:0.75rem;">
          ${campaigns.map((c) => `
            <div class="item-card">
              <div class="card-header" style="margin-bottom:0;">
                <div>
                  <strong>${esc(c.title)}</strong> · <span class="mono">${esc(c.reference_id || "NO-QR")}</span>
                  <div class="card-subtitle">${esc(c.organisation_name)} (${esc(c.registration_no)})</div>
                </div>
                <div class="action-row">${c.publication_status === (c.qr_status || "PENDING") ? badge(c.publication_status) : `<span class="card-subtitle">Campaign:</span> ${badge(c.publication_status)} <span class="card-subtitle">QR:</span> ${badge(c.qr_status || "PENDING")}`}</div>
              </div>
              <div class="card-subtitle">${esc(c.description)}</div>
              ${c.provider ? `
                <div class="donation-box">
                  <strong>Approved Payment Destination:</strong> ${esc(c.provider)} ·
                  ${esc(c.account_holder_name)} (<span class="mono">${esc(c.account_reference_masked)}</span>) ${badge(c.matching_status)}
                </div>
              ` : ""}
            </div>
          `).join("")}
        </div>
      </div>
    `;

    const submitCheck = async (q, acc, holder = "") => {
      try {
        lastDonationResult = await apiFetch("/api/verify/donation-check", {
          method: "POST",
          body: JSON.stringify({ campaign_query: q, account_reference: acc, account_holder_name: holder }),
        });
        render();
      } catch (err) {
        showToast(err.message, true);
      }
    };

    document.getElementById("don-check-form").addEventListener("submit", (e) => {
      e.preventDefault();
      submitCheck(
        document.getElementById("dc-query").value.trim(),
        document.getElementById("dc-acc").value.trim(),
        document.getElementById("dc-holder").value.trim()
      );
    });

    root.querySelectorAll(".dc-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("dc-query").value = btn.dataset.q;
        document.getElementById("dc-acc").value = btn.dataset.acc;
        submitCheck(btn.dataset.q, btn.dataset.acc);
      });
    });
  }

  async function renderHistoryTab(root) {
    const data = await apiFetch("/api/verify/history");
    const scans = data.secure_scans || [];
    const checks = data.general_checks || [];

    root.innerHTML = `
      <div class="card">
        <h1 class="card-title" style="margin-bottom:0.75rem;">Recent Secure QR Authentications</h1>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Ref ID</th><th>Publication</th><th>Result</th><th>Angle</th><th>Latency</th></tr></thead>
            <tbody>
              ${scans.length ? scans.map((s) => `
                <tr>
                  <td>${esc(fmtDate(s.created_at))}</td>
                  <td class="mono">${esc(s.reference_id_detected || "—")}</td>
                  <td>${esc(s.publication_title || "—")}</td>
                  <td>${badge(s.result_state)}</td>
                  <td>${s.measured_angle_deg !== null ? `${s.measured_angle_deg}°` : "—"}</td>
                  <td>${s.latency_ms} ms</td>
                </tr>
              `).join("") : `<tr><td colspan="6">No scans logged yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom:0.75rem;">Recent General Verification Checks</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Category</th><th>Submitted</th><th>Status</th><th>Sources</th></tr></thead>
            <tbody>
              ${checks.length ? checks.map((c) => `
                <tr>
                  <td>${esc(fmtDate(c.checked_at))}</td>
                  <td>${badge(c.submitted_type)}</td>
                  <td class="mono">${esc(c.submitted_value)}</td>
                  <td>${badge(c.result_status)}</td>
                  <td>${esc(c.source_summary)}</td>
                </tr>
              `).join("") : `<tr><td colspan="5">No general verification checks logged yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.addEventListener("paste", (e) => {
      if (activeTab !== "home" && activeTab !== "scan") return;
      const items = e.clipboardData?.items || [];
      for (const item of items) {
        if (item.type && item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) verifyDroppedOrUploadedFile(file);
          break;
        }
      }
    });
  });

  window.TLPublic = { render, setTab, stopCamera };
})();
