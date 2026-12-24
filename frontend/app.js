"use strict";
// Apple keyboards say ⌘, every other OS says Ctrl. navigator.platform can be "" or absent: then Ctrl.
const MOD = /Mac|iPhone|iPad|iPod/.test(navigator.platform || "") ? "⌘" : "Ctrl ";
/* never fail silently to a blank page */
function __fatalBanner(msg) {
  let el = document.getElementById("__fatal");
  if (!el) {
    el = document.createElement("div");
    el.id = "__fatal";
    el.style.cssText = "position:fixed;left:0;right:0;top:0;z-index:999;background:#331b1d;color:#f2726f;font:13px/1.5 -apple-system,sans-serif;padding:12px 16px;border-bottom:1px solid #f2726f";
    document.body && document.body.appendChild(el);
  }
  el.textContent = "job cache error: " + msg + "  — press " + MOD + "⇧R to hard-reload.";
}
window.addEventListener("error", (e) => __fatalBanner(e.message || String(e.error)));
window.addEventListener("unhandledrejection", (e) => __fatalBanner(String(e.reason && e.reason.message || e.reason)));
/* ═══════════════════════════════════════════════════════════════════════════
   job cache — dashboard client
   Pages render into #view; chrome (sidebar) + overlays (palette, modal, ws,
   toaster) persist. Keyboard-first, learns from your decisions.
   ═══════════════════════════════════════════════════════════════════════════ */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const api = (p, opts) => fetch(p, opts).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// Only absolute http(s) links reach href/src/window.open: a stored or imported URL can be
// javascript:, data: or //host. URL() parses the way browsers do (tabs, case, controls).
const safeUrl = (u) => { try { const x = new URL(String(u == null ? "" : u).trim()); return /^https?:$/.test(x.protocol) ? x.href : ""; } catch (e) { return ""; } };
// Tokens like "materials_ready" -> "materials ready". Escaped, because the
// values can come from an imported file and always end up inside HTML.
const rawLabel = (s) => String(s || "").replace(/_/g, " ");   // for text that's escaped later
const label = (s) => esc(rawLabel(s));
const pct = (v) => Math.round((v || 0) * 100);

/* ── icons (drawn SVG, single stroke) ──────────────────────────────────── */
const V = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICONS = {
  sidebar: V('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>'),
  overview: V('<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>'),
  jobs: V('<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M3 12h18"/>'),
  queue: V('<path d="M3 8l9-5 9 5-9 5-9-5Z"/><path d="M3 12l9 5 9-5"/><path d="M3 16l9 5 9-5"/>'),
  applications: V('<path d="M22 3 11 14"/><path d="M22 3l-7 18-4-8-8-4 19-6Z"/>'),
  insights: V('<path d="M4 20V4"/><path d="M4 20h16"/><path d="M8 16v-4M13 16V8M18 16v-6"/>'),
  profile: V('<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>'),
  settings: V('<path d="M9.594 3.94c.09-.542.56-.94 1.11-.94h2.593c.55 0 1.02.398 1.11.94l.213 1.281c.063.374.313.686.645.87.074.04.147.083.22.127.324.196.72.257 1.075.124l1.217-.456a1.125 1.125 0 0 1 1.37.49l1.296 2.247a1.125 1.125 0 0 1-.26 1.431l-1.003.827c-.293.24-.438.613-.431.992a6.759 6.759 0 0 1 0 .255c-.007.378.138.75.43.991l1.005.827c.424.35.534.955.26 1.43l-1.298 2.247a1.125 1.125 0 0 1-1.369.491l-1.217-.456c-.355-.133-.75-.072-1.076.124a6.57 6.57 0 0 1-.22.128c-.331.183-.581.495-.644.869l-.213 1.28c-.09.543-.56.941-1.11.941h-2.594c-.55 0-1.02-.398-1.11-.94l-.213-1.281c-.062-.374-.312-.686-.644-.87a6.52 6.52 0 0 1-.22-.127c-.325-.196-.72-.257-1.076-.124l-1.217.456a1.125 1.125 0 0 1-1.369-.49l-1.297-2.247a1.125 1.125 0 0 1 .26-1.431l1.004-.827c.292-.24.437-.613.43-.991a6.932 6.932 0 0 1 0-.255c.007-.38-.138-.751-.43-.992l-1.004-.827a1.125 1.125 0 0 1-.26-1.43l1.296-2.247a1.125 1.125 0 0 1 1.37-.491l1.216.456c.356.133.751.072 1.076-.124.072-.044.146-.087.22-.128.332-.183.582-.495.644-.869l.214-1.281Z"/><path d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z"/>'),
  sparkle: V('<path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><path d="M12 8.5 13.2 11 15.7 12.2 13.2 13.4 12 15.9 10.8 13.4 8.3 12.2 10.8 11 12 8.5Z"/>'),
  check: V('<path class="check-draw" d="M4 12.5l5 5L20 6.5"/>'),
  copy: V('<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>'),
  external: V('<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>'),
  refresh: V('<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>'),
  x: V('<path d="M6 6l12 12M18 6 6 18"/>'),
  info: V('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'),
  search: V('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>'),
  download: V('<path d="M12 3v12"/><path d="M7 11l5 4 5-4"/><path d="M5 21h14"/>'),
  upload: V('<path d="M12 21V9"/><path d="M7 13l5-4 5 4"/><path d="M5 3h14"/>'),
  trophy: V('<path d="M8 21h8M12 17v4M7 4h10v4a5 5 0 0 1-10 0V4Z"/><path d="M17 5h3v2a3 3 0 0 1-3 3M7 5H4v2a3 3 0 0 0 3 3"/>'),
  mic: V('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'),
  star: V('<path d="M12 3l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 18.8 6.2 21.8l1.1-6.5L2.6 9.8l6.5-.9L12 3Z"/>'),
  note: V('<path d="M4 4h16v13l-4 4H4V4Z"/><path d="M16 21v-4h4M8 9h8M8 13h5"/>'),
  brain: V('<path d="M9 3a3 3 0 0 0-3 3 3 3 0 0 0-1 5.8A3 3 0 0 0 7 17a3 3 0 0 0 5 1 3 3 0 0 0 5-1 3 3 0 0 0 2-5.2A3 3 0 0 0 18 6a3 3 0 0 0-3-3 3 3 0 0 0-3 1.5A3 3 0 0 0 9 3Z"/><path d="M12 4.5v14"/>'),
  sun: V('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4 12H2M22 12h-2M5 5 4 4M20 20l-1-1M19 5l1-1M4 20l1-1"/>'),
  moon: V('<path d="M21 12.8A8 8 0 1 1 11.2 3a6.5 6.5 0 0 0 9.8 9.8Z"/>'),
  popout: V('<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/>'),
  arrow: V('<path d="M5 12h14M13 6l6 6-6 6"/>'),
  bolt: V('<path d="M13 2 4 14h6l-1 8 9-12h-6l1-8Z"/>'),
  clock: V('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  chat: V('<path d="M21 12a8 8 0 0 1-8 8H7l-4 3v-4a8 8 0 1 1 18-7Z"/><path d="M8 11h8M8 14h5"/>'),
  trash: V('<path d="M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M6 7l1 13a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-13"/>'),
  book: V('<path d="M4 5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2V5Z"/><path d="M4 20a2 2 0 0 1 2-2h13"/><path d="M9 7h6M9 10h6"/>'),
  terminal: V('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>'),
  lock: V('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>'),
  pin: V('<path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21Z"/><circle cx="12" cy="9.5" r="2.5"/>'),
  building: V('<rect x="4" y="3" width="16" height="18" rx="1.5"/><path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2"/>'),
  globe: V('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>'),
  tag: V('<path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9-9-9Z"/><circle cx="7.5" cy="7.5" r="1.5"/>'),
  lang: V('<path d="M4 5h9M8.5 3v2M6 5c0 4 3 7 6 8M11 5c0 4-3 7-7 8"/><path d="M13 21l4-9 4 9M14.5 18h5"/>'),
  send: V('<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4Z"/>'),
};
const ico = (n, cls = "ico") => `<span class="${cls}">${ICONS[n] || ""}</span>`;

/* ── state ─────────────────────────────────────────────────────────────── */
let page = "overview";
let selectedId = null;
let fadeDetail = false;   // one-shot: fade the detail in when the next job auto-advances
let counts = { jobs: 0, queue: 0, applications: 0, pending: 0, starred: 0 };
let config = { owner_name: "", theme: "dark" };
// The user's own AI (an API key or a local model), set in Settings. Never holds the key.
let aiCfg = { configured: false, presets: [] };
async function loadAiCfg() { try { aiCfg = await api("/api/ai/settings"); } catch (e) {} }
// POST to a Write-with-AI endpoint; returns { ok, problems }.
async function aiPost(url) {
  try {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const data = await res.json().catch(() => ({}));
    return res.ok ? { ok: true, ...data } : { ok: false, problems: data.problems || [data.detail || "Something went wrong."] };
  } catch (e) { return { ok: false, problems: ["Couldn't reach job cache."] }; }
}
// CV file controls: an Upload button (PDF, .md or .txt) and, with an AI set up,
// Tidy with AI. `prefix` names the elements; `area` is the CV textarea's id.
const CV_ACCEPT = ".pdf,.md,.txt,application/pdf,text/markdown,text/plain";
function cvFileControls(prefix) {
  return `<div class="cv-file"><input type="file" id="${prefix}File" accept="${CV_ACCEPT}" hidden>
    <button type="button" class="btn btn-ghost btn-sm" id="${prefix}Upload">${ico("upload", "btn-ico")}<span class="cv-lbl">Upload CV (PDF, .md, .txt)</span></button>
    ${aiCfg.configured ? `<button type="button" class="btn btn-ghost btn-sm" id="${prefix}Tidy" title="Ask your AI to lay the text out cleanly, without changing what it says">${ico("sparkle", "btn-ico")}<span class="cv-lbl">Tidy with AI</span></button>` : ""}
    <span class="hint" id="${prefix}Name"></span></div>
    <div class="hint cv-notes" id="${prefix}Notes" hidden></div>`;
}
function wireCvFile(prefix, area) {
  const notes = (msgs, bad) => { const n = $(`#${prefix}Notes`); n.hidden = !msgs.length; n.textContent = msgs.join(" "); n.style.color = bad ? "var(--bad)" : ""; };
  $(`#${prefix}Upload`).onclick = () => $(`#${prefix}File`).click();
  $(`#${prefix}File`).onchange = async (e) => {
    const f = e.target.files[0]; e.target.value = ""; if (!f) return;
    $(`#${prefix}Name`).textContent = f.name;
    const isPdf = f.type === "application/pdf" || /\.pdf$/i.test(f.name);
    if (!isPdf) { $(`#${area}`).value = await f.text(); notes([]); return; }
    const lbl = $(`#${prefix}Upload .cv-lbl`); const was = lbl.textContent; lbl.textContent = "Reading the PDF…";
    try {
      const res = await fetch("/api/cv/extract", { method: "POST", headers: { "Content-Type": "application/pdf" }, body: await f.arrayBuffer() });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { notes(data.problems || [data.detail || "Couldn't read that PDF."], true); return; }
      $(`#${area}`).value = data.text; notes(data.notes || []);
    } catch (err) { notes(["Couldn't reach job cache."], true); }
    finally { lbl.textContent = was; }
  };
  const tidy = $(`#${prefix}Tidy`);
  if (tidy) tidy.onclick = async () => {
    const src = $(`#${area}`).value.trim();
    if (src.length < 40) { notes(["Paste or upload your CV first."], true); return; }
    const lbl = $(".cv-lbl", tidy); tidy.disabled = true; lbl.textContent = "Tidying…";
    try {
      const res = await fetch("/api/cv/tidy", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: src }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { notes(data.problems || ["Couldn't tidy it."], true); return; }
      $(`#${area}`).value = data.text; notes(["Tidied by your AI. Check nothing changed in what it says before saving."]);
    } catch (err) { notes(["Couldn't reach job cache."], true); }
    finally { tidy.disabled = false; lbl.textContent = "Tidy with AI"; }
  };
}
function aiProblemsHtml(problems) {
  return `<b>Not saved:</b><ul>${(problems || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
}
let modelReady = false;
let listCache = [];              // ids currently shown (for j/k nav)
let jobsPrefs = null;   // /api/preferences, cached for the Jobs sidebar's "Your preferences" box

const NAV = [
  { id: "overview", icon: "overview", label: "Overview", sec: null },
  { id: "jobs", icon: "jobs", label: "Jobs", sec: null },
  { id: "queue", icon: "queue", label: "Queue", sec: null },
  { id: "applications", icon: "applications", label: "Applications", sec: null },
  { id: "profile", icon: "profile", label: "Profile", sec: null },
  { id: "about", icon: "book", label: "How to use", sec: null },
];
const STATUSES = ["interested", "queued", "materials_ready", "applied", "interview", "offer", "rejected"];
const QUEUE_GROUPS = [["materials_ready", "Ready for your review", "check"], ["queued", "Waiting for your AI", "queue"]];
const QUEUE_EMPTY_ARGS = ["queue", "Your queue is empty", "Queue a job from <b>Jobs</b> and it'll show up here — or use the Q&amp;A assistant to draft answers to application questions."];
const APP_GROUPS = [["applied", "Applied", "send"], ["interview", "Interviewing", "mic"], ["offer", "Offers", "trophy"], ["rejected", "Closed", "x"]];
const STATUS_COLOR = {
  interested: "var(--faint)", queued: "var(--accent)", materials_ready: "var(--ok)",
  applied: "var(--accent-2)", interview: "var(--warn)", offer: "var(--ok)",
  rejected: "var(--bad)", dismissed: "var(--faint)", closed: "var(--line-2)",
};

/* ── toaster + copy ────────────────────────────────────────────────────── */
function toast(msg, type = "ok", ms = 2600) {
  const iconName = type === "err" ? "x" : type === "info" ? "info" : "check";
  const t = document.createElement("div");
  t.className = `toast ${type}`;
  t.innerHTML = `<span class="t-ico">${ICONS[iconName]}</span><span class="t-msg">${esc(msg)}</span>`;
  $("#toaster").appendChild(t);
  requestAnimationFrame(() => t.classList.add("show"));
  if (ms) setTimeout(() => { t.classList.remove("show"); setTimeout(() => t.remove(), 300); }, ms);
  return t;
}
async function copyText(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
    if (btn) {
      const prev = btn.innerHTML; btn.classList.add("copied");
      btn.innerHTML = `<span class="btn-ico">${ICONS.check}</span>${btn.dataset.lbl ? "<span>Copied</span>" : ""}`;
      setTimeout(() => { btn.classList.remove("copied"); btn.innerHTML = prev; }, 1500);
    }
    toast("Copied to clipboard", "ok");
  } catch (e) { toast("Couldn't copy", "err"); }
}

/* ── markdown-lite ─────────────────────────────────────────────────────── */
function mdLite(text) {
  return esc(text)
    .replace(/^### (.*)$/gm, "<h3>$1</h3>").replace(/^## (.*)$/gm, "<h2>$1</h2>")
    .replace(/^# (.*)$/gm, "<h1>$1</h1>").replace(/^&gt; (.*)$/gm, "<blockquote>$1</blockquote>")
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/^- (.*)$/gm, "• $1");
}
function renderAnalysis(md) {
  // Escape first: this text comes from an AI that quotes job postings, or from
  // an imported file, so it's never trusted as HTML.
  const items = (md || "").split("\n").filter((l) => l.trim().startsWith("- "))
    .map((l) => esc(l.replace(/^\s*-\s*/, "")).replace(/^([A-Za-z][\w /&#;]*?):/, "<b>$1:</b>"))
    .map((l) => `<li>${l.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")}</li>`);
  return items.length ? `<ul>${items.join("")}</ul>` : `<div>${esc(md || "")}</div>`;
}

/* ═══════════════════════════════════════════════════════════════════════════
   Chrome
   ═══════════════════════════════════════════════════════════════════════════ */
function renderNav() {
  $("#nav").innerHTML = NAV.map((n) => {
    const c = counts[n.id];
    const hot = n.id === "queue" && counts.pending > 0;
    const badge = (c && ["jobs", "queue", "applications"].includes(n.id)) ? `<span class="nav-count ${hot ? "hot" : ""}">${c}</span>` : "";
    return `<button class="nav-item ${n.id === page ? "active" : ""}" data-page="${n.id}">${ico(n.icon)}<span class="lbl">${n.label}</span>${badge}</button>`;
  }).join("");
  $$(".nav-item").forEach((el) => (el.onclick = () => setPage(el.dataset.page)));
  updateSidebarCompact();
}
// Manual, persisted — not tied to page/workspace state. Auto-toggling the
// sidebar on every navigation (the old behavior) was jarring; the user
// decides once and it stays that way until they click it again.
let sidebarCollapsed = false;
try { sidebarCollapsed = localStorage.getItem("jc-sidebar-collapsed") === "1"; } catch (e) {}
function updateSidebarCompact() {
  const app = $(".app");
  // The Apply workspace needs the width back -- force compact while it's
  // docked, regardless of the user's manual preference, and fall back to
  // that preference again as soon as it closes.
  if (app) app.classList.toggle("sidebar-compact", sidebarCollapsed || !!wsOpenForId);
  const btn = $("#sidebarToggleBtn");
  if (btn) btn.title = sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar";
}
function toggleSidebarCollapsed() {
  sidebarCollapsed = !sidebarCollapsed;
  try { localStorage.setItem("jc-sidebar-collapsed", sidebarCollapsed ? "1" : "0"); } catch (e) {}
  updateSidebarCompact();
}
function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  $("#themeBtn").innerHTML = ico(t === "dark" ? "sun" : "moon");
  config.theme = t; localStorage.setItem("jc-theme", t);
}
function toggleTheme() {
  const t = config.theme === "dark" ? "light" : "dark";
  applyTheme(t);
  api("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ theme: t }) }).catch(() => {});
}

/* ═══════════════════════════════════════════════════════════════════════════
   Shared bits: cards, detail, split shell
   ═══════════════════════════════════════════════════════════════════════════ */
function chipsFor(j) {
  return [
    `<span class="chip city">${esc(CITY_LABEL[j.city] || j.city)}</span>`,
    `<span class="chip">${ROLE_LABEL[j.role_family] ? esc(ROLE_LABEL[j.role_family]) : label(j.role_family)}</span>`,
    `<span class="chip">${label(j.seniority)}${j.req_years ? " · " + esc(j.req_years) + "y" : ""}</span>`,
    j.is_startup ? `<span class="chip startup">startup</span>` : "",
    `<span class="chip spon-${esc(j.sponsorship)}">${esc(sponText(j.sponsorship))}</span>`,
    (j.status && j.status !== "interested") ? `<span class="chip status">${label(j.status)}</span>` : "",
  ].join("");
}
function cardHtml(j, opts = {}) {
  const ready = j.status === "materials_ready";
  const applied = j.status === "applied";
  const showForYou = opts.forYou && j.for_you != null;
  const scoreBadge = showForYou
    ? `<span class="score foryou" title="For-you score">${pct(j.for_you)}</span>`
    : `<span class="score" title="Match score">${pct(j.match_score)}</span>`;
  return `<article class="card ${j.id === selectedId ? "active" : ""}" data-id="${j.id}">
    <button class="icon-btn star-btn cardstar ${j.starred ? "on" : ""}" data-star="${j.id}" title="Star">${ico("star")}</button>
    <div class="row1">
      <div style="min-width:0"><div class="title">${esc(j.title)}</div><div class="co">${esc(j.company)}</div></div>
      <div class="scorewrap">${scoreBadge}</div>
    </div>
    <div class="chips">${chipsFor(j)}</div>
    ${ready ? `<div class="card-cta"><button class="btn btn-ok btn-sm" data-apply="${j.id}">${ico("check", "btn-ico")}<span>Mark as applied</span></button></div>`
      : applied ? `<div class="ready-dot">${ico("check")} Applied</div>` : ""}
  </article>`;
}
function skeletons(n = 5) {
  return Array.from({ length: n }, () => `<div class="skel"><div class="skel-line" style="width:70%"></div><div class="skel-line" style="width:45%"></div><div class="skel-line" style="width:88%;margin-top:14px"></div></div>`).join("");
}
function emptyState(icon, title, body) {
  return `<div class="empty">${ico(icon)}<h3>${esc(title)}</h3><p>${body}</p></div>`;
}
function wireCards(root = document) {
  $$(".card", root).forEach((el) => (el.onclick = () => selectJob(el.dataset.id)));
  $$("[data-apply]", root).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); markApplied(b.dataset.apply); }));
  $$("[data-star]", root).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); toggleStar(b.dataset.star); }));
}
function selectJob(id) {
  selectedId = id;
  $$(".card").forEach((el) => el.classList.toggle("active", el.dataset.id === id));
  renderDetail(id);
}

/* shared split shell for jobs/queue/applications */
function splitShell(titleHtml, subHtml, actionsHtml, filtersHtml) {
  $("#view").innerHTML = `
    <div class="pagehead">
      <div class="pagehead-l"><h1 class="pagetitle">${titleHtml}</h1><p class="pagesub">${subHtml}</p></div>
      <div class="pagehead-r">${actionsHtml || ""}</div>
    </div>
    ${filtersHtml || ""}
    <div class="split"><section id="list" class="list"></section><section id="detail" class="detail"></section></div>`;
}

/* ── detail (shared) ───────────────────────────────────────────────────── */
function clearDetail(forPage) {
  teardownWorkspace();
  if (forPage === "queue") { renderQAChat(); return; }
  const map = {
    jobs: emptyState("jobs", "Select a job", "Pick a posting to see why it matched, what the model thinks, and queue it for a tailored application."),
    queue: emptyState("queue", "Nothing selected", "Choose a queued job to review the materials your AI wrote."),
    applications: emptyState("applications", "Select an application", "Review its materials, copy your answers, or update its status."),
  };
  if ($("#detail")) $("#detail").innerHTML = map[forPage] || map.jobs;
}
function matBlock(title, bodyHtml, copyText_) {
  const copy = copyText_ != null ? `<button class="btn btn-ghost btn-sm copy-btn" data-copy="1" data-lbl="1">${ico("copy", "btn-ico")}<span>Copy</span></button>` : "";
  return `<div class="mat-block"><header><h4>${esc(title)}</h4>${copy}</header><div class="mat-body prose" data-text="${esc(copyText_ || "")}">${bodyHtml}</div></div>`;
}
function materialsHtml(m) {
  if (!m) return `<div class="section-h">Generated materials</div>
    <div class="notice">${ico("sparkle")}<div><b>Not generated yet.</b> Two ways, with any AI:
      <ol class="ai-ways"><li>Click <b>Queue for AI</b>, then ask your AI to “follow prompts/apply.md” (Codex, Gemini CLI or any agent). Materials appear here automatically.</li>
      <li>No agent? <b>Copy prompt</b>, paste it into any chat AI (ChatGPT, Gemini, Claude, a local model), then <b>Paste reply</b> here.</li></ol>
      <div class="ai-actions">${aiCfg.configured ? `<button class="btn btn-primary btn-sm" id="aiWriteBtn">${ico("sparkle", "btn-ico")}<span class="ai-lbl">Write with AI</span></button>` : `<button class="btn btn-sm" id="aiSetupBtn">${ico("sparkle", "btn-ico")}<span>Set up your AI</span></button>`}
      <button class="btn btn-sm" id="aiCopyBtn">${ico("copy", "btn-ico")}<span>Copy prompt</span></button>
      <button class="btn btn-sm" id="aiPasteBtn">${ico("upload", "btn-ico")}<span>Paste reply</span></button></div>
      <div class="ai-problems" id="aiWriteProblems" hidden></div></div></div>`;
  const blocks = [];
  if (m.fit_summary) blocks.push(matBlock("Fit summary", `<p>${esc(m.fit_summary)}</p>`, null));
  if (m.cover_letter) {
    const paras = m.cover_letter_paragraphs.map((p) => `<div class="para"><button class="btn btn-ghost para-copy copy-btn" data-copy="1" title="Copy paragraph">${ico("copy", "btn-ico")}</button>${esc(p)}</div>`).join("");
    blocks.push(`<div class="mat-block"><header><h4>Cover letter</h4><button class="btn btn-ghost btn-sm copy-btn" data-copy="1" data-lbl="1">${ico("copy", "btn-ico")}<span>Copy letter</span></button></header><div class="mat-body" data-text="${esc(m.cover_letter)}">${paras}</div></div>`);
  }
  if (m.short_form) blocks.push(matBlock('"What brings you to apply?"', `<p>${esc(m.short_form)}</p>`, m.short_form));
  if (m.match_analysis) blocks.push(matBlock("Match analysis", `<div class="analysis">${renderAnalysis(m.match_analysis)}</div>`, null));
  if (m.cv_variant) blocks.push(matBlock("CV variant for this company", `<div class="analysis">${mdLite(m.cv_variant)}</div>`, m.cv_variant));
  return `<div class="section-h">${ico("check")} Generated materials</div><div class="mat">${blocks.join("")}</div>`;
}
function learnedHtml(j) {
  const lr = j.learned_reasons || [];
  if (!lr.length) return "";
  const rows = lr.map((r) => `<div class="lr"><span class="lr-k">${esc(r.label)}</span><span class="lr-v">${label(String(r.value))}</span><span class="lr-w ${r.weight >= 0 ? "pos" : "neg"}">${r.weight >= 0 ? "+" : ""}${r.weight.toFixed(2)}</span></div>`).join("");
  const badge = j.model_ready ? `<span class="pill ok">${pct(j.for_you)} for you</span>` : `<span class="pill muted">learning</span>`;
  return `<div class="section-h">${ico("brain")} Why the model rates this <span class="pill">${badge}</span></div><div class="learned">${rows}</div>`;
}
async function renderDetail(id) {
  const host = $("#detail"); if (!host) return;
  teardownWorkspace();
  const j = await api("/api/jobs/" + id);
  const m = j.materials_struct;
  const applied = j.status === "applied";
  const statusSel = `<label>Status <select class="input" id="statusSel">${STATUSES.map((s) => `<option value="${s}" ${s === j.status ? "selected" : ""}>${label(s)}</option>`).join("")}</select></label>`;
  const applyBtn = m
    ? (applied ? `<button class="btn is-done" disabled>${ico("check", "btn-ico")}<span>Applied</span></button>`
      : `<button class="btn btn-ok" id="applyBtn">${ico("check", "btn-ico")}<span>Mark as applied</span></button>`)
    : `<button class="btn btn-primary" id="queueBtn">${ico("sparkle", "btn-ico")}<span>Queue for AI</span></button>`;
  const wsBtn = j.apply_url ? `<button class="btn btn-primary" id="wsBtn">${ico("bolt", "btn-ico")}<span>Apply workspace</span></button>` : "";

  host.innerHTML = `
    <h1 class="d-title">${esc(j.title)}</h1>
    <div class="d-meta">
      <span>${esc(j.company)}</span><span class="dot">·</span><span>${esc(CITY_LABEL[j.city] || j.city)}</span><span class="dot">·</span>
      <span>${ROLE_LABEL[j.role_family] ? esc(ROLE_LABEL[j.role_family]) : label(j.role_family)}</span><span class="dot">·</span>
      <span>${label(j.seniority)}${j.req_years ? " (" + esc(j.req_years) + "y req)" : ""}</span><span class="dot">·</span>
      <span>${j.is_startup ? "startup" : "big company"}</span><span class="dot">·</span><span>${esc(sponText(j.sponsorship))}</span>
      ${j.ats_type ? `<span class="dot">·</span><span>via ${label(j.ats_type)}</span>` : ""}
    </div>
    <div class="d-bar">
      ${wsBtn}
      ${safeUrl(j.apply_url) ? `<a class="btn btn-ghost" href="${esc(safeUrl(j.apply_url))}" target="_blank" rel="noopener">${ico("external", "btn-ico")}<span>Open page</span></a>` : ""}
      ${applyBtn}
      <button class="btn btn-ghost star-btn ${j.starred ? "on" : ""}" id="starBtn">${ico("star", "btn-ico")}<span>${j.starred ? "Starred" : "Star"}</span></button>
      <button class="btn btn-ghost" id="dismissBtn">${ico("x", "btn-ico")}<span>Dismiss</span></button>
      <span class="spacer"></span>${statusSel}
    </div>
    ${materialsHtml(m)}
    ${learnedHtml(j)}
    <div class="section-h">Why it matched <span class="pill accent">${pct(j.match_score)}</span></div>
    <ul class="reasons">${(j.match_reasons || []).map((r) => `<li>${esc(r)}</li>`).join("") || "<li>No reasons recorded.</li>"}</ul>
    <div class="section-h">${ico("note")} Your notes</div>
    <div class="notes-wrap"><textarea class="input" id="notesArea" placeholder="Private notes: recruiter name, referral, deadline…">${esc(j.notes)}</textarea><button class="btn btn-sm btn-ghost notes-save" id="notesSave">Save</button></div>
    <div class="section-h">Description</div>
    <div class="desc">${esc(j.description || "(no description)")}</div>`;

  $$("[data-copy]", host).forEach((b) => (b.onclick = () => {
    const body = b.closest(".mat-block").querySelector(".mat-body");
    const text = b.classList.contains("para-copy") ? b.parentElement.textContent.trim() : body.dataset.text;
    copyText(text, b);
  }));
  const wire = (sel, fn) => { const el = $(sel, host); if (el) el.onclick = fn; };
  wire("#queueBtn", (e) => queueJob(id, e.currentTarget));
  wire("#aiCopyBtn", () => openAiPrompt(id));
  wire("#aiSetupBtn", () => openSettings("ai"));
  wire("#aiWriteBtn", async () => {
    const b = $("#aiWriteBtn"); if (!b) return;
    b.disabled = true; $(".ai-lbl", b).textContent = "Writing… (waits if your AI's rate limit is hit)";
    const box = $("#aiWriteProblems"); if (box) box.hidden = true;
    const r = await aiPost(`/api/jobs/${id}/ai-write`);
    if (r.ok) { toast("Materials written", "ok"); softReload(); return; }
    b.disabled = false; $(".ai-lbl", b).textContent = "Write with AI";
    if (box) { box.hidden = false; box.innerHTML = aiProblemsHtml(r.problems); }
  });
  wire("#aiPasteBtn", () => openAiPaste(id));
  wire("#applyBtn", () => markApplied(id));
  wire("#wsBtn", () => openWorkspace(id));
  wire("#starBtn", () => toggleStar(id));
  wire("#dismissBtn", () => dismissJob(id));
  wire("#notesSave", async () => { await api(`/api/jobs/${id}/notes`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ notes: $("#notesArea").value }) }); toast("Notes saved", "ok"); });
  const ss = $("#statusSel", host); if (ss) ss.onchange = async (e) => { await api(`/api/jobs/${id}/status`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: e.target.value }) }); toast(`Status → ${label(e.target.value)}`, "ok"); softReload(); };

  if (fadeDetail) {   // the next job just advanced into view: fade it in + flag the card
    fadeDetail = false;
    host.classList.remove("fade-swap"); void host.offsetWidth; host.classList.add("fade-swap");
    const card = $(`.card[data-id="${id}"]`);
    if (card) { card.scrollIntoView({ block: "nearest" }); card.classList.add("just-selected"); setTimeout(() => card.classList.remove("just-selected"), 950); }
  }
}

/* ═══════════════════════════════════════════════════════════════════════════
   Actions
   ═══════════════════════════════════════════════════════════════════════════ */
// When a job leaves the current list, pick the one that slides into its place
// (the next job, or the previous if it was last).
function nextAfter(id) {
  const idx = listCache.indexOf(id);
  const remaining = listCache.filter((x) => x !== id);
  return remaining[idx] || remaining[idx - 1] || null;
}
// Drop one card out of the visible list in place: fade it out, remove it from
// the DOM and from listCache, but leave every other card untouched. The list
// only ever gets refetched (with its loading skeleton) when it runs dry or on
// an explicit Refresh — never as a side effect of a single dismiss/queue.
function removeCard(id) {
  listCache = listCache.filter((x) => x !== id);
  const card = $(`.card[data-id="${id}"]`);
  if (card) {
    card.addEventListener("animationend", () => card.remove(), { once: true });
    card.classList.add("removing");
  }
}
// Advance the UI first, let the API call catch up in the background — the
// dismiss/queue POST no longer blocks the move to the next job.
async function advanceAfter(id, apiCall, onOk, onErr) {
  const next = (selectedId === id) ? nextAfter(id) : selectedId;
  removeCard(id);
  selectedId = next;
  fadeDetail = !!next;   // consumed by renderDetail once the next job's content lands
  const detailP = selectedId ? renderDetail(selectedId) : Promise.resolve(clearDetail(page));
  apiCall
    .then(() => onOk(next))
    .catch((e) => { onErr(e); softReload(); });   // out of sync with the server — resync for real
  await detailP;
  refreshCounts();
  if (!listCache.length) await softReload();   // ran out — quietly pull the next batch
}
async function queueJob(id, btn) {
  if (btn) btn.disabled = true;
  const co = ($(`.card[data-id="${id}"] .co`) || {}).textContent || "";
  await advanceAfter(id, api(`/api/jobs/${id}/queue`, { method: "POST" }),
    (next) => toast(`Queued for your AI${co ? " · " + co : ""}${next ? " — next job up" : ""}`, "ok"),
    () => toast("Couldn't queue this job", "err"));
}
async function dismissJob(id) {
  await advanceAfter(id, api(`/api/jobs/${id}/dismiss`, { method: "POST" }),
    (next) => toast(`Job dismissed${next ? " — next job up" : ""}`, "info"),
    () => toast("Couldn't dismiss this job", "err"));
}
async function markApplied(id) {
  try {
    await api(`/api/jobs/${id}/status`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: "applied" }) });
    toast("Marked as applied", "ok");
    if (wsOpenForId) { teardownWorkspace(); }
    selectedId = null;
    await setPage("queue");   // back to the queue to pick the next one
  } catch (e) { toast("Couldn't update status", "err"); }
}
async function toggleStar(id) {
  const j = await api("/api/jobs/" + id);
  const next = !j.starred;
  await api(`/api/jobs/${id}/star`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ starred: next }) });
  toast(next ? "Starred" : "Unstarred", "ok"); reload();
}

/* ═══════════════════════════════════════════════════════════════════════════
   Page: Jobs
   ═══════════════════════════════════════════════════════════════════════════ */
// Location and field labels come from the backend's catalog (prefs.catalog(),
// loaded once at startup by loadCatalog), so there's one list, not two.
let LOCATION_OPTS = [];
let CITY_LABEL = {};
let ROLE_OPTS = [];
let ROLE_LABEL = {};
async function loadCatalog() {
  try {
    const r = await api("/api/preferences");
    LOCATION_OPTS = r.catalog.locations || [];
    ROLE_OPTS = r.catalog.role_families || [];
    CITY_LABEL = Object.fromEntries(LOCATION_OPTS);
    ROLE_LABEL = Object.fromEntries(ROLE_OPTS);
    JOBS_KW_CHIPS = (r.preferences.keywords || []).slice(0, 6);
  } catch (e) { /* labels fall back to label(token) */ }
}
// Quick keyword chips on the Jobs page: the user's own boost keywords.
let JOBS_KW_CHIPS = [];

// All jobs fetched for the current level filter (the only server-side toggle
// left); everything else — city, keywords, sponsorship, company type, posted,
// search, saved-only, sort — is instant client-side filtering over this array,
// same as the rest of this session's "make it feel instant" work.
let jobsAll = [];
const JOBS_FIRST_PAGE = 5;   // small first paint — see results immediately
const JOBS_PAGE_SIZE = 24;   // bigger batches once scrolling (fewer fetch/render cycles)
let jobsIO = null;
let jobsView = {
  allLevels: false, q: "", kw: [], cities: new Set(), spon: "", ctype: "", posted: "",
  sort: "fy", starredOnly: false, expandedId: null, visibleCount: JOBS_FIRST_PAGE,
};
function daysAgo(iso) {
  if (!iso) return null;
  const d = (Date.now() - new Date(iso).getTime()) / 86400000;
  return Number.isFinite(d) ? Math.max(0, Math.floor(d)) : null;
}
function jobsPasses(j, skip) {
  const v = jobsView;
  // Built once per job per fetch: each keystroke filters the list three times
  // (feed, total, city counts), and lowercasing every row each time was most of the work.
  const hay = j._hay || (j._hay = (j.title + " " + j.company + " " + (j.location_raw || "") + " " + (j.blurb || "") + " " + (j.match_reasons || []).join(" ")).toLowerCase());
  const age = daysAgo(j.posted_at);
  return (skip === "city" || !v.cities.size || v.cities.has(j.city))
    && (!v.q.trim() || hay.includes(v.q.trim().toLowerCase()))
    && v.kw.every((k) => hay.includes(k.toLowerCase()))
    && (!v.spon || j.sponsorship === v.spon)
    && (!v.ctype || (v.ctype === "startup") === !!j.is_startup)
    && (!v.posted || age == null || (v.posted === "today" ? age === 0 : age <= 7))
    && (!v.starredOnly || j.starred);
}
function computeJobsList() {
  const scoreKey = jobsView.sort === "match" ? "match_score" : "for_you";
  let list = jobsAll.filter((j) => jobsPasses(j));
  list = [...list].sort(jobsView.sort === "new"
    ? (a, b) => new Date(b.posted_at || 0) - new Date(a.posted_at || 0)
    : (a, b) => (b[scoreKey] ?? b.match_score) - (a[scoreKey] ?? a.match_score));
  return list;
}
function jobBlurb(description) {
  const text = (description || "").replace(/\s+/g, " ").trim();
  if (text.length <= 140) return text;
  const cut = text.slice(0, 140);
  const sp = cut.lastIndexOf(" ");
  return (sp > 80 ? cut.slice(0, sp) : cut) + "…";
}
function companyAvatarHtml(company) {
  const mono = esc((company || "?").trim().slice(0, 2).toUpperCase());
  // Initials only: fetching a logo would tell a third party (a favicon
  // service) every company you look at, and your data is meant to stay local.
  return `<span class="jf-avatar"><span class="jf-avatar-mono">${mono}</span></span>`;
}
function scoreBarHtml(pctVal) {
  return `<div class="score-bar"><div class="score-bar-fill" style="width:${pctVal}%"></div></div>`;
}
// One wording for the sponsorship hint everywhere it's shown.
const sponText = (v) => v === "likely_sponsors" ? "Sponsors visas" : v === "no_sponsorship" ? "No sponsorship" : "Visa not mentioned";
function jobTagsHtml(j) {
  const sponLabel = sponText(j.sponsorship);
  const tags = [
    [rawLabel(j.seniority) + (j.req_years ? " · " + j.req_years + "y" : ""), "jobs"],
    [CITY_LABEL[j.city] || rawLabel(j.city), "pin"],
    [sponLabel, "globe", j.sponsorship === "likely_sponsors" ? "tag-sky" : ""],
    [j.is_startup ? "Startup" : "Established", "building"],
    [ROLE_LABEL[j.role_family] || rawLabel(j.role_family), "tag", "tag-accent"],
  ];
  return tags.map(([txt, ic, cls]) => `<span class="chip tag-chip ${cls || ""}">${ico(ic, "ico tag-ico")}${esc(txt)}</span>`).join("");
}
async function renderJobs() {
  $("#view").innerHTML = `
    <div class="pagehead"><div class="pagehead-l"><h1 class="pagetitle">Jobs</h1><p class="pagesub" id="jfSummary">Loading…</p></div>
      <div class="pagehead-r"><button class="btn btn-ghost" id="reloadBtn">${ico("refresh", "btn-ico")}<span>Refresh</span></button></div></div>
    <div class="jf-layout filters-closed" id="jfLayout">
      <button class="btn btn-ghost jf-filtertoggle" id="jfFilterToggle" aria-expanded="false" aria-controls="jfSide">${ico("search", "btn-ico")}<span>Filters</span></button>
      <aside class="jf-side" id="jfSide"></aside>
      <div class="jf-feed">
        <div class="jf-feedtop">
          <div class="seg" id="jfTabs"></div>
          <span class="grow"></span>
          <div class="jf-sort"><span class="jf-sort-lbl">Sort</span><div class="seg" id="jfSort"></div></div>
        </div>
        <div class="jf-hint" id="jfHint"></div>
        <div id="jfCards"></div>
      </div>
    </div>`;
  $("#reloadBtn").onclick = () => loadJobsAll(true);
  await loadJobsAll(false);
}
async function loadJobsAll(forceToast) {
  $("#jfCards").innerHTML = skeletons();
  const [data, prefs] = await Promise.all([
    api("/api/jobs?level=" + (jobsView.allLevels ? "all" : "suitable")),
    api("/api/preferences").catch(() => null),
  ]);
  jobsAll = data.jobs;
  jobsPrefs = prefs && prefs.preferences;
  jobsView.visibleCount = JOBS_FIRST_PAGE;
  // Arriving here from Overview or the command palette with a specific job in
  // mind (selectedId already set) opens straight to it, expanded and in view.
  const preselect = selectedId && jobsAll.some((j) => j.id === selectedId) ? selectedId : null;
  jobsView.expandedId = preselect;
  renderJobsFeed();
  if (preselect) {
    const card = $(`.card[data-id="${preselect}"]`);
    if (card) card.scrollIntoView({ block: "center" });
    const j = jobsAll.find((x) => x.id === preselect);
    if (j) { api("/api/jobs/" + preselect).then((full) => { j._learned = full.learned_reasons || []; if (jobsView.expandedId === preselect) renderJobsFeed(); }).catch(() => {}); }
  }
  if (forceToast) toast("Refreshed", "ok");
}
function jfPrefBoxHtml() {
  const p = jobsPrefs || {};
  const chips = [];
  (p.titles || []).slice(0, 3).forEach((t) => chips.push([t, "jobs"]));
  if ((p.titles || []).length > 3) chips.push(["+" + (p.titles.length - 3) + " titles", "jobs"]);
  (p.locations || []).slice(0, 2).forEach((l) => chips.push([CITY_LABEL[l] || rawLabel(l), "pin"]));
  if ((p.locations || []).length > 2) chips.push(["+" + (p.locations.length - 2) + " places", "pin"]);
  chips.push([(p.language ? rawLabel(p.language) : "Match posting") + " letters", "lang"]);
  return `<div class="jf-prefbox">
    <div class="jf-prefhead"><span>Your preferences</span><button class="linklike" id="jfEditPrefs">Edit</button></div>
    <div class="jf-chiprow">${chips.map(([t, ic]) => `<span class="chip pref-chip">${ico(ic, "ico tag-ico")}${esc(t)}</span>`).join("")}</div>
  </div>`;
}
function jfSideHtml() {
  const v = jobsView;
  const avail = jobsAll;
  const cityCounts = {};
  avail.forEach((j) => { if (jobsPasses(j, "city")) cityCounts[j.city] = (cityCounts[j.city] || 0) + 1; });
  const cityKeys = Object.keys(cityCounts).sort((a, b) => cityCounts[b] - cityCounts[a]);
  const cityRows = cityKeys.map((c) => {
    const on = v.cities.has(c);
    return `<button class="jf-cityrow ${on ? "on" : ""}" data-city="${esc(c)}"><span class="jf-checkbox">${on ? ico("check") : ""}</span><span class="jf-citylbl">${esc(CITY_LABEL[c] || rawLabel(c))}</span><span class="jf-cityn">${cityCounts[c]}</span></button>`;
  }).join("");
  const kwChips = JOBS_KW_CHIPS.map((k) => `<button class="chip filter-chip ${v.kw.includes(k) ? "on" : ""}" data-kw="${esc(k)}">${esc(k)}</button>`).join("");
  const pill = (val, cur, label_) => `<button class="chip filter-chip ${cur === val ? "on" : ""}" data-pillval="${esc(val)}">${esc(label_)}</button>`;
  const hasFilters = !!(v.cities.size || v.kw.length || v.q || v.spon || v.ctype || v.posted || v.allLevels);
  return `${jfPrefBoxHtml()}
    <div class="jf-filterbox">
      <div class="jf-fgroup">
        <div class="jf-flabel">Keywords</div>
        <div class="searchbox jf-kwsearch"><span class="ci">${ICONS.search}</span><input class="input" id="jfQ" placeholder="Title, company, skill" value="${esc(v.q)}"></div>
        <div class="jf-chiprow" id="jfKwChips">${kwChips}</div>
      </div>
      <div class="jf-fgroup">
        <div class="jf-flabel">City</div>
        <div class="jf-citylist">${cityRows || `<div class="jf-noneyet">No jobs harvested yet.</div>`}</div>
      </div>
      <div class="jf-fgroup" data-pillgroup="spon">
        <div class="jf-flabel">Visa sponsorship</div>
        <div class="jf-chiprow">${pill("likely_sponsors", v.spon, "Likely")}${pill("silent", v.spon, "Not mentioned")}${pill("no_sponsorship", v.spon, "No")}</div>
      </div>
      <div class="jf-fgroup" data-pillgroup="ctype">
        <div class="jf-flabel">Company</div>
        <div class="jf-chiprow">${pill("startup", v.ctype, "Startup")}${pill("est", v.ctype, "Established")}</div>
      </div>
      <div class="jf-fgroup" data-pillgroup="posted">
        <div class="jf-flabel">Posted</div>
        <div class="jf-chiprow">${pill("today", v.posted, "Today")}${pill("week", v.posted, "This week")}</div>
      </div>
      <button class="jf-switch-row" id="jfLevelToggle"><span class="jf-switch ${v.allLevels ? "on" : ""}"><span class="jf-switch-knob"></span></span>Show every level</button>
      ${hasFilters ? `<button class="linklike" id="jfClear">Clear filters</button>` : ""}
    </div>`;
}
function jobCardHtml(j, scoreKey) {
  const expanded = jobsView.expandedId === j.id;
  const shown = pct(j[scoreKey] ?? j.match_score);
  return `<article class="card jf-card ${expanded ? "expanded" : ""}" data-id="${j.id}">
    <div class="jf-cardtop" data-toggle="${j.id}">
      ${companyAvatarHtml(j.company)}
      <div class="jf-cardmain">
        <div class="jf-cardtitle">${esc(j.title)}</div>
        <div class="jf-cardco">${esc(j.company)}</div>
        <div class="jf-cardblurb">${esc(jobBlurb(j.blurb))}</div>
        <div class="jf-chiprow">${jobTagsHtml(j)}</div>
      </div>
      <div class="jf-scorewrap"><div class="jf-scorelbl">${scoreKey === "match_score" ? "Match" : "For you"}</div><div class="jf-scorenum">${shown}<span>/100</span></div>${scoreBarHtml(shown)}</div>
    </div>
    <div class="jf-cardactions">
      <button class="btn btn-ghost btn-sm star-btn ${j.starred ? "on" : ""}" data-star="${j.id}">${ico("star", "btn-ico")}<span>${j.starred ? "Saved" : "Save"}</span></button>
      <span class="jf-posted">${ico("clock", "ico tag-ico")}${ago(j.posted_at)}</span>
      <span class="grow"></span>
      <button class="btn btn-ghost btn-sm" data-dismiss="${j.id}">${ico("x", "btn-ico")}<span>Not for me</span></button>
      <button class="btn btn-primary btn-sm" data-queue="${j.id}">Queue for AI</button>
    </div>
    ${expanded ? jfExpandHtml(j) : ""}
  </article>`;
}
function ago(iso) {
  const d = daysAgo(iso);
  if (d == null) return "Unknown date";
  return d === 0 ? "Posted today" : d === 1 ? "Posted yesterday" : `Posted ${d}d ago`;
}
function jfExpandHtml(j) {
  const why = (j.match_reasons || []).map((r) => `<div class="jf-why-row">${esc(r)}</div>`).join("") || `<div class="jf-why-row">No reasons recorded.</div>`;
  const learned = j._learned == null
    ? `<div class="jf-why-row">${ico("refresh", "ico spin")} Loading…</div>`
    : (j._learned.length ? j._learned.map((r) => `<div class="jf-learn-row"><span class="jf-learn-w ${r.weight >= 0 ? "pos" : "neg"}">${r.weight >= 0 ? "+" : ""}${r.weight.toFixed(2)}</span><span>${esc(r.label)}: ${label(String(r.value))}</span></div>`).join("")
      : `<div class="jf-why-row">Not enough signal yet.</div>`);
  return `<div class="jf-expand">
    <div class="jf-expand-col"><div class="jf-expand-h">Why it matched · ${pct(j.match_score)}/100</div>${why}</div>
    <div class="jf-expand-col"><div class="jf-expand-h">Why it's ranked here${j.for_you != null ? " · " + pct(j.for_you) + " for you" : ""}</div>${learned}</div>
    <a class="jf-openlink" href="${esc(safeUrl(j.apply_url) || "#")}" target="_blank" rel="noopener">Open job page ↗</a>
  </div>`;
}
function renderJobsFeed() {
  const list = computeJobsList();
  listCache = list.map((j) => j.id);
  const scoreKey = jobsView.sort === "match" ? "match_score" : "for_you";
  // A job deep-linked from Overview/palette must land in view even if it's
  // past the current page — widen the page rather than leave it unrendered.
  if (jobsView.expandedId) {
    const idx = list.findIndex((j) => j.id === jobsView.expandedId);
    if (idx >= 0 && idx >= jobsView.visibleCount) jobsView.visibleCount = idx + 1;
  }
  const shown = list.slice(0, jobsView.visibleCount || JOBS_FIRST_PAGE);
  const hasMore = shown.length < list.length;
  $("#jfCards").innerHTML = list.length
    ? shown.map((j) => jobCardHtml(j, scoreKey)).join("") + (hasMore ? `<div class="jf-sentinel" id="jfSentinel"></div>` : "")
    : emptyState("search", "Nothing matches these filters", "Widen your filters or clear them to see everything.");
  wireJobsCards();
  wireJobsLazyLoad(hasMore);
  refreshJobsChrome();
}
// Infinite scroll: the feed lives inside .jf-layout's own scroll container
// (not the window), so the observer's root has to be pointed at it explicitly.
function wireJobsLazyLoad(hasMore) {
  if (jobsIO) { jobsIO.disconnect(); jobsIO = null; }
  if (!hasMore) return;
  const sentinel = $("#jfSentinel");
  const root = $(".jf-layout");
  if (!sentinel || !root) return;
  // Each page appends its cards before the sentinel instead of redrawing every
  // card plus the sidebar. Re-observing makes the observer report again, so a
  // sentinel that is still in range after the append loads the next page too.
  jobsIO = new IntersectionObserver((entries) => {
    if (!entries.some((e) => e.isIntersecting)) return;
    const list = computeJobsList(), from = jobsView.visibleCount || JOBS_FIRST_PAGE;
    jobsView.visibleCount = from + JOBS_PAGE_SIZE;
    const scoreKey = jobsView.sort === "match" ? "match_score" : "for_you";
    sentinel.insertAdjacentHTML("beforebegin", list.slice(from, jobsView.visibleCount).map((j) => jobCardHtml(j, scoreKey)).join(""));
    wireJobsCards();
    jobsIO.unobserve(sentinel);
    if (jobsView.visibleCount < list.length) jobsIO.observe(sentinel); else sentinel.remove();
  }, { root, rootMargin: "600px" });
  jobsIO.observe(sentinel);
}
// Everything except the card list itself (sidebar filters, tabs, sort, the
// summary line) — split out so a single dismiss/queue can update counts
// without touching #jfCards and cancelling the card's own fade-out animation.
function refreshJobsChrome() {
  const tabsOn = jobsView.starredOnly;
  const allCount = jobsAll.filter((j) => jobsPasses(j)).length;
  // Rebuild the sidebar only when it changed. The search box's own value is left
  // out of the comparison: the box already shows what was typed.
  const side = $("#jfSide"), html = jfSideHtml(), key = html.replace(/ id="jfQ"[^>]*>/, "");
  if (side._key !== key) { side.innerHTML = html; side._key = key; wireJobsSide(); }
  $("#jfTabs").innerHTML = `
    <button class="${!tabsOn ? "on" : ""}" data-tab="all">All matches</button>
    <button class="${tabsOn ? "on" : ""}" data-tab="saved">Saved${jobsAll.filter((j) => j.starred).length ? ` <span class="seg-n">${jobsAll.filter((j) => j.starred).length}</span>` : ""}</button>`;
  $("#jfSort").innerHTML = [["fy", "For you"], ["match", "Match"], ["new", "Newest"]]
    .map(([k, l]) => `<button class="${jobsView.sort === k ? "on" : ""}" data-sort="${k}">${l}</button>`).join("");
  $("#jfHint").textContent = { fy: "For you blends the match score with what you tend to queue, save or dismiss.", match: "Match only: how well the posting fits your CV and preferences.", new: "Newest postings first." }[jobsView.sort];
  $("#jfSummary").textContent = `${allCount} at your level · matched from ${jobsAll.length} harvested`;
  if (jobsAll.length < 15) {
    // Honest about thin results: free job boards lean towards tech and remote work.
    $("#jfHint").textContent = "Only a few jobs match. Free job boards cover some fields and countries thinly: "
      + "try more places or fields in Profile → Search preferences, lower the minimum score, "
      + "or add employers from your field to companies.yaml.";
  }
  wireJobsTop();
}
function refilterJobs() { jobsView.visibleCount = JOBS_FIRST_PAGE; renderJobsFeed(); }
function wireJobsSide() {
  const host = $("#jfSide");
  // The city counts change with most keystrokes, so the sidebar (and this box)
  // is often rebuilt: put focus and the caret back where they were, not at the end.
  $("#jfQ", host).oninput = (e) => {
    const box = e.target, start = box.selectionStart, end = box.selectionEnd;
    jobsView.q = box.value; refilterJobs();
    if (!box.isConnected) { const q = $("#jfQ"); q.focus(); q.setSelectionRange(start, end); }
  };
  $$("[data-kw]", host).forEach((b) => (b.onclick = () => {
    const k = b.dataset.kw; jobsView.kw = jobsView.kw.includes(k) ? jobsView.kw.filter((x) => x !== k) : [...jobsView.kw, k]; refilterJobs();
  }));
  $$(".jf-cityrow", host).forEach((b) => (b.onclick = () => {
    const c = b.dataset.city; if (jobsView.cities.has(c)) jobsView.cities.delete(c); else jobsView.cities.add(c); refilterJobs();
  }));
  $$("[data-pillval]", host).forEach((b) => (b.onclick = () => {
    const group = b.closest("[data-pillgroup]").dataset.pillgroup;
    const key = group === "spon" ? "spon" : group === "ctype" ? "ctype" : "posted";
    jobsView[key] = jobsView[key] === b.dataset.pillval ? "" : b.dataset.pillval;
    refilterJobs();
  }));
  const lvl = $("#jfLevelToggle", host); if (lvl) lvl.onclick = () => { jobsView.allLevels = !jobsView.allLevels; loadJobsAll(false); };
  const clr = $("#jfClear", host); if (clr) clr.onclick = () => { jobsView = { ...jobsView, q: "", kw: [], cities: new Set(), spon: "", ctype: "", posted: "", allLevels: false }; loadJobsAll(false); };
  const editP = $("#jfEditPrefs", host); if (editP) editP.onclick = () => setPage("profile");
}
function wireJobsTop() {
  $$("#jfTabs [data-tab]").forEach((b) => (b.onclick = () => { jobsView.starredOnly = b.dataset.tab === "saved"; refilterJobs(); }));
  $$("#jfSort [data-sort]").forEach((b) => (b.onclick = () => { jobsView.sort = b.dataset.sort; refilterJobs(); }));
  // Narrow screens: filters fold away behind a button so jobs come first.
  const ft = $("#jfFilterToggle");
  if (ft) ft.onclick = () => {
    const open = $("#jfLayout").classList.toggle("filters-closed") === false;
    ft.setAttribute("aria-expanded", String(open));
  };
}
function wireJobsCards() {
  const host = $("#jfCards");
  $$("[data-toggle]", host).forEach((el) => (el.onclick = () => toggleJobExpand(el.dataset.toggle)));
  $$("[data-star]", host).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); toggleStarCard(b.dataset.star); }));
  $$("[data-dismiss]", host).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); dismissJobCard(b.dataset.dismiss); }));
  $$("[data-queue]", host).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); queueJobCard(b.dataset.queue); }));
}
async function toggleJobExpand(id) {
  jobsView.expandedId = jobsView.expandedId === id ? null : id;
  selectedId = jobsView.expandedId;
  if (jobsView.expandedId) {
    renderJobsFeed();
    const j = jobsAll.find((x) => x.id === id);
    if (j && j._learned == null) {
      try {
        const full = await api("/api/jobs/" + id);
        j._learned = full.learned_reasons || [];
      } catch (e) { j._learned = []; }
      if (jobsView.expandedId === id) renderJobsFeed();
    }
  } else {
    renderJobsFeed();
  }
}
async function toggleStarCard(id) {
  const j = jobsAll.find((x) => x.id === id); if (!j) return;
  const next = !j.starred;
  j.starred = next;
  renderJobsFeed();
  try { await api(`/api/jobs/${id}/star`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ starred: next }) }); toast(next ? "Saved" : "Unsaved", "ok"); }
  catch (e) { j.starred = !next; renderJobsFeed(); toast("Couldn't update", "err"); }
}
async function dismissJobCard(id) {
  const j = jobsAll.find((x) => x.id === id);
  jobsAll = jobsAll.filter((x) => x.id !== id);
  removeCard(id);
  refreshCounts();
  try { await api(`/api/jobs/${id}/dismiss`, { method: "POST" }); toast(`Job dismissed${j ? " · " + j.company : ""}`, "info"); }
  catch (e) { toast("Couldn't dismiss this job", "err"); loadJobsAll(false); return; }
  if (!jobsAll.length) loadJobsAll(false); else refreshJobsChrome();
}
async function queueJobCard(id) {
  const j = jobsAll.find((x) => x.id === id);
  jobsAll = jobsAll.filter((x) => x.id !== id);
  removeCard(id);
  refreshCounts();
  try { await api(`/api/jobs/${id}/queue`, { method: "POST" }); toast(`Queued for your AI${j ? " · " + j.company : ""}`, "ok"); }
  catch (e) { toast("Couldn't queue this job", "err"); loadJobsAll(false); return; }
  if (!jobsAll.length) loadJobsAll(false); else refreshJobsChrome();
}

/* ═══════════════════════════════════════════════════════════════════════════
   Pages: Queue + Applications (grouped)
   ═══════════════════════════════════════════════════════════════════════════ */
async function renderGrouped(kind) {
  splitShell("Queue", "Jobs handed to your AI, materials to review, and an assistant for application questions.",
    `<button class="btn btn-primary" id="aiWriteAllBtn" hidden title="Write materials for every job waiting for the AI">${ico("sparkle", "btn-ico")}<span class="ai-lbl">Write all with AI</span></button><button class="btn btn-ghost" id="clearQueueBtn" hidden title="Archive jobs that have sat in the queue too long">${ico("trash", "btn-ico")}<span>Clear queue</span></button><button class="btn btn-ghost" id="qaBtn">${ico("chat", "btn-ico")}<span>Q&amp;A</span></button><button class="btn btn-ghost" id="reloadBtn">${ico("refresh", "btn-ico")}<span>Refresh</span></button>`);
  $("#reloadBtn").onclick = reload;
  $("#clearQueueBtn").onclick = confirmClearQueue;
  $("#aiWriteAllBtn").onclick = startAiWriteAll;
  watchAiWriteAll();  // pick up a run that's already going
  $("#qaBtn").onclick = () => { selectedId = null; $$(".card").forEach((el) => el.classList.remove("active")); renderQAChat(); };
  await loadGrouped(QUEUE_GROUPS, QUEUE_EMPTY_ARGS);
}

/* ── Write all with AI: the server writes queued jobs one by one; poll progress. */
let aiWriteTimer = null;
async function startAiWriteAll() {
  const r = await aiPost("/api/queue/ai-write");
  if (!r.ok) { toast(r.problems[0] || "Couldn't start", "err"); return; }
  if (!r.total) { toast("Nothing is waiting for the AI", "info"); return; }
  toast(`Writing ${r.total} job${r.total === 1 ? "" : "s"} with your AI…`, "info");
  watchAiWriteAll();
}
async function watchAiWriteAll() {
  clearInterval(aiWriteTimer);
  const tick = async () => {
    let p; try { p = await api("/api/queue/ai-progress"); } catch (e) { return; }
    const b = $("#aiWriteAllBtn");
    if (b) {
      b.dataset.running = p.running ? "1" : "";
      if (p.running) {
        b.hidden = false; b.disabled = true; b.title = p.current || "";
        $(".ai-lbl", b).textContent = p.waiting ? `Waiting ${p.waiting}s for your AI's rate limit… (${p.done + 1} of ${p.total})` : `Writing ${p.done + 1} of ${p.total}…`;
      }
      else b.disabled = false;
    }
    if (!p.running) {
      clearInterval(aiWriteTimer); aiWriteTimer = null;
      if (b && b.dataset.watched) {
        const ok = p.done - p.failed.length;
        toast(`Wrote ${ok} of ${p.total}` + (p.failed.length ? `; ${p.failed.length} couldn't be written` : ""), p.failed.length ? "info" : "ok");
        if (p.failed.length) showAiWriteFailures(p.failed, p.stopped);
        b.dataset.watched = "";
        refreshCounts(); loadGrouped(QUEUE_GROUPS, QUEUE_EMPTY_ARGS);
      }
      return;
    }
    if (b) b.dataset.watched = "1";
    if (p.done) loadGrouped(QUEUE_GROUPS, QUEUE_EMPTY_ARGS);
  };
  await tick();
  if ($("#aiWriteAllBtn")?.dataset.running) aiWriteTimer = setInterval(() => { if (!document.hidden) tick(); }, 2500);
}
function showAiWriteFailures(failed, stopped) {
  openModal(`<button class="icon-btn modal-x" data-close>${ICONS.x}</button>
    <h2>${stopped ? "Writing stopped" : "Some jobs weren't written"}</h2>
    <p class="sub">${stopped ? `${esc(stopped)} The rest are still in the queue.` : "They're still in the queue. Open one to try again, or use Copy prompt / Paste reply."}</p>
    <ul class="ai-fail">${failed.map((f) => `<li><b>${esc(f.company || "")}</b> · ${esc(f.title || "")}<br><span class="hint">${esc(f.problem)}</span></li>`).join("")}</ul>
    <div class="modal-actions"><button class="btn btn-primary" data-close>OK</button></div>`);
}

/* ── Clear queue: only jobs still waiting for the AI ("queued"). Jobs with
   materials already written stay in "Ready for your review". ────────────── */
function syncClearQueueBtn(waiting, ready) {
  const w = $("#aiWriteAllBtn");
  if (w && !w.dataset.running) { w.hidden = !(aiCfg.configured && waiting); $(".ai-lbl", w).textContent = `Write all with AI (${waiting})`; }
  const b = $("#clearQueueBtn");
  if (!b) return;
  b.hidden = !(waiting + ready);
  b.dataset.waiting = String(waiting || 0);
  b.dataset.ready = String(ready || 0);
}
const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const dayOffset = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return isoDay(d); };
// "On or before <day>" means before the start of the next day.
const dayAfter = (day) => { const d = new Date(day + "T00:00:00"); d.setDate(d.getDate() + 1); return isoDay(d); };
function confirmClearQueue() {
  const waiting = Number($("#clearQueueBtn")?.dataset.waiting || 0);
  const ready = Number($("#clearQueueBtn")?.dataset.ready || 0);
  const quick = [["7", "Older than 1 week"], ["14", "2 weeks"], ["30", "1 month"], ["all", "Everything"]];
  openModal(`<button class="icon-btn modal-x" data-close>${ICONS.x}</button>
    <h2>Clear the queue</h2>
    <p class="sub">Archive jobs you queued and never got to. Archived jobs leave the Queue and the Jobs list, keep their materials, and don't count as "not interested" for your recommendations.</p>
    <div class="field"><label>Added to the queue on or before</label>
      <div class="ob-chips" id="cqQuick">${quick.map(([v, l]) => `<button type="button" class="ob-chip ${v === "14" ? "on" : ""}" data-q="${v}">${esc(l)}</button>`).join("")}</div>
      <input type="date" class="input" id="cqDate" style="max-width:200px;margin-top:9px" max="${isoDay(new Date())}" value="${dayOffset(14)}">
    </div>
    <div class="field"><label>Which jobs</label>
      <label class="cq-opt"><input type="checkbox" id="cqWaiting" ${waiting ? "checked" : ""}> Waiting for the AI <span class="hint">${waiting} in queue</span></label>
      <label class="cq-opt"><input type="checkbox" id="cqReady" ${ready && !waiting ? "checked" : ""}> Ready for your review <span class="hint">${ready} in queue</span></label>
    </div>
    <p class="sub" id="cqPreview" role="status">Counting…</p>
    <div class="modal-actions"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="clearQueueGo" disabled>${ico("trash", "btn-ico")}<span class="cq-label">Archive</span></button></div>`);
  const opts = () => {
    const date = $("#cqDate").value;
    return { before: date ? dayAfter(date) : null, waiting: $("#cqWaiting").checked, ready: $("#cqReady").checked };
  };
  let seq = 0;
  const preview = async () => {
    const o = opts(), mine = ++seq;
    const qs = new URLSearchParams({ waiting: o.waiting, ready: o.ready, ...(o.before ? { before: o.before } : {}) });
    let n = 0;
    try { n = (await api("/api/queue/clear-preview?" + qs)).count; } catch (e) { n = 0; }
    if (mine !== seq || !$("#cqPreview")) return;
    $("#cqPreview").textContent = n ? `${n} job${n === 1 ? "" : "s"} will be archived.` : "No queued jobs match.";
    $("#clearQueueGo").disabled = !n;
    $("#clearQueueGo .cq-label").textContent = n ? `Archive ${n} job${n === 1 ? "" : "s"}` : "Archive";
  };
  $$("#cqQuick [data-q]").forEach((b) => (b.onclick = () => {
    $$("#cqQuick [data-q]").forEach((x) => x.classList.toggle("on", x === b));
    $("#cqDate").value = b.dataset.q === "all" ? isoDay(new Date()) : dayOffset(Number(b.dataset.q));
    preview();
  }));
  $("#cqDate").oninput = () => { $$("#cqQuick [data-q]").forEach((x) => x.classList.remove("on")); preview(); };
  $("#cqWaiting").onchange = preview;
  $("#cqReady").onchange = preview;
  preview();
  $("#clearQueueGo").onclick = async () => {
    $("#clearQueueGo").disabled = true;
    try {
      const res = await api("/api/queue/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(opts()) });
      closeModal();
      toast(res.cleared ? `Archived ${res.cleared} job${res.cleared === 1 ? "" : "s"} from the queue` : "Nothing matched", "ok");
    } catch (e) { closeModal(); toast("Couldn't clear the queue", "err"); }
    refreshCounts();
    loadGrouped(QUEUE_GROUPS, QUEUE_EMPTY_ARGS);
  };
}

/* ── Applications: one merged view — at-a-glance, company bubbles, and the
   full learned-preference insights, all in the same scroll. No tabs, no
   separate Insights page. Drilling into a company (click a bubble) swaps
   this out for the familiar list+detail history view. ─────────────────── */
let appsData = null;
let appsInsights = null;
let appsCompanyFilter = null;

// Shared by the at-a-glance strip and the full insights section below it.
function insightsTilesHtml(ins) {
  const m = ins.model;
  return `<div class="grid tiles" style="margin-bottom:16px">
    <div class="tile"><div class="t-top"><span class="t-label">Decisions</span>${ico("bolt")}</div><div class="t-num">${ins.totals.decided}</div><div class="t-foot">${ins.totals.pursued} pursued · ${ins.totals.rejected} passed</div></div>
    <div class="tile"><div class="t-top"><span class="t-label">Pursue rate</span>${ico("check")}</div><div class="t-num ok">${ins.totals.pursue_rate != null ? Math.round(ins.totals.pursue_rate * 100) + "%" : "—"}</div><div class="t-foot">of decided jobs</div></div>
    <div class="tile"><div class="t-top"><span class="t-label">Signals</span>${ico("brain")}</div><div class="t-num accent">${m.n_features}</div><div class="t-foot">feature weights</div></div>
    <div class="tile"><div class="t-top"><span class="t-label">Starred</span>${ico("star")}</div><div class="t-num">${ins.totals.starred}</div><div class="t-foot">your shortlist</div></div>
  </div>`;
}
function insightsBannerHtml(ins) {
  const m = ins.model;
  return m.ready
    ? `<div class="model-banner ready">${ico("check")}<div class="mb-txt"><b>Model active.</b> Learned from ${m.pos} pursued and ${m.neg} rejected jobs across ${m.n_features} signals. The <b>For you</b> sort now blends this with base relevance.</div></div>`
    : `<div class="model-banner">${ico("brain")}<div class="mb-txt"><b>Still learning.</b> It has ${m.pos} pursued and ${m.neg} rejected so far. <b>Dismiss</b> a few jobs you're not into (and star ones you love) so it can learn what to avoid, not just what you like.</div></div>`;
}
// The affinity panels + activity chart — everything from the old standalone
// Insights page, minus the tiles (already shown once, at the top).
function insightsPanelsHtml(ins) {
  const m = ins.model;
  const allW = [];
  ["role", "city", "company", "kw", "seniority", "sponsorship", "startup"].forEach((ns) => {
    (ins.likes[ns] || []).forEach((x) => allW.push(Math.abs(x.weight)));
    (ins.dislikes[ns] || []).forEach((x) => allW.push(Math.abs(x.weight)));
  });
  const maxW = Math.max(0.5, ...allW);
  const likePanel = (title, ns) => `<div class="panel"><h3>${title}</h3>${affRows(ins.likes[ns] || [], maxW)}</div>`;
  const maxN = ins.timeline.length ? Math.max(1, ...ins.timeline.map((d) => d.n)) : 1;
  const spark = ins.timeline.length
    ? `<div class="spark-wrap"><div class="spark">${ins.timeline.map((d) => `<div class="spark-col" title="${d.day}: ${d.n}"><span class="spark-n">${d.n || ""}</span><span class="bar" style="height:${(d.n / maxN) * 100}%"></span></div>`).join("")}</div></div>`
    : `<div style="color:var(--faint);font-size:12.5px">No activity logged yet.</div>`;
  return `
    <div class="grid aff-grid" style="margin-bottom:16px">
      ${likePanel("Roles", "role")}
      ${likePanel("Locations", "city")}
      ${likePanel("Keywords", "kw")}
      ${likePanel("Companies", "company")}
    </div>
    ${m.ready ? `<div class="grid aff-grid" style="margin-bottom:16px">
      <div class="panel"><h3>Passed on</h3>${affRows([...(ins.dislikes.kw || []), ...(ins.dislikes.role || []), ...(ins.dislikes.city || [])].sort((a, b) => a.weight - b.weight).slice(0, 8), maxW)}</div>
      <div class="panel"><h3>Level &amp; type</h3>${affRows([...(ins.likes.seniority || []), ...(ins.likes.startup || []), ...(ins.likes.sponsorship || [])], maxW)}</div>
    </div>` : ""}
    <div class="panel"><h3>Applications <span class="pill muted">30d</span></h3>${spark}</div>`;
}

function computeApplicationCompanies(data) {
  const byCo = new Map();
  for (const [status] of APP_GROUPS) {
    for (const j of (data.groups[status] || [])) {
      if (!byCo.has(j.company)) byCo.set(j.company, { company: j.company, items: [], counts: {} });
      const c = byCo.get(j.company);
      c.items.push(j);
      c.counts[status] = (c.counts[status] || 0) + 1;
    }
  }
  return [...byCo.values()].sort((a, b) => (b.items.length - a.items.length) || a.company.localeCompare(b.company));
}
function companyBubbleHtml(c) {
  const tags = [
    c.counts.interview ? `<span class="co-tag interview">${c.counts.interview} interviewing</span>` : "",
    c.counts.offer ? `<span class="co-tag offer">${c.counts.offer} offer</span>` : "",
  ].filter(Boolean).join("");
  return `<button class="co-bubble" data-co="${esc(c.company)}">
    ${companyAvatarHtml(c.company)}
    <div class="co-bubble-name">${esc(c.company)}</div>
    <div class="co-bubble-n">${c.items.length} application${c.items.length === 1 ? "" : "s"}</div>
    ${tags ? `<div class="co-bubble-tags">${tags}</div>` : ""}
  </button>`;
}
async function renderApplications() {
  $("#view").innerHTML = `
    <div class="pagehead">
      <div class="pagehead-l"><h1 class="pagetitle">Applications</h1><p class="pagesub">Where things stand, by company — and what the model has learned.</p></div>
      <div class="pagehead-r">
        <a class="btn btn-ghost" href="/api/applications.csv" download="applications.csv">${ico("download", "btn-ico")}<span>CSV</span></a>
        <button class="btn btn-ghost" id="reloadBtn">${ico("refresh", "btn-ico")}<span>Refresh</span></button>
      </div>
    </div>
    <div class="apps-wrap" id="appsBodyWrap"></div>`;
  $("#reloadBtn").onclick = reload;
  await loadApplications();
}
async function loadApplications() {
  const wrap = $("#appsBodyWrap"); if (!wrap) return;
  wrap.innerHTML = `<div class="scroll pad narrowpad">${skeletons(3)}</div>`;
  const [apps, ins] = await Promise.all([api("/api/applications"), api("/api/insights").catch(() => null)]);
  appsData = apps;
  appsInsights = ins;
  if (appsCompanyFilter && !computeApplicationCompanies(appsData).some((c) => c.company === appsCompanyFilter)) appsCompanyFilter = null;
  if (appsCompanyFilter) renderAppsDrill(); else renderAppsOverview();
}
// Default landing view: Companies (bubbles) on the left at 70% width, its
// own scroll; Insights (banner, at-a-glance, affinity panels, activity) on
// the right at 30%, no tabs. Full per-job details only show up once you
// drill into a company.
function renderAppsOverview() {
  const wrap = $("#appsBodyWrap"); if (!wrap || !appsData) return;
  const companies = computeApplicationCompanies(appsData);
  const bubblesHtml = companies.length
    ? `<div class="co-bubbles">${companies.map(companyBubbleHtml).join("")}</div>`
    : emptyState("applications", "No applications yet", "Queue a job for your AI, or mark one as applied, and it lands here.");
  wrap.innerHTML = `<div class="apps-split">
    <div class="apps-col-companies scroll pad">
      <div class="apps-section-h apps-section-h--first">Companies</div>
      ${bubblesHtml}
    </div>
    <div class="apps-col-insights scroll pad">
      ${appsInsights ? insightsBannerHtml(appsInsights) : ""}
      ${appsInsights ? `<div class="apps-section-h apps-section-h--first">At a glance</div>${insightsTilesHtml(appsInsights)}` : ""}
      ${appsInsights ? insightsPanelsHtml(appsInsights) : ""}
    </div>
  </div>`;
  $$("[data-co]", wrap).forEach((el) => (el.onclick = () => { appsCompanyFilter = el.dataset.co; selectedId = null; renderAppsDrill(); }));
}
// Drill-in: the familiar list+detail split, scoped to one company — this is
// where the full history (cover letter, CV variant, status) lives on demand.
function renderAppsDrill() {
  const wrap = $("#appsBodyWrap"); if (!wrap) return;
  wrap.innerHTML = `
    <div class="apps-drillbar"><button class="linklike" id="appsBack">← All companies</button><span class="apps-drillco">${esc(appsCompanyFilter)}</span></div>
    <div class="split"><section id="list" class="list"></section><section id="detail" class="detail"></section></div>`;
  $("#appsBack").onclick = () => { appsCompanyFilter = null; selectedId = null; renderAppsOverview(); };
  renderAppsList();
}
function renderAppsList() {
  const list = $("#list"); if (!list || !appsData) return;
  const parts = []; listCache = [];
  for (const [status, heading, iconName] of APP_GROUPS) {
    const items = (appsData.groups[status] || []).filter((j) => j.company === appsCompanyFilter);
    if (!items.length) continue;
    parts.push(`<div class="group-label">${ico(iconName)} ${esc(heading)} <span class="n">${items.length}</span></div>`);
    items.forEach((j) => { listCache.push(j.id); parts.push(cardHtml(j)); });
  }
  list.innerHTML = parts.length ? parts.join("") : emptyState("applications", `No applications for ${appsCompanyFilter}`, "");
  wireCards();
  if (selectedId && listCache.includes(selectedId)) renderDetail(selectedId); else clearDetail("applications");
}

/* ── Application Q&A chat (reusable: Queue page + Apply Workspace drawer) ─ */
function createQaChat(prefix) {
  const ids = { messages: `${prefix}Messages`, text: `${prefix}Text`, mention: `${prefix}Mention`, refs: `${prefix}Refs`, send: `${prefix}Send` };
  const st = { jobs: [], refs: [], mentionList: [], mentionSel: 0, pollTimer: null };
  const el = (id) => $("#" + id);

  function stopPoll() { if (st.pollTimer) { clearInterval(st.pollTimer); st.pollTimer = null; } }
  async function refreshJobs() {
    try {
      const a = await api("/api/applications");
      // any job you've generated materials for is referenceable (queued, ready, applied, …)
      st.jobs = Object.values(a.groups).flat().map((j) => ({ id: j.id, company: j.company, title: j.title, status: j.status }));
    } catch (e) { st.jobs = []; }
  }
  function mentionCtx() {
    const t = el(ids.text); if (!t) return null;
    const upto = t.value.slice(0, t.selectionStart);
    const m = upto.match(/(^|\s)@([\w-]*)$/);      // @ at a word boundary, up to the caret
    return m ? { q: m[2], start: t.selectionStart - m[2].length - 1 } : null;
  }
  function handleMention() {
    const ctx = mentionCtx();
    if (!ctx) return hideMention();
    const q = ctx.q.toLowerCase().replace(/[^a-z0-9]/g, "");
    st.mentionList = st.jobs.filter((j) => (j.company + j.title).toLowerCase().replace(/[^a-z0-9]/g, "").includes(q)).slice(0, 6);
    if (!st.mentionList.length) return hideMention();
    st.mentionSel = 0; renderMention();
  }
  function renderMention() {
    const pop = el(ids.mention); if (!pop) return;
    pop.innerHTML = st.mentionList.map((j, i) =>
      `<div class="qa-mi ${i === st.mentionSel ? "sel" : ""}" data-i="${i}"><span class="qa-mi-co">${esc(j.company)}</span><span class="qa-mi-title">${esc(j.title)}</span></div>`).join("");
    pop.hidden = false;
    pop.querySelectorAll(".qa-mi").forEach((elm) => (elm.onmousedown = (e) => { e.preventDefault(); pickMention(st.mentionList[+elm.dataset.i]); }));
  }
  function hideMention() { const p = el(ids.mention); if (p) { p.hidden = true; } st.mentionList = []; }
  function pickMention(job) {
    const t = el(ids.text); const ctx = mentionCtx(); if (!ctx || !job) return;
    const token = "@" + job.company.replace(/\s+/g, "");
    const before = t.value.slice(0, ctx.start);
    const after = t.value.slice(t.selectionStart);
    t.value = `${before}${token} ${after}`;
    const caret = (before + token + " ").length;
    t.setSelectionRange(caret, caret);
    addRef(job); hideMention(); t.focus();
  }
  function keydown(e) {
    const pop = el(ids.mention);
    if (pop && !pop.hidden && st.mentionList.length) {
      if (e.key === "ArrowDown") { e.preventDefault(); e.stopPropagation(); st.mentionSel = (st.mentionSel + 1) % st.mentionList.length; return renderMention(); }
      if (e.key === "ArrowUp") { e.preventDefault(); e.stopPropagation(); st.mentionSel = (st.mentionSel - 1 + st.mentionList.length) % st.mentionList.length; return renderMention(); }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); e.stopPropagation(); return pickMention(st.mentionList[st.mentionSel]); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); return hideMention(); }
    }
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); }
  }
  function addRef(job) { if (!st.refs.some((r) => r.id === job.id)) { st.refs.push(job); renderRefs(); } }
  function removeRef(id) { st.refs = st.refs.filter((r) => r.id !== id); renderRefs(); }
  function renderRefs() {
    const bar = el(ids.refs); if (!bar) return;
    bar.hidden = !st.refs.length;
    bar.innerHTML = st.refs.map((r) =>
      `<span class="qa-ref">${ico("jobs")}<span class="qa-ref-co">${esc(r.company)}</span><span class="qa-ref-t">${esc(r.title)}</span><button class="qa-ref-x" data-ref="${r.id}">${ICONS.x}</button></span>`).join("");
    bar.querySelectorAll("[data-ref]").forEach((b) => (b.onclick = () => removeRef(b.dataset.ref)));
  }
  function bubble(q) {
    const tag = q.company ? `<span class="qa-co">${esc(q.company)}</span>` : "";
    const ans = q.status === "answered"
      ? `<div class="qa-a"><div class="qa-a-text">${esc(q.answer)}</div>
          <button class="btn btn-ghost btn-sm copy-btn" data-copyq="${q.id}" data-lbl="1" data-text="${esc(q.answer)}">${ico("copy", "btn-ico")}<span>Copy</span></button></div>`
      : `<div class="qa-pending">${ico("clock")} Waiting for your AI (“follow prompts/answer.md”), or:
          ${aiCfg.configured ? `<button class="btn btn-primary btn-sm" data-qai="${esc(q.id)}">${ico("sparkle", "btn-ico")}<span class="ai-lbl">Answer with AI</span></button>` : ""}
          <button class="btn btn-ghost btn-sm" data-qprompt="${esc(q.id)}">${ico("copy", "btn-ico")}<span>Copy prompt</span></button>
          <button class="btn btn-ghost btn-sm" data-qpaste="${esc(q.id)}">${ico("upload", "btn-ico")}<span>Paste answer</span></button></div>`;
    return `<div class="qa-msg">
      <div class="qa-q"><span class="qa-q-text">${esc(q.question)}</span>${tag}
        <button class="icon-btn qa-del" data-delq="${q.id}" title="Delete">${ICONS.trash}</button></div>
      ${ans}</div>`;
  }
  async function load() {
    const box = el(ids.messages); if (!box) return;
    const data = await api("/api/questions");
    // The 4 s poll re-fetches while answers are pending; re-render only when
    // something changed, so the thread doesn't jump to the bottom while you read.
    const sig = JSON.stringify(data);
    if (box._sig === sig) return;
    box._sig = sig;
    if (!data.questions.length) {
      box.innerHTML = `<div class="qa-empty">${ico("chat")}<p>No questions yet.<br>Ask one below, then have your AI answer it.</p></div>`;
    } else {
      box.innerHTML = data.questions.map(bubble).join("");
      box.querySelectorAll("[data-copyq]").forEach((b) => (b.onclick = () => copyText(b.dataset.text, b)));
      box.querySelectorAll("[data-delq]").forEach((b) => (b.onclick = async () => { await api("/api/questions/" + b.dataset.delq, { method: "DELETE" }); load(); refreshCounts(); }));
      box.querySelectorAll("[data-qai]").forEach((b) => (b.onclick = async () => {
        b.disabled = true; $(".ai-lbl", b).textContent = "Writing…";
        const r = await aiPost(`/api/questions/${b.dataset.qai}/ai-write`);
        if (r.ok) { toast("Answer written", "ok"); load(); refreshCounts(); return; }
        b.disabled = false; $(".ai-lbl", b).textContent = "Answer with AI"; toast(r.problems[0] || "Couldn't write the answer", "err");
      }));
      box.querySelectorAll("[data-qprompt]").forEach((b) => (b.onclick = async () => {
        try { const r = await api(`/api/questions/${b.dataset.qprompt}/ai-prompt`); copyText(r.prompt, b); } catch (e) { toast("Couldn't build the prompt", "err"); }
      }));
      box.querySelectorAll("[data-qpaste]").forEach((b) => (b.onclick = () => {
        const qid = b.dataset.qpaste;
        openModal(`<h2>Paste the AI's answer</h2>
          <textarea class="input ai-box" id="qaPasteBox" style="min-height:180px" placeholder="The answer text"></textarea>
          <div class="ai-problems" id="qaPasteProblems" hidden></div>
          <div class="modal-actions"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="qaPasteSave">Save answer</button></div>`);
        $("#qaPasteSave").onclick = async () => {
          const res = await fetch(`/api/questions/${qid}/answer`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: $("#qaPasteBox").value }) });
          const d = await res.json().catch(() => ({}));
          if (!res.ok) { const p = $("#qaPasteProblems"); p.hidden = false; p.innerHTML = (d.problems || ["Something went wrong."]).map((x) => esc(x)).join("<br>"); return; }
          closeModal(); toast("Answer saved", "ok"); load();
        };
      }));
      box.scrollTop = box.scrollHeight;
    }
    stopPoll();
    if (data.pending > 0) st.pollTimer = setInterval(() => { if (document.hidden) return; if (el(ids.messages)) load(); else stopPoll(); }, 4000);
  }
  async function send() {
    const t = el(ids.text); const q = (t.value || "").trim(); if (!q) return;
    const job_ids = st.refs.map((r) => r.id);
    t.disabled = true;
    try {
      await api("/api/questions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q, job_ids }) });
      toast(job_ids.length ? `Queued with ${job_ids.length} reference${job_ids.length > 1 ? "s" : ""} for your AI` : "Question queued for your AI", "info");
      t.value = ""; st.refs = []; renderRefs(); hideMention();
      await load(); refreshCounts();
    } catch (e) { toast("Couldn't save question", "err"); }
    finally { t.disabled = false; t.focus(); }
  }
  function wire() {
    const t = el(ids.text);
    t.addEventListener("input", handleMention);
    t.addEventListener("keydown", keydown);
    t.addEventListener("blur", () => setTimeout(hideMention, 150));
    el(ids.send).onclick = send;
    renderRefs();
  }
  return { ids, state: st, stopPoll, refreshJobs, addRef, wire, load };
}
const qaMain = createQaChat("qa");
const qaWorkspace = createQaChat("wsQa");

async function renderQAChat() {
  const host = $("#detail"); if (!host) return;
  qaMain.state.refs = [];
  await qaMain.refreshJobs();
  // The page may have been rebuilt (another page or job opened) while waiting.
  if (!host.isConnected) return;
  host.innerHTML = `
    <div class="qa">
      <div class="qa-top">
        <div class="section-h" style="margin:0">${ico("chat")} Application Q&amp;A</div>
        <p class="qa-hint">Ask a question a form asks. Type <b>@</b> to reference a queued job (e.g. <code>@Northwind</code>) so your AI can use that role and its generated materials. After asking, have your AI answer it (“follow prompts/answer.md”).</p>
      </div>
      <div class="qa-messages" id="qaMessages">${skeletons(2)}</div>
      <div class="qa-input">
        <div class="qa-refs" id="qaRefs" hidden></div>
        <div class="qa-row">
          <div class="qa-textwrap">
            <textarea class="input" id="qaText" rows="2" placeholder="e.g. Describe a full-stack project — or @Northwind rewrite this as a cover letter"></textarea>
            <div class="qa-mention" id="qaMention" hidden></div>
          </div>
          <button class="btn btn-primary" id="qaSend">${ico("send", "btn-ico")}<span>Ask</span></button>
        </div>
      </div>
    </div>`;
  qaMain.wire();
  await qaMain.load();
}

/* ── Same Q&A chat, as a collapsible drawer inside the Apply Workspace ──── */
function toggleWsQa() {
  const drawer = $("#wsQa"); if (!drawer) return;
  drawer.classList.toggle("open", wsQaOpenFlag);
}
async function renderWsQaPanel(job) {
  const host = $("#wsQaBody"); if (!host) return;
  qaWorkspace.state.refs = [];
  await qaWorkspace.refreshJobs();
  if (job && job.id) qaWorkspace.addRef({ id: job.id, company: job.company, title: job.title });
  host.innerHTML = `
    <p class="qa-hint">Ask a question this form asks. <b>${esc(job.company)}</b> is referenced below — type <b>@</b> to add another queued job. After asking, have your AI answer it.</p>
    <div class="qa-messages" id="wsQaMessages">${skeletons(2)}</div>
    <div class="qa-input">
      <div class="qa-refs" id="wsQaRefs" hidden></div>
      <div class="qa-row">
        <div class="qa-textwrap">
          <textarea class="input" id="wsQaText" rows="2" placeholder="e.g. Describe a full-stack project"></textarea>
          <div class="qa-mention" id="wsQaMention" hidden></div>
        </div>
        <button class="btn btn-primary" id="wsQaSend">${ico("send", "btn-ico")}<span>Ask</span></button>
      </div>
    </div>`;
  qaWorkspace.wire();
  await qaWorkspace.load();
}
async function loadGrouped(groups, emptyArgs) {
  $("#list").innerHTML = skeletons(4);
  const data = await api("/api/applications");
  const parts = []; let total = 0; listCache = [];
  for (const [status, heading, iconName] of groups) {
    const items = data.groups[status] || [];
    if (!items.length) continue;
    total += items.length;
    parts.push(`<div class="group-label">${ico(iconName)} ${esc(heading)} <span class="n">${items.length}</span></div>`);
    items.forEach((j) => { listCache.push(j.id); parts.push(cardHtml(j)); });
  }
  $("#list").innerHTML = total ? parts.join("") : emptyState(...emptyArgs);
  syncClearQueueBtn((data.groups.queued || []).length, (data.groups.materials_ready || []).length);
  wireCards();
  if (selectedId && listCache.includes(selectedId)) renderDetail(selectedId); else clearDetail(page);
}

/* ═══════════════════════════════════════════════════════════════════════════
   Page: Overview
   ═══════════════════════════════════════════════════════════════════════════ */
function greeting() {
  const h = new Date().getHours();
  const t = h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  return config.owner_name ? `${t}, ${config.owner_name.split(" ")[0]}` : t;
}

/* ── "This week" applications strip (Overview header, beside Harvest) ──── */
const WS_DOW = ["M", "T", "W", "T", "F", "S", "S"];
function wsLocalKey(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function wsWeekDays() {
  const now = new Date();
  const dow = (now.getDay() + 6) % 7; // Monday = 0 .. Sunday = 6
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - dow);
  return Array.from({ length: 7 }, (_, i) => new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i));
}
async function loadWeekStrip() {
  const host = $("#weekStrip"); if (!host) return;
  let applied = [];
  try { applied = (await api("/api/applications/week")).applied || []; } catch (e) {}
  const host2 = $("#weekStrip"); if (!host2) return;   // page may have moved on while this awaited
  const days = wsWeekDays();
  const todayKey = wsLocalKey(new Date());
  const counts = new Map(days.map((d) => [wsLocalKey(d), 0]));
  applied.forEach((ts) => {
    const d = new Date(ts);
    if (isNaN(d.getTime())) return;
    const key = wsLocalKey(d);
    if (counts.has(key)) counts.set(key, counts.get(key) + 1);
  });
  const cols = days.map((d, i) => {
    const key = wsLocalKey(d);
    const n = counts.get(key) || 0;
    const state = key === todayKey ? "today" : key < todayKey ? "past" : "future";
    const shown = state === "future" ? 0 : Math.min(6, n);
    const ticks = Array.from({ length: shown }, () => `<span class="ws-tick"></span>`).join("");
    const dow = d.toLocaleDateString(undefined, { weekday: "short" });
    const tip = n ? `${dow} ${d.getDate()} · ${n} application${n === 1 ? "" : "s"}` : "No applications";
    return `<div class="ws-col ws-${state}" title="${esc(tip)}">
      <div class="ws-ticks">${ticks}</div>
      <div class="ws-lbl">${WS_DOW[i]}</div>
    </div>`;
  }).join("");
  host2.innerHTML = `<div class="ws-label">This<br>week</div><div class="ws-cols">${cols}</div>`;
}
async function renderOverview() {
  $("#view").innerHTML = `<div class="pagehead"><div class="pagehead-l"><h1 class="pagetitle">Overview</h1><p class="pagesub">Your job hunt at a glance.</p></div>
    <div class="pagehead-r">
      <div class="week-strip" id="weekStrip" title="Applications sent this week"></div>
      <button class="btn btn-ghost btn-sm harvest-trigger" id="ovHarvestBtn" data-label="Harvest">${ico("sparkle", "btn-ico")}<span class="btn-txt">Harvest</span></button>
      <button class="btn btn-ghost" id="reloadBtn">${ico("refresh", "btn-ico")}<span>Refresh</span></button>
    </div></div>
    <div class="scroll pad" id="ovBody">${skeletons(1)}</div>`;
  $("#reloadBtn").onclick = reload;
  $("#ovHarvestBtn").onclick = doHarvest;
  loadWeekStrip();
  const [stats, ins, jobsData] = await Promise.all([
    api("/api/stats"), api("/api/insights"), api("/api/jobs?sort=for_you&level=suitable"),
  ]);
  const bs = stats.by_status || {};
  const picks = jobsData.jobs.filter((j) => j.status === "interested").slice(0, 5);
  const funnelRows = [
    ["interested", "Interested"], ["queued", "Queued"], ["materials_ready", "Ready"],
    ["applied", "Applied"], ["interview", "Interview"], ["offer", "Offer"], ["rejected", "Closed"],
  ];
  const maxF = Math.max(1, ...funnelRows.map(([k]) => bs[k] || 0));
  const tile = (label_, num, cls, foot, icon, pageLink) =>
    `<div class="tile ${pageLink ? "click" : ""}" ${pageLink ? `data-goto="${pageLink}"` : ""}>
      <div class="t-top"><span class="t-label">${label_}</span>${ico(icon)}</div>
      <div class="t-num ${cls || ""}">${num}</div><div class="t-foot">${foot}</div></div>`;

  $("#ovBody").innerHTML = `
    <h1 class="hello">${esc(greeting())}</h1>
    <p class="hello-sub">${ins.totals.pursued} pursued · ${ins.totals.applied} applied · ${counts.pending} waiting for your review.</p>
    <div class="grid tiles" style="margin-bottom:16px">
      ${tile("Jobs that fit you", stats.browsable, "accent", "matched to your level", "jobs", "jobs")}
      ${tile("Ready to review", counts.pending || 0, counts.pending ? "ok" : "", "materials generated", "check", "queue")}
      ${tile("Applied", ins.totals.applied, "", "in flight", "send", "applications")}
      ${tile("Starred", ins.totals.starred, "", "your shortlist", "star", "jobs")}
    </div>
    <div class="grid two-col">
      <div class="panel">
        <h3>${ico("bolt")} Top picks for you <a data-goto="jobs">See all →</a></h3>
        <div class="picks">${picks.length ? picks.map((j) => `<div class="pick" data-id="${j.id}" tabindex="0" role="link">
          <span class="p-score">${pct(j.for_you)}</span>
          <div class="p-main"><div class="p-title">${esc(j.title)}</div><div class="p-co">${esc(j.company)} · ${esc(CITY_LABEL[j.city] || j.city)}</div></div>
          ${ico("arrow")}</div>`).join("") : emptyState("sparkle", "Nothing to pick yet", "Harvest jobs to get started.")}</div>
      </div>
      <div class="panel">
        <h3>${ico("insights")} Pipeline <a data-goto="insights">Insights →</a></h3>
        <div class="funnel">${funnelRows.map(([k, l]) => `<div class="fn-row">
          <span class="fn-k"><span class="dotc" style="background:${STATUS_COLOR[k]}"></span>${l}</span>
          <span class="fn-bar"><span style="--f:${(bs[k] || 0) / maxF};background:${STATUS_COLOR[k]}"></span></span>
          <span class="fn-n">${bs[k] || 0}</span></div>`).join("")}</div>
      </div>
    </div>`;
  // "insights" was a distinct page/tab once; it now just lives further down
  // the Applications view, so the goto target collapses to that page.
  $$("[data-goto]").forEach((el) => (el.onclick = () => setPage(el.dataset.goto === "insights" ? "applications" : el.dataset.goto)));
  $$(".pick[data-id]").forEach((el) => {
    el.onclick = () => { selectedId = el.dataset.id; setPage("jobs"); };
    el.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); el.click(); } };
  });
}

/* ═══════════════════════════════════════════════════════════════════════════
   Insights — affinity rows shared by the panels rendered inside Applications
   ═══════════════════════════════════════════════════════════════════════════ */
function affRows(list, maxW) {
  if (!list.length) return `<div style="color:var(--faint);font-size:12.5px;padding:4px 0">Not enough signal yet.</div>`;
  return `<div class="aff">${list.map((x) => {
    const w = Math.min(1, Math.abs(x.weight) / maxW);
    const side = x.weight >= 0 ? "pos" : "neg";
    const style = x.weight >= 0 ? `left:50%;width:${w * 50}%` : `right:50%;width:${w * 50}%`;
    return `<div class="aff-row"><span class="aff-k">${label(String(x.value))}</span>
      <span class="aff-track"><span class="${side}" style="${style}"></span></span>
      <span class="aff-sup">${x.pos}✓ ${x.neg}✕</span></div>`;
  }).join("")}</div>`;
}

/* ═══════════════════════════════════════════════════════════════════════════
   Page: Profile (search preferences + CV + application voice, all editable)
   ═══════════════════════════════════════════════════════════════════════════ */
let profileEditing = false;
const PREF_EXP = [["", "No preference"], ["0-1", "0-1 yrs"], ["1-3", "1-3 yrs"], ["3-5", "3-5 yrs"], ["5-8", "5-8 yrs"], ["8+", "8+ yrs"]];
const PREF_LANG = [["", "No preference"], ...[["english", "English"], ["french", "French"], ["german", "German"], ["spanish", "Spanish"], ["portuguese", "Portuguese"], ["italian", "Italian"], ["dutch", "Dutch"], ["posting", "Same as the posting"]]];
const PREF_MIN_SCORE = [["0", "Show all"], ["10", "10%"], ["20", "20%"], ["30", "30%"], ["40", "40%"], ["50", "50%"]];
const PREF_MAX_AGE = [["7", "1 week"], ["14", "2 weeks"], ["30", "1 month"], ["60", "2 months"], ["90", "3 months"], ["0", "No limit"]];

async function renderProfile() {
  $("#view").innerHTML = `<div class="pagehead"><div class="pagehead-l"><h1 class="pagetitle">Profile</h1><p class="pagesub">What you search for, and the CV and voice that shape every application.</p></div>
    <div class="pagehead-r"><div class="seg"><button data-mode="view" class="${!profileEditing ? "on" : ""}">Preview</button><button data-mode="edit" class="${profileEditing ? "on" : ""}">Edit</button></div></div></div>
    <div class="scroll pad" id="profBody">${skeletons(1)}</div>`;
  $$('.seg [data-mode]').forEach((b) => (b.onclick = () => { profileEditing = b.dataset.mode === "edit"; renderProfile(); }));
  const [p, pref] = await Promise.all([api("/api/profile"), api("/api/preferences")]);
  const prefsHtml = searchPrefsHtml(pref);
  const cvBlock = profileEditing
    ? `<div><div class="section-h">My CV <span class="pill muted">cv/cv.md</span></div><textarea class="input" id="cvEdit" style="min-height:44vh">${esc(p.cv)}</textarea>${cvFileControls("cvEdit")}</div>`
    : `<div><div class="section-h">My CV <span class="pill muted">cv/cv.md</span></div><div class="panel">${mdLite(p.cv || "(no cv.md yet — switch to Edit to add one)")}</div></div>`;
  const voiceBlock = profileEditing
    ? `<div><div class="section-h">Application voice <span class="pill muted">preferences.md</span></div><textarea class="input" id="prefEdit" style="min-height:44vh">${esc(p.preferences)}</textarea></div>`
    : `<div><div class="section-h">Application voice <span class="pill muted">preferences.md</span></div><div class="panel">${mdLite(p.preferences || "(no preferences.md)")}</div></div>`;
  const saveRow = profileEditing
    ? `<div class="modal-actions" style="justify-content:flex-start"><button class="btn btn-primary" id="saveProf">${ico("check", "btn-ico")}<span>Save CV &amp; voice</span></button></div>` : "";

  $("#profBody").innerHTML = `${prefsHtml}
    <div class="grid two-col" style="margin-top:20px">${cvBlock}${voiceBlock}</div>${saveRow}`;

  wireSearchPrefs(pref);
  if (profileEditing) {
    wireCvFile("cvEdit", "cvEdit");
    $("#saveProf").onclick = async () => {
      await api("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cv: $("#cvEdit").value, preferences: $("#prefEdit").value }) });
      toast("CV & voice saved", "ok"); watchRescore();
    };
  }
}

/* ── Search preferences: countries, role families, titles, keywords ──────── */
// Working copy, mutated by the chip/tag widgets, read on save.
let spDraft = null;
function searchPrefsHtml(pref) {
  const P = pref.preferences || {};
  spDraft = {
    locations: [...(P.locations || [])], role_families: [...(P.role_families || [])],
    titles: [...(P.titles || [])], keywords: [...(P.keywords || [])],
    experience: P.experience || "", language: P.language || "",
    min_score: String(P.min_score ?? 20), max_age_days: String(P.max_age_days ?? 30),
  };
  const cat = pref.catalog || { locations: [], role_families: [] };
  const chip = (group, tok, lbl, on) => `<button type="button" class="ob-chip ${on ? "on" : ""}" data-sp="${group}" data-val="${esc(tok)}">${esc(lbl)}</button>`;
  const locChips = cat.locations.map(([t, l]) => chip("locations", t, l, spDraft.locations.includes(t))).join("");
  const roleChips = cat.role_families.map(([t, l]) => chip("role_families", t, l, spDraft.role_families.includes(t))).join("");
  const sel = (id, opts, cur) => `<select class="input" id="${id}" style="max-width:220px">${opts.map(([v, l]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  const savedPill = pref.saved ? `<span class="pill ok">saved</span>` : `<span class="pill muted">from onboarding</span>`;
  return `
    <div class="panel sp-panel">
      <div class="sp-head">
        <div><div class="section-h" style="margin:0">${ico("search")} Search preferences ${savedPill}</div>
          <p class="qa-hint" style="margin:6px 0 0">Where and what to search for. These drive the harvester and ranking — edit them here anytime, no need to re-onboard. <b>Leave a group empty to include everything.</b></p></div>
      </div>
      <div class="sp-grid">
        <div class="sp-field"><label class="sp-label">Locations &amp; countries</label><div class="ob-chips" id="sp-locations">${locChips}</div></div>
        <div class="sp-field"><label class="sp-label">Fields</label><div class="ob-chips" id="sp-role_families">${roleChips}</div></div>
        <div class="sp-field"><label class="sp-label">Job titles to target <span class="hint">e.g. "translator", "brand designer", "backend engineer"</span></label>
          <div class="sp-tags" id="sp-titles-tags"></div>
          <div class="ob-add"><input class="input" id="sp-titles-add" placeholder="Add a job title…"><button type="button" class="btn btn-ghost btn-sm" id="sp-titles-btn">Add</button></div></div>
        <div class="sp-field"><label class="sp-label">Keywords to boost <span class="hint">skills, tools or topics that should rank higher</span></label>
          <div class="sp-tags" id="sp-keywords-tags"></div>
          <div class="ob-add"><input class="input" id="sp-keywords-add" placeholder="Add a keyword…"><button type="button" class="btn btn-ghost btn-sm" id="sp-keywords-btn">Add</button></div></div>
        <div class="sp-field"><label class="sp-label">Experience level</label>${sel("sp-experience", PREF_EXP, spDraft.experience)}</div>
        <div class="sp-field"><label class="sp-label">Cover-letter language</label>${sel("sp-language", PREF_LANG, spDraft.language)}</div>
        <div class="sp-field"><label class="sp-label">Minimum match score <span class="hint">hide weaker matches from Jobs</span></label>${sel("sp-min_score", PREF_MIN_SCORE, spDraft.min_score)}</div>
        <div class="sp-field"><label class="sp-label">Hide postings older than <span class="hint">also skipped when harvesting</span></label>${sel("sp-max_age_days", PREF_MAX_AGE, spDraft.max_age_days)}</div>
      </div>
      <div class="sp-actions">
        <button class="btn btn-primary" id="sp-save">${ico("check", "btn-ico")}<span>Save preferences</span></button>
        <button class="btn btn-ok" id="sp-save-harvest">${ico("sparkle", "btn-ico")}<span>Save &amp; re-harvest</span></button>
      </div>
    </div>`;
}
function wireSearchPrefs() {
  // chip groups (locations, role_families): toggle membership in the draft
  $$("[data-sp]").forEach((b) => (b.onclick = () => {
    const g = b.dataset.sp, v = b.dataset.val;
    const arr = spDraft[g];
    const i = arr.indexOf(v);
    if (i >= 0) { arr.splice(i, 1); b.classList.remove("on"); }
    else { arr.push(v); b.classList.add("on"); }
  }));
  // tag inputs (titles, keywords)
  ["titles", "keywords"].forEach((g) => {
    const box = $(`#sp-${g}-tags`);
    const draw = () => {
      box.innerHTML = spDraft[g].map((t, i) =>
        `<span class="sp-tag">${esc(t)}<button type="button" data-rm="${g}" data-i="${i}">${ICONS.x}</button></span>`).join("")
        || `<span class="sp-tag-empty">none — matches everything</span>`;
      box.querySelectorAll("[data-rm]").forEach((x) => (x.onclick = () => { spDraft[g].splice(+x.dataset.i, 1); draw(); }));
    };
    const input = $(`#sp-${g}-add`);
    const add = () => { const v = input.value.trim(); if (v && !spDraft[g].some((t) => t.toLowerCase() === v.toLowerCase())) spDraft[g].push(v); input.value = ""; input.focus(); draw(); };
    $(`#sp-${g}-btn`).onclick = add;
    input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } };
    draw();
  });
  const collect = () => ({
    locations: spDraft.locations, role_families: spDraft.role_families,
    titles: spDraft.titles, keywords: spDraft.keywords,
    experience: $("#sp-experience").value, language: $("#sp-language").value,
    min_score: Number($("#sp-min_score").value), max_age_days: Number($("#sp-max_age_days").value),
  });
  const save = async () => {
    await api("/api/preferences", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(collect()) });
  };
  $("#sp-save").onclick = async () => { await save(); toast("Search preferences saved", "ok"); renderProfile(); watchRescore(); };
  $("#sp-save-harvest").onclick = async (e) => {
    const btn = e.currentTarget; btn.disabled = true;
    try {
      await save();
      toast("Saved — re-harvesting with your preferences…", "info");
      const s = await api("/api/harvest", { method: "POST" });
      toast(`Harvested ${s.kept} jobs${s.errors && s.errors.length ? ` · ${s.errors.length} skipped` : ""}`, "ok");
      await refreshCounts(); renderProfile();
    } catch (err) { toast("Re-harvest failed", "err"); btn.disabled = false; }
  };
}

/* ═══════════════════════════════════════════════════════════════════════════
   Page: How to use (About)
   ═══════════════════════════════════════════════════════════════════════════ */
function renderAbout() {
  const step = (n, title, body) => `<li class="step"><span class="step-n">${n}</span><div><div class="step-t">${title}</div><div class="step-b">${body}</div></div></li>`;
  const cmd = (c, where, body) => `<div class="cmd"><div class="cmd-top"><code class="cmd-code">${esc(c)}</code><span class="cmd-where">${where}</span></div><div class="cmd-body">${body}</div></div>`;
  const key = (k, d) => `<div class="kbd-row"><span class="kbd-keys">${k}</span><span class="kbd-desc">${d}</span></div>`;
  const pageRow = (icon, name, d) => `<div class="pg-row">${ico(icon)}<div><b>${name}</b> ${d}</div></div>`;

  $("#view").innerHTML = `
    <div class="pagehead"><div class="pagehead-l"><h1 class="pagetitle">${ico("book")} How to use job cache</h1>
      <p class="pagesub">The whole workflow, every command, and the shortcuts.</p></div></div>
    <div class="scroll pad narrowpad" id="aboutBody">
      <div class="ab-hero">
        <p>job cache finds real jobs, ranks them against your CV, and helps you apply, all locally and with <b>no API keys</b>. The AI is <b>whichever one you already use</b>: an agent such as Claude Code, Codex or Gemini CLI reads the <code>queue/</code> folder, or any chat AI gets a copied prompt and you paste its reply back. Nothing to pay for beyond what you already have. Assisted apply, not auto-apply: it finds, ranks, and drafts; you review and submit.</p>
      </div>

      <div class="ab-grid">
        <div class="panel ab-flow">
          <h3>${ico("bolt")} The workflow</h3>
          <ol class="steps">
            ${step(1, "Set what you want", "In <b>Profile → Search preferences</b>, pick your countries, fields, target titles and keywords (leave a group empty to include everything). This drives what gets harvested and how it's ranked.")}
            ${step(2, "Harvest", "Click <b>Harvest jobs</b> (bottom-left). It pulls fresh postings from free public ATS boards <b>and</b> keyless aggregators (Remotive, Arbeitnow, Jobicy, Himalayas, RemoteOK), so the pool is wide. The first launch does this automatically.")}
            ${step(3, "Browse", "Go to <b>Jobs</b>. Filter, search, and sort by <b>For you</b>. Star ones you like, take private notes, or dismiss the rest. Jobs you've applied to or dismissed drop out of this list.")}
            ${step(4, "Queue", "On a job you want, click <b>Queue for AI</b>. It moves to the <b>Queue</b> tab.")}
            ${step(5, "Generate", "Ask your AI agent to process the queue (Claude Code: <code>/apply</code>; Codex, Gemini CLI, Cursor: “follow prompts/apply.md”). Or, on any job, <b>Copy prompt</b> into a chat AI and <b>Paste reply</b> back. You get a tailored cover letter and notes in your voice.")}
            ${step(6, "Review &amp; apply", "Back in the app, open a queued job. Read the materials, hit <b>Apply workspace</b> for side-by-side copy-paste (or <b>Pop out</b> the form), submit, then click <b>Mark as applied</b>.")}
            ${step(7, "Answer questions", "For custom form questions (\"describe a project…\"), use the <b>Q&amp;A</b> on the Queue page. Type <b>@</b> to reference a job, ask, have your AI answer it, and copy the draft.")}
            ${step(8, "Track &amp; learn", "<b>Applications</b> tracks each one's status, grouped by company, with what the model has learned right below — it sharpens the <b>For you</b> ranking as you go.")}
          </ol>
        </div>

        <div class="ab-side">
          <div class="panel">
            <h3>${ico("terminal")} Commands</h3>
            <div class="cmd-list">
              ${cmd("./run.sh", "terminal", "Start the app at <code>localhost:8000</code>. First run installs everything and harvests jobs. Port busy? <code>PORT=8080 ./run.sh</code>.")}
              ${cmd("prompts/apply.md", "any AI agent", "Turn your queued jobs into tailored cover letters + notes, grouped by company. In Claude Code this is <code>/apply</code>.")}
              ${cmd("prompts/answer.md", "any AI agent", "Draft answers to the questions you asked in the Queue Q&amp;A (uses your @-referenced jobs). In Claude Code: <code>/answer</code>.")}
              ${cmd("prompts/onboard.md", "any AI agent", "Write your personal <code>preferences.md</code> after onboarding. In Claude Code: <code>/onboard</code>.")}
            </div>
          </div>
          <div class="panel">
            <h3>${ico("brain")} Good to know</h3>
            <div class="pg-list">
              ${pageRow("sparkle", "Bring your own AI.", "No keys needed. Agents read the <code>queue/</code> folder; chat apps get a copied prompt. Both follow the same <code>prompts/</code>.")}
              ${pageRow("insights", "It learns from you.", "Every queue, apply, star, and dismiss trains the local model behind the <b>For you</b> sort and <b>Insights</b>.")}
              ${pageRow("popout", "Some forms can't embed.", "Some sites block being framed. Use <b>Pop out</b> to open the form beside your materials.")}
            </div>
          </div>
        </div>
      </div>

      <div class="ab-grid2">
        <div class="panel">
          <h3>${ico("jobs")} The pages</h3>
          <div class="pg-list">
            ${pageRow("overview", "Overview", "your hunt at a glance, plus top picks.")}
            ${pageRow("jobs", "Jobs", "browse matches (hides applied &amp; dismissed).")}
            ${pageRow("queue", "Queue", "pursue jobs, review materials, and the Q&amp;A assistant.")}
            ${pageRow("applications", "Applications", "your tracker by company, with what the model has learned built in, and CSV export.")}
            ${pageRow("profile", "Profile", "your search preferences (countries, roles, titles, keywords), CV, and voice.")}
          </div>
        </div>
        <div class="panel">
          <h3>${ico("bolt")} Keyboard shortcuts</h3>
          <div class="kbd-grid">
            ${key(`<kbd>${MOD.trim()}</kbd><kbd>K</kbd>`, "Command palette (search + jump + actions)")}
            ${key("<kbd>g</kbd> then <kbd>o</kbd>/<kbd>j</kbd>/<kbd>q</kbd>/<kbd>a</kbd>/<kbd>p</kbd>/<kbd>h</kbd>", "Go to a page")}
            ${key("<kbd>j</kbd> / <kbd>k</kbd>", "Move up / down the list")}
            ${key("<kbd>s</kbd>", "Star the selected job")}
            ${key("<kbd>e</kbd>", "Queue the selected job")}
            ${key("<kbd>x</kbd>", "Dismiss the selected job")}
            ${key("<kbd>/</kbd>", "Search jobs")}
            ${key("<kbd>Esc</kbd>", "Close a dialog or the workspace")}
            ${key("<kbd>?</kbd>", "Show this shortcut list")}
          </div>
        </div>
      </div>

      <div class="panel ab-share">
        <h3>${ico("download")} Back up or move your data</h3>
        <p>In <b>Settings</b>, <b>Export</b> saves everything to one file: your CV, preferences (including any work-authorisation notes), jobs, decisions and letters. Treat it like your CV: keep it private. <b>Import</b> restores it on another computer. A friend should clone the repo and onboard with their own CV instead.</p>
      </div>
    </div>`;
}

/* ═══════════════════════════════════════════════════════════════════════════
   Apply workspace (iframe + copyable materials)
   ═══════════════════════════════════════════════════════════════════════════ */
let wsQaOpenFlag = false;
let wsOpenForId = null;   // id of the job currently docked in the workspace, or null
async function openWorkspace(id) {
  const host = $("#detail"); if (!host) return;
  const j = await api("/api/jobs/" + id);
  if (!j.apply_url) { toast("No apply URL for this job", "err"); return; }
  wsOpenForId = id;
  updateSidebarCompact();
  const m = j.materials_struct;
  const applied = j.status === "applied";
  const leftBlocks = m ? materialsHtml(m) : emptyState("sparkle", "No materials yet", "Queue it for your AI, or use Copy prompt on the job.");
  host.classList.add("ws-host");
  host.innerHTML = `
    <div class="ws-head">
      <div><div class="ws-title">${esc(j.title)}</div><div class="ws-co">${esc(j.company)} · ${esc(j.city)}</div></div>
      <span class="spacer"></span>
      ${applied ? `<span class="pill ok">Applied</span>` : `<button class="btn btn-ok" id="wsApply">${ico("check", "btn-ico")}<span>Mark as applied</span></button>`}
      <button class="icon-btn" id="wsClose" title="Close (Esc)">${ICONS.x}</button>
    </div>
    <div class="ws-body">
      <div class="ws-left">
        <div style="color:var(--muted);font-size:12.5px;line-height:1.6">Copy from here, paste into the form. If the form won't embed on the right, hit <b>Pop out</b> to open it in a window beside the app. Hover a paragraph for a per-paragraph copy button.</div>
        ${leftBlocks}
      </div>
      <div class="ws-right">
        <div class="ws-toolbar">
          <span class="url">${esc(j.apply_url)}</span>
          <button class="btn btn-ghost btn-sm" id="wsReload" title="Reload">${ico("refresh", "btn-ico")}</button>
          <button class="btn btn-primary btn-sm" id="wsPop">${ico("popout", "btn-ico")}<span>Pop out</span></button>
          <button class="btn btn-ghost btn-sm" id="wsQaToggle" title="Application Q&amp;A">${ico("chat", "btn-ico")}<span>Q&amp;A</span></button>
        </div>
        <div class="ws-hint">${ico("info")}<span>Loaded but the form looks blank? A handful of sites block framing hard enough that nothing renders right — hit <b>Pop out</b> above to open it in a window beside the app instead.</span></div>
        <div class="ws-stage" id="wsStage"></div>
      </div>
      <div class="ws-qa ${wsQaOpenFlag ? "open" : ""}" id="wsQa">
        <div class="ws-qa-head">
          <div class="section-h" style="margin:0">${ico("chat")} Application Q&amp;A</div>
          <span class="spacer"></span>
          <button class="icon-btn" id="wsQaClose" title="Collapse">${ICONS.x}</button>
        </div>
        <div class="ws-qa-body qa" id="wsQaBody">${skeletons(2)}</div>
      </div>
    </div>`;
  $$("[data-copy]", host).forEach((b) => (b.onclick = () => {
    const body = b.closest(".mat-block").querySelector(".mat-body");
    const text = b.classList.contains("para-copy") ? b.parentElement.textContent.trim() : body.dataset.text;
    copyText(text, b);
  }));
  $("#wsClose").onclick = closeWorkspace;
  $("#wsReload").onclick = () => loadWsStage(id, j.apply_url);
  $("#wsPop").onclick = () => openDirectPopout(j.apply_url);
  $("#wsQaToggle").onclick = () => { wsQaOpenFlag = !wsQaOpenFlag; toggleWsQa(); };
  $("#wsQaClose").onclick = () => { wsQaOpenFlag = false; toggleWsQa(); };
  const wa = $("#wsApply"); if (wa) wa.onclick = () => markApplied(id);  // closes workspace + goes to Queue
  loadWsStage(id, j.apply_url);
  await renderWsQaPanel(j);
}
// Opens the apply page in its own positioned window — used by the toolbar's
// "Pop out" button and by the blocked-embed fallback card's CTA.
function openDirectPopout(url) {
  const w = Math.min(1040, Math.floor(screen.availWidth * 0.52));
  const left = Math.max(0, screen.availWidth - w);
  const safe = safeUrl(url);
  if (!safe) { toast("This job's link isn't a web address", "err"); return; }
  const win = window.open(safe, "jobapply", `width=${w},height=${Math.max(700, screen.availHeight - 60)},left=${left},top=24`);
  if (win) win.opener = null;   // the employer page must not be able to navigate the dashboard
  else { toast("Allow pop-ups for localhost, or opening in a new tab", "info"); window.open(safe, "_blank", "noopener"); }
}
function wsBlockedHtml(url) {
  return `<div class="empty">${ico("lock")}<h3>Oh, guess this website won't let us in</h3>
    <p>This site doesn't allow being shown inside another page (or isn't answering). Open it in its own window; your materials stay here to copy from.</p>
    <button class="btn btn-primary" id="wsOpenDirect">${ico("popout", "btn-ico")}<span>Open job page</span></button></div>`;
}
// (Re)loads the right-hand stage. The backend checks the site's real
// X-Frame-Options / CSP headers: sites that allow framing get a real iframe
// (their own origin, so their JS works); sites that refuse get a pop-out card.
// Their choice is respected; nothing is re-served from here.
async function loadWsStage(id, url) {
  const stage = $("#wsStage");
  if (!stage) return;
  stage.innerHTML = `<div class="empty">${ico("refresh", "ico spin")}<h3>Loading the application page…</h3></div>`;
  let res;
  try { res = await fetch("/api/proxy?job_id=" + encodeURIComponent(id)); } catch (e) { res = null; }
  if (wsOpenForId !== id) return;   // closed or switched jobs while this was in flight
  if (!res || !res.ok) {
    stage.innerHTML = wsBlockedHtml(url);
    $("#wsOpenDirect", stage).onclick = () => openDirectPopout(url);
    return;
  }
  const data = await res.json();
  if (wsOpenForId !== id) return;
  if (data.mode === "direct" && safeUrl(url)) {
    stage.innerHTML = `<iframe class="ws-frame" id="wsFrame" src="${esc(safeUrl(url))}" sandbox="allow-forms allow-scripts allow-same-origin allow-popups"></iframe>`;
    return;
  }
  // The site refuses to be framed: respect that and offer a pop-out window.
  stage.innerHTML = wsBlockedHtml(url);
  $("#wsOpenDirect", stage).onclick = () => openDirectPopout(url);
}
function teardownWorkspace() {
  qaWorkspace.stopPoll();
  wsOpenForId = null;
  updateSidebarCompact();
  const host = $("#detail");
  if (host) host.classList.remove("ws-host");
}
function closeWorkspace() {
  const id = wsOpenForId;
  teardownWorkspace();
  if (id && listCache.includes(id)) renderDetail(id); else clearDetail(page);
}

/* ═══════════════════════════════════════════════════════════════════════════
   Command palette
   ═══════════════════════════════════════════════════════════════════════════ */
let palItems = [], palSel = 0;
async function openPalette() {
  $("#palette").hidden = false;
  $("#palette").innerHTML = `<div class="scrim" data-close></div><div class="palette">
    <input id="palInput" placeholder="Search jobs, jump to a page, run a command…" autocomplete="off">
    <div class="pal-list" id="palList"></div></div>`;
  $("[data-close]", $("#palette")).onclick = closePalette;
  const input = $("#palInput"); trapFocus($("#palette"));
  const commands = [
    { t: "Go to Overview", ico: "overview", run: () => setPage("overview"), sub: "Page" },
    { t: "Go to Jobs", ico: "jobs", run: () => setPage("jobs"), sub: "Page" },
    { t: "Go to Queue", ico: "queue", run: () => setPage("queue"), sub: "Page" },
    { t: "Go to Applications", ico: "applications", run: () => setPage("applications"), sub: "Page" },
    { t: "Go to Profile", ico: "profile", run: () => setPage("profile"), sub: "Page" },
    { t: "Go to How to use", ico: "book", run: () => setPage("about"), sub: "Page" },
    { t: "Harvest jobs", ico: "sparkle", run: () => { closePalette(); doHarvest(); }, sub: "Action" },
    { t: "Toggle theme", ico: config.theme === "dark" ? "sun" : "moon", run: toggleTheme, sub: "Action" },
    { t: "Open settings", ico: "settings", run: openSettings, sub: "Action" },
    { t: "Export data", ico: "download", run: () => { window.location = "/api/export"; }, sub: "Back up" },
  ];
  let jobs = [];
  try { jobs = (await api("/api/jobs?level=all&sort=for_you")).jobs; } catch (e) {}
  // The user can close the palette (Escape, scrim click) while this fetch is
  // still in flight — closePalette() wipes #palette's innerHTML, so #palList
  // is gone by the time we get here. Bail out instead of crashing on null.
  if ($("#palette").hidden || !$("#palList")) return;
  const render = () => {
    const list = $("#palList"); if (!list) return;
    const q = input.value.trim().toLowerCase();
    const cmdMatches = commands.filter((c) => !q || c.t.toLowerCase().includes(q));
    const jobMatches = q ? jobs.filter((j) => (j.title + " " + j.company).toLowerCase().includes(q)).slice(0, 7) : [];
    palItems = [...cmdMatches.map((c) => ({ ...c, kind: "cmd" })), ...jobMatches.map((j) => ({ t: j.title, sub: j.company, ico: "jobs", kind: "job", id: j.id }))];
    palSel = 0;
    list.innerHTML =
      (cmdMatches.length ? `<div class="pal-sec">Commands</div>` + cmdMatches.map((c, i) => palRow(c, i)).join("") : "") +
      (jobMatches.length ? `<div class="pal-sec">Jobs</div>` + jobMatches.map((j, i) => palRow({ t: j.title, sub: j.company, ico: "jobs" }, cmdMatches.length + i)).join("") : "");
    highlightPal();
  };
  input.oninput = render; render();
  input.onkeydown = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); palSel = Math.min(palItems.length - 1, palSel + 1); highlightPal(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); palSel = Math.max(0, palSel - 1); highlightPal(); }
    else if (e.key === "Enter") { e.preventDefault(); runPal(palSel); }
    else if (e.key === "Escape") closePalette();
  };
}
function palRow(c, i) { return `<div class="pal-item" data-i="${i}">${ico(c.ico)}<span class="p-main">${esc(c.t)}</span><span class="p-sub">${esc(c.sub || "")}</span></div>`; }
function highlightPal() {
  $$("#palList .pal-item").forEach((el) => el.classList.toggle("sel", +el.dataset.i === palSel));
  $$("#palList .pal-item").forEach((el) => (el.onclick = () => runPal(+el.dataset.i)));
  const sel = $(`#palList .pal-item[data-i="${palSel}"]`); if (sel) sel.scrollIntoView({ block: "nearest" });
}
function runPal(i) {
  const it = palItems[i]; if (!it) return;
  closePalette();
  if (it.kind === "job") { selectedId = it.id; setPage("jobs"); }
  else if (it.run) it.run();
}
function closePalette() { $("#palette").hidden = true; $("#palette").innerHTML = ""; releaseFocus(); }

/* ═══════════════════════════════════════════════════════════════════════════
   Modal: settings / onboarding / share
   ═══════════════════════════════════════════════════════════════════════════ */
// --- any chat AI: copy the prompt out, paste the reply back -----------------
// The prompt is shown in a text box as well as copied, because phones and
// plain-http pages can't always write to the clipboard.
async function openAiPrompt(id) {
  let r;
  try { r = await api(`/api/jobs/${id}/ai-prompt`); } catch (e) { toast("Couldn't build the prompt", "err"); return; }
  openModal(`<h2>Prompt for any AI</h2>
    <p class="sub">Paste this into ChatGPT, Gemini, Claude, a local model or any chat AI. It contains your CV and your preferences, including any work-authorisation notes, so only use an AI you trust with them (you can remove anything before pasting). Then come back and click <b>Paste reply</b>.</p>
    <textarea class="input ai-box" id="aiPromptBox" readonly>${esc(r.prompt)}</textarea>
    <div class="modal-actions"><button class="btn btn-ghost" data-close>Close</button><button class="btn btn-primary" id="aiPromptCopy">${ico("copy", "btn-ico")}<span>Copy</span></button></div>`);
  $("#aiPromptCopy").onclick = (e) => { $("#aiPromptBox").select(); copyText(r.prompt, e.currentTarget); };
}
function openAiPaste(id) {
  openModal(`<h2>Paste the AI's reply</h2>
    <p class="sub">Paste the whole reply. It needs the four sections the prompt asked for (Cover letter, Fit summary, the short answer, Match analysis). Nothing is saved unless it checks out.</p>
    <textarea class="input ai-box" id="aiReplyBox" placeholder="## Cover letter&#10;..."></textarea>
    <div class="ai-problems" id="aiProblems" hidden></div>
    <div class="modal-actions"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="aiReplySave">Save materials</button></div>`);
  $("#aiReplySave").onclick = async () => {
    const res = await fetch(`/api/jobs/${id}/ai-result`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: $("#aiReplyBox").value }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const box = $("#aiProblems"); box.hidden = false;
      box.innerHTML = `<b>Not saved:</b><ul>${(data.problems || [data.detail || "Something went wrong."]).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>`;
      return;
    }
    closeModal(); toast("Materials saved", "ok"); softReload();
  };
}
// Modals and the palette keep Tab inside themselves and hand focus back to
// whatever opened them, so keyboard users don't land on <body>.
let focusOpener = null;
function trapFocus(root) {
  if (!focusOpener) focusOpener = document.activeElement;
  const tabbable = () => $$("a[href], button, input, select, textarea, [tabindex]:not([tabindex='-1'])", root).filter((e) => !e.disabled && e.offsetParent);
  root.onkeydown = (e) => {
    const f = tabbable(), i = f.indexOf(document.activeElement);
    if (e.key === "Tab" && f.length && (e.shiftKey ? i <= 0 : i === f.length - 1)) { e.preventDefault(); f[e.shiftKey ? f.length - 1 : 0].focus(); }
  };
  if (tabbable()[0]) tabbable()[0].focus();
}
function releaseFocus() { if (focusOpener && document.contains(focusOpener)) focusOpener.focus(); focusOpener = null; }
function openModal(html) {
  $("#modal").hidden = false;
  $("#modal").innerHTML = `<div class="scrim" data-close></div><div class="modal">${html}</div>`;
  $$("[data-close]", $("#modal")).forEach((el) => (el.onclick = closeModal));
  trapFocus($("#modal"));
}
function closeModal() { $("#modal").hidden = true; $("#modal").innerHTML = ""; releaseFocus(); }
function wireAiSettings() {
  const presets = aiCfg.presets || [];
  const sel = $("#aiPreset"); if (!sel) return;
  sel.innerHTML += presets.map((pr) => `<option value="${esc(pr.id)}">${esc(pr.label)}</option>`).join("");
  sel.value = aiCfg.preset || "";
  $("#aiBase").value = aiCfg.base_url || "";
  $("#aiModel").value = aiCfg.model || "";
  const status = (msg, bad) => { $("#aiStatus").textContent = msg; $("#aiStatus").style.color = bad ? "var(--bad)" : ""; };
  const keyHint = () => {
    const pr = presets.find((x) => x.id === sel.value);
    $("#aiKeyRow").hidden = !!pr && !pr.needs_key && sel.value !== "custom";
    $("#aiKey").placeholder = aiCfg.has_key && sel.value === aiCfg.preset ? `saved (${aiCfg.key_hint}), leave empty to keep` : (pr && pr.needs_key ? "paste your API key" : "optional");
    $("#aiClearKey").hidden = !aiCfg.has_key;
  };
  sel.onchange = () => {
    const pr = presets.find((x) => x.id === sel.value);
    if (pr) $("#aiBase").value = pr.base_url;
    if (sel.value !== aiCfg.preset) $("#aiModel").value = "";
    keyHint();
  };
  keyHint();
  status(aiCfg.configured ? `Ready: ${aiCfg.model}` : "Not set up yet.");
  const save = async (extra = {}) => {
    const res = await fetch("/api/ai/settings", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset: sel.value, base_url: $("#aiBase").value, model: $("#aiModel").value, api_key: $("#aiKey").value || null, ...extra }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { status((data.problems || ["Couldn't save"])[0], true); return false; }
    aiCfg = data; $("#aiKey").value = ""; keyHint();
    status(aiCfg.configured ? `Saved. Ready: ${aiCfg.model}` : "Saved. Add a model (and a key if the provider needs one).");
    return true;
  };
  $("#aiSave").onclick = () => save();
  $("#aiClearKey").onclick = () => save({ clear_key: true });
  $("#aiLoadModels").onclick = async () => {
    if (!(await save())) return;
    status("Loading models…");
    try {
      const res = await fetch("/api/ai/models"); const data = await res.json();
      if (!res.ok) { status((data.problems || ["Couldn't load models"])[0], true); return; }
      $("#aiModelList").innerHTML = data.models.map((m) => `<option value="${esc(m)}">`).join("");
      status(data.models.length ? `${data.models.length} models: pick one in the Model box, then Save.` : "The provider listed no models; type the model name.");
      $("#aiModel").focus();
    } catch (e) { status("Couldn't load models", true); }
  };
  $("#aiTest").onclick = async () => {
    if (!(await save())) return;
    status("Asking your AI…");
    const r = await aiPost("/api/ai/test");
    status(r.ok ? `Works. It replied: “${r.reply}”` : r.problems[0], !r.ok);
  };
}
function openSettings(focus) {
  openModal(`
    <button class="icon-btn modal-x" data-close>${ICONS.x}</button>
    <h2>Settings</h2><p class="sub">Personalize your workspace. Everything is stored locally in this repo.</p>
    <div class="field"><label>Your name <span class="hint">shown on the overview</span></label><input class="input" id="setName" value="${esc(config.owner_name)}"></div>
    <div class="field"><label>Theme</label><div class="seg" id="setTheme"><button data-t="dark" class="${config.theme === "dark" ? "on" : ""}">Dark</button><button data-t="light" class="${config.theme === "light" ? "on" : ""}">Light</button></div></div>
    <div class="field"><label>Your data <span class="hint">CV, preferences, decisions, generated materials, Q&amp;A</span></label>
      <div class="share-box">Your data lives on your machine, never in the repo. <b>Export</b> saves all of it to one file (back it up or move machines; it contains your CV, so keep it private). <b>Import</b> restores it.
        <div style="display:flex;gap:8px;margin-top:11px">
          <a class="btn btn-sm" href="/api/export">${ico("download", "btn-ico")}<span>Export everything</span></a>
          <button class="btn btn-sm" id="importBtn">${ico("upload", "btn-ico")}<span>Import</span></button>
          <input type="file" id="importFile" accept="application/json" hidden>
        </div>
      </div>
    </div>
    <div class="field" id="aiSection"><label>Your AI <span class="hint">an API key or a local model writes materials in one click</span></label>
      <div class="share-box">With a provider set here, <b>Write with AI</b> appears on jobs, in the Queue and in Q&amp;A. Your CV, preferences and the job go to the provider you pick, so choose one you trust; a local model (Ollama, LM Studio) keeps everything on this computer. The key stays in <code>data/ai.json</code> on this computer and is never exported.
        <div class="ai-grid">
          <label>Provider<select class="input" id="aiPreset"><option value="">Choose…</option></select></label>
          <label>Address<input class="input" id="aiBase" spellcheck="false" autocomplete="off"></label>
          <label>Model<span class="ai-model-row"><input class="input" id="aiModel" list="aiModelList" spellcheck="false" autocomplete="off" placeholder="type or load the list"><button type="button" class="btn btn-sm" id="aiLoadModels">Load models</button></span><datalist id="aiModelList"></datalist></label>
          <label id="aiKeyRow">API key<input class="input" id="aiKey" type="password" spellcheck="false" autocomplete="off"></label>
        </div>
        <div style="display:flex;gap:8px;margin-top:11px;flex-wrap:wrap"><button class="btn btn-sm btn-primary" id="aiSave">Save</button><button class="btn btn-sm" id="aiTest">Test</button><button class="btn btn-sm btn-ghost" id="aiClearKey" hidden>Remove key</button></div>
        <div class="hint" id="aiStatus" role="status" style="margin-top:8px"></div>
      </div>
    </div>
    <div class="field"><label>Browser companion <span class="hint">optional extension</span></label>
      <div class="share-box">The companion extension notices when you submit an application on Lever, Greenhouse or Ashby and marks the job applied for you (with an Undo). On other sites it asks first. Install it from the <code>companion/</code> folder (see its README), then paste this token into its settings.
        <div style="display:flex;gap:8px;margin-top:11px;align-items:center;flex-wrap:wrap">
          <input class="input" id="compToken" readonly value="Loading…" style="flex:1;min-width:180px;font-family:var(--font-mono)">
          <button class="btn btn-sm" id="compCopy">${ico("copy", "btn-ico")}<span>Copy</span></button>
          <button class="btn btn-ghost btn-sm" id="compNew" title="Pairing a new token disconnects the extension until you paste it there">New token</button>
        </div>
      </div>
    </div>
    <div class="field"><label>Onboarding</label>
      <div class="share-box">Re-run the setup form (CV + cities, experience, roles), then <code>/onboard</code> regenerates your <code>preferences.md</code>.
        <div style="margin-top:11px"><button class="btn btn-sm" id="reonboardBtn">${ico("sparkle", "btn-ico")}<span>Re-run onboarding</span></button></div>
      </div>
    </div>
    <div class="modal-actions"><button class="btn btn-ghost" data-close>Close</button><button class="btn btn-primary" id="saveSet">Save</button></div>`);
  api("/api/companion/token").then((r) => { if ($("#compToken")) $("#compToken").value = r.token; }).catch(() => { if ($("#compToken")) $("#compToken").value = "Couldn't load the token"; });
  $("#compCopy").onclick = async () => {
    try { await navigator.clipboard.writeText($("#compToken").value); toast("Token copied", "ok"); }
    catch (e) { $("#compToken").select(); toast("Select the token and copy it", "info"); }
  };
  $("#compNew").onclick = async () => {
    try { const r = await api("/api/companion/token", { method: "POST" }); $("#compToken").value = r.token; toast("New token: paste it into the extension", "info"); }
    catch (e) { toast("Couldn't make a new token", "err"); }
  };
  wireAiSettings();
  if (focus === "ai") $("#aiSection").scrollIntoView({ block: "start" });
  $("#reonboardBtn").onclick = async () => { closeModal(); let st = {}; try { st = await api("/api/onboarding"); } catch (e) {} openOnboarding(st); };
  $$("#setTheme [data-t]").forEach((b) => (b.onclick = () => { $$("#setTheme [data-t]").forEach((x) => x.classList.toggle("on", x === b)); applyTheme(b.dataset.t); }));
  $("#saveSet").onclick = async () => {
    config.owner_name = $("#setName").value.trim();
    await api("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ owner_name: config.owner_name, theme: config.theme }) });
    toast("Settings saved", "ok"); closeModal(); if (page === "overview") renderOverview();
  };
  $("#importBtn").onclick = () => $("#importFile").click();
  $("#importFile").onchange = async (e) => {
    const file = e.target.files[0]; if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      const prof = data.profile || {};
      if ((prof.cv || prof.preferences) &&
          !confirm("This file contains a CV and/or preferences. Importing replaces yours with them. Continue?")) {
        e.target.value = ""; return;
      }
      const res = await api("/api/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        jobs: data.jobs || [], events: data.events || [], questions: data.questions || [],
        materials: data.materials || {}, profile: data.profile || {}, config: data.config || {}, merge: true,
      }) });
      toast(`Imported ${res.added} new job${res.added === 1 ? "" : "s"}, ${res.materials} materials`, "ok"); closeModal(); reload();
    } catch (err) { toast("Import failed — bad file", "err"); }
  };
}
// Onboarding offers the same locations and fields as Search preferences.
const OB_CITIES = () => LOCATION_OPTS;
const OB_ROLES = () => ROLE_OPTS.filter(([k]) => k !== "other");
const OB_EXP = [["0-1", "0-1 yrs"], ["1-3", "1-3 yrs"], ["3-5", "3-5 yrs"], ["5-8", "5-8 yrs"], ["8+", "8+ yrs"]];
const OB_LANG = [["english", "English"], ["french", "French"], ["german", "German"], ["spanish", "Spanish"], ["portuguese", "Portuguese"], ["italian", "Italian"], ["dutch", "Dutch"], ["posting", "Same as the posting"]];

async function maybeOnboard() {
  try {
    const st = await api("/api/onboarding");
    if (!st.needs_onboarding) return;   // the welcome form was saved before
    try { if (localStorage.getItem("jc-onboard-skipped")) return; } catch (e) {}
    openOnboarding(st);
  } catch (e) {}
}
function openOnboarding(st) {
  const chips = (id, opts) => opts.map((o) => {
    const [v, l] = Array.isArray(o) ? o : [o, o];
    return `<button type="button" class="ob-chip" data-group="${id}" data-val="${v}">${esc(l)}</button>`;
  }).join("");
  const prefsReady = st && st.preferences_ready;
  openModal(`
    <h2>Welcome to job cache</h2>
    <p class="sub">Tell it about you. Your CV and answers stay on your machine; nothing is committed to the repo.</p>
    <div class="field"><label>Your name</label><input class="input" id="obName" placeholder="Alex Rivera"></div>
    <div class="field"><label>Your CV <span class="hint">upload your PDF, or paste the text</span></label>
      <textarea class="input" id="obCv" style="min-height:150px" placeholder="# Your Name&#10;## Skills&#10;..."></textarea>
      ${cvFileControls("obCv")}
    </div>
    <div class="field"><label>Where do you want to work?</label><div class="ob-chips" id="ob-cities">${chips("cities", OB_CITIES())}</div>
      <div class="ob-add"><input class="input" id="ob-cities-add" placeholder="Add another city…"><button type="button" class="btn btn-ghost btn-sm" id="ob-cities-addBtn">Add</button></div>
    </div>
    <div class="field"><label>Experience</label><div class="ob-chips" id="ob-exp">${chips("experience", OB_EXP)}</div></div>
    <div class="field"><label>What kind of work?</label><div class="ob-chips" id="ob-roles">${chips("roles", OB_ROLES())}</div>
      <div class="ob-add"><input class="input" id="ob-roles-add" placeholder="Add another role type…"><button type="button" class="btn btn-ghost btn-sm" id="ob-roles-addBtn">Add</button></div>
    </div>
    <div class="field"><label>Cover-letter language</label><div class="ob-chips" id="ob-lang">${chips("language", OB_LANG)}</div></div>
    <div class="field"><label>How should your cover letters sound? <span class="hint">optional</span></label>
      <textarea class="input" id="obTone" style="min-height:56px" placeholder="e.g. direct and confident, a bit warm, no corporate jargon"></textarea></div>
    <div class="share-box">Next, your AI turns these answers into your writing preferences (voice + a reference letter): with an agent, or by copying a prompt into any chat AI. ${prefsReady ? "You already have preferences; saving refreshes your inputs." : ""}</div>
    <div class="modal-actions"><button class="btn btn-ghost" id="obSkip">Skip for now</button><button class="btn btn-primary" id="obSave">Save &amp; continue</button></div>`);
  // Fill in what was saved before, so reopening never wipes it.
  const saved = (st && st.onboarding) || {};
  if (saved.owner_name || config.owner_name) $("#obName").value = saved.owner_name || config.owner_name;
  if (st && st.cv) $("#obCv").value = st.cv;
  if (saved.tone) $("#obTone").value = saved.tone;
  const want = { cities: saved.cities || [], roles: saved.roles || [], experience: [saved.experience], language: [saved.language] };
  $$(".ob-chip", $("#modal")).forEach((b) => { if ((want[b.dataset.group] || []).includes(b.dataset.val)) b.classList.add("on"); });
  $("#obSkip").onclick = () => { try { localStorage.setItem("jc-onboard-skipped", "1"); } catch (e) {} closeModal(); };
  // single-select for experience/language, multi for cities/roles
  const single = new Set(["experience", "language"]);
  const bindChip = (b) => (b.onclick = () => {
    if (single.has(b.dataset.group)) $$(`.ob-chip[data-group="${b.dataset.group}"]`).forEach((x) => x.classList.toggle("on", x === b));
    else b.classList.toggle("on");
  });
  $$(".ob-chip", $("#modal")).forEach(bindChip);
  // custom tags: cities and roles accept free-text additions beyond the fixed list
  [["cities", "#ob-cities"], ["roles", "#ob-roles"]].forEach(([group, sel]) => {
    const container = $(sel);
    const input = $(`${sel}-add`);
    const addTag = () => {
      const val = input.value.trim();
      if (!val) return;
      const existing = $$(".ob-chip", container).find((x) => x.dataset.val.toLowerCase() === val.toLowerCase());
      if (existing) { existing.classList.add("on"); }
      else {
        const b = document.createElement("button");
        b.type = "button"; b.className = "ob-chip on"; b.dataset.group = group; b.dataset.val = val; b.textContent = val;
        bindChip(b);
        container.appendChild(b);
      }
      input.value = ""; input.focus();
    };
    $(`${sel}-addBtn`).onclick = addTag;
    input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); addTag(); } };
  });
  wireCvFile("obCv", "obCv");
  $("#obSave").onclick = async () => {
    const picked = (g) => $$(`.ob-chip.on[data-group="${g}"]`).map((x) => x.dataset.val);
    const body = {
      owner_name: ($("#obName").value || "").trim(),
      cv: $("#obCv").value.trim(),
      cities: picked("cities"), roles: picked("roles"),
      experience: picked("experience")[0] || "", language: picked("language")[0] || "",
      tone: ($("#obTone").value || "").trim(),
    };
    await api("/api/onboarding", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    config.owner_name = body.owner_name;
    closeModal();
    openPrefsStep();
    watchRescore();
    reload();
  };
}
// After the welcome form: turn the answers into preferences.md with any AI.
async function openPrefsStep() {
  openModal(`<h2>${ico("sparkle")} One last step: your writing voice</h2>
    <p class="sub">Saved. Your jobs are being re-ranked against your CV now. Next, let your AI write <code>preferences.md</code> (how your letters should sound). Pick one:</p>
    <ol class="ai-ways">
      <li><b>An AI agent</b> in this folder (Codex, Gemini CLI, Cursor...): ask it to “follow prompts/onboard.md”. In Claude Code: <code>/onboard</code>.</li>
      <li><b>Any chat AI</b> (ChatGPT, Gemini, Claude, a local model): copy the prompt, paste it in, then paste the reply below.</li>
      <li><b>Neither for now:</b> skip. A neutral default voice is used until you add one in Profile.</li>
    </ol>
    <div class="ai-actions">${aiCfg.configured ? `<button class="btn btn-primary btn-sm" id="obAiWrite">${ico("sparkle", "btn-ico")}<span class="ai-lbl">Write it with my AI</span></button>` : ""}<button class="btn btn-sm" id="obPromptCopy">${ico("copy", "btn-ico")}<span>Copy prompt</span></button></div>
    <div class="ai-problems" id="obAiProblems" hidden></div>
    <textarea class="input ai-box" id="obPrefsBox" style="min-height:160px" placeholder="Paste the AI's reply (your preferences.md) here"></textarea>
    <div class="modal-actions"><button class="btn btn-ghost" data-close>Skip</button><button class="btn btn-primary" id="obPrefsSave">Save preferences</button></div>`);
  if ($("#obAiWrite")) $("#obAiWrite").onclick = async (e) => {
    const b = e.currentTarget; b.disabled = true; $(".ai-lbl", b).textContent = "Writing…";
    const r = await aiPost("/api/onboarding/ai-write");
    if (r.ok) { closeModal(); toast("Preferences written: review them in Profile", "ok"); return; }
    b.disabled = false; $(".ai-lbl", b).textContent = "Write it with my AI";
    $("#obAiProblems").hidden = false; $("#obAiProblems").innerHTML = aiProblemsHtml(r.problems);
  };
  $("#obPromptCopy").onclick = async (e) => {
    const btn = e.currentTarget;
    try { const r = await api("/api/onboarding/ai-prompt"); copyText(r.prompt, btn); } catch (err) { toast("Couldn't build the prompt", "err"); }
  };
  $("#obPrefsSave").onclick = async () => {
    const text = ($("#obPrefsBox").value || "").trim();
    if (text.length < 80) { toast("That looks too short to be preferences.md", "err"); return; }
    await api("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preferences: text }) });
    closeModal(); toast("Preferences saved", "ok");
  };
}
// Re-scoring runs on the server after the CV or preferences change; tell the
// user, and refresh once it's done.
async function watchRescore() {
  toast("Re-ranking your jobs…", "info");
  for (let i = 0; i < 40; i++) {
    await new Promise((r) => setTimeout(r, 1500));
    try { if (!(await api("/api/rescore")).running) { softReload(); toast("Jobs re-ranked for you", "ok"); return; } } catch (e) { return; }
  }
}

/* ═══════════════════════════════════════════════════════════════════════════
   Harvest + routing + counts
   ═══════════════════════════════════════════════════════════════════════════ */
// Two harvest triggers exist (sidebar + Overview header) — both share the
// .harvest-trigger class so either one reflects the busy state correctly,
// and each keeps its own idle label via data-label.
function _setHarvestBusy(busy) {
  $$(".harvest-trigger").forEach((b) => {
    b.disabled = busy;
    const txt = b.querySelector(".btn-txt");
    if (txt) txt.textContent = busy ? "Harvesting…" : (b.dataset.label || "Harvest jobs");
  });
}
async function doHarvest() {
  _setHarvestBusy(true);
  try {
    const r = await fetch("/api/harvest", { method: "POST" });
    const s = await r.json().catch(() => ({}));
    if (r.status === 429) { toast(s.detail || "Harvested recently; try again later.", "info"); return; }
    if (!r.ok) throw new Error(r.status);
    toast(`Harvested ${s.kept} jobs${s.errors && s.errors.length ? ` · ${s.errors.length} skipped` : ""}`, "ok"); await reload();
  }
  catch (e) { toast("Harvest failed", "err"); }
  finally { _setHarvestBusy(false); }
}
async function setPage(p) {
  page = p;
  renderNav();
  await reload();
}
async function reload() {
  try {
    await refreshCounts();
    if (page === "overview") await renderOverview();
    else if (page === "jobs") await renderJobs();
    else if (page === "queue") await renderGrouped("queue");
    else if (page === "applications") await renderApplications();
    else if (page === "about") renderAbout();
    else if (page === "profile") await renderProfile();
  } catch (err) {
    showFatal(err);
  }
}
// Lighter-weight refresh for in-place actions (queue/dismiss/status change):
// updates the list + detail panes without rebuilding the page shell (filters,
// search box, tab bar), so the view doesn't visibly "reload".
async function softReload() {
  try {
    await refreshCounts();
    if (page === "jobs") await loadJobs();
    else if (page === "queue") await loadGrouped(QUEUE_GROUPS, QUEUE_EMPTY_ARGS);
    else if (page === "applications") await loadApplications();
    else await reload();
  } catch (err) {
    showFatal(err);
  }
}
function showFatal(err) {
  const v = $("#view");
  if (v) v.innerHTML = `<div class="empty">${ico("info")}<h3>Something failed to load</h3>
    <p>${esc(String(err && err.message || err))}</p>
    <button class="btn btn-primary" id="fatalReload">Reload</button></div>`;
  const b = $("#fatalReload"); if (b) b.onclick = () => location.reload();
  console.error("job cache:", err);
}
// Toast with one action (e.g. Undo). Stays longer than a plain toast.
function toastAction(msg, label, run, ms = 12000) {
  const t = document.createElement("div");
  t.className = "toast ok";
  t.innerHTML = `<span class="t-ico">${ICONS.check}</span><span class="t-msg">${esc(msg)}</span><button class="btn btn-ghost btn-sm t-act">${esc(label)}</button>`;
  $("#toaster").appendChild(t);
  requestAnimationFrame(() => t.classList.add("show"));
  const close = () => { t.classList.remove("show"); setTimeout(() => t.remove(), 300); };
  $(".t-act", t).onclick = async () => { $(".t-act", t).disabled = true; try { await run(); } finally { close(); } };
  setTimeout(close, ms);
}

/* ── Browser companion: the optional extension marks a job applied when you
   submit on the employer's site. Poll for those marks and offer an Undo. ── */
let companionCursor = null;
async function pollCompanion() {
  try {
    const res = await api("/api/companion/recent" + (companionCursor ? "?since=" + encodeURIComponent(companionCursor) : ""));
    const first = companionCursor === null;
    companionCursor = res.cursor || companionCursor;
    if (first) return;  // just set the cursor; never replay old marks
    for (const ev of res.events || []) {
      toastAction(`Marked as applied: ${ev.company || "job"}${ev.title ? " · " + ev.title : ""}`, "Undo", async () => {
        try {
          await api("/api/companion/undo-dashboard", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ job_id: ev.job_id }) });
          toast("Undone", "info");
        } catch (e) { toast("Couldn't undo, it may have changed since", "err"); }
        refreshCounts(); reload();
      });
    }
    if ((res.events || []).length) { refreshCounts(); reload(); return true; }
  } catch (e) {}
  return false;
}

let lastStats = "", offlineToast = null;
async function refreshCounts() {
  try {
    const s = await api("/api/stats");
    if (offlineToast) { offlineToast.remove(); offlineToast = null; toast("Reconnected to job cache", "info"); }
    const sig = JSON.stringify(s);
    if (sig === lastStats) return false;   // nothing moved: skip the nav re-render
    lastStats = sig;
    const bs = s.by_status || {};
    counts.jobs = s.browsable || 0;
    counts.pending = bs.materials_ready || 0;
    counts.queue = (bs.queued || 0) + (bs.materials_ready || 0);
    counts.applications = (bs.applied || 0) + (bs.interview || 0) + (bs.offer || 0) + (bs.rejected || 0);
    counts.starred = s.starred || 0;
    modelReady = s.model_ready;
    renderNav();
    $("#footStat").textContent = `${counts.jobs} fit you`;
    return true;
  } catch (e) {
    // The server is gone (stopped, laptop asleep): say so until a poll succeeds,
    // and report "moved" so the poll keeps retrying every 15 s instead of backing off.
    if (!offlineToast) offlineToast = toast("Can't reach job cache. Is it still running? Retrying...", "err", 0);
    return true;
  }
}

// Background polls run only while the tab is visible, and catch up the moment
// it is shown again. Browsers without the Page Visibility API leave
// document.hidden undefined, so they simply keep polling.
function whileVisible(fn, ms) {
  setInterval(() => { if (!document.hidden) fn(); }, ms);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) fn(true); });
}

/* ── Update banner: is origin/main ahead of what's running locally? ─────── */
function setBannerHeight() {
  const el = $("#updateBanner");
  document.documentElement.style.setProperty("--banner-h", el && !el.hidden ? el.offsetHeight + "px" : "0px");
}
async function checkForUpdate() {
  let v;
  try { v = await api("/api/version"); } catch (e) { return; }
  const el = $("#updateBanner"); if (!el) return;
  if (!v || !v.available || v.up_to_date) { el.hidden = true; setBannerHeight(); return; }
  if (localStorage.getItem("jc-update-dismissed") === v.latest) { el.hidden = true; setBannerHeight(); return; }
  const behind = v.behind ? `${v.behind} commit${v.behind === 1 ? "" : "s"} behind` : "out of date";
  el.innerHTML = `${ico("info")}<span class="ub-text">A newer version of job cache is available (${esc(behind)}). Run <code>git pull origin main</code>, then restart the app to update.</span>
    <button class="ub-x" id="ubDismiss" title="Dismiss">${ICONS.x}</button>`;
  el.hidden = false;
  $("#ubDismiss").onclick = () => { el.hidden = true; setBannerHeight(); localStorage.setItem("jc-update-dismissed", v.latest); };
  setBannerHeight();
}
window.addEventListener("resize", () => { if (!$("#updateBanner")?.hidden) setBannerHeight(); });

/* ═══════════════════════════════════════════════════════════════════════════
   Keyboard
   ═══════════════════════════════════════════════════════════════════════════ */
let gPending = false;
function moveSel(delta) {
  if (!listCache.length) return;
  let i = listCache.indexOf(selectedId);
  i = i < 0 ? 0 : Math.min(listCache.length - 1, Math.max(0, i + delta));
  selectedId = listCache[i];
  const card = $(`.card[data-id="${selectedId}"]`);
  if (card) { $$(".card").forEach((el) => el.classList.toggle("active", el.dataset.id === selectedId)); card.scrollIntoView({ block: "nearest" }); }
  if (page !== "jobs") renderDetail(selectedId);
}
document.addEventListener("keydown", (e) => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); $("#palette").hidden ? openPalette() : closePalette(); return; }
  if (e.key === "Escape") {
    if (wsOpenForId) {
      if (wsQaOpenFlag) { wsQaOpenFlag = false; return toggleWsQa(); }
      return closeWorkspace();
    }
    if (!$("#modal").hidden) return closeModal();
    if (!$("#palette").hidden) return closePalette();
  }
  if (typing) return;
  if (gPending) {
    gPending = false;
    const map = { o: "overview", j: "jobs", q: "queue", a: "applications", p: "profile", h: "about" };
    if (map[e.key]) { setPage(map[e.key]); return; }
  }
  if (e.key === "g") { gPending = true; setTimeout(() => (gPending = false), 800); return; }
  if (e.key === "/") { e.preventDefault(); if (page !== "jobs") setPage("jobs").then(() => $("#jfQ")?.focus()); else $("#jfQ")?.focus(); return; }
  if (e.key === "j") moveSel(1);
  else if (e.key === "k") moveSel(-1);
  else if (e.key === "s" && selectedId) { if (page === "jobs") toggleStarCard(selectedId); else toggleStar(selectedId); }
  else if (e.key === "e" && selectedId) { if (page === "jobs") queueJobCard(selectedId); else queueJob(selectedId); }
  else if (e.key === "x" && selectedId) { if (page === "jobs") dismissJobCard(selectedId); else dismissJob(selectedId); }
  else if (e.key === "?") toast(MOD + "K palette ·g+o/j/q/a/p/h pages · j/k move · s star · e queue · x dismiss", "info");
});

/* ═══════════════════════════════════════════════════════════════════════════
   Boot
   ═══════════════════════════════════════════════════════════════════════════ */
$("#harvestBtn").onclick = doHarvest;
$("#cmdTrigger").onclick = openPalette;
$("#settingsBtn").innerHTML = ico("settings"); $("#settingsBtn").onclick = openSettings;
$("#themeBtn").onclick = toggleTheme;
$("#sidebarToggleBtn").innerHTML = ico("sidebar"); $("#sidebarToggleBtn").onclick = toggleSidebarCollapsed;

(async function init() {
  try {
    try { applyTheme(localStorage.getItem("jc-theme") || localStorage.getItem("jh-theme") || "dark"); } catch (e) { document.documentElement.dataset.theme = "dark"; }
    try { config = await api("/api/config"); } catch (e) {}
    await loadAiCfg();
    await loadCatalog();
    $("#cmdTrigger kbd").textContent = MOD + "K";
    // Static markup (index.html) marks icons with data-ico; fill them in, or the
    // compact sidebar's Harvest button is an empty square on phones.
    $$("[data-ico]").forEach((el) => { if (!el.innerHTML.trim()) el.innerHTML = ICONS[el.dataset.ico] || ""; });
    try { applyTheme(config.theme || "dark"); } catch (e) {}
    renderNav();
    const boot = new URLSearchParams(location.search);
    if (boot.get("job")) selectedId = boot.get("job");
    await setPage(NAV.some((n) => n.id === boot.get("page")) ? boot.get("page") : "overview");
    maybeOnboard();
    pollCompanion();
    // Every 15 s while something changes; after a minute of no change, once a minute.
    let idle = 0;
    whileVisible(async (shown) => {
      if (!shown && idle >= 4 && idle++ % 4) return;
      const moved = (await refreshCounts()) | (await pollCompanion());
      idle = moved ? 0 : idle + 1;
    }, 15000);
    checkForUpdate();
    setInterval(() => { if (!document.hidden) checkForUpdate(); }, 600000);
  } catch (err) {
    showFatal(err);
  }
})();
