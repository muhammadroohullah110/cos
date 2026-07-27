/* COS dashboard client: view router, live WebSocket, multi-provider settings,
   configurable engine URL (for split PWA/engine hosting), and PWA install. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  outputTarget: "csv",
  activeRunId: null,
  running: false,
  providers: [],
};

/* ---- engine URL (where the scraping engine lives) ---------------------- */
// Blank => same origin as this page. Set to a remote URL to drive an engine
// running elsewhere (PWA on Hostinger, engine on a VPS).
const engineBase = () => (localStorage.getItem("cos_engine") || "").replace(/\/$/, "");
const api = (path) => engineBase() + path;
function wsUrl() {
  const base = engineBase();
  if (base) return base.replace(/^http/, "ws") + "/ws";
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws`;
}

/* ---- view router ------------------------------------------------------- */

function showView(name) {
  $$(".nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  if (name === "catalog") loadRuns();
  if (name === "config") loadSettings();
  window.scrollTo(0, 0);
}
$$(".nav button").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));

/* ---- toast ------------------------------------------------------------- */

let toastTimer = null;
function toast(msg, kind = "", hint = "") {
  const el = $("#toast");
  el.className = `toast show ${kind}`;
  el.innerHTML = hint ? `${escapeHtml(msg)}<div class="hint">${escapeHtml(hint)}</div>` : escapeHtml(msg);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = "toast"), kind === "err" ? 7000 : 4000);
}

function setStatus(stateName, label) {
  const s = $("#status");
  s.dataset.state = stateName;
  s.querySelector(".label").textContent = label;
}

/* ---- target: output picker + start ------------------------------------- */

$("#seg-output").addEventListener("click", (e) => {
  const opt = e.target.closest(".opt");
  if (!opt) return;
  $$("#seg-output .opt").forEach((o) => o.classList.toggle("on", o === opt));
  state.outputTarget = opt.dataset.target;
});

state.website = "any";
$("#seg-website").addEventListener("click", (e) => {
  const opt = e.target.closest(".opt");
  if (!opt) return;
  $$("#seg-website .opt").forEach((o) => o.classList.toggle("on", o === opt));
  state.website = opt.dataset.website;
});

function collectFilters() {
  const num = (id) => {
    const v = parseFloat($(id).value);
    return Number.isFinite(v) ? v : null;
  };
  return {
    website: state.website,
    min_rating: num("#f-minrating"),
    max_rating: num("#f-maxrating"),
    min_reviews: num("#f-minreviews"),
    max_reviews: num("#f-maxreviews"),
    require_phone: $("#f-phone").checked,
    require_email: $("#f-email").checked,
  };
}

$("#btn-start").addEventListener("click", async () => {
  const keyword = $("#in-keyword").value.trim();
  const location = $("#in-location").value.trim();
  if (!keyword || !location) {
    toast("Enter a business type and a location.", "err");
    return;
  }
  const body = {
    keyword, location,
    max_results: parseInt($("#in-max").value, 10) || 300,
    enrich: $("#in-enrich").checked,
    export_targets: [state.outputTarget],
    filters: collectFilters(),
  };
  let res;
  try {
    res = await fetch(api("/api/runs"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    toast("Could not reach the engine.", "err", "Check the Engine URL in Config.");
    return;
  }
  if (!res.ok) {
    const err = await res.json();
    toast(err.user_message || err.error || "Could not start.", "err", err.hint || "");
    return;
  }
  resetLive(keyword, location);
  showView("acquire");
});

/* ---- live view --------------------------------------------------------- */

function resetLive(keyword, location) {
  state.running = true;
  $("#acquire-title").textContent = `Sweeping for ${keyword}.`;
  $("#acquire-sub").textContent = `${location} — each cell is a search tile.`;
  $("#m-tiles").textContent = "0/0";
  $("#m-unique").textContent = "0";
  $("#m-enriched").textContent = "0";
  $("#m-emails").textContent = "0";
  $("#feed").innerHTML = "";
  $("#btn-view-results").style.display = "none";
  $("#btn-cancel").disabled = false;
  buildCoverage(0);
  setStatus("running", "ACQUIRING");
}

function buildCoverage(n) {
  const grid = $("#coverage");
  const cols = Math.max(3, Math.ceil(Math.sqrt(Math.max(n, 1))));
  grid.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
  grid.innerHTML = "";
  const cells = Math.max(n, cols * cols);
  for (let i = 0; i < cells; i++) {
    const c = document.createElement("div");
    c.className = "cell";
    grid.appendChild(c);
  }
}

function paintCoverage(done, total) {
  const cells = $$("#coverage .cell");
  if (total > cells.length) buildCoverage(total);
  $$("#coverage .cell").forEach((c, i) => {
    c.classList.remove("scan", "done");
    if (i < done) c.classList.add("done");
    else if (i === done) c.classList.add("scan");
  });
}

function feedLine(html) {
  const feed = $("#feed");
  const line = document.createElement("div");
  line.className = "line";
  line.innerHTML = `<span class="t">${new Date().toLocaleTimeString()}</span> &nbsp; ${html}`;
  feed.prepend(line);
  while (feed.children.length > 120) feed.removeChild(feed.lastChild);
}

$("#btn-cancel").addEventListener("click", async () => {
  await fetch(api("/api/runs/cancel"), { method: "POST" });
  toast("Aborting after the current tile…");
  $("#btn-cancel").disabled = true;
});
$("#btn-view-results").addEventListener("click", () => showView("catalog"));

/* ---- WebSocket: live events ------------------------------------------- */

function connectWs() {
  let ws;
  try {
    ws = new WebSocket(wsUrl());
  } catch (e) {
    setTimeout(connectWs, 3000);
    return;
  }
  ws.onmessage = (ev) => handleEvent(JSON.parse(ev.data));
  ws.onclose = () => setTimeout(connectWs, 1500);
}

function handleEvent(e) {
  const d = e.data || {};
  switch (e.topic) {
    case "run.started":
      state.activeRunId = e.run_id;
      feedLine(`run <b>${e.run_id}</b> started`);
      break;
    case "tile.done":
      $("#m-tiles").textContent = `${d.done}/${d.total}`;
      $("#m-unique").textContent = d.unique;
      paintCoverage(d.done, d.total);
      break;
    case "lead.found":
      $("#m-unique").textContent = d.unique;
      feedLine(`lead <b>${escapeHtml(d.name)}</b>`);
      break;
    case "enrich.started":
      setStatus("enriching", "ENRICHING");
      feedLine(`enriching <b>${d.total}</b> websites…`);
      break;
    case "enrich.progress":
      $("#m-enriched").textContent = d.enriched;
      $("#m-emails").textContent = d.emails;
      break;
    case "run.finished":
      state.running = false;
      finishRun(d);
      break;
    case "run.failed":
      state.running = false;
      setStatus("failed", "FAILED");
      toast(d.user_message || d.detail || "Run failed.", "err", d.hint || "");
      $("#btn-cancel").disabled = true;
      break;
  }
}

function finishRun(d) {
  const r = d.report || {};
  if ((d.status || "completed") === "cancelled") {
    setStatus("idle", "IDLE");
    feedLine("run cancelled");
  } else {
    setStatus("done", "COMPLETE");
    feedLine(`done — <b>${r.unique}</b> leads, <b>${r.emails_found}</b> emails`);
    toast(`Done — ${r.unique} leads, ${r.emails_found} emails found.`, "ok");
  }
  $("#btn-cancel").disabled = true;
  $("#btn-view-results").style.display = "";
  if (state.activeRunId) autoExport(state.activeRunId);
}

async function autoExport(runId) {
  if (state.outputTarget === "gsheets") {
    const res = await fetch(api(`/api/runs/${runId}/export`), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target: "gsheets" }),
    });
    const data = await res.json();
    if (res.ok) toast(`Exported ${data.count} leads → ${data.location}`, "ok");
    else toast(data.user_message || "Sheet export failed.", "err", data.hint || "");
  }
  // CSV: the user downloads it from the Catalog (works for remote engines too).
}

/* ---- catalog ----------------------------------------------------------- */

async function loadRuns() {
  let runs;
  try { runs = await (await fetch(api("/api/runs"))).json(); }
  catch (e) { toast("Could not reach the engine.", "err", "Check the Engine URL in Config."); return; }
  const sel = $("#sel-run");
  sel.innerHTML = "";
  if (!runs.length) {
    $("#catalog-empty").style.display = "";
    $("#leads-body").innerHTML = "";
    $("#catalog-count").textContent = "";
    return;
  }
  $("#catalog-empty").style.display = "none";
  runs.forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.run_id;
    opt.textContent = `${r.options.keyword} @ ${r.options.location} — ${r.unique} leads [${r.status}]`;
    sel.appendChild(opt);
  });
  loadLeads(sel.value);
}

$("#sel-run").addEventListener("change", (e) => loadLeads(e.target.value));
$("#filter").addEventListener("input", renderLeads);

let currentLeads = [];
async function loadLeads(runId) {
  state.activeRunId = runId;
  currentLeads = await (await fetch(api(`/api/runs/${runId}/leads`))).json();
  renderLeads();
}

function renderLeads() {
  const q = $("#filter").value.toLowerCase();
  const rows = currentLeads
    .filter((r) => !q || `${r.name} ${r.category} ${r.email} ${r.address}`.toLowerCase().includes(q))
    .sort((a, b) => (parseFloat(b.score) || 0) - (parseFloat(a.score) || 0));
  $("#catalog-count").textContent = `${rows.length} / ${currentLeads.length} leads`;
  const body = $("#leads-body");
  body.innerHTML = "";
  rows.forEach((r) => {
    const socials = ["facebook", "instagram", "linkedin", "twitter", "youtube", "tiktok"]
      .filter((k) => r[k]).length;
    const score = r.score ? Math.round(parseFloat(r.score) * 100) : 0;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td data-l="Score"><span class="pill${score >= 60 ? "" : " none"}">${score}</span></td>
      <td data-l="Name">${escapeHtml(r.name)}</td>
      <td data-l="Category">${escapeHtml(r.category)}</td>
      <td data-l="Phone">${escapeHtml(r.phone_e164 || r.phone)}</td>
      <td data-l="Email">${r.email ? `<a href="mailto:${escapeHtml(r.email)}">${escapeHtml(r.email)}</a>` : "—"}</td>
      <td data-l="WhatsApp">${r.whatsapp ? `<a href="${escapeHtml(r.whatsapp)}" target="_blank" rel="noopener">chat</a>` : "—"}</td>
      <td data-l="Website">${r.website ? `<a href="${escapeHtml(r.website)}" target="_blank" rel="noopener">site</a>` : "—"}</td>
      <td data-l="Rating">${r.rating || "—"}</td>
      <td data-l="Socials">${socials ? `<span class="pill">${socials}</span>` : `<span class="pill none">0</span>`}</td>`;
    body.appendChild(tr);
  });
}

$("#btn-export-csv").addEventListener("click", () => {
  if (!state.activeRunId) return;
  // Download in the browser — works whether the engine is local or remote.
  const a = document.createElement("a");
  a.href = api(`/api/runs/${state.activeRunId}/export.csv`);
  a.download = `cos-${state.activeRunId}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast("Downloading CSV…", "ok");
});
$("#btn-export-sheets").addEventListener("click", async () => {
  if (!state.activeRunId) return;
  const res = await fetch(api(`/api/runs/${state.activeRunId}/export`), {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target: "gsheets" }),
  });
  const data = await res.json();
  if (res.ok) toast(`Exported ${data.count} leads → ${data.location}`, "ok");
  else toast(data.user_message || data.error || "Export failed.", "err", data.hint || "");
});

/* ---- config: providers + settings + engine URL ------------------------ */

async function loadProviders() {
  try { state.providers = await (await fetch(api("/api/providers"))).json(); }
  catch (e) { state.providers = []; }
  const sel = $("#cfg-provider");
  sel.innerHTML = "";
  state.providers.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.label;
    sel.appendChild(opt);
  });
}

function providerById(id) {
  return state.providers.find((p) => p.id === id);
}

function applyProviderUI(id) {
  const p = providerById(id);
  if (!p) return;
  // model suggestions
  const dl = $("#model-suggestions");
  dl.innerHTML = "";
  (p.models || []).forEach((m) => {
    const o = document.createElement("option");
    o.value = m;
    dl.appendChild(o);
  });
  $("#cfg-model").placeholder = p.default_model || "default";
  $("#provider-note").textContent = p.note || "";
  $("#field-baseurl").style.display = p.editable_base ? "" : "none";
  $("#field-aikey").style.display = p.needs_key ? "" : "none";
}

$("#cfg-provider").addEventListener("change", (e) => applyProviderUI(e.target.value));

async function loadSettings() {
  if (!state.providers.length) await loadProviders();
  let s;
  try { s = await (await fetch(api("/api/settings"))).json(); }
  catch (e) { toast("Could not reach the engine.", "err", "Check the Engine URL below."); return; }

  $("#cfg-provider").value = s.ai.provider || "anthropic";
  applyProviderUI(s.ai.provider || "anthropic");
  $("#cfg-model").value = s.ai.model || "";
  $("#cfg-baseurl").value = s.ai.base_url || "";
  $("#cfg-aikey").value = "";
  $("#cfg-aikey").placeholder = s.ai.api_key === "***set***" ? "•••• key saved ••••" : "your key";
  $("#ai-state").textContent = s.ai.enabled ? "AI features ON" : "AI features off";

  $("#cfg-creds").value = (s.export && s.export.gsheets_credentials_file) || "";
  $("#cfg-sheeturl").value = (s.export && s.export.gsheets_spreadsheet_url) || "";
  $("#cfg-min").value = s.pacing.min_delay_s;
  $("#cfg-max").value = s.pacing.max_delay_s;
  $("#sa-email").textContent = s.gsheets_service_account || "— save the JSON filename first —";
  $("#cfg-engine").value = localStorage.getItem("cos_engine") || "";
}

$("#btn-save-ai").addEventListener("click", async () => {
  const provider = $("#cfg-provider").value;
  const p = providerById(provider);
  const key = $("#cfg-aikey").value.trim();
  const ai = { provider, model: $("#cfg-model").value.trim(), base_url: $("#cfg-baseurl").value.trim() };
  if (key) ai.api_key = key;
  await postSettings({ ai });
  $("#cfg-aikey").value = "";
  toast(p && p.needs_key && !key && p.default_model !== "" ? "Saved. Add a key to enable it." : "AI settings saved.", "ok");
  loadSettings();
});
$("#btn-test-ai").addEventListener("click", async () => {
  toast("Testing connection…");
  const res = await fetch(api("/api/settings/test-ai"), { method: "POST" });
  const data = await res.json();
  toast(data.message, data.ok ? "ok" : "err");
});
$("#btn-clear-ai").addEventListener("click", async () => {
  await postSettings({ ai: { clear_key: true } });
  toast("API key removed.");
  loadSettings();
});
$("#btn-save-sheets").addEventListener("click", async () => {
  const data = await postSettings({
    export: {
      gsheets_credentials_file: $("#cfg-creds").value.trim(),
      gsheets_spreadsheet_url: $("#cfg-sheeturl").value.trim(),
    },
  });
  if (data.gsheets_service_account) $("#sa-email").textContent = data.gsheets_service_account;
  toast("Google Sheets setup saved.", "ok");
});
$("#btn-save-pacing").addEventListener("click", async () => {
  await postSettings({
    pacing: {
      min_delay_s: parseFloat($("#cfg-min").value),
      max_delay_s: parseFloat($("#cfg-max").value),
    },
  });
  toast("Pacing saved.", "ok");
});
$("#btn-save-engine").addEventListener("click", () => {
  const url = $("#cfg-engine").value.trim().replace(/\/$/, "");
  if (url) localStorage.setItem("cos_engine", url);
  else localStorage.removeItem("cos_engine");
  toast("Connection saved. Reconnecting…", "ok");
  connectWs();
  loadRuns();
});

async function postSettings(payload) {
  const res = await fetch(api("/api/settings"), {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return res.json();
}

/* ---- utils ------------------------------------------------------------- */

function escapeHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---- theme (light / dark) --------------------------------------------- */

const THEME_COLORS = { dark: "#0A1413", light: "#EAF1EE" };

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  let meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", THEME_COLORS[theme]);
}

function initTheme() {
  const stored = localStorage.getItem("cos_theme");
  const system = window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  applyTheme(stored || system);
}

$("#theme-toggle").addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  localStorage.setItem("cos_theme", next);
  applyTheme(next);
});

initTheme();

/* ---- boot -------------------------------------------------------------- */

$("#in-enrich").addEventListener("change", (e) => {
  $("#enrich-label").textContent = e.target.checked
    ? "Visit each website for emails & socials"
    : "Skip — Google Maps fields only";
});

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () =>
    navigator.serviceWorker.register("/sw.js").catch(() => {}));
}

connectWs();
buildCoverage(9);
