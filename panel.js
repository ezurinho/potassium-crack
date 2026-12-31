/*__POTASSIUM_CRACK_PANEL__*/
/* Potassium Crack panel: floating button + panel inside the Potassium window.
   Injected by panel_bridge.py (WebView2 CDP). Plain JS, no framework. */
(function () {
  if (window.__pcPanel || window.__pcPanelLoading) return;
  window.__pcPanelLoading = true;

  var VERSION = "0.1.0";
  var API = window.__PC_API__ || "http://127.0.0.1:18445";
  var POLL_MS = 2000;
  var S = { status: null, down: false, busy: false, open: false, timer: null };

  var CSS = [
    "#pc-fab{position:fixed;right:14px;bottom:44px;z-index:2147482000;display:inline-flex;align-items:center;gap:7px;height:30px;padding:0 12px 0 10px;border-radius:999px;border:1px solid var(--border,#2a2f3a);background:var(--bg-elevated,#1c1f26);color:var(--text-muted,#9aa3b2);font:600 11.5px var(--font-sans,'Segoe UI',system-ui,sans-serif);letter-spacing:.01em;cursor:pointer;box-shadow:0 6px 18px rgba(0,0,0,.28);transition:color .15s,border-color .15s,transform .15s,background .15s}",
    "#pc-fab:hover{color:var(--text,#f3f4f6);border-color:var(--border-strong,#3a4150);background:var(--bg-hover,#1e222b);transform:translateY(-1px)}",
    "#pc-fab:focus-visible,#pc-panel button:focus-visible{outline:2px solid var(--accent,#8b5cf6);outline-offset:2px}",
    "#pc-fab .pc-dot{width:7px;height:7px;border-radius:50%;background:linear-gradient(135deg,var(--accent,#8b5cf6),#4f46e5);box-shadow:0 0 0 3px rgba(139,92,246,.16)}",
    "#pc-panel{position:fixed;right:14px;bottom:84px;z-index:2147482001;width:408px;max-width:calc(100vw - 28px);max-height:calc(100vh - 104px);display:flex;flex-direction:column;border-radius:16px;border:1px solid var(--border,#2a2f3a);background:var(--bg-panel,#14161c);color:var(--text,#f3f4f6);overflow:hidden;font:400 13px/1.4 var(--font-sans,'Segoe UI',system-ui,sans-serif);box-shadow:0 24px 60px rgba(0,0,0,.5);animation:pc-in .16s ease-out}",
    "#pc-panel[hidden]{display:none}",
    "@keyframes pc-in{from{opacity:0;transform:translateY(8px) scale(.985)}to{opacity:1;transform:none}}",
    "@media (prefers-reduced-motion:reduce){#pc-panel{animation:none}#pc-fab{transition:none}}",
    ".pc-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px 12px;border-bottom:1px solid var(--border,#2a2f3a)}",
    ".pc-brand{display:flex;align-items:center;gap:10px;min-width:0}",
    ".pc-badge{display:grid;place-items:center;width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--accent,#8b5cf6),#4f46e5);color:var(--on-accent,#fff);font:700 14px var(--font-sans,'Segoe UI',system-ui,sans-serif);flex-shrink:0}",
    ".pc-title{font-size:15px;font-weight:600;line-height:1.15}",
    ".pc-sub{font-size:11px;color:var(--text-muted,#9aa3b2);margin-top:2px}",
    ".pc-x{display:grid;place-items:center;width:26px;height:26px;border-radius:7px;border:0;background:transparent;color:var(--text-muted,#9aa3b2);cursor:pointer;font-size:13px}",
    ".pc-x:hover{background:var(--bg-hover,#1e222b);color:var(--text,#f3f4f6)}",
    ".pc-body{padding:12px 16px 16px;overflow:auto;display:flex;flex-direction:column;gap:10px}",
    ".pc-down{padding:7px 10px;border-radius:8px;border:1px solid rgba(245,158,11,.35);background:rgba(245,158,11,.08);color:var(--warn,#f59e0b);font-size:12px}",
    ".pc-down[hidden]{display:none}",
    ".pc-warn{padding:7px 10px;border-radius:8px;border:1px solid rgba(245,158,11,.35);background:rgba(245,158,11,.08);color:var(--warn,#f59e0b);font-size:12px}",
    ".pc-warn[hidden]{display:none}",
    ".pc-sec{font-size:10.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--text-muted,#9aa3b2);margin-top:2px}",
    ".pc-grid{display:grid;grid-template-columns:88px 1fr;gap:6px 12px;font-size:12px}",
    ".pc-k{color:var(--text-muted,#9aa3b2)}",
    ".pc-v{color:var(--text,#f3f4f6);word-break:break-word}",
    ".pc-ok{color:var(--ok,#22c55e)}",
    ".pc-bad{color:var(--warn,#f59e0b)}",
    ".pc-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}",
    ".pc-b{height:30px;padding:0 12px;border-radius:8px;border:1px solid var(--border,#2a2f3a);background:var(--bg-elevated,#1c1f26);color:var(--text,#f3f4f6);font:500 12px var(--font-sans,'Segoe UI',system-ui,sans-serif);cursor:pointer;transition:border-color .15s,filter .15s}",
    ".pc-b:hover:not(:disabled){border-color:var(--border-strong,#3a4150)}",
    ".pc-b:disabled{opacity:.5;cursor:default}",
    ".pc-primary{background:var(--accent,#8b5cf6);color:var(--on-accent,#fff);border-color:transparent}",
    ".pc-primary:hover:not(:disabled){filter:brightness(.94)}",
    ".pc-danger{color:var(--danger,#ef4444)}",
    ".pc-b[data-pc-armed=\"1\"]{border-color:var(--danger,#ef4444);color:var(--danger,#ef4444);background:rgba(239,68,68,.08)}",
    ".pc-out{display:flex;flex-direction:column;gap:4px;font-size:12px;line-height:1.45;max-height:190px;overflow:auto}",
    ".pc-out:empty{display:none}",
    ".pc-line{display:flex;gap:8px;align-items:flex-start;padding:5px 8px;border-radius:7px;background:var(--bg-app,#0f1115);border:1px solid var(--border,#2a2f3a)}",
    ".pc-line .pc-ic{flex-shrink:0;color:var(--text-muted,#9aa3b2)}",
    ".pc-line .pc-tx{color:var(--text,#f3f4f6);word-break:break-word;min-width:0}",
    ".pc-line.pc-ok .pc-ic{color:var(--ok,#22c55e)}",
    ".pc-line.pc-bad .pc-ic{color:var(--warn,#f59e0b)}"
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
  function headers(extra) {
    var h = extra || {};
    if (window.__PC_TOKEN__) h["X-Panel-Token"] = String(window.__PC_TOKEN__);
    return h;
  }

  function fetchStatus() {
    var opts = { method: "GET", headers: headers(), cache: "no-store" };
    var ctrl = null, timer = null;
    if (typeof AbortController === "function") {
      ctrl = new AbortController();
      opts.signal = ctrl.signal;
      timer = setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, 6000);
    }
    function done() { if (timer) { clearTimeout(timer); timer = null; } }
    return fetch(API + "/status", opts).then(function (r) {
      done();
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }, function (e) { done(); throw e; });
  }
  function postAction(name) {
    return fetch(API + "/action?name=" + encodeURIComponent(name), {
      method: "POST",
      headers: headers({ "Content-Type": "application/json" }),
      cache: "no-store",
      body: "{}"
    }).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok || !j || !j.ok) throw new Error((j && j.error) || ("HTTP " + r.status));
        return j;
      }, function () { throw new Error("HTTP " + r.status); });
    });
  }

  function panelHTML() {
    return '' +
      '<div class="pc-head">' +
        '<div class="pc-brand"><span class="pc-badge" aria-hidden="true">K</span>' +
        '<div><div class="pc-title">Potassium Crack</div>' +
        '<div class="pc-sub">v' + esc(VERSION) + ' \u00b7 made by Ezur746</div></div></div>' +
        '<button type="button" class="pc-x" data-pc="close" aria-label="Close panel" title="Close">\u2715</button>' +
      '</div>' +
      '<div class="pc-body">' +
        '<div class="pc-down" data-pc="down" role="alert" hidden>Crack helper is not running.</div>' +
        '<div class="pc-warn" data-pc="auth-warn" role="alert" hidden>Auth not verified: attach is blocked so Roblox never gets an Authentication Error. Run the hidden test first.</div>' +
        '<div class="pc-sec">Status</div>' +
        '<div class="pc-grid">' +
          '<div class="pc-k">Auth</div><div class="pc-v" data-pc="v-auth">\u2026</div>' +
          '<div class="pc-k">Auto-patch</div><div class="pc-v" data-pc="v-watch">\u2026</div>' +
          '<div class="pc-k">Server</div><div class="pc-v" data-pc="v-server">\u2026</div>' +
          '<div class="pc-k">Hosts</div><div class="pc-v" data-pc="v-hosts">\u2026</div>' +
          '<div class="pc-k">Certificate</div><div class="pc-v" data-pc="v-cert">\u2026</div>' +
          '<div class="pc-k">Agent</div><div class="pc-v" data-pc="v-agent">\u2026</div>' +
          '<div class="pc-k">Learned</div><div class="pc-v" data-pc="v-learned">\u2026</div>' +
        '</div>' +
        '<div class="pc-sec">Crack</div>' +
        '<div class="pc-row">' +
          '<button type="button" class="pc-b pc-primary" data-pc="b-diag">Diagnose</button>' +
          '<button type="button" class="pc-b" data-pc="b-agent">Run agent now</button>' +
          '<button type="button" class="pc-b" data-pc="b-update">Check for update</button>' +
          '<button type="button" class="pc-b" data-pc="b-repair">Repair</button>' +
          '<button type="button" class="pc-b" data-pc="b-watch">Start watcher</button>' +
          '<button type="button" class="pc-b pc-danger" data-pc="b-uninstall">Uninstall</button>' +
        '</div>' +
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
  function learnedText(lr) {
    var keys = lr ? Object.keys(lr) : [], parts = [], i;
    for (i = 0; i < keys.length && parts.length < 3; i++) {
      var it = lr[keys[i]] || {}, bf = it.best ? (it.fixes || {})[it.best] : null;
      if (!bf || !(bf.ok || bf.fail)) continue;
      parts.push(keys[i] + " \u2192 " + it.best + " (" + (bf.ok || 0) + "/" + ((bf.ok || 0) + (bf.fail || 0)) + ")");
    }
    return parts.length ? parts.join(" \u00b7 ") : "nothing yet";
  }

  function renderStatus(st) {
    S.status = st;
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
      if (w.alive) setText("v-watch", "running \u00b7 heartbeat " + fmtAgo(wAge) + " ago \u00b7 v" + (w.version || "?"), "pc-ok");
      else setText("v-watch", "not running \u00b7 last heartbeat " + fmtAgo(wAge) + " ago", "pc-bad");
    } else {
      setText("v-watch", "no heartbeat yet", "pc-bad");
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
      setText("v-server", "unknown", "");
      setText("v-hosts", "unknown", "");
      setText("v-cert", "unknown", "");
      setText("v-agent", "unknown", "");
      setText("v-learned", "nothing yet", "");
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

  function checkUpdate() {
    logLine("Asking the watcher to check for updates\u2026");
    var t0 = Date.now() / 1000;
    return postAction("check_update").then(function () {
      return waitFor(function (st) {
        var w = st.watcher || {};
        return !!(w.latest && Number(w.latest_ts || 0) >= t0 - 2);
      }, 15000, 1000);
    }).then(function (st) {
      var w = (st && st.watcher) || {};
      var ver = w.latest ? String(w.latest) : null;
      if (!ver) { logLine("Could not check for updates right now. Try again later.", "pc-bad"); return; }
      if (cmp(ver, VERSION) > 0) logLine("Version v" + ver + " is out. You have v" + VERSION + ".", "pc-ok");
      else logLine("You are on the latest version (v" + VERSION + ").", "pc-ok");
    });
  }

  function repair() {
    logLine("Asking the watcher for a full repair (files, hosts, certificate, user.bin, server, watcher)\u2026");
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

  function uninstall() {
    logLine("Asking the watcher to uninstall the crack\u2026");
    return postAction("uninstall").then(function () {
      logLine("The crack turns off, the PotassiumAutoPatch task is removed and the debug port is closed. Your Potassium files stay in place.", "pc-ok");
      return sleep(2500);
    }).then(function () { return refresh(); });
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
    on("b-agent", function () { run(agentRun); });
    on("b-update", function () { run(checkUpdate); });
    on("b-repair", function () { run(repair); });
    on("b-watch", function () { run(startWatcher); });
    var ub = q("b-uninstall");
    if (ub) arm(ub, uninstall);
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
    fab.appendChild(dot);
    fab.appendChild(document.createTextNode("Potassium Crack"));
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
  }

  if (document.body) boot();
  else document.addEventListener("DOMContentLoaded", boot, { once: true });
})();
