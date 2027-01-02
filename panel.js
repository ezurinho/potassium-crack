/*__POTASSIUM_CRACK_PANEL__*/
/* Potassium Crack panel: same panel layout and buttons as the other crack,
   backed by the hidden panel helper on 127.0.0.1:18445. Injected by panel_bridge.py (WebView2 CDP). */
(function () {
  if (window.__pcPanel || window.__pcPanelLoading) return;
  window.__pcPanelLoading = true;

  var VERSION = "0.2.10";
  var API = window.__PC_API__ || "http://127.0.0.1:18445";
  var POLL_MS = 2000;
  var S = { status: null, down: false, busy: false, open: false, timer: null, version: VERSION, newer: "" };

  var CSS = [
    "#pc-fab{position:fixed;right:14px;bottom:44px;z-index:2147482000;display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 10px;border-radius:999px;border:1px solid var(--border,#2a2f3a);background:var(--bg-elevated,#1c1f26);color:var(--text-muted,#9aa3b2);font:500 11px var(--font-sans,'Segoe UI',system-ui,sans-serif);cursor:pointer}",
    "#pc-fab:hover{color:var(--text,#f3f4f6);border-color:var(--border-strong,#3a4150)}",
    "#pc-fab .pc-dot{width:6px;height:6px;border-radius:50%;background:var(--ok,#22c55e);display:none}",
    "#pc-fab.pc-newer .pc-dot{display:inline-block;background:var(--warn,#f59e0b)}",
    "#pc-fab:focus-visible,#pc-panel button:focus-visible{outline:2px solid var(--accent,#8b5cf6);outline-offset:2px}",
    "#pc-panel{position:fixed;right:14px;bottom:80px;z-index:2147482001;width:520px;max-width:94vw;max-height:calc(100vh - 104px);display:flex;flex-direction:column;border-radius:16px;border:1px solid var(--border,#2a2f3a);background:var(--bg-panel,#14161c);color:var(--text,#f3f4f6);overflow:hidden;font:400 13px/1.4 var(--font-sans,'Segoe UI',system-ui,sans-serif);box-shadow:0 24px 60px rgba(0,0,0,.5);animation:pc-in .16s ease-out}",
    "#pc-panel[hidden]{display:none}",
    "@keyframes pc-in{from{opacity:0;transform:translateY(8px) scale(.985)}to{opacity:1;transform:none}}",
    "@media (prefers-reduced-motion:reduce){#pc-panel{animation:none}}",
    ".pc-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 18px 12px;border-bottom:1px solid var(--border,#2a2f3a)}",
    ".pc-title{font-size:15px;font-weight:600;line-height:1.15}",
    ".pc-sub{font-size:11px;color:var(--text-muted,#9aa3b2);margin-top:2px}",
    ".pc-x{display:grid;place-items:center;width:26px;height:26px;border-radius:7px;border:0;background:transparent;color:var(--text-muted,#9aa3b2);cursor:pointer;font-size:13px}",
    ".pc-x:hover{background:var(--bg-hover,#1e222b);color:var(--text,#f3f4f6)}",
    ".pc-body{padding:14px 18px 18px;overflow:auto;display:flex;flex-direction:column;gap:12px}",
    ".pc-down{padding:7px 10px;border-radius:8px;border:1px solid rgba(245,158,11,.35);background:rgba(245,158,11,.08);color:var(--warn,#f59e0b);font-size:12px}",
    ".pc-down[hidden],.pc-warn[hidden]{display:none}",
    ".pc-warn{padding:7px 10px;border-radius:8px;border:1px solid rgba(245,158,11,.35);background:rgba(245,158,11,.08);color:var(--warn,#f59e0b);font-size:12px}",
    ".pc-grid{display:grid;grid-template-columns:88px 1fr;gap:6px 12px;font-size:12px}",
    ".pc-k{color:var(--text-muted,#9aa3b2)}",
    ".pc-v{color:var(--text,#f3f4f6);word-break:break-word}",
    ".pc-ok{color:var(--ok,#22c55e)}",
    ".pc-bad{color:var(--warn,#f59e0b)}",
    ".pc-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}",
    ".pc-b{height:30px;padding:0 12px;border-radius:8px;border:1px solid var(--border,#2a2f3a);background:var(--bg-elevated,#1c1f26);color:var(--text,#f3f4f6);font:500 12px var(--font-sans,'Segoe UI',system-ui,sans-serif);cursor:pointer}",
    ".pc-b:hover:not(:disabled){border-color:var(--border-strong,#3a4150)}",
    ".pc-b:disabled{opacity:.5;cursor:default}",
    ".pc-primary{background:var(--accent,#8b5cf6);color:var(--on-accent,#fff);border-color:transparent}",
    ".pc-primary:hover:not(:disabled){filter:brightness(.94)}",
    ".pc-danger{color:var(--danger,#ef4444)}",
    ".pc-b.pc-on{border-color:var(--accent,#8b5cf6);color:var(--accent,#8b5cf6);box-shadow:inset 0 0 0 1px var(--accent,#8b5cf6)}",
    ".pc-b[data-pc-armed=\"1\"]{border-color:var(--danger,#ef4444);color:var(--danger,#ef4444);background:rgba(239,68,68,.08)}",
    ".pc-tog{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--text-muted,#9aa3b2);cursor:pointer}",
    ".pc-tog input{accent-color:var(--accent,#8b5cf6)}",
    ".pc-sec{font-size:10.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--text-muted,#9aa3b2);margin-top:2px}",
    ".pc-togs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px 10px}",
    ".pc-out{display:flex;flex-direction:column;gap:4px;font-size:12px;line-height:1.45;max-height:220px;overflow:auto}",
    ".pc-out:empty{display:none}",
    ".pc-line{display:flex;gap:8px;align-items:flex-start;padding:5px 8px;border-radius:7px;background:var(--bg-app,#0f1115);border:1px solid var(--border,#2a2f3a)}",
    ".pc-line .pc-ic{flex-shrink:0;color:var(--text-muted,#9aa3b2)}",
    ".pc-line .pc-tx{color:var(--text,#f3f4f6);word-break:break-word;min-width:0}",
    ".pc-line.pc-ok .pc-ic{color:var(--ok,#22c55e)}",
    ".pc-line.pc-bad .pc-ic{color:var(--warn,#f59e0b)}",
    ".pc-out .pc-b{margin-top:2px}"
  ].join("\n");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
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
  function fmtDur(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (sec < 60) return sec + "s";
    var m = Math.floor(sec / 60);
    if (m < 60) return m + "m";
    return Math.floor(m / 60) + "h " + (m % 60) + "m";
  }
  function headers(extra) {
    var h = extra || {};
    if (window.__PC_TOKEN__) h["X-Panel-Token"] = String(window.__PC_TOKEN__);
    return h;
  }
  function request(path, opts) {
    var o = opts || {};
    var init = { method: o.method || "GET", headers: headers(o.headers), cache: "no-store" };
    if (o.body !== undefined) init.body = o.body;
    var ctrl = null, timer = null;
    if (typeof AbortController === "function") {
      ctrl = new AbortController();
      init.signal = ctrl.signal;
      timer = setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, o.timeout || 8000);
    }
    function done() { if (timer) { clearTimeout(timer); timer = null; } }
    return fetch(API + path, init).then(function (r) {
      done();
      return r.json().then(function (j) {
        if (!r.ok || !j || j.ok === false) throw new Error((j && (j.error || j.detail)) || ("HTTP " + r.status));
        return j;
      }, function () {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return {};
      });
    }, function (e) { done(); throw e; });
  }
  function fetchStatus() { return request("/status"); }
  function postAction(name) {
    return request("/action?name=" + encodeURIComponent(name), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}"
    });
  }
  function postSetting(name, value) {
    return request("/setting?name=" + encodeURIComponent(name), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value: !!value })
    });
  }
  function fetchLogs() { return request("/logs"); }
  function fetchChangelog() { return request("/changelog", { timeout: 12000 }); }
  function fetchFflags() { return request("/fflags"); }
  function applyFflags(preset) {
    return request("/fflags/apply", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preset: preset })
    });
  }

  function panelHTML() {
    return '' +
      '<div class="pc-head">' +
        '<div><div class="pc-title">Potassium Crack</div>' +
        '<div class="pc-sub" data-pc="sub">v' + esc(VERSION) + ' \u00b7 made by Ezur746</div></div>' +
        '<button type="button" class="pc-x" data-pc="close" aria-label="Close panel" title="Close">\u2715</button>' +
      '</div>' +
      '<div class="pc-body">' +
        '<div class="pc-down" data-pc="down" role="alert" hidden>Crack helper is not running.</div>' +
        '<div class="pc-warn" data-pc="auth-warn" role="alert" hidden>Auth not verified: attach is blocked so Roblox never gets an Authentication Error. Run the hidden test first.</div>' +
        '<div class="pc-grid">' +
          '<div class="pc-k">Crack</div><div class="pc-v" data-pc="v-crack">v' + esc(VERSION) + '</div>' +
          '<div class="pc-k">Potassium</div><div class="pc-v" data-pc="v-app">\u2026</div>' +
          '<div class="pc-k">Auth</div><div class="pc-v" data-pc="v-auth">\u2026</div>' +
          '<div class="pc-k">Server</div><div class="pc-v" data-pc="v-server">\u2026</div>' +
          '<div class="pc-k">Hosts</div><div class="pc-v" data-pc="v-hosts">\u2026</div>' +
          '<div class="pc-k">Certificate</div><div class="pc-v" data-pc="v-cert">\u2026</div>' +
          '<div class="pc-k">Auto-patch</div><div class="pc-v" data-pc="v-watch">\u2026</div>' +
          '<div class="pc-k">Update</div><div class="pc-v" data-pc="v-update">\u2026</div>' +
          '<div class="pc-k">Agent</div><div class="pc-v" data-pc="v-agent">\u2026</div>' +
          '<div class="pc-k">Failed</div><div class="pc-v" data-pc="v-failed">\u2026</div>' +
          '<div class="pc-k">Learned</div><div class="pc-v" data-pc="v-learned">\u2026</div>' +
        '</div>' +
        '<div class="pc-row">' +
          '<button type="button" class="pc-b pc-primary" data-pc="b-diag">Diagnose</button>' +
          '<button type="button" class="pc-b pc-primary" data-pc="b-repair">Repair everything</button>' +
          '<button type="button" class="pc-b" data-pc="b-agent">Run agent now</button>' +
          '<button type="button" class="pc-b" data-pc="b-update">Check for update</button>' +
          '<button type="button" class="pc-b" data-pc="b-changelog">Changelog</button>' +
          '<button type="button" class="pc-b" data-pc="b-logs">Logs</button>' +
          '<button type="button" class="pc-b pc-primary" data-pc="b-watch" hidden>Start watcher</button>' +
        '</div>' +
        '<div class="pc-row">' +
          '<label class="pc-tog"><input type="checkbox" data-pc="auto"><span>Auto-update</span></label>' +
          '<button type="button" class="pc-b" data-pc="b-pause">Pause 1 h</button>' +
          '<button type="button" class="pc-b" data-pc="b-copydiag">Copy diagnostics</button>' +
          '<button type="button" class="pc-b pc-danger" data-pc="b-restore">Restore original</button>' +
          '<button type="button" class="pc-b pc-danger" data-pc="b-uninstall">Uninstall</button>' +
        '</div>' +
        '<div class="pc-sec">Crack extras</div>' +
        '<div class="pc-togs">' +
          '<label class="pc-tog"><input type="checkbox" data-pc="t-autorepair"><span>Auto-repair</span></label>' +
        '</div>' +
        '<div class="pc-sec">Roblox</div>' +
        '<div class="pc-row" data-pc="rb-row">' +
          '<button type="button" class="pc-b pc-primary" data-pc="b-launch">Launch Roblox</button>' +
        '</div>' +
        '<div class="pc-v" data-pc="v-roblox">Roblox: not checked</div>' +
        '<div class="pc-sec">Roblox presets</div>' +
        '<div class="pc-row" data-pc="ff-row">' +
          '<button type="button" class="pc-b" data-pc="ff-fps">Max FPS</button>' +
          '<button type="button" class="pc-b" data-pc="ff-ping">Low ping</button>' +
          '<button type="button" class="pc-b" data-pc="ff-low">Low graphics</button>' +
          '<button type="button" class="pc-b" data-pc="ff-d3d11">D3D11</button>' +
          '<button type="button" class="pc-b pc-primary" data-pc="ff-max">All</button>' +
          '<button type="button" class="pc-b" data-pc="ff-default">Restore</button>' +
        '</div>' +
        '<div class="pc-v" data-pc="v-fflags">Roblox presets: no preset</div>' +
        '<div class="pc-sec">Crack presets</div>' +
        '<div class="pc-row" data-pc="cp-row">' +
          '<button type="button" class="pc-b" data-pc="cp-full">Full auto</button>' +
          '<button type="button" class="pc-b" data-pc="cp-lite">Lite</button>' +
          '<button type="button" class="pc-b" data-pc="cp-manual">Manual</button>' +
        '</div>' +
        '<div class="pc-v" data-pc="v-crackpreset">Crack presets: no preset</div>' +
        '<div class="pc-out" data-pc="out" role="log" aria-live="polite" aria-label="Crack log"></div>' +
      '</div>';
  }

  function el(name) {
    var p = document.getElementById("pc-panel");
    return p ? p.querySelector('[data-pc="' + name + '"]') : null;
  }
  function setText(name, text, cls) {
    var e = el(name);
    if (!e) return;
    if (e.textContent !== text) e.textContent = text;
    e.className = "pc-v" + (cls ? " " + cls : "");
  }
  function logLine(text, cls) {
    var out = el("out");
    if (!out) return;
    var d = document.createElement("div");
    d.className = "pc-line" + (cls ? " " + cls : "");
    var ic = document.createElement("span");
    ic.className = "pc-ic";
    ic.textContent = cls === "pc-ok" ? "\u2713" : cls === "pc-bad" ? "\u2717" : "\u2022";
    var tx = document.createElement("span");
    tx.className = "pc-tx";
    tx.textContent = String(text == null ? "" : text);
    d.appendChild(ic);
    d.appendChild(tx);
    out.appendChild(d);
    out.scrollTop = out.scrollHeight;
  }
  function clearLog() {
    var out = el("out");
    if (out) out.textContent = "";
  }
  function outButton(label, cls, fn) {
    var out = el("out");
    if (!out) return;
    var b = document.createElement("button");
    b.type = "button";
    b.className = "pc-b" + (cls ? " " + cls : "");
    b.textContent = label;
    b.addEventListener("click", function (e) { e.preventDefault(); fn(); });
    out.appendChild(b);
    out.scrollTop = out.scrollHeight;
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

  function applySettings(st) {
    var p = document.getElementById("pc-panel");
    if (!p) return;
    var s = (st && st.settings) || {};
    var chk = function (name, v) { var e = el(name); if (e) e.checked = !!v; };
    chk("auto", s["crack.auto_update"] !== false);
    chk("t-autorepair", s["crack.auto_repair"] !== false);
    applyCrackPresetState(s);
    var pu = Number((st && st.pause_until) || 0);
    var pb = el("b-pause");
    if (pb) pb.textContent = pu ? "Paused " + fmtDur(pu - Date.now() / 1000) : "Pause 1 h";
  }

  var CRACK_PRESETS = {
    full: { label: "Full auto", auto_update: true, auto_repair: true },
    lite: { label: "Lite", auto_update: true, auto_repair: false },
    manual: { label: "Manual", auto_update: false, auto_repair: false }
  };
  function crackPresetFromSettings(s) {
    var au = s["crack.auto_update"] !== false, ar = s["crack.auto_repair"] !== false;
    if (au && ar) return "full";
    if (au && !ar) return "lite";
    if (!au && !ar) return "manual";
    return "";
  }
  function applyCrackPresetState(s) {
    var cur = crackPresetFromSettings(s || {});
    var v = el("v-crackpreset");
    if (v) {
      var txt = cur ? ("Crack presets: active \u00b7 " + CRACK_PRESETS[cur].label) : "Crack presets: custom";
      if (v.textContent !== txt) v.textContent = txt;
    }
    var ids = { "cp-full": "full", "cp-lite": "lite", "cp-manual": "manual" };
    Object.keys(ids).forEach(function (id) {
      var b = el(id);
      if (b) { if (cur === ids[id]) b.classList.add("pc-on"); else b.classList.remove("pc-on"); }
    });
  }

  function applyFab(st) {
    var fab = document.getElementById("pc-fab");
    if (!fab) return;
    var u = (st && st.update) || {};
    var ver = (st && st.crack_version) || S.version;
    if (ver && cmp(ver, S.version) > 0) S.version = String(ver);
    var newer = u.available ? String(u.latest || "") : "";
    S.newer = newer;
    var label = "Crack" + (newer ? " \u2022" : "");
    var txt = fab.querySelector(".pc-txt");
    if (txt && txt.textContent !== label) txt.textContent = label;
    fab.title = newer ? "Potassium Crack \u00b7 v" + newer + " is out" : "Potassium Crack";
    if (newer) fab.classList.add("pc-newer"); else fab.classList.remove("pc-newer");
  }

  function renderStatus(st) {
    S.status = st;
    var ver = String(st.crack_version || S.version);
    if (cmp(ver, S.version) > 0) S.version = ver;
    var sub = el("sub");
    if (sub) sub.textContent = "v" + S.version + " \u00b7 made by Ezur746";
    setText("v-crack", "v" + S.version, "");
    var pt = st.potassium || {};
    setText("v-app", pt.app_version || pt.gui_name || "unknown", pt.app_version ? "" : "pc-bad");
    var av = st.auth_verified || {};
    var aw = el("auth-warn");
    if (av.ok) {
      setText("v-auth", "Verified", "pc-ok");
      if (aw) aw.hidden = true;
    } else {
      setText("v-auth", "Not verified \u2014 attach blocked", "pc-bad");
      if (aw) aw.hidden = false;
    }
    var w = st.watcher || {};
    if (w.ts) {
      var wAge = w.age != null ? w.age : Math.max(0, Date.now() / 1000 - Number(w.ts));
      if (w.alive) setText("v-watch", "running \u00b7 checked " + fmtAgo(wAge) + " ago \u00b7 v" + (w.version || "?"), "pc-ok");
      else setText("v-watch", "not running \u00b7 last check " + fmtAgo(wAge) + " ago", "pc-bad");
    } else {
      setText("v-watch", "no heartbeat yet", "pc-bad");
    }
    var ws = el("b-watch");
    if (ws) ws.hidden = !!(w.ts && w.alive);
    var u = st.update || {};
    if (u.latest) {
      if (u.ok === false) setText("v-update", "failed: " + (u.error || "unknown error"), "pc-bad");
      else if (u.available) setText("v-update", "v" + u.latest + " is out (you have v" + S.version + ")", "pc-bad");
      else setText("v-update", "ok \u00b7 latest v" + u.latest, "pc-ok");
    } else if (u.ts) {
      setText("v-update", "ok", "pc-ok");
    } else {
      setText("v-update", "not checked", "");
    }
    var srv = st.server || {};
    if (srv.running) setText("v-server", "running \u00b7 port " + (srv.port || 443) + (srv.pid ? " \u00b7 pid " + srv.pid : ""), "pc-ok");
    else setText("v-server", "stopped", "pc-bad");
    var hosts = st.hosts || {};
    if (hosts.ok) {
      var n = (hosts.mapped || []).length;
      setText("v-hosts", "on" + (n ? " \u00b7 " + n + (n === 1 ? " name" : " names") + " to 127.0.0.1" : ""), "pc-ok");
    } else {
      setText("v-hosts", "off \u00b7 block missing", "pc-bad");
    }
    var ca = st.ca || {};
    if (ca.ok) setText("v-cert", "trusted", "pc-ok");
    else setText("v-cert", "not trusted \u00b7 " + (ca.hint || ca.detail || "certificate not trusted"), "pc-bad");
    var a = st.agent || {};
    if (a.ts) {
      var aAge = a.age != null ? a.age : Math.max(0, Date.now() / 1000 - Number(a.ts)), atxt, acls = "pc-bad";
      if (aAge > 60) atxt = "not running \u00b7 last check " + fmtAgo(aAge) + " ago";
      else if (a.status === "ok") { atxt = "all good \u00b7 checked " + fmtAgo(aAge) + " ago"; acls = "pc-ok"; }
      else if (a.status === "fixed") { atxt = "fixed: " + a.summary + (a.case_no ? " (case #" + a.case_no + ")" : "") + " \u00b7 " + fmtAgo(aAge) + " ago"; acls = "pc-ok"; }
      else if (a.status === "manual") atxt = "needs manual: " + a.summary + " \u00b7 " + fmtAgo(aAge) + " ago";
      else atxt = (a.summary || "found something") + " \u00b7 checked " + fmtAgo(aAge) + " ago";
      setText("v-agent", atxt, acls);
      setText("v-learned", learnedText(a.learned), "");
    } else {
      setText("v-agent", "no report yet", "pc-bad");
      setText("v-learned", "nothing yet", "");
    }
    var f = st.failed;
    setText("v-failed", f && f.reason ? f.reason : "none", f && f.reason ? "pc-bad" : "");
    applySettings(st);
    applyFab(st);
    applyFflagsState(st);
  }

  function applyFflagsState(st) {
    var ff = (st && st.fflags) || {}, cur = String(ff.preset || "");
    var v = el("v-fflags");
    if (v) {
      var txt = cur ? ("Roblox presets: active \u00b7 " + (ff.label || cur)) : "Roblox presets: no preset";
      if (v.textContent !== txt) v.textContent = txt;
    }
    var ids = { "ff-fps": "fps", "ff-ping": "ping", "ff-low": "low", "ff-d3d11": "d3d11", "ff-max": "max" };
    Object.keys(ids).forEach(function (id) {
      var b = el(id);
      if (b) { if (cur === ids[id]) b.classList.add("pc-on"); else b.classList.remove("pc-on"); }
    });
  }

  function setDown(down) {
    if (S.down === down) return;
    S.down = down;
    var b = el("down");
    if (b) b.hidden = !down;
    var p = document.getElementById("pc-panel");
    if (p) {
      var btns = p.querySelectorAll("button.pc-b"), i;
      for (i = 0; i < btns.length; i++) btns[i].disabled = down || S.busy;
    }
    if (down) {
      setText("v-auth", "unknown", "");
      var aw = el("auth-warn");
      if (aw) aw.hidden = true;
      setText("v-watch", "unknown", "");
      setText("v-update", "unknown", "");
      setText("v-server", "unknown", "");
      setText("v-hosts", "unknown", "");
      setText("v-cert", "unknown", "");
      setText("v-agent", "unknown", "");
      setText("v-failed", "unknown", "");
      setText("v-learned", "nothing yet", "");
      setText("v-app", "unknown", "");
      logLine("Crack helper is not running.", "pc-bad");
    } else {
      logLine("Connected to the crack helper.", "pc-ok");
    }
  }

  function refresh() {
    return fetchStatus().then(function (st) {
      setDown(false);
      renderStatus(st);
      return st;
    }, function () {
      setDown(true);
      return null;
    });
  }

  function schedulePoll() {
    if (S.timer) { clearTimeout(S.timer); S.timer = null; }
    if (!S.open) return;
    S.timer = setTimeout(function () {
      refresh().then(schedulePoll, schedulePoll);
    }, POLL_MS);
  }

  function open() {
    ensureUI();
    var p = document.getElementById("pc-panel");
    if (!p) return;
    if (!S.open) {
      p.hidden = false;
      S.open = true;
      var fab = document.getElementById("pc-fab");
      if (fab) fab.setAttribute("aria-expanded", "true");
      refresh();
      schedulePoll();
    }
  }
  function close() {
    var p = document.getElementById("pc-panel");
    if (p) p.hidden = true;
    S.open = false;
    if (S.timer) { clearTimeout(S.timer); S.timer = null; }
    var fab = document.getElementById("pc-fab");
    if (fab) fab.setAttribute("aria-expanded", "false");
  }

  function setBusy(busy) {
    S.busy = busy;
    var p = document.getElementById("pc-panel");
    if (!p) return;
    var btns = p.querySelectorAll("button.pc-b"), i;
    for (i = 0; i < btns.length; i++) btns[i].disabled = busy || S.down;
  }
  function run(fn) {
    if (S.busy) return;
    if (S.down) refresh();
    setBusy(true);
    clearLog();
    Promise.resolve().then(fn).catch(function (e) {
      var msg = String(e && e.message ? e.message : e);
      var name = String((e && e.name) || "");
      if (name === "AbortError" || /Failed to fetch|NetworkError|Load failed|aborted|AbortError/i.test(msg)) {
        if (!S.down) setDown(true);
        else logLine("Crack helper is not running.", "pc-bad");
      } else {
        logLine(msg, "pc-bad");
      }
    }).then(function () {
      setBusy(false);
      return refresh();
    });
  }

  function waitFor(pred, timeoutMs, stepMs) {
    var deadline = Date.now() + timeoutMs;
    function attempt() {
      return fetchStatus().then(function (st) {
        setDown(false);
        renderStatus(st);
        if (pred(st)) return st;
        if (Date.now() >= deadline) return null;
        return sleep(stepMs || 700).then(attempt);
      }, function () {
        setDown(true);
        return null;
      });
    }
    return attempt();
  }

  function showHeartbeat(st) {
    var w = st.watcher || {};
    if (w.ts) {
      logLine("Last heartbeat: " + fmtAgo(w.age) + " ago, v" + (w.version || "?") + (w.alive ? "" : " (not running)"), w.alive ? "pc-ok" : "pc-bad");
    } else {
      logLine("No heartbeat file yet. Click Start watcher or run PotassiumSetup as administrator.", "pc-bad");
    }
    var srv = st.server || {}, hosts = st.hosts || {}, ca = st.ca || {}, ub = st.user_bin || {};
    logLine("Local server: " + (srv.running ? "running on port " + (srv.port || 443) : "stopped"), srv.running ? "pc-ok" : "pc-bad");
    logLine("Hosts block: " + (hosts.ok ? "on" : "off"), hosts.ok ? "pc-ok" : "pc-bad");
    logLine("Certificate: " + (ca.ok ? (ca.detail || "trusted") : (ca.detail || "not trusted")), ca.ok ? "pc-ok" : "pc-bad");
    logLine("Local session (user.bin): " + (ub.ok ? "ok" : (ub.detail || "not valid")), ub.ok ? "pc-ok" : "pc-bad");
  }
  function logAgentSummary(a) {
    if (a.status === "ok") logLine("Everything is in place (" + (a.checks || 6) + " checks).", "pc-ok");
    else if (a.status === "fixed") logLine("The agent fixed it: " + a.summary + (a.case_no ? " (case #" + a.case_no + ")" : ""), "pc-ok");
    else if (a.status === "manual") logLine("Needs a manual fix: " + a.summary, "pc-bad");
    else logLine("Found something: " + (a.summary || "check the log"), "pc-bad");
  }

  function diagnose() {
    logLine("Asking the watcher for a fresh check\u2026");
    var t0 = Date.now() / 1000;
    return postAction("diagnose").then(function () {
      return waitFor(function (st) {
        var a = st.agent || {}, d = st.diagnose || {};
        return !!((a.ts && Number(a.ts) >= t0 - 1.5) || (d.ts && Number(d.ts) >= t0 - 1.5));
      }, 12000, 700);
    }).then(function (st) {
      if (!st) {
        logLine("The watcher did not answer. Showing the last heartbeat instead.", "pc-bad");
        return fetchStatus().then(function (s) { showHeartbeat(s); return s; }, function () { return null; });
      }
      var a = st.agent || {}, d = st.diagnose || {}, i, j;
      var freshDiag = !!(d.ts && Number(d.ts) >= t0 - 1.5);
      if (freshDiag && d.items && d.items.length) {
        for (i = 0; i < d.items.length; i++) {
          var it = d.items[i] || {};
          logLine((it.title || it.name || it.id || "check") + ": " + (it.detail || (it.ok ? "ok" : "needs attention")), it.ok ? "pc-ok" : "pc-bad");
        }
      } else {
        var checks = (a.state && Object.keys(a.state).length) ? a.state : (st.checks || {});
        var rows = [
          ["Potassium files", checks.files, "files missing"],
          ["File hashes", checks.hashes, "hashes changed"],
          ["Hosts block", checks.hosts, "hosts block missing or wrong"],
          ["Local certificate", checks.ca, ((st.ca || {}).hint || (st.ca || {}).detail || "certificate not trusted")],
          ["Local server", checks.server, "server not running"],
          ["Local session (user.bin)", (st.user_bin || {}).ok, "user.bin missing or invalid"]
        ];
        for (i = 0; i < rows.length; i++) logLine(rows[i][0] + ": " + (rows[i][1] ? "ok" : rows[i][2]), rows[i][1] ? "pc-ok" : "pc-bad");
        var cs = a.cases || [];
        for (i = 0; i < cs.length; i++) {
          if (cs[i].state === "ok" || cs[i].state === "fixed") continue;
          logLine((cs[i].title || cs[i].id) + ": " + (cs[i].detail || cs[i].state), cs[i].state === "warn" ? "pc-bad" : "");
          var sp = cs[i].steps || [];
          for (j = 0; j < sp.length; j++) logLine((j + 1) + ". " + sp[j]);
        }
      }
      logAgentSummary(a);
      return st;
    });
  }

  function agentRun() {
    logLine("Asking the Crack Agent to check and fix everything\u2026");
    var t0 = Date.now() / 1000;
    return postAction("agent_run").then(function () {
      return waitFor(function (st) {
        var a = st.agent || {};
        return !!(a.ts && Number(a.ts) >= t0 - 1.5);
      }, 22000, 1000);
    }).then(function (st) {
      if (!st) { logLine("The agent is busy or the watcher is not running.", "pc-bad"); return; }
      var a = st.agent || {}, cs = a.cases || [], h = a.history || [], lr = a.learned || {}, i, j;
      for (i = 0; i < cs.length; i++) {
        if (cs[i].state === "ok" || cs[i].state === "fixed") continue;
        logLine((cs[i].title || cs[i].id) + ": " + (cs[i].detail || cs[i].state), cs[i].state === "warn" ? "pc-bad" : "");
        var sp = cs[i].steps || [];
        for (j = 0; j < sp.length; j++) logLine((j + 1) + ". " + sp[j]);
      }
      if (a.status === "ok") logLine("All good (" + (a.checks || 6) + " checks).", "pc-ok");
      else if (a.status === "fixed") logLine("Fixed: " + a.summary + (a.case_no ? " (case #" + a.case_no + ")" : ""), "pc-ok");
      else if (a.status === "manual") logLine("Needs a manual fix: " + a.summary, "pc-bad");
      else logLine("Found something: " + (a.summary || "check the log"), "pc-bad");
      for (i = Math.max(0, h.length - 4); i < h.length; i++) {
        logLine((h[i].ok ? "\u2713 " : "\u2717 ") + h[i].id + " \u2014 " + h[i].detail, h[i].ok ? "pc-ok" : "pc-bad");
      }
      var ks = Object.keys(lr), shown = 0;
      for (i = 0; i < ks.length && shown < 3; i++) {
        var it = lr[ks[i]] || {}, bf = it.best ? (it.fixes || {})[it.best] : null;
        if (!bf || !(bf.ok || bf.fail)) continue;
        logLine("Learned: " + ks[i] + " \u2192 " + it.best + " (" + (bf.ok || 0) + "/" + ((bf.ok || 0) + (bf.fail || 0)) + ")", "pc-ok");
        shown++;
      }
    });
  }

  function requestUpdate(ver) {
    logLine("Asking the auto-patch to update to v" + ver + "\u2026");
    return postAction("update").then(function () {
      logLine("Downloading v" + ver + "\u2026 the auto-patch restarts the panel when it finishes.");
      var deadline = Date.now() + 90000;
      function tick() {
        return fetchStatus().then(function (st) {
          renderStatus(st);
          var cur = String((st.update || {}).local || st.crack_version || S.version);
          if (cmp(cur, ver) >= 0) {
            logLine("Updated to v" + cur + ".", "pc-ok");
            return st;
          }
          if (Date.now() >= deadline) {
            logLine("The update is still running in the background. Check again in a minute.", "pc-bad");
            return st;
          }
          return sleep(2000).then(tick);
        }, function () { return null; });
      }
      return sleep(1500).then(tick);
    });
  }

  function checkUpdate() {
    logLine("Checking GitHub for a new crack version\u2026");
    var t0 = Date.now() / 1000;
    return postAction("check_update").then(function () {
      return waitFor(function (st) {
        var u = st.update || {};
        return !!(u.latest_ts && Number(u.latest_ts) >= t0 - 2);
      }, 15000, 1000);
    }).then(function (st) {
      var u = (st && st.update) || {};
      var ver = u.latest ? String(u.latest) : null;
      if (!ver) { logLine("Could not reach GitHub. Try again later.", "pc-bad"); return; }
      var cur = String(u.local || S.version);
      if (u.available || cmp(ver, cur) > 0) {
        logLine("New version v" + ver + " is out! You have v" + cur + ".", "pc-ok");
        outButton("Update now", "pc-primary", function () { run(function () { return requestUpdate(ver); }); });
        outButton("Open download page", "", function () {
          try { window.open((st && st.releases_url) || "https://github.com/ezurinho/potassium-crack/releases/latest", "_blank"); } catch (e) {}
        });
      } else {
        logLine("You are on the latest version (v" + cur + ").", "pc-ok");
      }
    });
  }

  function repair() {
    logLine("Asking the watcher to repair everything (files, hosts, certificate, user.bin, server, task)\u2026");
    var t0 = Date.now() / 1000;
    return postAction("repair").then(function () {
      return waitFor(function (st) {
        var a = st.agent || {}, d = st.diagnose || {};
        return !!((a.ts && Number(a.ts) >= t0 - 1.5) || (d.ts && Number(d.ts) >= t0 - 1.5));
      }, 25000, 1000);
    }).then(function (st) {
      if (!st) { logLine("The repair is still running in the background. Check again in a minute.", "pc-bad"); return; }
      var a = st.agent || {}, d = st.diagnose || {}, i;
      var freshDiag = !!(d.ts && Number(d.ts) >= t0 - 1.5);
      if (st.patched) { logLine("Repair done. Everything is in place.", "pc-ok"); return; }
      if (freshDiag && d.items && d.items.length) {
        var bad = 0;
        for (i = 0; i < d.items.length; i++) {
          if (d.items[i].ok) continue;
          bad++;
          logLine((d.items[i].title || d.items[i].name || "check") + ": " + (d.items[i].detail || "needs attention"), "pc-bad");
        }
        if (!bad) logLine("Repair done. Everything is in place.", "pc-ok");
        else logLine("Repair finished with " + bad + " problem" + (bad === 1 ? "" : "s") + " left.", "pc-bad");
        return;
      }
      if (a.status === "fixed") logLine("Fixed: " + a.summary, "pc-ok");
      else if (a.status === "ok") logLine("Everything is in place.", "pc-ok");
      else logLine("Repair finished: " + (a.summary || "some checks still need attention"), "pc-bad");
    });
  }

  function startWatcher() {
    logLine("Starting the Potassium watcher\u2026");
    var t0 = Date.now() / 1000;
    return postAction("start_watcher").then(function () {
      return waitFor(function (st) {
        var w = st.watcher || {};
        return !!(w.alive && Number(w.ts || 0) >= t0 - 2);
      }, 15000, 800);
    }).then(function (st) {
      if (st) {
        logLine("Watcher is running (v" + ((st.watcher || {}).version || "?") + ").", "pc-ok");
        return;
      }
      logLine("The watcher did not answer. Run PotassiumSetup as administrator, or start PotassiumAutoPatch.exe yourself.", "pc-bad");
    });
  }

  function togglePause() {
    var st = S.status || {};
    var pu = Number(st.pause_until || 0);
    return postAction("pause").then(function (res) {
      var v = Number(res.value || 0);
      if (v) logLine("Auto-repair paused for 1 hour.", "pc-ok");
      else if (pu) logLine("Pause off. Auto-repair is back on.", "pc-ok");
      else logLine("Pause off. Auto-repair is back on.", "pc-ok");
    });
  }

  function copyDiag() {
    return Promise.all([
      fetchStatus().catch(function () { return null; }),
      fetchLogs().catch(function () { return null; })
    ]).then(function (r) {
      var st = r[0] || {}, lg = r[1] || {};
      var w = st.watcher || {}, u = st.update || {}, srv = st.server || {}, ca = st.ca || {};
      var lines = [
        "Potassium Crack v" + S.version + " \u00b7 Potassium " + ((st.potassium || {}).app_version || "?"),
        "Auth: " + ((st.auth_verified || {}).ok ? "verified" : "not verified (attach blocked)"),
        "Server: " + (srv.running ? "running on port " + (srv.port || 443) : "stopped") +
          " \u00b7 hosts " + ((st.hosts || {}).ok ? "on" : "off") + " \u00b7 certificate " + (ca.ok ? "trusted" : "not trusted"),
        "Auto-patch: " + (w.alive ? "running" : "not running") + " \u00b7 v" + (w.version || "?") +
          " \u00b7 agent " + ((st.agent || {}).status || "?"),
        "Update: " + (u.ok === false ? "failed: " + (u.error || "?") : (u.latest ? "latest v" + u.latest : "not checked")) +
          " \u00b7 local v" + S.version + (u.available ? " \u00b7 update available" : ""),
        "Panel helper v" + ((st.bridge || {}).version || "?") + " \u00b7 cdp " + (((st.bridge || {}).cdp_connected) ? "connected" : "off"),
        "--- log ---"
      ];
      var logl = (lg.lines || []).slice(-8);
      for (var i = 0; i < logl.length; i++) lines.push(logl[i]);
      if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error("no clipboard");
      return navigator.clipboard.writeText(lines.join("\n")).then(function () {
        logLine("Diagnostics copied to the clipboard.", "pc-ok");
      });
    });
  }

  function showChangelog() {
    logLine("Loading the changelog from GitHub\u2026");
    return fetchChangelog().then(function (j) {
      var body = String(j.body || "");
      if (!body) { logLine("Could not load the changelog from GitHub. You are on v" + S.version + ".", "pc-bad"); return; }
      clearLog();
      var lines = body.split(/\r?\n/);
      for (var i = 0; i < lines.length; i++) {
        var l = lines[i].trim();
        if (!l) continue;
        logLine(l.replace(/^[-*]\s*/, ""), l.indexOf("Potassium Crack") === 0 ? "pc-ok" : "");
      }
    });
  }

  function showLogs() {
    return fetchLogs().then(function (j) {
      var lines = (j.lines || []).slice(-14);
      if (!lines.length) { logLine("No log yet.", "pc-bad"); return; }
      clearLog();
      for (var i = 0; i < lines.length; i++) logLine(lines[i].length > 220 ? lines[i].slice(0, 220) + "\u2026" : lines[i]);
    });
  }

  function restoreOriginal() {
    logLine("Asking the watcher to restore the original Potassium files\u2026");
    return postAction("restore").then(function () {
      logLine("Done. The crack turns off, the hosts block and certificate are removed and the Potassium files are restored.", "pc-ok");
      return sleep(2500);
    }).then(function () { return refresh(); });
  }

  function uninstall() {
    logLine("Asking the watcher to uninstall the crack\u2026");
    return postAction("uninstall").then(function () {
      logLine("The crack turns off, the PotassiumAutoPatch task is removed and the debug port is closed. Your Potassium files stay in place.", "pc-ok");
      return sleep(2500);
    }).then(function () { return refresh(); });
  }

  function launchRoblox() {
    logLine("Opening Roblox…");
    return postAction("launch_roblox").then(function (res) {
      if (res && res.already) { logLine("Roblox is already open.", "pc-ok"); return; }
      if (res && res.started) { logLine("Roblox is opening. Wait for the home screen, then press Attach in Potassium.", "pc-ok"); return; }
      logLine("Could not open Roblox: " + ((res && res.error) || "unknown error"), "pc-bad");
    }, function (e) {
      logLine("Could not open Roblox: " + (e && e.message ? e.message : e), "pc-bad");
    });
  }

  function setPreset(id) {
    logLine("Applying Roblox preset: " + id + "\u2026");
    return applyFflags(id).then(function (res) {
      if (id === "default") logLine("Roblox settings restored.", "pc-ok");
      else logLine("Preset " + id + " on (" + (res.count || 0) + "/" + (res.total || 0) + " folders).", "pc-ok");
      return refresh();
    }, function (e) {
      logLine("Could not apply the preset: " + (e && e.message ? e.message : e), "pc-bad");
      return refresh();
    });
  }

  function setCrackPreset(id) {
    var p = CRACK_PRESETS[id];
    if (!p) return Promise.resolve();
    logLine("Applying crack preset: " + p.label + "\u2026");
    return postSetting("crack.auto_update", p.auto_update).then(function () {
      return postSetting("crack.auto_repair", p.auto_repair);
    }).then(function () {
      logLine("Crack preset " + p.label + " on.", "pc-ok");
      return refresh();
    }, function (e) {
      logLine("Could not apply the crack preset: " + (e && e.message ? e.message : e), "pc-bad");
      return refresh();
    });
  }

  function setSetting(key, value) {
    return postSetting(key, value).then(function () { return refresh(); }, function (e) {
      logLine("Could not save the setting: " + (e && e.message ? e.message : e), "pc-bad");
      return refresh();
    });
  }

  function arm(btn, fn) {
    btn.addEventListener("click", function () {
      if (btn.getAttribute("data-pc-armed") === "1") {
        btn.removeAttribute("data-pc-armed");
        btn.textContent = btn.getAttribute("data-pc-label") || "Uninstall";
        run(fn);
        return;
      }
      btn.setAttribute("data-pc-armed", "1");
      btn.setAttribute("data-pc-label", btn.textContent);
      btn.textContent = "Click again to confirm";
      setTimeout(function () {
        if (btn.getAttribute("data-pc-armed") === "1") {
          btn.removeAttribute("data-pc-armed");
          btn.textContent = btn.getAttribute("data-pc-label") || "Uninstall";
        }
      }, 4000);
    });
  }

  function bind(root) {
    function q(n) { return root.querySelector('[data-pc="' + n + '"]'); }
    function on(n, fn) {
      var b = q(n);
      if (b) b.addEventListener("click", function (e) { e.preventDefault(); fn(b); });
    }
    on("close", close);
    on("b-diag", function () { run(diagnose); });
    on("b-launch", function () { run(launchRoblox); });
    on("b-repair", function () { run(repair); });
    on("b-agent", function () { run(agentRun); });
    on("b-update", function () { run(checkUpdate); });
    on("b-watch", function () { run(startWatcher); });
    on("b-pause", function () { run(togglePause); });
    on("b-changelog", function () { run(showChangelog); });
    var ffIds = { "ff-fps": "fps", "ff-ping": "ping", "ff-low": "low", "ff-d3d11": "d3d11", "ff-max": "max", "ff-default": "default" };
    Object.keys(ffIds).forEach(function (id) {
      on(id, function () { run(function () { return setPreset(ffIds[id]); }); });
    });
    Object.keys(CRACK_PRESETS).forEach(function (id) {
      on("cp-" + id, function () { run(function () { return setCrackPreset(id); }); });
    });
    on("b-logs", function () { run(showLogs); });
    on("b-copydiag", function () { run(copyDiag); });
    var rb = q("b-restore");
    if (rb) arm(rb, restoreOriginal);
    var ub = q("b-uninstall");
    if (ub) arm(ub, uninstall);
    var au = q("auto");
    if (au) au.addEventListener("change", function () { setSetting("crack.auto_update", au.checked); });
    var ar = q("t-autorepair");
    if (ar) ar.addEventListener("change", function () { setSetting("crack.auto_repair", ar.checked); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && S.open) close();
    });
  }

  function ensureUI() {
    if (document.getElementById("pc-fab")) return;
    if (!document.getElementById("pc-style")) {
      var st = document.createElement("style");
      st.id = "pc-style";
      st.textContent = CSS;
      (document.head || document.documentElement).appendChild(st);
    }
    var fab = document.createElement("button");
    fab.id = "pc-fab";
    fab.type = "button";
    fab.setAttribute("data-pc", "fab");
    fab.setAttribute("aria-controls", "pc-panel");
    fab.setAttribute("aria-expanded", "false");
    fab.title = "Potassium Crack";
    var dot = document.createElement("span");
    dot.className = "pc-dot";
    dot.setAttribute("aria-hidden", "true");
    var txt = document.createElement("span");
    txt.className = "pc-txt";
    txt.textContent = "Crack";
    fab.appendChild(dot);
    fab.appendChild(txt);
    fab.addEventListener("click", function () { if (S.open) close(); else open(); });
    document.body.appendChild(fab);

    var p = document.createElement("section");
    p.id = "pc-panel";
    p.setAttribute("data-pc", "panel");
    p.setAttribute("role", "dialog");
    p.setAttribute("aria-label", "Potassium Crack");
    p.hidden = true;
    p.innerHTML = panelHTML();
    document.body.appendChild(p);
    bind(p);
  }

  function boot() {
    if (window.__pcPanel) return;
    ensureUI();
    window.__pcPanel = {
      version: VERSION,
      api: API,
      open: open,
      close: close,
      refresh: refresh,
      action: function (name) { return postAction(name); },
      status: function () { return S.status; }
    };
    delete window.__pcPanelLoading;
    refresh();
    setInterval(function () {
      if (S.open) return;
      fetchStatus().then(function (st) { setDown(false); renderStatus(st); }, function () { setDown(true); });
    }, 15000);
  }

  if (document.body) boot();
  else document.addEventListener("DOMContentLoaded", boot, { once: true });
})();
