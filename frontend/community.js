(() => {
  const { esc, showToast, apiFetch, badge, fmtDate, state } = window.TL;

  const SESSION_KEY = "trustlens_awareness_session";
  let sessionToken = localStorage.getItem(SESSION_KEY) || "";
  if (!sessionToken) {
    sessionToken = "sess_" + Math.random().toString(36).slice(2, 12);
    localStorage.setItem(SESSION_KEY, sessionToken);
  }

  let cachedModules = null;
  let activeModIdx = 0;
  let quizStage = "LEARN"; // LEARN (Simulation) -> POST (Test) -> RESULTS (Score)
  let postResult = null;
  let lastReportNotice = "";

  async function renderReportTab(root) {
    let myReports = [];
    if (state.user) {
      try {
        const res = await apiFetch("/api/reports/my");
        myReports = res.reports || [];
      } catch {
        myReports = [];
      }
    }

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Report Suspicious QR, Link or Campaign (Module 9)</h1>
            <p class="card-subtitle">
              Help alert moderators about quishing posters, substituted bank accounts, or impersonated organisations.
              Reports are treated as signals pending verification, never published automatically as confirmed accusations.
            </p>
          </div>
          <button type="button" id="btn-prefill-report" class="btn btn-outline btn-sm">1-Click Demo Quishing Prefill</button>
        </div>

        ${lastReportNotice ? `
          <div class="donation-box" style="margin-bottom:0.85rem;">
            <strong>Report Submitted:</strong> ${esc(lastReportNotice)}
          </div>
        ` : ""}

        <form id="public-report-form" novalidate>
          <div class="form-grid">
            <div class="field">
              <label for="rep-type">Target Type</label>
              <select id="rep-type" required>
                <option value="URL">Suspicious URL / Quishing Link</option>
                <option value="QR">QR Code / Poster Reference</option>
                <option value="DONATION_CAMPAIGN">Donation Campaign</option>
                <option value="BANK_ACCOUNT">Bank Account / Phone</option>
                <option value="ORGANISATION">Organisation Impersonation</option>
              </select>
            </div>
            <div class="field">
              <label for="rep-category">Category</label>
              <select id="rep-category" required>
                <option value="QUISHING">QR Phishing (Quishing)</option>
                <option value="PAYMENT_SUBSTITUTION">Payment Destination Substitution</option>
                <option value="FAKE_CHARITY">Fake / Unauthorised Charity</option>
                <option value="IMPERSONATION">Organisation Impersonation</option>
                <option value="EXPIRED_OR_CLONED">Revoked / Cloned Poster</option>
              </select>
            </div>
            <div class="field full">
              <label for="rep-ref">Target Reference (URL, QR Ref ID like TL000101, or Bank Account)</label>
              <input id="rep-ref" type="text" required placeholder="e.g. http://maybank2u-bantuan-claim.xyz/login or TL000101" data-error="rep-ref-err">
              <div id="rep-ref-err" class="error-msg">Error: Enter the target URL, QR reference, or account.</div>
            </div>
            <div class="field full">
              <label for="rep-expl">Explanation &amp; Where It Was Observed</label>
              <textarea id="rep-expl" required minlength="8" placeholder="Describe what happened, where the poster/link appeared, and any suspicious details..." data-error="rep-expl-err"></textarea>
              <div id="rep-expl-err" class="error-msg">Error: Enter at least 8 characters describing the issue.</div>
            </div>
            <div class="field full">
              <label for="rep-file">Attach Screenshot / Photo Evidence (Optional)</label>
              <input id="rep-file" type="file" accept="image/*,.pdf,.txt">
            </div>
          </div>
          <div class="action-row" style="margin-top:0.85rem;">
            <button type="submit" class="btn btn-primary">Submit Report to Moderators</button>
          </div>
        </form>
      </div>

      ${state.user ? `
        <div class="card">
          <h2 class="card-title" style="margin-bottom:0.75rem;">My Submitted Reports</h2>
          ${myReports.length === 0 ? `<p class="card-subtitle">You have not submitted any reports yet.</p>` : `
            <div class="table-wrap">
              <table>
                <thead><tr><th>ID</th><th>Type</th><th>Target</th><th>Status</th><th>Moderator Notes</th><th>Submitted</th></tr></thead>
                <tbody>
                  ${myReports.map((r) => `
                    <tr>
                      <td>#${r.report_id}</td>
                      <td>${badge(r.target_type)}</td>
                      <td class="mono">${esc(r.target_reference)}</td>
                      <td>${badge(r.status)}</td>
                      <td>${esc(r.moderator_notes || "Pending review")}</td>
                      <td>${esc(fmtDate(r.created_at))}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          `}
        </div>
      ` : `
        <div class="card">
          <p class="card-subtitle">Sign in as a Public User (e.g. via Demo Switcher → Nurul Huda) to track your submitted report statuses.</p>
        </div>
      `}
    `;

    document.getElementById("btn-prefill-report").addEventListener("click", () => {
      document.getElementById("rep-type").value = "URL";
      document.getElementById("rep-category").value = "QUISHING";
      document.getElementById("rep-ref").value = "http://maybank2u-bantuan-claim.xyz/login";
      document.getElementById("rep-expl").value = "Poster pasted near campus bus stop claiming RM300 student aid; QR redirects to insecure .xyz banking lookalike.";
    });

    document.getElementById("public-report-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!e.target.reportValidity()) return;
      const fd = new FormData();
      fd.append("target_type", document.getElementById("rep-type").value);
      fd.append("category", document.getElementById("rep-category").value);
      fd.append("target_reference", document.getElementById("rep-ref").value.trim());
      fd.append("explanation", document.getElementById("rep-expl").value.trim());
      const file = document.getElementById("rep-file").files[0];
      if (file) fd.append("file", file);
      try {
        const res = await apiFetch("/api/reports", { method: "POST", body: fd });
        lastReportNotice = `Report #${res.report.report_id} recorded (${res.report.status}). ${res.notice}`;
        showToast(`Report #${res.report.report_id} submitted.`);
        await renderReportTab(root);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  function renderQuizQuestionsHtml(mod, prefix) {
    return (mod.questions || []).map((q, qi) => `
      <div class="item-card" style="margin-bottom:0.75rem;">
        <strong>Q${qi + 1}. ${esc(q.prompt)}</strong>
        <div style="display:flex;flex-direction:column;gap:0.35rem;margin-top:0.4rem;">
          ${q.options.map((opt, oi) => `
            <label style="display:flex;align-items:center;gap:0.5rem;cursor:pointer;font-size:0.86rem;">
              <input type="radio" name="${prefix}-q-${qi}" value="${oi}" required>
              <span>${esc(opt)}</span>
            </label>
          `).join("")}
        </div>
      </div>
    `).join("");
  }

  function collectQuizAnswers(formEl, prefix, count) {
    const ans = {};
    for (let i = 0; i < count; i += 1) {
      const checked = formEl.querySelector(`input[name="${prefix}-q-${i}"]:checked`);
      if (checked) ans[String(i)] = Number(checked.value);
    }
    return ans;
  }

  async function renderAwarenessTab(root) {
    if (!cachedModules) {
      const res = await apiFetch("/api/awareness/modules");
      cachedModules = res.modules || [];
    }
    let summary = null;
    try {
      summary = await apiFetch(`/api/awareness/summary?session_token=${encodeURIComponent(sessionToken)}`);
    } catch {
      summary = { aggregate: {}, my_results: [] };
    }

    const mod = cachedModules[activeModIdx];
    if (!mod) {
      root.innerHTML = `<div class="card"><p class="card-subtitle">No awareness modules available.</p></div>`;
      return;
    }

    const agg = summary.aggregate || {};

    const STAGE_LABELS = { LEARN: "Simulation", POST: "Test", RESULTS: "Score" };

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h1 class="card-title">Digital Safety &amp; Quishing Awareness Lab (Module 10 · Demo 5)</h1>
            <p class="card-subtitle">Complete Interactive Scam Simulations → Test → View Score &amp; Explanations.</p>
          </div>
          <div class="filter-bar">
            ${cachedModules.map((m, idx) => `
              <button type="button" class="filter-pill ${idx === activeModIdx ? "active" : ""}" data-mod-idx="${idx}">
                ${esc(m.title)}
              </button>
            `).join("")}
          </div>
        </div>

        <div class="kpi-grid" style="margin-bottom:0.85rem;">
          <div class="kpi-card">
            <div class="kpi-label">Active Stage</div>
            <div class="kpi-value" style="font-size:1.25rem;">${esc(STAGE_LABELS[quizStage] || quizStage)}</div>
            <div class="kpi-note">Simulation → Test → Score</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Your Latest Score</div>
            <div class="kpi-value">${postResult ? `${postResult.score} / ${postResult.max_score}` : "—"}</div>
            <div class="kpi-note">${postResult ? `${postResult.pct}% accuracy` : "Take the test to get your score"}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Platform Avg Score</div>
            <div class="kpi-value">${agg.avg_post_pct ?? 0}%</div>
            <div class="kpi-note">Across completed awareness tests</div>
          </div>
        </div>

        <div class="action-row" style="margin-bottom:1rem;">
          <button type="button" class="btn btn-sm ${quizStage === "LEARN" ? "btn-navy" : "btn-outline"}" data-stage="LEARN">1. Simulation &amp; Checklist</button>
          <button type="button" class="btn btn-sm ${quizStage === "POST" ? "btn-navy" : "btn-outline"}" data-stage="POST">2. Test</button>
          <button type="button" class="btn btn-sm ${quizStage === "RESULTS" ? "btn-navy" : "btn-outline"}" data-stage="RESULTS">3. Score</button>
        </div>

        ${quizStage === "LEARN" ? `
          <div style="display:flex;flex-direction:column;gap:0.85rem;">
            ${(mod.simulations || []).map((s) => `
              <div class="item-card" style="border-left:4px solid #d97706;">
                <strong>${esc(s.title)}</strong>
                <p class="card-subtitle">${esc(s.scenario)}</p>
                <div class="evidence-box" style="background:#fffbeb;border-color:#fde68a;">
                  <strong>Key Red Flags &amp; Defenses:</strong>
                  <ul>${(s.red_flags || []).map((rf) => `<li>${esc(rf)}</li>`).join("")}</ul>
                </div>
              </div>
            `).join("")}
            <div class="donation-box">
              <strong>Safe Verification Checklist:</strong>
              <ul style="margin:0.4rem 0 0;padding-left:1.2rem;">
                ${(mod.checklist || []).map((c) => `<li>${esc(c)}</li>`).join("")}
              </ul>
            </div>
            <div>
              <button type="button" id="btn-go-post" class="btn btn-primary">Proceed to Test →</button>
            </div>
          </div>
        ` : ""}

        ${quizStage === "POST" ? `
          <form id="post-quiz-form">
            <p class="card-subtitle" style="margin-bottom:0.75rem;">Answer these ${mod.max_score} scenario questions to check your understanding:</p>
            ${renderQuizQuestionsHtml(mod, "post")}
            <button type="submit" class="btn btn-primary">Submit Test &amp; View Score</button>
          </form>
        ` : ""}

        ${quizStage === "RESULTS" ? `
          <div>
            ${!postResult ? `<p class="card-subtitle">Complete the Test first to view your score and explanations.</p>` : `
              <div class="kpi-card" style="border-color:#a7f3d0;background:#ecfdf5;margin-bottom:0.85rem;">
                <div class="kpi-label">Your Test Score</div>
                <div class="kpi-value">${postResult.score} / ${postResult.max_score} (${postResult.pct}%)</div>
                <div class="kpi-note">Review the question-by-question explanations below.</div>
              </div>
              ${postResult.feedback ? `
                <h2 class="card-title" style="margin-bottom:0.5rem;">Question-by-Question Explanations</h2>
                <div style="display:flex;flex-direction:column;gap:0.5rem;">
                  ${postResult.feedback.map((f) => `
                    <div class="layer-box ${f.is_correct ? "pass" : "fail"}">
                      <strong>Q${f.index + 1}: ${f.is_correct ? "Correct" : "Incorrect"}</strong>
                      <div class="card-subtitle">${esc(f.explanation)}</div>
                    </div>
                  `).join("")}
                </div>
              ` : ""}
            `}
          </div>
        ` : ""}
      </div>
    `;

    root.querySelectorAll("[data-mod-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeModIdx = Number(btn.dataset.modIdx);
        quizStage = "LEARN";
        postResult = null;
        renderAwarenessTab(root);
      });
    });

    root.querySelectorAll("[data-stage]").forEach((btn) => {
      btn.addEventListener("click", () => {
        quizStage = btn.dataset.stage;
        renderAwarenessTab(root);
      });
    });

    document.getElementById("btn-go-post")?.addEventListener("click", () => {
      quizStage = "POST";
      renderAwarenessTab(root);
    });

    document.getElementById("post-quiz-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const answers = collectQuizAnswers(e.target, "post", mod.max_score);
      if (Object.keys(answers).length < mod.max_score) {
        return showToast("Please answer all questions.", true);
      }
      try {
        postResult = await apiFetch("/api/awareness/submit", {
          method: "POST",
          body: JSON.stringify({ module_id: mod.module_id, stage: "POST", answers, session_token: sessionToken }),
        });
        quizStage = "RESULTS";
        showToast(`Test score: ${postResult.score}/${postResult.max_score} (${postResult.pct}%)`);
        renderAwarenessTab(root);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  async function renderTab(tab, root) {
    if (tab === "report") await renderReportTab(root);
    else if (tab === "awareness") await renderAwarenessTab(root);
  }

  window.TLCommunity = { renderTab };
})();
