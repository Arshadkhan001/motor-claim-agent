// ---- setup ------------------------------------------------------------------
const sb = supabase.createClient(APP_CONFIG.SUPABASE_URL, APP_CONFIG.SUPABASE_ANON_KEY);
const $ = (id) => document.getElementById(id);
let me = null;

// Escape text before putting it in HTML (stops XSS from user/LLM text)
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => (n == null ? "-" : "INR " + Number(n).toLocaleString("en-IN"));
const say = (id, text, isError = false) => {
  $(id).textContent = text; $(id).classList.toggle("error", isError);
};

async function api(path, options = {}, session = null) {
  if (!session) {
    const { data, error } = await sb.auth.getSession();
    if (error) throw error;
    session = data.session;
  }
  const headers = { ...(options.headers || {}) };
  if (session) headers.Authorization = "Bearer " + session.access_token;
  const res = await fetch(path, { ...options, headers });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `Request failed (${res.status}). Check the backend terminal for details.`);
  return body;
}

// ---- login ------------------------------------------------------------------
$("google-btn").onclick = async () => {
  $("google-btn").disabled = true;
  say("auth-msg", "Opening Google...");
  try {
    const { error } = await sb.auth.signInWithOAuth({ provider: "google", options: { redirectTo: window.location.origin } });
    if (error) throw error;
  } catch (error) {
    say("auth-msg", error.message || "Could not open Google sign-in.", true);
    $("google-btn").disabled = false;
  }
};

$("logout-btn").onclick = async () => {
  const { error } = await sb.auth.signOut();
  if (error) alert("Could not sign out: " + error.message);
};

let authRevision = 0;
sb.auth.onAuthStateChange((_event, session) => {
  const revision = ++authRevision;
  if (!session) return showAuth();
  // Run outside the auth callback; use its session without requesting it again.
  setTimeout(() => {
    if (revision !== authRevision) return;
    enterApp(session, revision).catch((error) => {
      if (revision !== authRevision) return;
      showAuth();
      say("auth-msg", "Could not load your account: " + error.message, true);
    });
  }, 0);
});

function showAuth() {
  me = null; $("app-view").hidden = true; $("auth-view").hidden = false;
  $("google-btn").disabled = false;
  $("mine-list").innerHTML = ""; $("review-list").innerHTML = "";
  $("result").innerHTML = "";
}

async function enterApp(session, revision) {
  if (me && me.id === session.user.id) return;
  $("auth-view").hidden = false;
  say("auth-msg", "Loading your account...");
  const profile = await api("/api/me", {}, session);
  if (revision !== authRevision) return;
  me = profile;
  say("auth-msg", "");
  $("who").textContent = me.email;
  $("review-tab").hidden = me.role !== "reviewer";
  $("auth-view").hidden = true; $("app-view").hidden = false;
  openTab("new");
}

// ---- tabs -------------------------------------------------------------------
document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => openTab(b.dataset.tab)));

function openTab(name) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach((p) => (p.hidden = p.id !== "tab-" + name));
  if (name === "mine") loadMine().catch(e => { $("mine-list").textContent = e.message; });
  if (name === "review") loadQueue().catch(e => { $("review-list").textContent = e.message; });
}

// ---- rendering ----------------------------------------------------------------
const LABEL = { approved: "Approved", needs_review: "Waiting for human review",
  rejected: "Rejected", processing: "Processing" };

function rulesHtml(rules) {
  return `<ul class="rules">${(rules || []).map((r) =>
    `<li class="${r.passed ? "pass" : "fail"}">${esc(r.rule.replaceAll("_", " "))}: ${esc(r.detail)}</li>`
  ).join("")}</ul>`;
}

function claimCard(c, extra = "") {
  const ex = c.extracted || {};
  const docs = (c.documents || []).map((d) =>
    `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.file_name)}</a>`).join("");
  return `<article class="card">
    <div class="card-head">
      <strong>${esc(ex.policy_number || "Policy not found")} · ${esc(ex.incident_type || "claim")}</strong>
      <span class="badge ${c.status}">${LABEL[c.status] || c.status}</span>
    </div>
    <p class="muted">${new Date(c.created_at).toLocaleString()} · Claimed ${money(ex.estimated_amount)}
      ${c.approved_amount ? " · Approved " + money(c.approved_amount) : ""}</p>
    <p>${esc(c.ai_reason)}</p>
    ${c.reviewer_note ? `<p><strong>Reviewer note:</strong> ${esc(c.reviewer_note)}</p>` : ""}
    ${docs ? `<p class="docs">${docs}</p>` : ""}
    <details><summary>See the checks</summary>${rulesHtml(c.rule_results)}
      <p class="muted">Customer wrote: ${esc(c.description)}</p></details>
    ${extra}
  </article>`;
}

// ---- submit -------------------------------------------------------------------
$("submit-btn").onclick = async () => {
  const description = $("description").value.trim();
  const files = $("files").files;
  if (description.length < 20) return say("submit-msg", "Describe what happened (at least 20 characters).", true);
  if (!files.length) return say("submit-msg", "Add at least one proof file.", true);
  if (files.length > 5 || [...files].some(f => f.size > 5 * 1024 * 1024 || !f.size)) {
    return say("submit-msg", "Attach 1–5 non-empty files, each no larger than 5 MB.", true);
  }

  const form = new FormData();
  form.append("description", description);
  for (const f of files) form.append("files", f);

  $("submit-btn").disabled = true;
  say("submit-msg", "Reading your documents. This can take up to a minute...");
  $("result").innerHTML = "";
  try {
    const out = await api("/api/claims", { method: "POST", body: form });
    say("submit-msg", "");
    $("result").innerHTML = claimCard(await api("/api/claims/" + out.id));
    $("description").value = ""; $("files").value = "";
  } catch (e) {
    say("submit-msg", e.message, true);
  } finally {
    $("submit-btn").disabled = false;
  }
};

// ---- lists --------------------------------------------------------------------
async function loadMine() {
  $("mine-list").innerHTML = "<p class='muted'>Loading...</p>";
  const claims = await api("/api/claims");
  $("mine-list").innerHTML = claims.length
    ? claims.map((c) => claimCard(c)).join("")
    : "<p class='muted'>No claims yet. Submit your first one from the New claim tab.</p>";
}

async function loadQueue() {
  $("review-list").innerHTML = "<p class='muted'>Loading...</p>";
  const claims = await api("/api/review/queue");
  $("review-list").innerHTML = claims.length
    ? claims.map((c) => claimCard(c, `
        <label for="note-${c.id}">Note for the customer</label>
        <textarea id="note-${c.id}" rows="2"></textarea>
        <div class="review-actions">
          <button class="btn" onclick="decide('${c.id}','approved')">Approve</button>
          <button class="btn btn-danger" onclick="decide('${c.id}','rejected')">Reject</button>
        </div>`)).join("")
    : "<p class='muted'>Nothing waiting. All claims are decided.</p>";
}

async function decide(id, decision) {
  const note = document.getElementById("note-" + id).value;
  const buttons = document.getElementById("note-" + id).closest("article").querySelectorAll("button");
  buttons.forEach(b => b.disabled = true);
  try {
    await api("/api/review/" + id, { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision, note }) });
    await loadQueue();
  } catch (error) {
    alert(error.message);
  } finally {
    buttons.forEach(b => b.disabled = false);
  }
}
