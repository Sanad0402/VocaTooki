"use strict";

const $ = (id) => document.getElementById(id);
const LS_KEY = "vt_runner_cfg";
const LS_USERS = "vt_runner_custom_users";
const LS_RALLY_PROJECT = "vt_runner_rally_project";
const LS_API = "vt_runner_api";            // the API picked in the Run dialog last time
const LS_GAME = "vt_runner_game";          // the game picked in the Run dialog last time

let CONFIG = null;
let MODES = [];
let SUITE = { folders: [] };
let SEL_FOLDERS = new Set();
let SEL_CASES = new Set();
let EXPANDED = new Set();   // folder ids currently expanded (default: all collapsed)
let evtSource = null;
let statusTimer = null;

// Run slots: two runs can play side by side (AltTester allows 2 connected apps).
// SLOT is the slot the page is LOOKING at; every run/stop/status/stream/report
// call goes through slotApi() so the same view code serves either slot.
let SLOT = "A";
let RUN_SLOT = "A";          // the slot the next run will start in (first free one)
let SLOTS_RUNNING = 0;
const LS_TARGET = "vt_runner_target";   // "Run on" picked in the Run dialog last time
const slotApi = (p) => `/api/slot/${SLOT}/${p}`;

// ---------------------------------------------------------------- init
async function init() {
  CONFIG = await (await fetch("/api/config")).json();
  MODES = CONFIG.modes;
  SUITE = CONFIG.suite || { folders: [] };

  // Run types
  const rtEl = $("run_type");
  rtEl.innerHTML = "";
  (CONFIG.run_types || []).forEach((r) => {
    const o = document.createElement("option");
    o.value = r.key; o.textContent = r.label;
    rtEl.appendChild(o);
  });
  rtEl.value = (CONFIG.defaults && CONFIG.defaults.run_type) || "lesson_range";
  rtEl.addEventListener("change", () => { onRunTypeChange(); saveCfg(); renderRunTypeSeg(); });
  renderRunTypeSeg();

  // Modes
  const modeEl = $("mode");
  modeEl.innerHTML = "";
  MODES.forEach((m) => {
    const o = document.createElement("option");
    o.value = m.key; o.textContent = m.label;
    modeEl.appendChild(o);
  });
  modeEl.value = CONFIG.defaults.mode;
  modeEl.addEventListener("change", updateModeDesc);

  $("lesson_from").value = CONFIG.defaults.lesson_from;
  $("lesson_to").value = CONFIG.defaults.lesson_to;
  $("platform").value = CONFIG.defaults.platform;
  $("host").value = CONFIG.defaults.host;
  $("port").value = CONFIG.defaults.port;

  $("btn-add-user").addEventListener("click", () => { addCustomUserRow(); saveCustomRows(); });
  $("custom-users").addEventListener("input", saveCustomRows);
  $("custom-users").addEventListener("change", saveCustomRows);

  // "all / none" per checkbox group: fill it if anything is unticked, else clear.
  document.querySelectorAll(".guest-all").forEach((btn) => {
    btn.addEventListener("click", () => {
      const g = guestCfg();
      const isLang = btn.dataset.group === "lang";
      const all = isLang ? (g.languages || []) : (g.levels || []);
      const sel = isLang ? SEL_LANGS : SEL_LEVELS;
      const fill = sel.size < all.length;
      sel.clear();
      if (fill) all.forEach((v) => sel.add(v));
      renderGuestGrid();
      saveCfg();
    });
  });
  $("custom-users").addEventListener("click", (e) => {
    if (e.target.classList && e.target.classList.contains("cu-remove")) saveCustomRows();
  });

  $("btn-add-folder").addEventListener("click", () => showFolderForm(null));
  $("btn-add-case").addEventListener("click", () => showCaseForm(null));
  const liveBtn = $("btn-live-skeleton");
  if (liveBtn) liveBtn.addEventListener("click", generateFromLiveApp);

  // Rally event listeners (safe — only attach if elements exist)
  const syncBtn = $("btn-sync-rally");
  const testBtn = $("btn-rally-test");
  const projectBtn = $("btn-rally-project");
  const projectSel = $("rally-project");
  if (syncBtn) syncBtn.addEventListener("click", syncRally);
  if (testBtn) testBtn.addEventListener("click", testRally);
  if (projectBtn) projectBtn.addEventListener("click", toggleProjectPicker);
  if (projectSel) projectSel.addEventListener("change", () => {
    try { localStorage.setItem(LS_RALLY_PROJECT, projectSel.value); } catch (e) {}
  });

  restoreConfig();
  restoreCustomUsers();
  updateModeDesc();
  renderSuiteTree();
  onRunTypeChange();

  initRallyCard();

  $("btn-run").addEventListener("click", () => startRun(false));
  $("btn-dry").addEventListener("click", () => startRun(true));
  $("btn-stop").addEventListener("click", stopRun);
  const clearSelBtn = $("btn-clear-sel");
  if (clearSelBtn) clearSelBtn.addEventListener("click", clearSelection);
  const clearRunsBtn = $("btn-clear-runs");
  if (clearRunsBtn) clearRunsBtn.addEventListener("click", clearRuns);

  // Tabs (Results / Last runs)
  $("tab-results").addEventListener("click", () => showPane("results"));
  $("tab-runs").addEventListener("click", () => showPane("runs"));
  $("tab-status").addEventListener("click", () => showPane("status"));
  $("tab-builds").addEventListener("click", () => showPane("builds"));
  $("bp-start").addEventListener("click", startBuild);
  $("bp-stop").addEventListener("click", stopBuild);
  // A build started earlier (or from another tab) shows its dot on the tab right away.
  fetch("/api/build/status").then((r) => r.json()).then((st) => {
    const flag = $("builds-flag"); if (st.running) { flag.textContent = "●"; flag.className = "flag l-warn"; }
  }).catch(() => {});
  $("rs-save").addEventListener("click", saveReleaseConfig);

  // Live-log level filters + follow toggle
  document.querySelectorAll(".fchip[data-f]").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".fchip[data-f]").forEach((c) => c.classList.remove("on"));
      chip.classList.add("on");
      const log = $("log");
      log.classList.toggle("f-warn", chip.dataset.f === "warn");
      log.classList.toggle("f-err", chip.dataset.f === "err");
    });
  });
  $("chip-follow").addEventListener("click", () => {
    FOLLOW = !FOLLOW;
    $("chip-follow").classList.toggle("on", FOLLOW);
    if (FOLLOW) { const log = $("log"); log.scrollTop = log.scrollHeight; }
  });

  // Screenshot dialog (asked once per run, right after Run is clicked).
  // Bound defensively: a stale cached page without this markup must not throw
  // here and take the whole panel's init down with it.
  const on = (id, evt, fn) => { const el = $(id); if (el) el.addEventListener(evt, fn); };
  on("sm-close", "click", () => resolveShots(null));
  on("sm-cancel", "click", () => resolveShots(null));
  on("sm-start", "click", () => {
    const api = readApiChoice();
    const game = readGameChoice();
    try { localStorage.setItem(LS_API, api); localStorage.setItem(LS_GAME, game); } catch (e) {}
    resolveShots({ ...readShotsDialog(), backend: api, game });
  });
  on("sm-game", "change", () => applyGameChoice(readGameChoice()));
  on("shots-modal", "click", (e) => { if (e.target.id === "shots-modal") resolveShots(null); });
  on("sm-all", "click", () => setAllShots(true));
  on("sm-none", "click", () => setAllShots(false));
  on("sm-list", "change", updateShotsCount);
  on("btn-shots-clear", "click", () => deleteShots(null));

  // Post-to-Rally modal + bulk
  $("rm-close").addEventListener("click", closeRallyPost);
  $("rm-cancel").addEventListener("click", closeRallyPost);
  $("rm-post").addEventListener("click", submitRallyPost);
  $("rally-modal").addEventListener("click", (e) => { if (e.target.id === "rally-modal") closeRallyPost(); });
  const postAllBtn = $("btn-post-all");
  if (postAllBtn) postAllBtn.addEventListener("click", postAllToRally);
  // Delegated: "→ Rally" and "delete shots" survive single-row re-renders
  $("results").addEventListener("click", (e) => {
    const del = e.target.closest(".shots-del");
    if (del) { deleteShots(del.dataset.run); return; }
    const b = e.target.closest(".post-rally");
    if (!b) return;
    const c = (LAST_CASES || []).find((x) => x.tc_id === b.dataset.tc);
    if (c) openRallyPost(c);
  });

  loadShots();
  pollAltTester();
  setInterval(pollAltTester, 20000);
  initUnityLaunch();
  initSlots();
  pollEnv();
  setInterval(pollEnv, 20000);

  const snap = await (await fetch(slotApi("status"))).json();
  applyState(snap.state);
  attachSlotStream(snap);
  renderFromSnapshot(snap);
  if (snap.report_html || snap.report_txt) showReports();
  loadRuns();
}

let FOLLOW = true;

function renderRunTypeSeg() {
  const seg = $("run-type-seg");
  if (!seg || !CONFIG) return;
  seg.innerHTML = "";
  (CONFIG.run_types || []).forEach((r) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = r.label;
    b.classList.toggle("on", $("run_type").value === r.key);
    b.addEventListener("click", () => {
      const rt = $("run_type");
      if (rt.value === r.key) return;
      rt.value = r.key;
      rt.dispatchEvent(new Event("change"));   // reuses the existing handler
    });
    seg.appendChild(b);
  });
}

async function pollAltTester() {
  const dot = $("alt-dot"), label = $("alt-conn-label");
  if (!dot) return;
  const host = $("host").value || "127.0.0.1";
  const port = $("port").value || "13000";
  label.textContent = `AltTester ${host}:${port}`;
  try {
    const r = await (await fetch(`/api/preflight?host=${encodeURIComponent(host)}&port=${encodeURIComponent(port)}`)).json();
    dot.className = "dot " + (r.ok ? "on" : "off");
    $("alt-conn").title = r.ok ? "AltTester server reachable" : "AltTester server NOT reachable — start the app";
  } catch (e) {
    dot.className = "dot";
  }
}

// ---------------------------------------------------------------- Unity + AltTester
// One click: AltTester Desktop up, the game opened in Unity (or asked, if open),
// Play mode with AltTester, then one short driver check (runner/unity_launcher.py).
let unityPoll = null;

function showUnityStatus(s) {
  const msg = $("unity-msg"), btn = $("btn-unity");
  const busy = ["starting", "waiting", "verifying"].includes(s.phase);
  btn.disabled = busy;
  msg.className = "unity-msg " + (s.phase === "ready" ? "ok" : s.phase === "failed" ? "bad" : "");
  msg.textContent = s.message || "";
  msg.title = (s.steps || []).join("\n");
  return busy;
}

async function pollUnity(game) {
  try {
    const s = await (await fetch(`/api/unity/status?game=${encodeURIComponent(game)}`)).json();
    if (!showUnityStatus(s)) {
      clearInterval(unityPoll); unityPoll = null;
      pollAltTester();
    }
  } catch (_) { /* panel restarting - keep polling */ }
}

async function launchUnity() {
  const game = $("unity-game").value;
  try { localStorage.setItem("unityGame", game); } catch (_) {}
  $("btn-unity").disabled = true;
  $("unity-msg").className = "unity-msg";
  $("unity-msg").textContent = "Starting…";
  const res = await fetch("/api/unity/launch", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ game }),
  });
  const data = await res.json();
  if (!data.ok) {
    showUnityStatus({ phase: "failed", message: data.error || "Launch failed" });
    return;
  }
  showUnityStatus(data);
  if (unityPoll) clearInterval(unityPoll);
  unityPoll = setInterval(() => pollUnity(game), 2000);
}

function initUnityLaunch() {
  const btn = $("btn-unity");
  if (!btn) return;
  try { const g = localStorage.getItem("unityGame"); if (g) $("unity-game").value = g; } catch (_) {}
  btn.addEventListener("click", launchUnity);
  // Resume showing a launch that is still going (page refreshed mid-launch).
  fetch(`/api/unity/status?game=${encodeURIComponent($("unity-game").value)}`)
    .then(r => r.json())
    .then(s => { if (s.ok && showUnityStatus(s)) unityPoll = setInterval(() => pollUnity($("unity-game").value), 2000); })
    .catch(() => {});
}

function showPane(which) {
  $("pane-results").classList.toggle("hidden", which !== "results");
  $("pane-runs").classList.toggle("hidden", which !== "runs");
  $("pane-status").classList.toggle("hidden", which !== "status");
  $("pane-builds").classList.toggle("hidden", which !== "builds");
  $("tab-results").classList.toggle("on", which === "results");
  $("tab-runs").classList.toggle("on", which === "runs");
  $("tab-status").classList.toggle("on", which === "status");
  $("tab-builds").classList.toggle("on", which === "builds");
  if (which === "status") loadReleaseStatus();
  if (which === "builds") openBuildsPane(); else closeBuildsPane();
}

// ---------------------------------------------------------------- builds tab
// Build the AltTester players from the panel. The work is build_alttester.ps1,
// started by runner/builds.py with its console in a file the pane tails.
let BP_TIMER = null, BP_LOG_CURSOR = 0, BP_LOG_FILE = "", BP_SOURCE = localStorage.getItem("vt.buildSource") || "head";

async function openBuildsPane() {
  await renderBuildSource();
  await refreshBuildPane();
  if (!BP_TIMER) BP_TIMER = setInterval(refreshBuildPane, 2000);
}
function closeBuildsPane() { if (BP_TIMER) { clearInterval(BP_TIMER); BP_TIMER = null; } }

async function renderBuildSource() {
  const box = $("bp-source");
  let s = {};
  try { s = await (await fetch("/api/build/source")).json(); } catch (e) { s = { ok: false, error: String(e) }; }
  if (!s.ok) { box.innerHTML = `<span class="l-error">${escapeHtml(s.error || "repo not readable")}</span>`; return; }
  const dirty = s.dirty ? `<span class="l-warn">· ${s.dirty} uncommitted file(s) — not built, commit first</span>` : "· clean";
  const sync = (s.ahead || s.behind)
    ? `<span class="l-warn">· ${s.ahead ? s.ahead + " ahead" : ""}${s.ahead && s.behind ? ", " : ""}${s.behind ? s.behind + " behind" : ""} origin/master</span>`
    : "";
  const opts = [
    { key: "head", title: `Repo as it is now · ${escapeHtml(s.branch)} ${escapeHtml((s.head || "").slice(0, 9))}`,
      hint: `${escapeHtml(s.head_subject || "")} ${dirty} ${sync}` },
    { key: "master", title: `origin/master · ${escapeHtml((s.origin_master || "").slice(0, 9))}`,
      hint: `${escapeHtml(s.origin_subject || "")} · fetched fresh from Bitbucket when the build starts` },
  ];
  box.innerHTML = opts.map((o) => `<label class="api-opt">
      <input type="radio" name="bp-source" value="${o.key}" ${o.key === BP_SOURCE ? "checked" : ""}>
      <span><b>${o.title}</b><br><span class="hint" style="margin:0">${o.hint}</span></span></label>`).join("");
  box.querySelectorAll('input[name="bp-source"]').forEach((r) => r.addEventListener("change", () => {
    BP_SOURCE = r.value; localStorage.setItem("vt.buildSource", BP_SOURCE);
  }));
}

function fmtElapsed(sec) { const m = Math.floor(sec / 60), s = sec % 60; return m ? `${m}m ${String(s).padStart(2, "0")}s` : `${s}s`; }

async function refreshBuildPane() {
  let st = { running: false, current: null };
  try { st = await (await fetch("/api/build/status")).json(); } catch (e) {}
  const cur = st.current;
  $("bp-start").disabled = st.running;
  $("bp-stop").disabled = !st.running;
  const flag = $("builds-flag");
  flag.textContent = st.running ? "●" : "";
  flag.className = "flag " + (st.running ? "l-warn" : "");
  const state = $("bp-state");
  if (!cur) state.textContent = "No build started from the panel yet.";
  else if (st.running) state.innerHTML = `<span class="l-warn">Building ${escapeHtml(cur.platforms.join(" + "))} from ${escapeHtml(cur.source_label)} · ${fmtElapsed(cur.elapsed)}</span>`;
  else if (cur.stopped) state.innerHTML = `<span class="l-warn">Stopped after ${fmtElapsed(cur.elapsed)} (${escapeHtml(cur.platforms.join(" + "))}, ${escapeHtml(cur.source_label)})</span>`;
  else if (cur.ok) state.innerHTML = `<span class="l-ok">BUILD OK · ${escapeHtml(cur.platforms.join(" + "))} from ${escapeHtml(cur.source_label)} in ${fmtElapsed(cur.elapsed)}</span>`;
  else state.innerHTML = `<span class="l-error">BUILD FAILED (exit ${cur.exit_code}) · ${escapeHtml(cur.platforms.join(" + "))} from ${escapeHtml(cur.source_label)} — read the log</span>`;

  if (cur) {
    if (cur.log !== BP_LOG_FILE) { BP_LOG_FILE = cur.log; BP_LOG_CURSOR = 0; $("bp-log").textContent = ""; }
    try {
      const chunk = await (await fetch(`/api/build/log?from=${BP_LOG_CURSOR}`)).json();
      if (chunk.text) {
        const log = $("bp-log");
        const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        log.textContent += chunk.text;
        BP_LOG_CURSOR = chunk.next;
        if (atBottom) log.scrollTop = log.scrollHeight;
      }
    } catch (e) {}
  }
  if (!st.running || !$("bp-list").dataset.loaded) await renderBuildList();
}

async function renderBuildList() {
  let builds = [];
  try { builds = (await (await fetch("/api/builds")).json()).builds || []; } catch (e) {}
  const el = $("bp-list");
  el.dataset.loaded = "1";
  if (!builds.length) { el.innerHTML = '<span class="muted" style="padding:12px;display:block">No AltTester build on disk yet.</span>'; return; }
  const rows = builds.map((b, i) => {
    const plats = Object.entries(b.platforms || {}).map(([name, p]) =>
      `<span class="${p.ok ? "l-ok" : "l-error"}" title="${escapeAttr(p.artifact || "")}">${escapeHtml(name)}${p.summary ? " · " + escapeHtml(p.summary) : ""}</span>`).join("<br>");
    return `<tr><td>${i === 0 ? '<b title="newest">★</b> ' : ""}${escapeHtml(b.version || "")} <span class="muted">${escapeHtml(b.commit || "")}</span></td>
      <td>${escapeHtml(fmtBuiltAt(b.builtAt))}</td><td>${plats}</td>
      <td class="muted" style="overflow-wrap:anywhere">${escapeHtml(b.path || "")}</td></tr>`;
  }).join("");
  el.innerHTML = `<table><thead><tr><th>Version · commit</th><th>Built</th><th>Players</th><th>Folder</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function fmtBuiltAt(iso) {              // 2026-12-01T02:06:56 -> 01/12/2026 02:06
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(iso || "");
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}` : (iso || "");
}

async function startBuild() {
  const platforms = [];
  if ($("bp-webgl").checked) platforms.push("webgl");
  if ($("bp-android").checked) platforms.push("android");
  if (!platforms.length) { $("bp-state").innerHTML = '<span class="l-error">Pick WebGL and/or Android first.</span>'; return; }
  const clean = $("bp-clean").checked;
  const src = BP_SOURCE === "master" ? "origin/master" : "the repo's current commit";
  if (!confirm(`Build ${platforms.join(" + ")} from ${src}${clean ? ", every Addressables bundle rebuilt" : ""}?\n\nAbout an hour per platform. The panel keeps running; runs are slower meanwhile.`)) return;
  $("bp-start").disabled = true;
  try {
    const res = await fetch("/api/build/start", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ platforms, source: BP_SOURCE, clean }) });
    const data = await res.json();
    if (!res.ok) { $("bp-state").innerHTML = `<span class="l-error">${escapeHtml(data.error || "could not start")}</span>`; $("bp-start").disabled = false; return; }
  } catch (e) { $("bp-state").innerHTML = `<span class="l-error">${escapeHtml(String(e))}</span>`; $("bp-start").disabled = false; return; }
  await refreshBuildPane();
}

async function stopBuild() {
  if (!confirm("Stop the build? Unity is killed and the half-built output is left on disk (the next build resets the worktree).")) return;
  try { await fetch("/api/build/stop", { method: "POST" }); } catch (e) {}
  await refreshBuildPane();
}

// ---------------------------------------------------------------- release status
// Automated runs record themselves (runner/core.py); this is where the release
// is named, the platform being tested is chosen, and the cases AltTester cannot
// run get ticked off by hand.
async function loadReleaseStatus() {
  try {
    const data = await (await fetch("/api/status/release")).json();
    renderReleaseStatus($("release-status"), data, true);
    wireReleaseControls();
    if (!$("rs-release").value) $("rs-release").value = data.release || "";
    if (data.platform) $("rs-platform").value = data.platform;
    const share = document.querySelector(".rs-share");
    if (share) {
      share.textContent = location.hostname === "127.0.0.1" || location.hostname === "localhost"
        ? "Share with the team: start the panel with PANEL_HOST=0.0.0.0, then send http://<this machine>:5000/status"
        : "Shared read-only at /status";
    }
  } catch (e) {
    $("release-status").innerHTML = '<p class="rs-loading">Could not load: ' + e.message + "</p>";
  }
}

async function saveReleaseConfig() {
  const body = {
    release: $("rs-release").value.trim(),
    platform: $("rs-platform").value,
  };
  await withBusy($("rs-save"), "saving…", async () => {
    const data = await (await fetch("/api/status/config", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })).json();
    renderReleaseStatus($("release-status"), data, true);
    wireReleaseControls();
  });
}

// Scope edits and manual verdicts. Re-bound after every render because the
// pane is rebuilt wholesale.
function wireReleaseControls() {
  const root = $("release-status");
  if (!root) return;

  root.querySelectorAll(".rs-x").forEach((b) => b.addEventListener("click", () =>
    postScope(b.dataset.kind, b.dataset.id, false)));

  const addBtn = root.querySelector("#rs-add-btn");
  if (addBtn) addBtn.addEventListener("click", () => {
    const folder = root.querySelector("#rs-add-folder").value;
    const oneCase = root.querySelector("#rs-add-case").value;
    const typed = root.querySelector("#rs-add-other").value.trim();
    if (folder) return postScope("folder", folder, true);
    if (oneCase) return postScope("case", oneCase, true);
    if (typed) return postScope(/^TF/i.test(typed) ? "folder" : "case", typed, true);
  });

  root.querySelectorAll(".rs-set").forEach((sel) => sel.addEventListener("change", async () => {
    const data = await (await fetch("/api/status/case", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: sel.dataset.case, platform: sel.dataset.platform,
                             verdict: sel.value }),
    })).json();
    renderReleaseStatus($("release-status"), data, true);
    wireReleaseControls();
  }));
}

async function postScope(kind, id, add) {
  const data = await (await fetch("/api/status/scope", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, id, add }),
  })).json();
  renderReleaseStatus($("release-status"), data, true);
  wireReleaseControls();
}

function updateModeDesc() {
  const m = MODES.find((x) => x.key === $("mode").value);
  $("mode-desc").textContent = m ? m.description : "";
}

let SEL_LANGS = new Set();
let SEL_LEVELS = new Set();

function guestCfg() { return (CONFIG.guest || {}); }

function renderGuestGrid() {
  const g = guestCfg();
  if (!g.languages) return;
  if (!SEL_LANGS.size && !SEL_LEVELS.size) {
    SEL_LANGS = new Set(g.default_languages || []);
    SEL_LEVELS = new Set(g.default_levels || []);
  }
  const draw = (elId, items, sel) => {
    const box = $(elId);
    if (!box) return;
    box.innerHTML = "";
    items.forEach((name) => {
      const lab = document.createElement("label");
      lab.className = "guest-opt";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = sel.has(name);
      cb.addEventListener("change", () => {
        cb.checked ? sel.add(name) : sel.delete(name);
        updateGuestCount();
        saveCfg();
      });
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(" " + name));
      box.appendChild(lab);
    });
  };
  draw("guest-langs", g.languages, SEL_LANGS);
  draw("guest-levels", g.levels, SEL_LEVELS);
  updateGuestCount();
}

function updateGuestCount() {
  const n = SEL_LANGS.size * SEL_LEVELS.size;
  const el = $("guest-count");
  if (el) el.textContent = n ? `${n} guest registration${n === 1 ? "" : "s"}` : "nothing selected";
  const note = $("guest-note");
  if (note) {
    // The clear-data rule is why a batch cannot run unattended; say so BEFORE
    // the user ticks half the grid and presses Run.
    note.textContent = n > 1
      ? `${guestCfg().reset_note || ""} Dry-run lists all ${n}; a real run takes one pair at a time.`
      : (guestCfg().reset_note || "");
  }
}

function currentRunType() { return $("run_type").value; }

function onRunTypeChange() {
  const rt = currentRunType();
  const suiteMode = rt === "test_folder" || rt === "test_case";
  const guestMode = rt === "guest";
  // A guest has no account and no lesson range, so those inputs go away.
  $("lesson-config").classList.toggle("hidden", suiteMode || guestMode);
  $("suite-config").classList.toggle("hidden", !suiteMode);
  if ($("guest-config")) $("guest-config").classList.toggle("hidden", !guestMode);
  if (guestMode) renderGuestGrid();
  if (suiteMode) {
    $("suite-label").textContent = rt === "test_folder" ? "Test Folders" : "Test Cases";
    $("suite-hint").textContent = rt === "test_folder"
      ? "Select folder(s) to run every test case inside. The user is hard-coded per test case."
      : "Select test case(s) to run. The user is hard-coded per test case.";
    $("suite-tree").classList.toggle("sel-folder", rt === "test_folder");
    $("suite-tree").classList.toggle("sel-case", rt === "test_case");
  }
  updateSelCount();
}

// ---------------------------------------------------------------- custom users
function addCustomUserRow(prefill) {
  prefill = prefill || {};
  const enabled = prefill.enabled === undefined ? true : !!prefill.enabled;
  const row = document.createElement("div");
  row.className = "custom-user";
  row.innerHTML = `
    <input type="checkbox" class="cu-enabled" title="Include in run" ${enabled ? "checked" : ""}>
    <input type="text" class="cu-username" placeholder="username" value="${escapeAttr(prefill.username || "")}">
    <input type="password" class="cu-password" placeholder="password" value="${escapeAttr(prefill.password || "")}">
    <input type="text" class="cu-class" placeholder="class id (optional)" value="${escapeAttr(prefill.class_id || "")}">
    <button type="button" class="small danger cu-remove" title="Remove this user">✕</button>`;
  row.querySelector(".cu-remove").addEventListener("click", () => row.remove());
  $("custom-users").appendChild(row);
}
function getCustomRows() {
  return [...document.querySelectorAll("#custom-users .custom-user")].map((r) => ({
    enabled: r.querySelector(".cu-enabled").checked,
    username: r.querySelector(".cu-username").value.trim(),
    password: r.querySelector(".cu-password").value,
    class_id: r.querySelector(".cu-class").value.trim(),
  }));
}
function getCustomUsersForRun() {
  return getCustomRows().filter((r) => r.enabled && (r.username || r.password))
    .map((r) => ({ username: r.username, password: r.password, class_id: r.class_id }));
}
function saveCustomRows() { try { localStorage.setItem(LS_USERS, JSON.stringify(getCustomRows())); } catch (e) {} }
function restoreCustomUsers() {
  let rows;
  try { rows = JSON.parse(localStorage.getItem(LS_USERS)); } catch (e) {}
  $("custom-users").innerHTML = "";
  if (Array.isArray(rows) && rows.length) rows.forEach((r) => addCustomUserRow(r));
  else addCustomUserRow();
}

// ---------------------------------------------------------------- suite manager
function setSuite(tree) { SUITE = tree || { folders: [] }; renderSuiteTree(); }

// Implementation-status badge for a test case: real / stub / unlinked.
// Makes it obvious which cases actually test something vs. auto-generated
// stubs (which skip) vs. cases with no pytest linked yet.
function implBadge(impl) {
  const map = {
    real:     { cls: "impl-real",     txt: "generated ✓",   title: "Test generated in the framework — runs against the app" },
    // NOT "not generated": the file IS written on every generate. It skips,
    // and saying otherwise sent people hunting a generator that was working.
    // The reason it skips is in the message the generate button returns.
    stub:     { cls: "impl-stub",     txt: "generated · skips", title: "The test was generated, but it SKIPS — something it needs is missing (usually a field in the Rally case; the generate message says which). Add it in Rally, re-sync and generate again." },
    unlinked: { cls: "impl-unlinked", txt: "no test",       title: "No pytest test linked — runs as SKIPPED" },
  };
  const b = map[impl] || map.unlinked;
  return `<span class="impl-badge ${b.cls}" title="${b.title}">${b.txt}</span>`;
}

// Per-case "generate". Live-first: the connection settings are sent so the
// server reads the RUNNING app (AltTester) and wires the real element names
// into the test; it only falls back to offline templates if the app is down.
// Why a generated test cannot run yet — shown, not buried. The reason comes
// from the test's own skip marker, so it names exactly what is missing.
function showGenerateProblem(tcId, reason) {
  const box = $("skeleton-msg");
  if (box) {
    box.classList.add("err");
    box.classList.remove("ok", "warn", "info");
  }
  window.alert(
    `${tcId} — generated, but the test will SKIP.

` +
    `${reason}

` +
    `Fix it in the Rally case, then Sync and generate again.`
  );
}

async function generateCase(c, btn) {
  const cfg = gatherConfig(false);
  setSkeletonMsg(`${c.id}: reading the live app at ${cfg.host}:${cfg.port}…`, "info");
  await withBusy(btn, "generating…", async () => {
    try {
      const res = await fetch(`/api/suite/case/${encodeURIComponent(c.id)}/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          host: cfg.host, port: cfg.port, platform: cfg.platform,
          app_id: cfg.app_id, device_instance_id: cfg.device_instance_id,
        }),
      });
      const data = await res.json();
      if (!res.ok) { setSkeletonMsg(data.error || "Generation failed.", "err"); return; }
      // Offline fallback means the app wasn't read — amber, not green.
      setSkeletonMsg(data.message || `${c.id}: generated.`,
                     data.source === "offline" ? "warn" : "ok");
      if (data.suite) setSuite(data.suite);
      // A generated test that SKIPS is the case people read as "generation did
      // nothing". It always says why — usually a field missing from the Rally
      // case — so say it out loud rather than only in a status line.
      if (data.skip_reason) {
        showGenerateProblem(c.id, data.skip_reason);
      }
    } catch (e) {
      setSkeletonMsg("Generation failed: " + e, "err");
    }
  });
}

function toggleFolder(id) {
  EXPANDED.has(id) ? EXPANDED.delete(id) : EXPANDED.add(id);
  renderSuiteTree();
}

function renderSuiteTree() {
  const el = $("suite-tree");
  if (!el) return;
  el.innerHTML = "";
  const folders = SUITE.folders || [];
  if (!folders.length) {
    el.innerHTML = '<span class="muted">No test folders yet. Use “+ Add folder”.</span>';
    return;
  }

  // Build hierarchy (folders arrive in tree order with depth + nested cases).
  const byId = {};
  folders.forEach((f) => (byId[f.id] = f));
  const children = {};
  const roots = [];
  folders.forEach((f) => {
    if (f.parent && byId[f.parent]) (children[f.parent] = children[f.parent] || []).push(f);
    else roots.push(f);
  });

  const renderCase = (c, depth) => {
    const row = document.createElement("div");
    row.className = "suite-row case";
    row.style.paddingLeft = (depth * 18 + 6) + "px";
    row.innerHTML = `
      <span class="twisty"></span>
      <input type="checkbox" class="sel-c" value="${escapeAttr(c.id)}" ${SEL_CASES.has(c.id) ? "checked" : ""}>
      <span class="idchip">${escapeHtml(c.id)}</span>
      <span class="nm" title="${escapeAttr(c.name)}">${escapeHtml(c.name)}</span>
      ${implBadge(c.impl)}
      ${c.updated ? `<span class="upd-badge" title="A Rally sync changed this case's generated code${c.updated_at ? " on " + escapeAttr(c.updated_at) : ""} — re-generate to put the new data (e.g. changed credentials) into the test">updated</span>` : ""}
      <span class="row-actions">
        ${c.impl === "real" && !c.updated ? "" :
          `<button type="button" class="link c-gen" title="${c.updated ? "Re-generate this test so the code matches the updated Rally case" : "Read the running app (AltTester) and write this case's test code into the project"}">${c.updated ? "re-generate" : "generate"}</button>`}
        <button type="button" class="link c-edit">edit</button>
        <button type="button" class="link danger c-del">delete</button>
      </span>`;
    row.querySelector(".sel-c").addEventListener("change", (e) => {
      e.target.checked ? SEL_CASES.add(c.id) : SEL_CASES.delete(c.id); saveCfg(); updateSelCount();
    });
    // Full test-case name: shown on hover via title, and click toggles the
    // row into wrapped (multi-line) mode for long names.
    row.querySelector(".nm").addEventListener("click", () => row.classList.toggle("nm-open"));
    const genBtn = row.querySelector(".c-gen");
    if (genBtn) genBtn.addEventListener("click", () => generateCase(c, genBtn));
    row.querySelector(".c-edit").addEventListener("click", () => showCaseForm(c));
    row.querySelector(".c-del").addEventListener("click", (e) => deleteCase(c, e.currentTarget));
    el.appendChild(row);
  };

  const renderFolder = (f, depth) => {
    const kids = children[f.id] || [];
    const cases = f.cases || [];
    const hasChildren = kids.length > 0 || cases.length > 0;
    const expanded = EXPANDED.has(f.id);
    const row = document.createElement("div");
    row.className = "suite-row folder";
    row.style.paddingLeft = (depth * 18 + 6) + "px";
    row.innerHTML = `
      <span class="twisty">${hasChildren ? (expanded ? "▾" : "▸") : ""}</span>
      <input type="checkbox" class="sel-f" value="${escapeAttr(f.id)}" ${SEL_FOLDERS.has(f.id) ? "checked" : ""}>
      <span class="idchip">${escapeHtml(f.id)}</span>
      <span class="nm" title="${escapeAttr(f.name)}">${escapeHtml(f.name)}</span>
      <span class="count">${cases.length ? "· " + cases.length : ""}</span>
      <span class="row-actions">
        <button type="button" class="link f-edit">edit</button>
        <button type="button" class="link danger f-del">delete</button>
      </span>`;
    row.addEventListener("click", (e) => {
      if (e.target.closest("input, button")) return;   // checkbox / edit / delete don't toggle
      if (hasChildren) toggleFolder(f.id);
    });
    row.querySelector(".sel-f").addEventListener("change", (e) => {
      e.target.checked ? SEL_FOLDERS.add(f.id) : SEL_FOLDERS.delete(f.id); saveCfg(); updateSelCount();
    });
    row.querySelector(".f-edit").addEventListener("click", () => showFolderForm(f));
    row.querySelector(".f-del").addEventListener("click", (e) => deleteFolder(f, e.currentTarget));
    el.appendChild(row);

    if (expanded) {
      kids.forEach((k) => renderFolder(k, depth + 1));
      cases.forEach((c) => renderCase(c, depth + 1));
    }
  };

  roots.forEach((r) => renderFolder(r, 0));
  updateSelCount();
}

function updateSelCount() {
  const el = $("sel-count");
  if (!el) return;
  const rt = currentRunType();
  const n = rt === "test_folder" ? SEL_FOLDERS.size : SEL_CASES.size;
  el.textContent = n ? `${n} selected` : "";
  const runBtn = $("btn-run");
  if (runBtn && (rt === "test_folder" || rt === "test_case")) {
    runBtn.textContent = n ? `▶ Run ${n} selected` : "▶ Run";
  } else if (runBtn) {
    runBtn.textContent = "▶ Run";
  }
  // Only offer "clear" when there IS a selection to clear.
  const clearBtn = $("btn-clear-sel");
  if (clearBtn) clearBtn.classList.toggle("hidden", !n);
}

function clearSelection() {
  // Both sets, whichever run type is showing: a folder ticked earlier stays
  // ticked behind a run-type switch and would silently join the next run.
  SEL_FOLDERS.clear();
  SEL_CASES.clear();
  document.querySelectorAll("#suite input[type=checkbox]").forEach((b) => { b.checked = false; });
  renderSuiteTree();
  updateSelCount();
  saveCfg();
}

function folderOptions(selected) {
  return ['<option value="">(top level)</option>'].concat(
    SUITE.folders.map((f) => `<option value="${escapeAttr(f.id)}" ${f.id === selected ? "selected" : ""}>${escapeHtml(f.id)} — ${escapeHtml(f.name)}</option>`)
  ).join("");
}

function showFolderForm(folder) {
  const editing = !!folder;
  $("suite-form").classList.remove("hidden");
  $("suite-form").innerHTML = `
    <h3>${editing ? "Edit" : "Add"} folder</h3>
    <div class="row">
      <div class="field"><label>ID</label><input id="sf_id" value="${escapeAttr(editing ? folder.id : "")}" ${editing ? "disabled" : ""} placeholder="TF200"></div>
      <div class="field grow"><label>Name</label><input id="sf_name" value="${escapeAttr(editing ? folder.name : "")}" placeholder="Login – Lockout"></div>
    </div>
    <div class="field"><label>Parent</label><select id="sf_parent">${folderOptions(editing ? folder.parent : "")}</select></div>
    <div class="suite-toolbar">
      <button type="button" class="small primary" id="sf_save">Save</button>
      <button type="button" class="small" id="sf_cancel">Cancel</button>
      <span id="sf_msg" class="error hidden"></span>
    </div>`;
  $("sf_cancel").addEventListener("click", () => $("suite-form").classList.add("hidden"));
  $("sf_save").addEventListener("click", async (e) => {
    const body = { id: $("sf_id").value.trim(), name: $("sf_name").value.trim(), parent: $("sf_parent").value };
    if (editing) body._action = "update";
    await withBusy(e.currentTarget, "saving…",
                   () => suitePost("/api/suite/folder", body, "sf_msg"));
  });
}

function showCaseForm(c) {
  const editing = !!c;
  $("suite-form").classList.remove("hidden");
  $("suite-form").innerHTML = `
    <h3>${editing ? "Edit" : "Add"} test case</h3>
    <div class="row">
      <div class="field"><label>ID</label><input id="sc_id" value="${escapeAttr(editing ? c.id : "")}" ${editing ? "disabled" : ""} placeholder="TC129"></div>
      <div class="field grow"><label>Name (exact Rally)</label><input id="sc_name" value="${escapeAttr(editing ? c.name : "")}" placeholder="TC02 – ..."></div>
    </div>
    <div class="field"><label>Folder</label><select id="sc_folder">${folderOptions(c ? c.folder : "")}</select></div>
    <div class="field"><label>Pytest nodeid <span class="hint">(path::test_function — creds live inside the test)</span></label>
      <input id="sc_nodeid" value="${escapeAttr(c && c.nodeid ? c.nodeid : "")}"
        placeholder="Tests/rally/TF194_Login/TF195_Positive_Flow/test_tc129_xxx.py::test_xxx"></div>
    <div class="suite-toolbar">
      <button type="button" class="small primary" id="sc_save">Save</button>
      <button type="button" class="small" id="sc_cancel">Cancel</button>
      <span id="sc_msg" class="error hidden"></span>
    </div>`;
  $("sc_cancel").addEventListener("click", () => $("suite-form").classList.add("hidden"));
  $("sc_save").addEventListener("click", async (e) => {
    const body = {
      id: $("sc_id").value.trim(), name: $("sc_name").value.trim(), folder: $("sc_folder").value,
      action_kind: "pytest", nodeid: $("sc_nodeid").value.trim(),
    };
    if (editing) body._action = "update";
    await withBusy(e.currentTarget, "saving…",
                   () => suitePost("/api/suite/case", body, "sc_msg"));
  });
}

async function suitePost(url, body, msgId) {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) { const m = $(msgId); m.textContent = data.error || "Failed."; m.classList.remove("hidden"); return; }
  setSuite(data);
  $("suite-form").classList.add("hidden");
}

async function deleteFolder(f, btn) {
  if (!confirm(`Delete folder ${f.id} – ${f.name}? (subfolders and test cases inside it will also be deleted, along with their generated test files)`)) return;
  await withBusy(btn, "deleting…", async () => {
    const res = await fetch(`/api/suite/folder/${encodeURIComponent(f.id)}?cascade=1`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) { showError(data.error || "Delete failed."); return; }
    SEL_FOLDERS.delete(f.id); setSuite(data);
    if (data.prune_message) {
      setSkeletonMsg(`${f.id} deleted · ${data.prune_message}`,
                     (data.kept_tests || []).length ? "warn" : "ok");
    }
  });
}

async function deleteCase(c, btn) {
  if (!confirm(`Delete test case ${c.id} – ${c.name}?\n\nIts generated test file is removed from the project too.`)) return;
  await withBusy(btn, "deleting…", async () => {
    const res = await fetch(`/api/suite/case/${encodeURIComponent(c.id)}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) { showError(data.error || "Delete failed."); return; }
    SEL_CASES.delete(c.id); setSuite(data);
    // Say what left the project — silent file deletions are worse than noisy ones.
    if (data.prune_message) {
      setSkeletonMsg(`${c.id} deleted · ${data.prune_message}`,
                     (data.kept_tests || []).length ? "warn" : "ok");
    }
  });
}

// Suite message line. `level` is "ok" | "warn" | "err" | "info" — a plain
// boolean still works (true = error) for older call sites. Success is green:
// it used to share the amber warning box, which read as "something is off".
function setSkeletonMsg(text, level) {
  const el = $("skeleton-msg");
  if (!el) return;
  const lvl = level === true ? "err"
            : (level === false || level == null) ? "ok"
            : String(level);
  el.textContent = text || "";
  el.style.color = "";        // colour comes from the state class now
  el.classList.remove("msg-ok", "msg-warn", "msg-err", "msg-info");
  el.classList.add(`msg-${["ok", "warn", "err", "info"].includes(lvl) ? lvl : "ok"}`);
}

// Show a button as busy while an await runs: spinner + optional label, disabled
// so it can't be double-fired, always restored. Used by every action that waits
// on the server (generate, Rally sync/post, saves).
async function withBusy(btn, busyLabel, fn) {
  if (!btn) return fn();
  const prevHTML = btn.innerHTML;
  const wasDisabled = btn.disabled;
  btn.disabled = true;
  btn.classList.add("is-busy");
  btn.innerHTML = `<span class="spinner" aria-hidden="true"></span>${busyLabel || prevHTML}`;
  try {
    return await fn();
  } finally {
    btn.classList.remove("is-busy");
    btn.innerHTML = prevHTML;
    btn.disabled = wasDisabled;
  }
}

// #4 — discover elements on the LIVE app and turn selected stub cases into real
// skeletons. Needs the game + AltTester running (uses the Connection settings).
async function generateFromLiveApp() {
  const ids = [...SEL_CASES];
  if (!ids.length) {
    setSkeletonMsg("Tick at least one test case (checkbox) first — this reads the running app's current scene.", "warn");
    return;
  }
  const cfg = gatherConfig(false);
  setSkeletonMsg(`Connecting to ${cfg.host}:${cfg.port} and discovering elements…`, "info");
  await withBusy($("btn-live-skeleton"), "discovering…", async () => {
    try {
      const res = await fetch("/api/suite/skeleton", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          test_cases: ids, host: cfg.host, port: cfg.port, platform: cfg.platform,
          app_id: cfg.app_id, device_instance_id: cfg.device_instance_id,
        }),
      });
      const data = await res.json();
      if (!res.ok) { setSkeletonMsg(data.error || "Generation failed.", "err"); return; }
      if (data.suite) { SUITE = data.suite; renderSuiteTree(); }
      const results = data.results || [];
      const failed = results.filter((r) => !r.ok);
      // A file that was written is NOT necessarily a usable test: when the
      // Rally case is missing something the generator needs, the template
      // emits a skip that says exactly what. Show that sentence — otherwise
      // the panel reports "generated 1/1" for a test that cannot run, and the
      // generator looks broken when the case is simply under-specified.
      const stubs = results.filter((r) => r.ok && r.stub);
      let msg = data.message || "Done.";
      if (failed.length) {
        msg += " · Failed: " + failed.map((r) => `${r.id} (${r.error})`).join(", ");
      }
      if (stubs.length) {
        msg += " · Generated but SKIPPED — " +
          stubs.map((r) => `${r.id}: ${r.reason || "no reason given"}`).join(" · ");
      }
      setSkeletonMsg(msg, (failed.length || stubs.length) ? "warn" : "ok");
    } catch (e) {
      setSkeletonMsg("Request failed: " + e.message, "err");
    }
  });
}

// ---------------------------------------------------------------- config
function gatherConfig(dryRun) {
  const rt = currentRunType();
  const base = {
    run_type: rt, dry_run: dryRun, email_report: $("email_report").checked,
    backend: savedApi(),                     // the Run dialog overrides this for a real run
    game: savedGame(),                       // likewise the game
    platform: $("platform").value.trim(), host: $("host").value.trim(),
    port: parseInt($("port").value, 10),
    app_id: $("app_id").value.trim(), device_instance_id: $("device_instance_id").value.trim(),
  };
  if (rt === "test_folder") return { ...base, test_folders: [...SEL_FOLDERS] };
  if (rt === "test_case") return { ...base, test_cases: [...SEL_CASES] };
  if (rt === "guest") {
    return { ...base, guest_languages: [...SEL_LANGS], guest_levels: [...SEL_LEVELS] };
  }
  return {
    ...base, users: getCustomUsersForRun(),
    lesson_from: parseInt($("lesson_from").value, 10),
    lesson_to: parseInt($("lesson_to").value, 10),
    mode: $("mode").value,
  };
}

function saveCfg() {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify({
      ...gatherConfig(false), sel_folders: [...SEL_FOLDERS], sel_cases: [...SEL_CASES],
      sel_langs: [...SEL_LANGS], sel_levels: [...SEL_LEVELS],
    }));
  } catch (e) {}
}

function restoreConfig() {
  let s;
  try { s = JSON.parse(localStorage.getItem(LS_KEY)); } catch (e) { return; }
  if (!s) return;
  const set = (id, v) => { if (v !== undefined && v !== null && $(id)) $(id).value = v; };
  if (s.run_type && CONFIG.run_types.some((r) => r.key === s.run_type)) $("run_type").value = s.run_type;
  set("lesson_from", s.lesson_from); set("lesson_to", s.lesson_to);
  set("platform", s.platform); set("host", s.host); set("port", s.port);
  set("app_id", s.app_id); set("device_instance_id", s.device_instance_id);
  if (typeof s.email_report === "boolean") $("email_report").checked = s.email_report;
  if (s.mode && MODES.some((m) => m.key === s.mode)) $("mode").value = s.mode;
  if (Array.isArray(s.sel_folders)) SEL_FOLDERS = new Set(s.sel_folders);
  if (Array.isArray(s.sel_cases)) SEL_CASES = new Set(s.sel_cases);
  if (Array.isArray(s.sel_langs)) SEL_LANGS = new Set(s.sel_langs);
  if (Array.isArray(s.sel_levels)) SEL_LEVELS = new Set(s.sel_levels);
}

// ---------------------------------------------------------------- run
function clientValidate(cfg) {
  if (cfg.run_type === "test_folder" && !(cfg.test_folders || []).length) return "Select at least one test folder.";
  if (cfg.run_type === "test_case" && !(cfg.test_cases || []).length) return "Select at least one test case.";
  if (cfg.run_type === "lesson_range" && !(cfg.users || []).length) return "Add at least one user.";
  if (cfg.run_type === "guest") {
    if (!(cfg.guest_languages || []).length) return "Pick at least one native language.";
    if (!(cfg.guest_levels || []).length) return "Pick at least one English level.";
  }
  return null;
}

async function startRun(dryRun) {
  hideError();
  const cfg = gatherConfig(dryRun);
  saveCfg();
  const err = clientValidate(cfg);
  if (err) { showError(err); return; }

  // Ask which cases should be photographed. A dry run executes nothing, so
  // there is nothing to photograph and nothing to ask.
  if (!dryRun) {
    const shots = await askShots(cfg);
    if (!shots) return;                       // dialog cancelled -> no run
    Object.assign(cfg, shots);
    // A real run goes to the first FREE slot (the dialog said which); the view follows it.
    if (!RUN_SLOT) { showError("Both run slots are busy — stop one first."); return; }
    if (RUN_SLOT !== SLOT) await selectSlot(RUN_SLOT);
  }

  if (evtSource) { evtSource.close(); evtSource = null; }
  $("log").innerHTML = "";
  $("results").innerHTML = "";
  $("reports").classList.add("hidden");
  updateFailFlag([]);
  showPane("results");
  const target = cfg.target && cfg.target !== "editor" ? cfg.target : "";
  setProgress(0, target ? `Preparing the ${target} target (build, app, AltTester connection)…` : "Starting…");

  const res = await fetch(slotApi("run"), {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cfg),
  });
  const data = await res.json();
  if (!res.ok) {
    // What the target preparation did before it gave up is worth seeing.
    (data.prep || []).forEach((line) => appendLog(line, ""));
    showError(data.error || "Failed to start run.");
    setProgress(0, "Not started.");
    return;
  }

  openStream();
  if (!dryRun) { applyState("running"); startStatusPolling(); refreshSlotBar(); }
}

async function stopRun() { await fetch(slotApi("stop"), { method: "POST" }); }

// ------------------------------------------------- screenshots for this run
// Asked once, right after Run is clicked: one camera checkbox per case that
// will actually execute (resolved server-side, so a folder selection shows the
// cases it expands to). Cancel = no run at all.
let SHOTS_RESOLVE = null;

function askShots(cfg) {
  const modal = $("shots-modal");
  if (!modal) return Promise.resolve({});     // no dialog markup -> run as before
  return new Promise((resolve) => {
    SHOTS_RESOLVE = resolve;
    renderTargetChoice();
    renderGameChoice(cfg);
    renderApiChoice();
    renderShotsDialog(cfg);
    modal.classList.remove("hidden");
  });
}

function resolveShots(value) {
  $("shots-modal").classList.add("hidden");
  const done = SHOTS_RESOLVE;
  SHOTS_RESOLVE = null;
  if (done) done(value);
}

async function renderShotsDialog(cfg) {
  const list = $("sm-list");
  if (cfg.run_type === "lesson_range") {
    // A lesson run has no test cases — one switch for the whole run (5 frames).
    list.innerHTML = `<label class="shot-row">
      <input type="checkbox" class="shot-box" data-lesson="1" checked>
      <span class="shot-name">Lesson run · mode “${escapeHtml(cfg.mode || "")}”</span>
      <span class="hint" style="margin:0">up to 5 frames</span></label>`;
    updateShotsCount();
    return;
  }
  list.innerHTML = '<span class="muted">Resolving cases…</span>';
  let cases = [];
  try {
    const res = await fetch("/api/run/preview", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cfg),
    });
    // Say WHY it failed. A 404 here means one thing in practice: the panel
    // process predates this route and has to be restarted.
    if (!res.ok) {
      throw new Error(res.status === 404
        ? "this panel process is older than the screenshot feature — restart run_panel.py"
        : `the panel answered HTTP ${res.status}`);
    }
    cases = (await res.json()).cases || [];
  } catch (e) {
    list.innerHTML = `<span class="muted">Could not resolve the selection:
      ${escapeHtml(String((e && e.message) || e))}.<br>Screenshots will be taken for every case.</span>`;
    updateShotsCount();
    return;
  }
  if (!cases.length) {
    list.innerHTML = '<span class="muted">No cases resolved for this selection.</span>';
    updateShotsCount();
    return;
  }
  list.innerHTML = cases.map((c) => `<label class="shot-row">
    <input type="checkbox" class="shot-box" data-tc="${escapeAttr(c.tc_id)}" checked>
    <span class="shot-tc">${escapeHtml(c.tc_id || "")}</span>
    <span class="shot-name">${escapeHtml(c.tc_name || "")}</span>
    ${c.linked ? "" : '<span class="hint" style="margin:0">not generated</span>'}</label>`).join("");
  updateShotsCount();
}

function setAllShots(on) {
  document.querySelectorAll("#sm-list .shot-box").forEach((b) => { b.checked = on; });
  updateShotsCount();
}

function updateShotsCount() {
  const boxes = [...document.querySelectorAll("#sm-list .shot-box")];
  const on = boxes.filter((b) => b.checked).length;
  const el = $("sm-count");
  if (!el) return;
  el.textContent = boxes.length
    ? (on ? `${on} of ${boxes.length} selected` : "none selected — only failure screenshots")
    : "";
}

// ------------------------------------------------------- API for this run
// Asked in the same dialog, before every real run: which backend every API
// call of the run goes to. Pre-selects the last choice; "auto" if none.
function savedApi() {
  let v = "";
  try { v = localStorage.getItem(LS_API) || ""; } catch (e) {}
  const keys = (CONFIG.backends || []).map((b) => b.key);
  return keys.includes(v) ? v : "auto";
}

function renderApiChoice() {
  const box = $("sm-api");
  if (!box) return;
  const current = savedApi();
  box.innerHTML = (CONFIG.backends || []).map((b) => `<label class="api-opt">
      <input type="radio" name="sm-api" value="${escapeAttr(b.key)}" ${b.key === current ? "checked" : ""}>
      <b>${escapeHtml(b.key)}</b>
      <span class="hint" style="margin:0">${escapeHtml(b.url || b.label.replace(/^auto /, ""))}</span>
    </label>`).join("");
}

// ------------------------------------------------------ game for this run
// Asked first in the same dialog: Voca Tooki or Kideo Land. It picks the
// login, the way to a lesson and the lesson flow; the solvers are shared.
function savedGame() {
  let v = "";
  try { v = localStorage.getItem(LS_GAME) || ""; } catch (e) {}
  const keys = ((CONFIG && CONFIG.games) || []).map((g) => g.key);
  return keys.includes(v) ? v : ((CONFIG && CONFIG.defaults && CONFIG.defaults.game) || "vt");
}

function renderGameChoice(cfg) {
  const box = $("sm-game");
  if (!box) return;
  const current = savedGame();
  box.innerHTML = ((CONFIG && CONFIG.games) || []).map((g) => `<label class="api-opt">
      <input type="radio" name="sm-game" value="${escapeAttr(g.key)}" ${g.key === current ? "checked" : ""}>
      <b>${escapeHtml(g.label)}</b></label>`).join("");
  SHOTS_CFG = cfg;
  applyGameChoice(current);
}

let SHOTS_CFG = null;

function applyGameChoice(game) {
  const spec = ((CONFIG && CONFIG.games) || []).find((g) => g.key === game) || {};
  const hint = $("sm-game-hint");
  let text = spec.hint || "";
  // The lesson mode means something slightly different per game -- say what.
  if (SHOTS_CFG && SHOTS_CFG.run_type === "lesson_range" && CONFIG.modes_by_game) {
    const m = (CONFIG.modes_by_game[game] || []).find((x) => x.key === SHOTS_CFG.mode);
    if (m) text += ` Mode here: ${m.label} — ${m.description}`;
  }
  if (hint) hint.textContent = text;
  const apiBox = $("sm-api-box");
  if (apiBox) apiBox.style.display = spec.uses_api === false ? "none" : "";
}

function readGameChoice() {
  const on = document.querySelector('#sm-game input[name="sm-game"]:checked');
  return on ? on.value : savedGame();
}

function readApiChoice() {
  const on = document.querySelector('#sm-api input[name="sm-api"]:checked');
  return on ? on.value : savedApi();
}

function readShotsDialog() {
  // "Run on" + build ride along with the screenshot choice (same dialog, same merge).
  const target = readTargetChoice();
  try { localStorage.setItem(LS_TARGET, target); } catch (e) {}
  const buildRow = $("sm-build-row");
  const extra = { target, build_id: (buildRow && !buildRow.classList.contains("hidden") && $("sm-build")) ? $("sm-build").value : "",
                  webgl_show_browser: !!($("sm-webgl-show") && $("sm-webgl-show").checked) };
  const boxes = [...document.querySelectorAll("#sm-list .shot-box")];
  if (boxes.some((b) => b.dataset.lesson)) return { ...extra, shots_enabled: boxes[0].checked };
  // No boxes at all (resolve failed) -> keep the screenshot default.
  if (!boxes.length) return extra;
  return { ...extra, shot_cases: boxes.filter((b) => b.checked).map((b) => b.dataset.tc) };
}

// ------------------------------------------------------- where this run plays
// "Run on": Unity Editor (as today, nothing prepared) | WebGL build | Android build.
// The builds come from C:\Work\AltTester Builds (newest first); the slot note says
// which slot the run will start in.
let TARGETS_INFO = { targets: [], builds: [] };

function savedTarget() {
  let v = "";
  try { v = localStorage.getItem(LS_TARGET) || ""; } catch (e) {}
  return ["editor", "webgl", "android"].includes(v) ? v : "editor";
}

async function renderTargetChoice() {
  const box = $("sm-target");
  if (!box) return;
  try { TARGETS_INFO = await (await fetch("/api/targets")).json(); } catch (e) { TARGETS_INFO = { targets: [], builds: [] }; }
  const current = savedTarget();
  box.innerHTML = (TARGETS_INFO.targets || []).map((t) => `<label class="api-opt">
      <input type="radio" name="sm-target" value="${escapeAttr(t.key)}" ${t.key === current ? "checked" : ""}>
      <b>${escapeHtml(t.label)}</b></label>`).join("");
  box.querySelectorAll('input[name="sm-target"]').forEach((r) => r.addEventListener("change", () => applyTargetChoice(r.value)));
  applyTargetChoice(current);

  let slots = [];
  try { slots = (await (await fetch("/api/slots")).json()).slots || []; } catch (e) {}
  const busy = slots.filter((s) => s.state === "running");
  const free = slots.find((s) => s.state !== "running");
  RUN_SLOT = free ? free.id : null;
  const note = $("sm-slot-note");
  if (note) {
    note.textContent = RUN_SLOT
      ? `Will run in Slot ${RUN_SLOT}` + (busy.length ? ` — Slot ${busy[0].id} keeps running (two apps at once is AltTester's limit).` : ".")
      : "Both slots are running — stop one first.";
  }
  const start = $("sm-start");
  if (start) start.disabled = !RUN_SLOT;
}

function applyTargetChoice(key) {
  const spec = (TARGETS_INFO.targets || []).find((t) => t.key === key) || {};
  const hint = $("sm-target-hint");
  if (hint) hint.textContent = spec.hint || "";
  const want = key === "webgl" ? "WebGL" : (key === "android" ? "Android" : null);
  const row = $("sm-build-row");
  if (!row) return;
  const showRow = $("sm-webgl-show-row");
  if (showRow) showRow.classList.toggle("hidden", key !== "webgl");
  if (!want) { row.classList.add("hidden"); return; }
  const builds = (TARGETS_INFO.builds || []).filter((b) => b.platforms && b.platforms[want] && b.platforms[want].ok);
  const sel = $("sm-build");
  sel.innerHTML = builds.length
    ? builds.map((b, i) => `<option value="${escapeAttr(b.id)}">${i === 0 ? "newest · " : ""}${escapeHtml(b.version || "")} ${escapeHtml(b.commit || "")} · ${escapeHtml((b.builtAt || "").replace("T", " ").slice(0, 16))}</option>`).join("")
    : '<option value="">no build yet</option>';
  const noteEl = $("sm-build-note");
  if (noteEl) noteEl.textContent = builds.length ? "" : `no ${want} AltTester build yet — run build_alttester.ps1`;
  row.classList.remove("hidden");
}

function readTargetChoice() {
  const on = document.querySelector('#sm-target input[name="sm-target"]:checked');
  return on ? on.value : savedTarget();
}

// ------------------------------------------------------- run slots (view + bar)
function initSlots() {
  document.querySelectorAll("#slotbar .slot").forEach((b) => b.addEventListener("click", () => selectSlot(b.dataset.slot)));
  refreshSlotBar();
  setInterval(refreshSlotBar, 4000);
}

async function refreshSlotBar() {
  let slots = [];
  try { slots = (await (await fetch("/api/slots")).json()).slots || []; } catch (e) { return; }
  SLOTS_RUNNING = slots.filter((s) => s.state === "running").length;
  slots.forEach((s) => {
    const el = $("slot-state-" + s.id);
    if (!el) return;
    const t = s.target && s.target.target && s.target.target !== "editor" ? ` · ${s.target.target}` : "";
    el.textContent = (s.state || "offline") + t;
    const btn = el.closest(".slot");
    if (btn) btn.classList.toggle("running", s.state === "running");
  });
  const run = $("btn-run");
  if (run) run.disabled = SLOTS_RUNNING >= 2;
}

async function selectSlot(id) {
  if (id === SLOT) return;
  SLOT = id;
  document.querySelectorAll("#slotbar .slot").forEach((b) => b.classList.toggle("on", b.dataset.slot === id));
  if (evtSource) { evtSource.close(); evtSource = null; }
  stopStatusPolling();
  $("log").innerHTML = ""; $("results").innerHTML = ""; $("reports").classList.add("hidden");
  setProgress(0, "Not started.");
  let snap = {};
  try { snap = await (await fetch(slotApi("status"))).json(); } catch (e) {}
  applyState(snap.state || "idle");
  renderFromSnapshot(snap);
  if (snap.report_html || snap.report_txt) showReports();
  attachSlotStream(snap);
}

// A running slot streams live; a finished one (done / error / stopped) still has
// its log and progress in the server buffer, and the stream replays them and
// ends. Without this, opening a finished slot showed an empty log and
// "Not started." above four PASSED rows (seen 2026-12-01).
function attachSlotStream(snap) {
  if (snap.state === "running") { openStream(); startStatusPolling(); }
  else if ((snap.event_count || 0) > 0) openStream();
}

// ------------------------------------------------------- environment chips
function setChip(id, text, cls) { const el = $(id); if (!el) return; el.textContent = text; el.className = "chip " + cls; }

async function pollEnv() {
  try {
    const t = await (await fetch("/api/targets")).json();
    const n = (t.apps || []).length;
    setChip("chip-apps", `apps ${n}/2`, n ? "ok" : "off");
    $("chip-apps").title = n ? (t.apps || []).map((a) => `${a.platform} ${a.app_id}`).join("\n") : "No app connected to AltTester Desktop";
    setChip("chip-web", `Web :${t.web_port}`, t.web_server ? "ok" : "off");
  } catch (e) {}
  try {
    const u = await (await fetch("/api/unity/status?game=vt")).json();
    setChip("chip-desktop", "Desktop", u.desktop_running ? "ok" : "bad");
  } catch (e) {}
  try {
    const a = await (await fetch("/api/android/status")).json();
    const live = (a.devices || []).filter((d) => d.state === "device");
    setChip("chip-android", live.length ? `Android · ${live.map((d) => d.model || d.serial).join(", ")}` : "Android · none", live.length ? "ok" : "off");
  } catch (e) {}
}

// ------------------------------------------------------- screenshot gallery
let SHOTS_BY_CASE = {};      // tc_id (lowercased) -> newest run folder
let SHOTS_BY_RUN = {};       // run folder id -> run (one activity PLAY in a lesson run)

async function loadShots() {
  let runs = [];
  try { runs = (await (await fetch("/api/shots")).json()).runs || []; } catch (e) { return; }
  const byCase = {};
  for (const r of runs) {                    // newest first: first wins
    const key = String(r.label || "").toLowerCase();
    if (key && !byCase[key]) byCase[key] = r;
  }
  SHOTS_BY_CASE = byCase;
  SHOTS_BY_RUN = Object.fromEntries(runs.map((r) => [r.run_id, r]));
}

function shotsFor(tcId) {
  return SHOTS_BY_CASE[String(tcId || "").toLowerCase()] || null;
}

function shotsHtml(tcId, runId) {
  // A lesson-run row names its own play's folder (shots_run); falling back to
  // the newest folder for the activity NAME is what showed the easy level's
  // frames on the medium and hard rows.
  const run = runId ? (SHOTS_BY_RUN[runId] || null) : shotsFor(tcId);
  if (!run || !run.files.length) return "";
  const thumbs = run.files.map((f) => {
    const url = `/api/shots/${encodeURIComponent(run.run_id)}/${encodeURIComponent(f)}`;
    const name = f.replace(/^\d+-/, "").replace(/\.png$/i, "");
    return `<a href="${url}" target="_blank" title="${escapeAttr(name)}">
      <img class="shot-thumb" src="${url}" alt="${escapeAttr(name)}" loading="lazy"></a>`;
  }).join("");
  return `<details class="shots-cell"><summary>📷 ${run.files.length} screenshot(s)</summary>
    <div class="shot-strip">${thumbs}</div>
    <button type="button" class="link shots-del" data-run="${escapeAttr(run.run_id)}">🗑 delete these</button>
    </details>`;
}

async function deleteShots(runId) {
  const what = runId ? `the screenshots of ${runId}` : "ALL run screenshots on disk";
  if (!confirm(`Delete ${what}?`)) return;
  const msg = $("shots-msg");
  try {
    const url = "/api/shots" + (runId ? `?run_id=${encodeURIComponent(runId)}` : "");
    const data = await (await fetch(url, { method: "DELETE" })).json();
    if (msg) msg.textContent = data.message || "Deleted.";
  } catch (e) {
    if (msg) msg.textContent = "Could not delete the screenshots: " + e;
    return;
  }
  await loadShots();
  if (LAST_CASES && LAST_CASES.length) renderCases(LAST_CASES);
}

// ---------------------------------------------------------------- stream
function openStream() {
  if (evtSource) evtSource.close();
  evtSource = new EventSource(slotApi("stream"));
  evtSource.onmessage = (e) => { let evt; try { evt = JSON.parse(e.data); } catch (_) { return; } handleEvent(evt); };
  evtSource.onerror = () => {};
}

function handleEvent(evt) {
  switch (evt.type) {
    case "log": appendLog(evt.line, evt.t); break;
    case "progress": onProgress(evt); break;
    case "cases": renderCases(evt.cases); break;
    case "case": updateCaseRow(evt.case); break;
    case "plan": break;
    case "state": applyState(evt.state); if (evt.error) showError(evt.error); break;
    case "end":
      applyState(evt.state);
      if (evtSource) { evtSource.close(); evtSource = null; }
      stopStatusPolling(); refreshStatusOnce(); loadRuns(); loadShots(); refreshSlotBar(); break;
  }
}

// ---------------------------------------------------------------- last runs
async function loadRuns() {
  const el = $("runs");
  if (!el) return;
  let runs = [];
  try { runs = (await (await fetch("/api/runs")).json()).runs || []; } catch (_) { return; }
  const cnt = $("runs-count");
  if (cnt) cnt.textContent = runs.length ? `· ${runs.length}` : "";
  if (!runs.length) {
    el.innerHTML = '<span class="muted" style="padding:12px;display:block">No runs recorded yet.</span>';
    return;
  }
  const stateCls = (s) => s === "done" ? "l-ok" : (s === "error" ? "l-error" : "l-warn");
  const rows = runs.map((r) => {
    const t = r.totals || {};
    const counts = ["PASSED", "FAILED", "SKIPPED", "CANCELLED"]
      .filter((k) => t[k]) .map((k) => `${t[k]} ${k.toLowerCase()}`).join(" · ");
    const links = [
      r.report_html ? `<a href="/api/runs/${escapeAttr(r.id)}/report.html" target="_blank">html</a>` : "",
      r.report_txt ? `<a href="/api/runs/${escapeAttr(r.id)}/report.txt">txt</a>` : "",
    ].filter(Boolean).join(" ");
    return `<tr>
      <td>${escapeHtml(r.finished_at || r.id)}</td>
      <td>${escapeHtml(r.kind || "")}</td>
      <td class="${stateCls(r.state)}">${escapeHtml(r.state || "")}</td>
      <td>${escapeHtml(counts || "—")}</td>
      <td>${links || '<span class="muted">no report</span>'}</td>
    </tr>`;
  }).join("");
  el.innerHTML = `<table>
    <thead><tr><th>Finished</th><th>Type</th><th>State</th><th>Results</th><th>Report</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

async function clearRuns() {
  if (!confirm("Clear the recorded run history? (Report files on disk are kept.)")) return;
  try { await fetch("/api/runs/clear", { method: "POST" }); } catch (_) {}
  loadRuns();
}

function onProgress(p) {
  const pct = Math.round((p.fraction || 0) * 100);
  if (p.total !== undefined) {           // suite progress
    setProgress(pct, `${p.done}/${p.total} test cases` + (p.label ? ` · ${p.label}` : ""));
  } else {                               // lesson-range progress
    const lesson = (p.lesson === null || p.lesson === undefined) ? "—" : p.lesson;
    setProgress(pct, `User ${p.user_index}/${p.user_total} (${p.username}) · lesson ${lesson} · ${p.lessons_done}/${p.lessons_total} lessons`);
  }
}

function setProgress(pct, text) { $("progress-bar").style.width = pct + "%"; if (text) $("progress-text").textContent = text; }

// ---------------------------------------------------------------- status / results
function startStatusPolling() { stopStatusPolling(); statusTimer = setInterval(refreshStatusOnce, 1500); }
function stopStatusPolling() { if (statusTimer) { clearInterval(statusTimer); statusTimer = null; } }
async function refreshStatusOnce() {
  try {
    // Frames land while the run is going — pick them up before re-rendering so
    // a case shows its screenshots as soon as they exist.
    await loadShots();
    const snap = await (await fetch(slotApi("status"))).json();
    renderFromSnapshot(snap);
    if (snap.report_html || snap.report_txt) showReports();
    if (["done", "error", "stopped"].includes(snap.state)) { applyState(snap.state); stopStatusPolling(); }
  } catch (e) {}
}

function renderFromSnapshot(snap) {
  if (snap.cases && snap.cases.length) renderCases(snap.cases);
  else renderResults(snap.results);
}

let LAST_CASES = [];

function renderCases(cases) {
  const el = $("results");
  updateFailFlag(cases);
  LAST_CASES = cases || [];
  const done = (cases || []).filter((c) => ["PASSED", "FAILED", "SKIPPED"].includes(c.status));
  const tb = $("results-toolbar");
  if (tb) tb.classList.toggle("hidden", done.length === 0);
  if (!cases || !cases.length) { el.innerHTML = ""; return; }
  const rows = cases.map((c) => caseRow(c)).join("");
  el.innerHTML = `<table>
    <thead><tr><th>TC ID</th><th>Test Case</th><th>User</th><th>Status</th><th>Duration</th><th>Details</th><th>Rally</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
  // delegation set up once in init(); rows replaced later still work
}

function updateFailFlag(cases) {
  const flag = $("fail-flag");
  if (!flag) return;
  const n = (cases || []).filter((c) => c.status === "FAILED").length;
  flag.textContent = n ? `${n} failed` : "";
}
function caseRow(c) {
  let err = c.error ? `<details><summary>error</summary><pre>${escapeHtml(c.error)}</pre></details>` : "";
  if (c.screenshot) {
    const url = `/api/screenshots/${encodeURIComponent(c.screenshot)}`;
    err += `<details><summary>📷 screenshot (where it got stuck)</summary>
      <a href="${url}" target="_blank"><img src="${url}" style="max-width:420px"></a></details>`;
  }
  err += shotsHtml(c.tc_id);
  const ran = ["PASSED", "FAILED", "SKIPPED"].includes(c.status);
  const rally = ran
    ? `<button type="button" class="link post-rally" data-tc="${escapeAttr(c.tc_id)}"
         title="Create a TestCaseResult in Rally for this run">→ Rally</button>`
    : "";
  return `<tr data-tc="${escapeAttr(c.tc_id)}">
    <td>${escapeHtml(c.tc_id || "")}</td><td>${escapeHtml(c.tc_name || "")}</td>
    <td>${escapeHtml(c.username || "")}</td>
    <td class="st-${escapeHtml(c.status || "")}">${escapeHtml(c.status || "")}</td>
    <td>${escapeHtml(c.duration || "")}</td><td>${err}</td><td>${rally}</td></tr>`;
}

// -------------------------------------------------- post results to Rally
function verdictFor(status) {
  return status === "PASSED" ? "Pass" : (status === "SKIPPED" ? "Inconclusive" : "Fail");
}
function defaultBuild() {
  const p = ($("platform") && $("platform").value) || "WindowsEditor";
  const d = new Date();
  const s = d.getFullYear() + String(d.getMonth() + 1).padStart(2, "0") + String(d.getDate()).padStart(2, "0");
  return `${p}-${s}`;
}
let POST_TARGET = null;
function openRallyPost(c) {
  POST_TARGET = c;
  $("rm-tc").value = `${c.tc_id} — ${c.tc_name || ""}`;
  $("rm-verdict").value = verdictFor(c.status);
  $("rm-build").value = defaultBuild();
  const noteLines = [`Automated run: ${c.status}`];
  if (c.duration) noteLines.push(`Duration: ${c.duration}`);
  // What the test said about its own run — on a PASS too. Without it a green
  // result never mentions the parts a run could not cover (Treasure Island's
  // Speaking skill has no solver), and reads as though everything was checked.
  if (c.note) noteLines.push("", c.note);
  if (c.error) noteLines.push("", c.error);
  $("rm-notes").value = noteLines.join("\n");
  const shotRow = $("rm-shot-row");
  shotRow.style.display = c.screenshot ? "flex" : "none";
  $("rm-attach").checked = !!c.screenshot;
  $("rm-msg").textContent = "";
  $("rally-modal").classList.remove("hidden");
}
function closeRallyPost() { $("rally-modal").classList.add("hidden"); POST_TARGET = null; }

async function submitRallyPost() {
  if (!POST_TARGET) return;
  $("rm-msg").textContent = "Posting…";
  await withBusy($("rm-post"), "posting…", async () => {
    try {
      const res = await fetch("/api/rally/post-result", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tc_id: POST_TARGET.tc_id,
          verdict: $("rm-verdict").value,
          build: $("rm-build").value,
          notes: $("rm-notes").value,
          screenshot: $("rm-attach").checked ? (POST_TARGET.screenshot || "") : "",
        }),
      });
      const data = await res.json();
      if (!res.ok) { $("rm-msg").textContent = data.error || "Failed to post."; return; }
      $("rm-msg").textContent = data.message || "Posted.";
      setTimeout(closeRallyPost, 900);
    } catch (e) {
      $("rm-msg").textContent = "Failed to post: " + e;
    }
  });
}

async function postAllToRally() {
  const cases = (LAST_CASES || []).filter((c) => ["PASSED", "FAILED", "SKIPPED"].includes(c.status));
  if (!cases.length) return;
  const msg = $("post-all-msg");
  if (!confirm(`Post ${cases.length} result(s) to Rally?`)) return;
  // One request per case, so the button counts them off as it goes.
  await withBusy($("btn-post-all"), `posting 0/${cases.length}…`, async () => {
    const btn = $("btn-post-all");
    let ok = 0, fail = 0;
    for (const c of cases) {
      msg.textContent = `Posting ${c.tc_id}… (${ok + fail}/${cases.length})`;
      btn.innerHTML = `<span class="spinner" aria-hidden="true"></span>posting ${ok + fail + 1}/${cases.length}…`;
      try {
        const res = await fetch("/api/rally/post-result", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            tc_id: c.tc_id, verdict: verdictFor(c.status), build: defaultBuild(),
            notes: `Automated run: ${c.status}`
                   + (c.note ? "\n\n" + c.note : "")
                   + (c.error ? "\n\n" + c.error : ""),
            screenshot: c.screenshot || "",
          }),
        });
        (res.ok ? ok++ : fail++);
      } catch (e) { fail++; }
    }
    msg.textContent = `Posted ${ok} result(s) to Rally` + (fail ? `, ${fail} failed` : "");
  });
}
function updateCaseRow(c) {
  if (!c) return;
  const tr = document.querySelector(`#results tr[data-tc="${CSS.escape(c.tc_id)}"]`);
  if (tr) tr.outerHTML = caseRow(c); else refreshStatusOnce();
}

function renderResults(groups) {
  const el = $("results");
  if (!groups || !groups.length) { el.innerHTML = ""; updateFailFlagEntries(0); return; }
  el.innerHTML = "";
  let fails = 0;
  groups.forEach((g) => {
    const wrap = document.createElement("div");
    const title = document.createElement("div");
    title.className = "group-title";
    title.textContent = `${g.username} · class ${g.class_id} · lessons ${g.lesson_from}-${g.lesson_to}`;
    wrap.appendChild(title);
    const rows = (g.entries || []).map((e) => {
      if (e.status === "FAILED") fails++;
      let err = e.error ? `<details${e.status === "FAILED" ? " open" : ""}><summary>error</summary><pre>${escapeHtml(e.error)}</pre></details>` : "";
      if (e.screenshot) {
        const url = `/api/screenshots/${encodeURIComponent(e.screenshot)}`;
        err += `<details><summary>📷 screenshot (where it got stuck)</summary>
          <a href="${url}" target="_blank"><img src="${url}" style="max-width:420px"></a></details>`;
      }
      // The per-activity evidence frames (1-opened / 2-solved / 3-feedback).
      // Keyed by the activity NAME, which is exactly the label screenshots.py
      // files them under. Without this a lesson run only ever showed the
      // failure shot, so a PASSED activity's evidence was written to disk and
      // never surfaced.
      err += shotsHtml(e.activity, e.shots_run);
      return `<tr><td>${escapeHtml(e.activity || "")}</td>
        <td class="st-${escapeHtml(e.status || "")}">${escapeHtml(e.status || "")}</td>
        <td>${escapeHtml(e.duration || "")}</td><td>${err}</td></tr>`;
    }).join("");
    wrap.innerHTML += `<table>
      <thead><tr><th>Activity</th><th>Status</th><th>Duration</th><th>Error</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="4" class="muted">No activities yet…</td></tr>'}</tbody></table>`;
    el.appendChild(wrap);
  });
  updateFailFlagEntries(fails);
}

function updateFailFlagEntries(n) {
  const flag = $("fail-flag");
  if (flag) flag.textContent = n ? `${n} failed` : "";
}

function showReports() {
  $("reports").classList.remove("hidden");
  $("link-html").href = slotApi("report.html") + "?t=" + Date.now();
  $("link-txt").href = slotApi("report.txt") + "?t=" + Date.now();
}

// ---------------------------------------------------------------- ui state
function applyState(state) {
  const badge = $("state-badge");
  badge.className = "badge " + state; badge.textContent = state;
  const running = state === "running";
  // Run stays enabled while a slot is free (the next run goes there); Stop acts on the viewed slot.
  $("btn-run").disabled = SLOTS_RUNNING >= 2; $("btn-dry").disabled = running; $("btn-stop").disabled = !running;
  if (!running) { const nl = $("now-line"); if (nl) nl.classList.add("hidden"); }
}

function appendLog(line, ts) {
  const log = $("log");
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  const span = document.createElement("span");
  let cls = "";
  if (/\[(ERROR|FATAL|FAIL)\]|\bERROR\b/.test(line)) cls = "l-error";
  else if (/\[WARN|\[STOP|\bWARN\b/.test(line)) cls = "l-warn";
  else if (/\[(PASS|REPORT|INFO)\]|\bPASSED\b|Connected|complete/.test(line)) cls = "l-ok";
  span.className = cls;
  span.textContent = (ts ? `[${ts}] ` : "") + line + "\n";
  log.appendChild(span);
  while (log.childNodes.length > 700) log.removeChild(log.firstChild);
  if (FOLLOW || atBottom) log.scrollTop = log.scrollHeight;
  updateNowLine(line);
}

// Promote the latest meaningful event out of the log into the "Now:" line
// under the progress bar, so the current step is visible without reading
// the console.
function updateNowLine(line) {
  if (!/\[act\]|\[info\]|\[Activity\]|\[Map Navigation\]|\[Login\]|\[START\]|\[PASS\]|\[FAIL\]|progress /.test(line)) return;
  const el = $("now-line");
  if (!el) return;
  el.classList.remove("hidden");
  $("now-text").textContent = line.replace(/^\s*\[[0-9:]+\]\s*/, "").slice(0, 160);
}

function showError(msg) { const e = $("error"); e.textContent = msg; e.classList.remove("hidden"); }
function hideError() { $("error").classList.add("hidden"); }
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function escapeAttr(s) { return escapeHtml(s); }

// ---------------------------------------------------------------- Rally sync
function initRallyCard() {
  const rally = CONFIG.rally || {};
  // Always show the card + the Sync button. Connection state is reflected by
  // the dot colour and messaging — never by hiding the button (that was too
  // fragile and left users staring at an empty card).
  $("rally-card").classList.remove("hidden");
  $("rally-controls").classList.remove("hidden");

  if (rally.has_config) {
    $("rally-dot").classList.add("ok");
    $("rally-empty").classList.add("hidden");
    renderLastSync(rally.last_sync);
    loadRallyProjects();   // lazily fill the dropdown from Rally
  } else {
    $("rally-dot").classList.remove("ok");
    $("rally-last").textContent = "Not connected";
    $("rally-empty").classList.remove("hidden");
  }
}

function renderLastSync(info) {
  const el = $("rally-last");
  if (!info || !info.synced_at) { el.textContent = "Never synced"; return; }
  const when = formatRelativeTime(info.synced_at);
  const n = info.total_cases;
  el.textContent = `Last synced ${when}` + (n != null ? ` · ${n} case${n === 1 ? "" : "s"}` : "");
}

async function loadRallyProjects() {
  let data;
  try { data = await (await fetch("/api/rally/projects")).json(); } catch (e) { return; }
  if (!data || !data.configured || !Array.isArray(data.projects)) return;

  const sel = $("rally-project");
  const autoName = (data.projects.find((p) => p.id === data.auto_detected) || {}).name;
  sel.innerHTML = "";
  const auto = document.createElement("option");
  auto.value = "";
  auto.textContent = "⚡ Auto-detect" + (autoName ? ` (${autoName})` : "");
  sel.appendChild(auto);
  data.projects.forEach((p) => {
    const o = document.createElement("option");
    o.value = p.id; o.textContent = p.name;
    sel.appendChild(o);
  });

  // Restore remembered choice (only if it still exists).
  let saved = null;
  try { saved = localStorage.getItem(LS_RALLY_PROJECT); } catch (e) {}
  if (saved && data.projects.some((p) => p.id === saved)) sel.value = saved;
}

function toggleProjectPicker() {
  $("rally-project-row").classList.toggle("hidden");
}

async function testRally() {
  const statusEl = $("rally-status");
  statusEl.textContent = "Testing…";
  statusEl.className = "rally-status syncing";
  await withBusy($("btn-rally-test"), "testing…", async () => {
    try {
      const r = await (await fetch("/api/rally/test", { method: "POST" })).json();
      statusEl.textContent = (r.ok ? "✓ " : "✕ ") + r.message;
      statusEl.className = "rally-status " + (r.ok ? "success" : "error");
      $("rally-dot").classList.toggle("ok", !!r.ok);
    } catch (err) {
      statusEl.textContent = "✕ " + err.message;
      statusEl.className = "rally-status error";
    }
  });
}

async function syncRally() {
  const statusEl = $("rally-status");
  const projectId = $("rally-project") ? $("rally-project").value : "";

  statusEl.textContent = "Syncing…";
  statusEl.className = "rally-status syncing";

  await withBusy($("btn-sync-rally"), "syncing…", async () => {
    try {
      const response = await fetch("/api/rally/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: projectId }),
      });

      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Sync failed");

      statusEl.textContent = "✓ " + (result.message || "Synced");
      statusEl.className = "rally-status success";

      if (result.suite) { SUITE = result.suite; renderSuiteTree(); }
      // Surface the freshly imported tree: switch to the Test Folder view.
      if ($("run_type").value === "lesson_range") {
        $("run_type").value = "test_folder";
        onRunTypeChange();
        saveCfg();
      }
      if (result.synced_at) {
        renderLastSync({ synced_at: result.synced_at, total_cases: result.count });
      }
      // A sync can delete code for cases removed in Rally — never silently.
      if (result.prune_message) {
        setSkeletonMsg("Sync · " + result.prune_message,
                       (result.kept_tests || []).length ? "warn" : "ok");
      }
      hideError();

      setTimeout(() => {
        statusEl.textContent = "";
        statusEl.className = "rally-status";
      }, 4000);

    } catch (err) {
      statusEl.textContent = "✕ " + err.message;
      statusEl.className = "rally-status error";
    }
  });
}

function formatRelativeTime(iso) {
  const then = Date.parse(iso);
  if (isNaN(then)) return "recently";
  const secs = Math.round((Date.now() - then) / 1000);
  if (secs < 60) return "just now";
  const mins = Math.round(secs / 60);
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs} hr${hrs === 1 ? "" : "s"} ago`;
  const days = Math.round(hrs / 24);
  if (days < 30) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Date(then).toLocaleDateString();
}

init().catch((err) => console.error("Init error:", err));
