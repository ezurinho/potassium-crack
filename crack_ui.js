/*__POTASSIUM_CRACK_UI__*/
(function () {
  if (window.__potassiumCrack) return;
  var VERSION = "__VERSION__";
  var REPO = "https://github.com/ezurinho/potassium-crack";
  var MANIFEST = REPO + "/releases/latest/download/version.json";
  var BASE_DIR = 15;
  var WATCH_FILE = "Config\\potassium-crack-watch.json";
  var AGENT_FILE = "Config\\potassium-crack-agent.json";
  var SETTINGS_FILE = "Config\\potassium-crack-settings.json";
  var LOG_FILE = "AutoPatch\\autopatch.log";
  var VERSION_FILE = "AutoPatch\\crack_version.json";
  var S = { latest: null, newer: "", busy: false, settings: {} };
  var RUN = null;

  var CSS = [
    "#mc-fab{position:fixed;right:14px;bottom:44px;z-index:2147482000;display:inline-flex;align-items:center;height:26px;padding:0 10px;border-radius:999px;border:1px solid var(--border,#2a2f3a);background:var(--bg-elevated,#1c1f26);color:var(--text-muted,#9aa3b2);font:500 11px var(--font-sans,'Segoe UI',system-ui,sans-serif);cursor:pointer}",
    "#mc-fab:hover{color:var(--text,#f3f4f6);border-color:var(--border-strong,#3a4150)}",
    "#mc-ov{position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.55);font-family:var(--font-sans,'Segoe UI',system-ui,sans-serif)}",
    "#mc-panel{width:540px;max-width:94vw;max-height:88vh;display:flex;flex-direction:column;border-radius:16px;border:1px solid var(--border,#2a2f3a);background:var(--bg-panel,#14161c);color:var(--text,#f3f4f6);overflow:hidden;font-size:13px;box-shadow:0 24px 60px rgba(0,0,0,.45)}",
    ".mc-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px 12px;border-bottom:1px solid var(--border,#2a2f3a)}",
    ".mc-brand{display:flex;align-items:center;gap:10px;min-width:0}",
    ".mc-badge{display:grid;place-items:center;width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--accent,#8b5cf6),#4f46e5);color:var(--on-accent,#fff);font:700 14px var(--font-sans,'Segoe UI',system-ui,sans-serif);flex-shrink:0}",
    ".mc-title{font-size:15px;font-weight:600;line-height:1.15}",
    ".mc-sub{font-size:11px;color:var(--text-muted,#9aa3b2);margin-top:2px}",
    ".mc-x{display:grid;place-items:center;width:26px;height:26px;border-radius:7px;border:0;background:transparent;color:var(--text-muted,#9aa3b2);cursor:pointer;font-size:13px}",
    ".mc-x:hover{background:var(--bg-hover,#1e222b);color:var(--text,#f3f4f6)}",
    ".mc-body{padding:12px 16px 16px;overflow:auto;display:flex;flex-direction:column;gap:10px}",
    ".mc-sec{font-size:10.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--text-muted,#9aa3b2);margin-top:2px}",
    ".mc-grid{display:grid;grid-template-columns:96px 1fr;gap:6px 12px;font-size:12px}",
    ".mc-k{color:var(--text-muted,#9aa3b2)}",
    ".mc-v{color:var(--text,#f3f4f6);word-break:break-word}",
    ".mc-ok{color:var(--ok,#22c55e)}",
    ".mc-bad{color:var(--warn,#f59e0b)}",
    ".mc-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}",
    ".mc-b{height:30px;padding:0 12px;border-radius:8px;border:1px solid var(--border,#2a2f3a);background:var(--bg-elevated,#1c1f26);color:var(--text,#f3f4f6);font:500 12px var(--font-sans,'Segoe UI',system-ui,sans-serif);cursor:pointer}",
    ".mc-b:hover{border-color:var(--border-strong,#3a4150)}",
    ".mc-b:disabled{opacity:.5;cursor:default}",
    ".mc-primary{background:var(--accent,#8b5cf6);color:var(--on-accent,#fff);border-color:transparent}",
    ".mc-primary:hover{filter:brightness(.94)}",
    ".mc-danger{color:var(--danger,#ef4444)}",
    ".mc-tog{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--text-muted,#9aa3b2);cursor:pointer}",
    ".mc-tog input{accent-color:var(--accent,#8b5cf6)}",
    ".mc-out{display:flex;flex-direction:column;gap:4px;font-size:12px;line-height:1.45;max-height:200px;overflow:auto}",
    ".mc-out:empty{display:none}",
    ".mc-line{display:flex;gap:8px;align-items:flex-start;padding:5px 8px;border-radius:7px;background:var(--bg-app,#0f1115);border:1px solid var(--border,#2a2f3a)}",
    ".mc-line span:first-child{flex-shrink:0;color:var(--text-muted,#9aa3b2)}",
    ".mc-line span:last-child{color:var(--text,#f3f4f6)}",
    ".mc-line.mc-ok span:first-child{color:var(--ok,#22c55e)}",
    ".mc-line.mc-bad span:first-child{color:var(--warn,#f59e0b)}"
  ].join("\n");

  function css() {
    if (document.getElementById("mc-style")) return;
    var st = document.createElement("style");
    st.id = "mc-style";
    st.textContent = CSS;
    (document.head || document.documentElement).appendChild(st);
  }

  function inv(cmd, args) {
    if (!window.__TAURI_INTERNALS__ || !window.__TAURI_INTERNALS__.invoke) return Promise.reject(new Error("Tauri bridge is not ready"));
    return window.__TAURI_INTERNALS__.invoke(cmd, args || {});
  }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function cmp(a, b) {
    var x = String(a).split("."), y = String(b).split("."), i, d;
    for (i = 0; i < Math.max(x.length, y.length); i++) {
      d = (parseInt(x[i], 10) || 0) - (parseInt(y[i], 10) || 0);
      if (d) return d;
    }
    return 0;
  }
  function fmtAgo(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (sec < 60) return sec + "s";
    if (sec < 3600) return Math.round(sec / 60) + "m";
    return (sec / 3600).toFixed(1) + "h";
  }

  async function fsRead(path) {
    try {
      var r = await inv("plugin:fs|read_text_file", { path: path, options: { baseDir: BASE_DIR } });
      if (typeof r === "string") return r;
      var u = r instanceof ArrayBuffer ? new Uint8Array(r) : Uint8Array.from(r || []);
      return new TextDecoder("utf-8").decode(u);
    } catch (e) { return null; }
  }
  async function fsWrite(path, text) {
    try {
      await inv("plugin:fs|write_text_file", text, {
        headers: { path: encodeURIComponent(path), options: JSON.stringify({ baseDir: BASE_DIR }) }
      });
      return true;
    } catch (e) { return false; }
  }
  async function loadSettings() {
    var j = null;
    try { var t = await fsRead(SETTINGS_FILE); if (t) j = JSON.parse(t); } catch (e) { j = null; }
    if (!j) {
      try { j = JSON.parse(localStorage.getItem("potassium.crack.settings") || "{}"); } catch (e) { j = {}; }
    }
    S.settings = (j && typeof j === "object") ? j : {};
    return S.settings;
  }
  async function setSetting(key, value) {
    S.settings[key] = value;
    var cur = {};
    try { var t = await fsRead(SETTINGS_FILE); if (t) cur = JSON.parse(t) || {}; } catch (e) { cur = {}; }
    if (typeof cur !== "object" || cur === null) cur = {};
    cur[key] = value;
    var ok = await fsWrite(SETTINGS_FILE, JSON.stringify(cur, null, 2));
    try { localStorage.setItem("potassium.crack.settings", JSON.stringify(S.settings)); } catch (e) {}
    return ok;
  }
  function request(key) { return setSetting(key, Date.now()); }

  async function readState() {
    var w = null, a = null;
    try { var tw = await fsRead(WATCH_FILE); if (tw) w = JSON.parse(tw); } catch (e) { w = null; }
    try { var ta = await fsRead(AGENT_FILE); if (ta) a = JSON.parse(ta); } catch (e) { a = null; }
    return { watch: w, agent: a };
  }

  function panelHTML() {
    return '<div class="mc-head"><div class="mc-brand"><span class="mc-badge">K</span><div><div class="mc-title">Potassium Crack</div><div class="mc-sub">v' + esc(VERSION) + ' \u00b7 made by Ezur746</div></div></div><button class="mc-x" data-mc="close" aria-label="Close">\u2715</button></div>' +
      '<div class="mc-body">' +
      '<div class="mc-sec">General</div>' +
      '<div class="mc-grid">' +
      '<div class="mc-k">Crack</div><div class="mc-v" data-mc="v-crack">v' + esc(VERSION) + '</div>' +
      '<div class="mc-k">Potassium</div><div class="mc-v" data-mc="v-potassium">\u2026</div>' +
      '<div class="mc-k">Auto-patch</div><div class="mc-v" data-mc="v-watch">\u2026</div>' +
      '<div class="mc-k">Server</div><div class="mc-v" data-mc="v-server">\u2026</div>' +
      '<div class="mc-k">Hosts</div><div class="mc-v" data-mc="v-hosts">\u2026</div>' +
      '<div class="mc-k">Certificate</div><div class="mc-v" data-mc="v-cert">\u2026</div>' +
      '<div class="mc-k">Agent</div><div class="mc-v" data-mc="v-agent">\u2026</div>' +
      '<div class="mc-k">Learned</div><div class="mc-v" data-mc="v-learned">\u2026</div>' +
      '</div>' +
      '<div class="mc-sec">Crack</div>' +
      '<div class="mc-row">' +
      '<button class="mc-b mc-primary" data-mc="diag">Diagnose</button>' +
      '<button class="mc-b" data-mc="agent">Run agent now</button>' +
      '<button class="mc-b" data-mc="upd">Check for update</button>' +
      '<button class="mc-b" data-mc="logs">Logs</button>' +
      '<button class="mc-b mc-primary" data-mc="watch-start" hidden>Start watcher</button>' +
      '<button class="mc-b" data-mc="fix">Arreglar</button>' +
      '</div>' +
      '<div class="mc-row">' +
      '<label class="mc-tog"><input type="checkbox" data-mc="auto"><span>Auto-update</span></label>' +
      '<label class="mc-tog"><input type="checkbox" data-mc="autorepair"><span>Auto-repair</span></label>' +
      '</div>' +
      '<div class="mc-row">' +
      '<button class="mc-b mc-danger" data-mc="restore">Restore original</button>' +
      '<button class="mc-b mc-danger" data-mc="uninstall">Uninstall</button>' +
      '</div>' +
      '<div class="mc-out" data-mc="out"></div>' +
      '</div>';
  }

  function setText(root, name, text, cls) {
    var els = root.querySelectorAll('[data-mc="' + name + '"]'), i;
    for (i = 0; i < els.length; i++) {
      els[i].textContent = text;
      els[i].className = "mc-v" + (cls ? " " + cls : "");
    }
  }
  function learnedText(lr) {
    var keys = lr ? Object.keys(lr) : [], parts = [], i;
    for (i = 0; i < keys.length && parts.length < 3; i++) {
      var it = lr[keys[i]] || {}, bf = it.best ? (it.fixes || {})[it.best] : null;
      if (!bf || !(bf.ok || bf.fail)) continue;
      parts.push(keys[i] + " \u2192 " + it.best + " (" + (bf.ok || 0) + "/" + ((bf.ok || 0) + (bf.fail || 0)) + ")");
    }
    return parts.length ? parts.join(" \u00b7 ") : "nothing yet";
  }

  async function refreshStatus(root) {
    root = root || document;
    var st = await readState(), w = st.watch, a = st.agent, now = Date.now() / 1000, i;
    var wAge = w && w.ts ? now - Number(w.ts) : null;
    var alive = wAge !== null && wAge < 45;
    if (w && w.ts) {
      if (alive) setText(root, "v-watch", "running \u00b7 heartbeat " + fmtAgo(wAge) + " ago \u00b7 v" + (w.version || "?"), "mc-ok");
      else setText(root, "v-watch", "not running \u00b7 last heartbeat " + fmtAgo(wAge) + " ago", "mc-bad");
    } else setText(root, "v-watch", "no heartbeat yet", "mc-bad");
    var ws = root.querySelectorAll('[data-mc="watch-start"]');
    for (i = 0; i < ws.length; i++) ws[i].hidden = alive;
    if (w && (w.app_version || w.gui_name)) {
      setText(root, "v-potassium", (w.app_version || "version unknown") + (w.gui_name ? " \u00b7 " + w.gui_name : ""), "");
    } else setText(root, "v-potassium", "\u2026", "");
    if (w && w.ts) {
      if (w.server) setText(root, "v-server", "running \u00b7 port " + (w.port || 443) + (w.server_pid ? " \u00b7 pid " + w.server_pid : ""), "mc-ok");
      else setText(root, "v-server", "stopped", "mc-bad");
      setText(root, "v-hosts", w.hosts ? "on \u00b7 auth host to 127.0.0.1" : "off \u00b7 block missing", w.hosts ? "mc-ok" : "mc-bad");
      var certTxt = w.ca ? "trusted" : ((w.ca_user && w.ca_machine === false) ? "not trusted in LocalMachine Root (run Repair as admin)" : "not trusted");
      setText(root, "v-cert", certTxt, w.ca ? "mc-ok" : "mc-bad");
    } else {
      setText(root, "v-server", "unknown", "");
      setText(root, "v-hosts", "unknown", "");
      setText(root, "v-cert", "unknown", "");
    }
    if (a && a.ts) {
      var aAge = now - Number(a.ts), atxt, acls = "mc-bad";
      if (aAge > 60) atxt = "not running \u00b7 last check " + fmtAgo(aAge) + " ago";
      else if (a.status === "ok") { atxt = "all good \u00b7 checked " + fmtAgo(aAge) + " ago"; acls = "mc-ok"; }
      else if (a.status === "fixed") { atxt = "fixed: " + a.summary + (a.case_no ? " (case #" + a.case_no + ")" : "") + " \u00b7 " + fmtAgo(aAge) + " ago"; acls = "mc-ok"; }
      else if (a.status === "manual") atxt = "needs manual: " + a.summary + " \u00b7 " + fmtAgo(aAge) + " ago";
      else atxt = a.summary + " \u00b7 checked " + fmtAgo(aAge) + " ago";
      setText(root, "v-agent", atxt, acls);
      setText(root, "v-learned", learnedText(a.learned), "");
    } else {
      setText(root, "v-agent", "no report yet", "mc-bad");
      setText(root, "v-learned", "nothing yet", "");
    }
  }

  function refreshInfo(root) {
    var chk = function (n, v) { var el = root.querySelector('[data-mc="' + n + '"]'); if (el) el.checked = !!v; };
    chk("auto", S.settings["crack.auto_update"] !== false);
    chk("autorepair", S.settings["crack.auto_repair"] !== false);
    refreshStatus(root);
  }

  async function fetchLatest() {
    try {
      var txt = await inv("hub_fetch", { url: MANIFEST });
      if (typeof txt === "string") { var j = JSON.parse(txt); S.latest = j; return j; }
    } catch (e) {}
    return null;
  }
  function openUrl(u) { try { inv("plugin:opener|open_url", { url: u }); } catch (e) {} }

  async function diagnose(ui) {
    var log = ui.log, t0 = Date.now(), a = null, i;
    log("Asking the watcher for a fresh check\u2026");
    await request("crack.diagnose_requested");
    for (i = 0; i < 10; i++) {
      await sleep(800);
      try { var t = await fsRead(AGENT_FILE); a = t ? JSON.parse(t) : null; } catch (e) { a = null; }
      if (a && Number(a.ts) * 1000 >= t0 - 1500) break;
      a = null;
    }
    if (!a) {
      log("The watcher did not answer. Showing the last heartbeat instead.", "mc-bad");
      var st = await readState(), w = st.watch;
      if (w && w.ts) {
        var age = Date.now() / 1000 - Number(w.ts);
        log("Last heartbeat: " + fmtAgo(age) + " ago, v" + (w.version || "?") + (age < 45 ? "" : " (not running)"), age < 45 ? "mc-ok" : "mc-bad");
        log("Local server: " + (w.server ? "running on port " + (w.port || 443) : "stopped"), w.server ? "mc-ok" : "mc-bad");
        log("Hosts block: " + (w.hosts ? "on" : "off"), w.hosts ? "mc-ok" : "mc-bad");
        log("Certificate: " + (w.ca ? "trusted" : ((w.ca_user && w.ca_machine === false) ? "not trusted in LocalMachine Root (run Repair as admin)" : "not trusted")), w.ca ? "mc-ok" : "mc-bad");
      } else log("No heartbeat file yet. Click Start watcher or open Arreglar-Potassium.exe.", "mc-bad");
      refreshStatus(ui.root);
      return;
    }
    var rows = [
      ["Potassium files", a.state && a.state.files, "files missing"],
      ["File hashes", a.state && a.state.hashes, "hashes changed"],
      ["Hosts block", a.state && a.state.hosts, "hosts block missing or wrong"],
      ["Local certificate", a.state && a.state.ca, "certificate not trusted"],
      ["Local server", a.state && a.state.server, "server not running"]
    ];
    for (i = 0; i < rows.length; i++) {
      var ok = !!rows[i][1];
      log(rows[i][0] + ": " + (ok ? "ok" : rows[i][2]), ok ? "mc-ok" : "mc-bad");
    }
    var cs = a.cases || [], j;
    for (i = 0; i < cs.length; i++) if (cs[i].state !== "ok" && cs[i].state !== "fixed") {
      log((cs[i].title || cs[i].id) + ": " + (cs[i].detail || cs[i].state), cs[i].state === "warn" ? "mc-bad" : "");
      var sp = cs[i].steps || [];
      for (j = 0; j < sp.length; j++) log((j + 1) + ". " + sp[j]);
    }
    if (a.status === "ok") log("Everything is in place (" + (a.checks || 6) + " checks).", "mc-ok");
    else if (a.status === "fixed") log("The agent fixed it: " + a.summary + (a.case_no ? " (case #" + a.case_no + ")" : ""), "mc-ok");
    else if (a.status === "manual") log("Needs a manual fix: " + a.summary, "mc-bad");
    else log("Found something: " + a.summary, "mc-bad");
    refreshStatus(ui.root);
  }

  async function agentRun(ui) {
    var log = ui.log, t0 = Date.now(), a = null, i;
    log("Asking the Crack Agent to check and fix everything\u2026");
    await request("crack.agent_run_requested");
    for (i = 0; i < 20; i++) {
      await sleep(1000);
      try { var t = await fsRead(AGENT_FILE); a = t ? JSON.parse(t) : null; } catch (e) { a = null; }
      if (a && Number(a.ts) * 1000 >= t0 - 1500) break;
      a = null;
    }
    if (!a) { log("The agent is busy or the watcher is not running.", "mc-bad"); return; }
    var cs = a.cases || [], j;
    for (i = 0; i < cs.length; i++) if (cs[i].state !== "ok" && cs[i].state !== "fixed") {
      log((cs[i].title || cs[i].id) + ": " + (cs[i].detail || cs[i].state), cs[i].state === "warn" ? "mc-bad" : "");
      var sp = cs[i].steps || [];
      for (j = 0; j < sp.length; j++) log((j + 1) + ". " + sp[j]);
    }
    if (a.status === "ok") log("All good (" + (a.checks || 6) + " checks).", "mc-ok");
    else if (a.status === "fixed") log("Fixed: " + a.summary + (a.case_no ? " (case #" + a.case_no + ")" : ""), "mc-ok");
    else if (a.status === "manual") log("Needs a manual fix: " + a.summary, "mc-bad");
    else log("Found something: " + a.summary, "mc-bad");
    var h = a.history || [];
    for (i = Math.max(0, h.length - 4); i < h.length; i++) {
      log((h[i].ok ? "\u2713 " : "\u2717 ") + h[i].id + " \u2014 " + h[i].detail, h[i].ok ? "mc-ok" : "mc-bad");
    }
    var lr = a.learned || {}, ks = Object.keys(lr), shown = 0;
    for (i = 0; i < ks.length && shown < 3; i++) {
      var it = lr[ks[i]], bf = it && it.best ? (it.fixes || {})[it.best] : null;
      if (!bf || !(bf.ok || bf.fail)) continue;
      log("Learned: " + ks[i] + " \u2192 " + it.best + " (" + (bf.ok || 0) + "/" + ((bf.ok || 0) + (bf.fail || 0)) + ")", "mc-ok");
      shown++;
    }
    refreshStatus(ui.root);
  }

  async function checkUpdate(ui) {
    var log = ui.log, j = await fetchLatest();
    var ver = j && j.version ? String(j.version) : null;
    if (!ver) {
      log("This window cannot reach GitHub. Asking the watcher to check\u2026");
      await request("crack.update_check_requested");
      for (var i = 0; i < 12; i++) {
        await sleep(1500);
        var w = null;
        try { var t = await fsRead(WATCH_FILE); w = t ? JSON.parse(t) : null; } catch (e) {}
        if (w && w.latest && Number(w.latest_ts || 0) * 1000 >= Date.now() - 60000) { ver = String(w.latest); break; }
      }
    }
    if (!ver) { log("Could not check for updates right now. Try again later.", "mc-bad"); return; }
    if (cmp(ver, VERSION) > 0) {
      log("Version v" + ver + " is out. You have v" + VERSION + ".", "mc-ok");
      var b = document.createElement("button");
      b.className = "mc-b mc-primary";
      b.textContent = "Update now";
      b.onclick = function () { if (RUN) RUN(function () { return requestUpdate(ui, ver); }); else requestUpdate(ui, ver); };
      ui.out.appendChild(b);
      var b2 = document.createElement("button");
      b2.className = "mc-b";
      b2.textContent = "Open releases page";
      b2.onclick = function () { openUrl(REPO + "/releases/latest"); };
      ui.out.appendChild(b2);
    } else log("You are on the latest version (v" + VERSION + ").", "mc-ok");
  }

  async function requestUpdate(ui, ver) {
    ui.log("Asking the watcher to update to v" + ver + "\u2026");
    await request("crack.update_requested");
    for (var i = 0; i < 45; i++) {
      await sleep(2000);
      var v = null;
      try { var t = await fsRead(VERSION_FILE); v = t ? JSON.parse(t).version : null; } catch (e) {}
      if (v && cmp(v, ver) >= 0) {
        ui.log("Updated to v" + v + ". The watcher and the local server restart on their own.", "mc-ok");
        var sub = document.querySelector("#mc-panel .mc-sub");
        if (sub) sub.textContent = "v" + v + " \u00b7 made by Ezur746";
        var cell = document.querySelector('#mc-panel [data-mc="v-crack"]');
        if (cell) cell.textContent = "v" + v;
        return;
      }
    }
    ui.log("The update is still running in the background. Check again in a minute.", "mc-bad");
  }

  async function openDir(ui, sub) {
    try {
      var dir = await inv("plugin:path|resolve_directory", { directory: BASE_DIR });
      var p = String(dir).replace(/[\\/]+$/, "") + "\\" + sub;
      await inv("plugin:opener|open_path", { path: p });
      ui.log("Opened " + p, "mc-ok");
    } catch (e) { ui.log("Could not open " + sub + ": " + e, "mc-bad"); }
  }

  async function showLogs(ui) {
    var txt = null;
    try { txt = await fsRead(LOG_FILE); } catch (e) {}
    var lines = String(txt || "").split(/\r?\n/).filter(function (l) { return l.trim(); });
    if (!lines.length) ui.log("No watcher log yet.", "mc-bad");
    else lines.slice(-12).forEach(function (l) { ui.log(l.length > 220 ? l.slice(0, 220) + "\u2026" : l); });
    var b = document.createElement("button");
    b.className = "mc-b";
    b.textContent = "Open folder";
    b.onclick = function () { openDir(ui, "AutoPatch"); };
    ui.out.appendChild(b);
  }

  async function watcherStart(ui) {
    var log = ui.log, dir = null, p = "", i, w = null;
    log("Starting the Potassium watcher\u2026");
    try { dir = await inv("plugin:path|resolve_directory", { directory: BASE_DIR }); } catch (e) { dir = null; }
    if (dir) {
      p = String(dir).replace(/[\\/]+$/, "") + "\\AutoPatch\\PotassiumAutoPatch.exe";
      try { await inv("plugin:opener|open_path", { path: p }); } catch (e) { log("Could not start the watcher: " + e, "mc-bad"); }
    } else log("Could not find the Potassium data folder.", "mc-bad");
    for (i = 0; i < 12; i++) {
      await sleep(1000);
      try { var t = await fsRead(WATCH_FILE); w = t ? JSON.parse(t) : null; } catch (e) { w = null; }
      if (w && w.ts && Date.now() / 1000 - Number(w.ts) < 20) {
        log("Watcher is running (v" + (w.version || "?") + ").", "mc-ok");
        refreshStatus(ui.root);
        return;
      }
    }
    log("The watcher did not answer. Run Arreglar-Potassium.exe as administrator, or open " + (p || "AutoPatch\\PotassiumAutoPatch.exe") + " yourself.", "mc-bad");
    refreshStatus(ui.root);
  }

  async function arreglar(ui) {
    var log = ui.log, dir = null, base = "", tries = [], i;
    log("Opening Arreglar-Potassium\u2026");
    try { dir = await inv("plugin:path|resolve_directory", { directory: BASE_DIR }); } catch (e) { dir = null; }
    if (dir) {
      base = String(dir).replace(/[\\/]+$/, "");
      tries = [base + "\\Arreglar-Potassium.exe", base + "\\AutoPatch\\Arreglar-Potassium.exe", base + "\\Arreglar-Potassium.cmd"];
    }
    for (i = 0; i < tries.length; i++) {
      try {
        await inv("plugin:opener|open_path", { path: tries[i] });
        log("Arreglar is starting. It fixes the crack and opens Potassium again.", "mc-ok");
        return;
      } catch (e) {}
    }
    log("Arreglar-Potassium.exe was not found. Asking the watcher to repair instead\u2026");
    await agentRun(ui);
  }

  async function restoreOriginal(ui) {
    ui.log("Asking the watcher to turn the crack off\u2026");
    await request("crack.restore_requested");
    setTimeout(function () { setSetting("crack.restore_requested", 0); }, 20000);
    ui.log("The server stops, the hosts block and the certificate are removed, and the Potassium files are put back from Backups.", "mc-ok");
  }

  async function uninstall(ui) {
    ui.log("Asking the watcher to uninstall the crack\u2026");
    await request("crack.uninstall_requested");
    setTimeout(function () { setSetting("crack.uninstall_requested", 0); }, 20000);
    ui.log("The crack turns off and the PotassiumAutoPatch task is removed. Your Potassium files stay in place.", "mc-ok");
  }

  function bind(root) {
    var q = function (n) { return root.querySelector('[data-mc="' + n + '"]'); };
    var out = q("out");
    var ui = {
      root: root,
      out: out,
      log: function (t, cls) {
        if (!out) return;
        var d = document.createElement("div");
        d.className = "mc-line " + (cls || "");
        var ic = cls === "mc-ok" ? "\u2713" : cls === "mc-bad" ? "\u2717" : "\u2022";
        d.innerHTML = "<span>" + ic + "</span><span>" + esc(t) + "</span>";
        out.appendChild(d);
        out.scrollTop = out.scrollHeight;
        var bd = root.querySelector(".mc-body");
        if (bd) bd.scrollTop = bd.scrollHeight;
      }
    };
    var run = async function (fn) {
      if (S.busy) return;
      S.busy = true;
      var btns = root.querySelectorAll("button.mc-b"), i;
      for (i = 0; i < btns.length; i++) btns[i].disabled = true;
      if (out) out.innerHTML = "";
      try { await fn(ui); } catch (e) { ui.log(String(e && e.message ? e.message : e), "mc-bad"); }
      S.busy = false;
      for (i = 0; i < btns.length; i++) btns[i].disabled = false;
      refreshInfo(root);
    };
    RUN = run;
    var arm = function (btn, fn) {
      btn.addEventListener("click", function () {
        if (btn.getAttribute("data-armed") === "1") {
          btn.removeAttribute("data-armed");
          btn.textContent = btn.getAttribute("data-label") || btn.textContent;
          run(fn);
          return;
        }
        btn.setAttribute("data-armed", "1");
        btn.setAttribute("data-label", btn.textContent);
        btn.textContent = "Click again to confirm";
        setTimeout(function () {
          if (btn.getAttribute("data-armed") === "1") {
            btn.removeAttribute("data-armed");
            btn.textContent = btn.getAttribute("data-label") || btn.textContent;
          }
        }, 4000);
      });
    };
    var on = function (name, ev, fn) {
      var el = q(name);
      if (el) el.addEventListener(ev, function () { fn(el); });
    };
    on("diag", "click", function () { run(diagnose); });
    on("agent", "click", function () { run(agentRun); });
    on("upd", "click", function () { run(checkUpdate); });
    on("logs", "click", function () { if (out) out.innerHTML = ""; run(showLogs); });
    on("watch-start", "click", function () { run(watcherStart); });
    on("fix", "click", function () { run(arreglar); });
    on("auto", "change", function (el) { setSetting("crack.auto_update", el.checked); });
    on("autorepair", "change", function (el) { setSetting("crack.auto_repair", el.checked); });
    var rb = q("restore");
    if (rb) arm(rb, restoreOriginal);
    var ub = q("uninstall");
    if (ub) arm(ub, uninstall);
    refreshInfo(root);
  }

  function open() {
    if (document.getElementById("mc-ov")) return;
    css();
    var ov = document.createElement("div");
    ov.id = "mc-ov";
    var p = document.createElement("div");
    p.id = "mc-panel";
    p.innerHTML = panelHTML();
    ov.appendChild(p);
    document.body.appendChild(ov);
    ov.addEventListener("click", function (e) { if (e.target === ov) close(); });
    var x = p.querySelector('[data-mc="close"]');
    if (x) x.onclick = close;
    loadSettings().then(function () {
      bind(p);
      refreshStatus(p);
    });
  }

  function close() {
    var ov = document.getElementById("mc-ov");
    if (ov) ov.remove();
  }

  function ensureButton() {
    var fab = document.getElementById("mc-fab");
    if (!fab) {
      css();
      fab = document.createElement("button");
      fab.id = "mc-fab";
      fab.onclick = open;
      document.body.appendChild(fab);
    }
    var label = "Crack" + (S.newer ? " \u2022" : "");
    if (fab.textContent !== label) fab.textContent = label;
    fab.title = S.newer ? "Potassium Crack \u00b7 v" + S.newer + " is out" : "Potassium Crack";
  }

  async function startupCheck() {
    await sleep(4000);
    var j = await fetchLatest();
    if (j && j.version && cmp(j.version, VERSION) > 0) {
      S.newer = j.version;
      ensureButton();
    }
  }

  document.addEventListener("click", function (e) {
    var t = e.target;
    if (t && t.closest && t.closest("#potassium-crack-btn")) {
      e.preventDefault();
      e.stopPropagation();
      open();
    }
  }, true);

  window.__potassiumCrack = {
    version: VERSION,
    open: open,
    close: close,
    diagnose: diagnose,
    agentRun: agentRun,
    checkUpdate: checkUpdate,
    showLogs: showLogs,
    watcherStart: watcherStart,
    arreglar: arreglar,
    restoreOriginal: restoreOriginal,
    uninstall: uninstall,
    refresh: refreshStatus
  };

  css();
  ensureButton();
  startupCheck();
  setInterval(ensureButton, 2000);
  setInterval(function () {
    var p = document.getElementById("mc-panel");
    if (p) refreshStatus(p);
  }, 4000);
})();
