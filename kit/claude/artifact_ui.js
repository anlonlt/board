/* artifact_ui.js — the board page's buttons that called the local server directly (not through api()), redone with
   the Artifact's own means, plus a pluggable MCP Link Reader that opens authenticated external links (SharePoint,
   Gmail, Google Drive, Notion, Linear, ...) in an OS-style movable/resizable/snappable reader window using the
   viewer's own MCP connectors. Inserted after the page's script by build_artifact_page.py. */
(function () {
  "use strict";
  var BOARD_URL = window.__KIT_BOARD_URL__ || "";

  function copy(text) {
    if (navigator.clipboard && navigator.clipboard.writeText)
      return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return false; });
    return Promise.resolve(false);
  }
  function note(msg) { var n = document.getElementById("c-note"); if (n) n.textContent = msg; }
  function openPostId() { try { return sessionStorage.getItem("board-open") || ""; } catch (e) { return ""; } }

  /* "Link for AI" (#ai-share): one self-contained text that works whatever the receiving AI is.
     The report-back instructions come FIRST so an agent (e.g. Claude in Chrome) knows before starting
     that its result must be posted back to the board, where, and in what shape. */
  function selfContained(pid) {
    var c = window.claude, head = (window.__KIT_AI_BRIEF__ || function () { return BOARD_URL; })(pid);
    if (!pid || !c || !c.use) return Promise.resolve(head);
    return c.use("db").then(function (db) {
      if (!db) return head;
      if (window.__KIT_WRAP_DB__) db = window.__KIT_WRAP_DB__(db);
      return Promise.all([
        db.doc("posts/" + pid).get(),
        db.collection("comments").where("post_id", "==", pid).get()
      ]).then(function (r) {
        var p = r[0].exists ? r[0].data() : {};
        var cs = (r[1].docs || []).map(function (d) { return d.data(); }).filter(function (x) { return !x.like && !x.removed; })
          .sort(function (a, b) { return String(a.created_at).localeCompare(String(b.created_at)); }).slice(-20);
        return [
          "# For the AI reading this: a task from the board \"" + (p.title || pid) + "\" (post " + pid + ")",
          "",
          "**When you finish, or as soon as you are blocked, you MUST post your result on the board** (not only in this chat). Your answer is not seen until it is there.",
          "- **Claude in Chrome (the owner's browser):** open " + BOARD_URL + " , search `" + pid + "` (Ctrl+K / Cmd+K, or the search box), open the post, write your result in its comment box starting with `[chrome]`, press Send. Never send real emails, notices or shares, nor change real data, unless the post says the owner approved it.",
          "- **Claude Code** (has the `ArtifactData` tool): steps at the end.",
          "- **A chat with no board access:** end your reply with the result block below; the owner pastes it under the post.",
          "",
          "**Result block** (in the board's language):",
          "```",
          "[<your kind: chrome / code / chat>] Result for " + pid,
          "Done: <what you did, in short steps>",
          "Checked: <what you verified, with numbers or names>",
          "Not done / blocked: <what and why; what the owner must do or approve>",
          "```",
          "",
          "---",
          "",
          "## The task: " + (p.title || pid),
          "", String(p.body || "").trim(), "",
          cs.length ? "## Comments so far (latest " + cs.length + ")\n" + cs.map(function (x) {
            return "- **" + (x.from === "owner" || x.from === "viewer" ? "Owner" : (x.from || "?")) + "** (" + String(x.created_at || "").slice(0, 16).replace("T", " ") + "): " + String(x.text || "").replace(/\n/g, "\n  ");
          }).join("\n") : "",
          "", "---", "",
          head
        ].join("\n");
      });
    }).catch(function () { return head; });
  }

  /* After "Link for AI": a floating card with a fresh-gesture Copy button, desktop app shortcuts
     (Electron does not open claude.ai links from an Artifact), and a prefilled claude.ai/new?q= link in browsers. */
  var Q_MAX = 6000;
  var FR = /^fr/i.test(String(window.__KIT_TALK__ || ""));
  var T = FR ? {
    copied: "Texte copié. Donne-le à une IA :", give: "Donne-le à une IA :", copy: "Copier le texte", copiedBtn: "Copié",
    open: "Ouvrir un nouveau chat Claude avec ce texte", app: "Dans l'app Claude : nouveau chat (Cmd+N sur Mac, Ctrl+N sur Windows), puis colle (Cmd+V / Ctrl+V).",
    other: "Claude dans Chrome ou Cowork : colle (Cmd+V / Ctrl+V) dans sa boîte.", long: "Texte long : le lien n'en met que le début ; colle pour avoir tout.",
    manual: "La copie automatique est bloquée ici : le texte est sélectionné, fais Cmd+C / Ctrl+C.", close: "Fermer"
  } : {
    copied: "Copied. Give it to an AI:", give: "Give it to an AI:", copy: "Copy the text", copiedBtn: "Copied",
    open: "Open a new Claude chat with it", app: "In the Claude app: new chat (Cmd+N on Mac, Ctrl+N on Windows), then paste (Cmd+V / Ctrl+V).",
    other: "Claude in Chrome or Cowork: paste (Cmd+V / Ctrl+V) in its box.", long: "Long text: the link only carries its start; paste for all of it.",
    manual: "Automatic copy is blocked here: the text is selected, press Cmd+C / Ctrl+C.", close: "Close"
  };
  var IN_APP = /Electron|Claude\//i.test(navigator.userAgent || "");
  function openChatToast(brief, copied) {
    var old = document.getElementById("kit-ai-toast"); if (old) old.remove();
    var short = brief.length > Q_MAX ? brief.slice(0, Q_MAX) + "\n\n[...]" : brief;
    var t = document.createElement("div"); t.id = "kit-ai-toast"; t.setAttribute("role", "status");
    t.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:70;max-width:min(440px,calc(100vw - 32px));background:var(--surface,#fff);color:var(--ink,#111);border:1px solid var(--line,#ccc);border-radius:14px;box-shadow:0 12px 36px rgba(0,0,0,.3);padding:12px 14px;display:flex;flex-direction:column;gap:8px;overscroll-behavior:contain;";
    var m = document.createElement("div"); m.textContent = copied ? T.copied : T.give;
    var cb = document.createElement("button"); cb.type = "button"; cb.className = "btn ember"; cb.textContent = copied ? T.copiedBtn : T.copy;
    cb.onclick = function () {
      copy(brief).then(function (ok) {
        if (ok) { cb.textContent = T.copiedBtn; return; }
        window.prompt(T.manual, brief);
      });
    };
    t.appendChild(m); t.appendChild(cb);
    var how = document.createElement("div"); how.className = "note"; how.textContent = T.app; t.appendChild(how);
    if (!IN_APP) {
      var a = document.createElement("a"); a.className = "btn"; a.target = "_blank"; a.rel = "noopener";
      a.href = "https://claude.ai/new?q=" + encodeURIComponent(short); a.textContent = T.open; t.appendChild(a);
      if (brief.length > Q_MAX) { var lg = document.createElement("div"); lg.className = "note"; lg.textContent = T.long; t.appendChild(lg); }
    }
    var n = document.createElement("div"); n.className = "note"; n.textContent = T.other; t.appendChild(n);
    var x = document.createElement("button"); x.type = "button"; x.className = "btn small"; x.textContent = T.close;
    x.onclick = function () { t.remove(); }; t.appendChild(x);
    document.body.appendChild(t);
    setTimeout(function () { if (t.parentNode) t.remove(); }, 90000);
  }

  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest && ev.target.closest("#ai-share");
    if (!btn) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    var pid = openPostId();
    selfContained(pid).then(function (brief) { return copy(brief).then(function (ok) { return [ok, brief]; }); }).then(function (r) {
      var ok = r[0], brief = r[1];
      openChatToast(brief, ok);
      if (ok) { note("Copied: the link to this post and how an AI answers it (it needs a Claude account the board is shared with)."); return; }
      var c = window.claude;
      (c && c.use ? c.use("downloads") : Promise.resolve(null)).then(function (dl) {
        if (dl) return dl.save({ filename: "ai-brief-" + (pid || "board") + ".md", data: brief })
          .then(function () { note("Saved ai-brief-" + (pid || "board") + ".md"); }, function () {});
        window.prompt(T.manual, brief);
      });
    });
  }, true);

  /* A1b: the drop box. A file the owner drops on a post (from the phone too) goes to the Artifact's assets and is
     named on the post: drops: [{id, name, type, size, at}]; `kit.py artifact read` lists them for the session. The
     page's upload refuses some types (`unsupported_type`, text/html among them), so a text file of such a type goes
     up as text/plain (same bytes, its real name and type kept on the post) and any other in a stored zip. */
  var DROP_MAX = 20 * 1024 * 1024;
  var DROP_OK = /^(image\/(png|jpeg|gif|webp|svg\+xml)|video\/(mp4|webm)|application\/(zip|pdf|json|javascript)|font\/(woff2?|ttf|otf)|text\/(csv|markdown|plain|css|javascript))$/;
  var DROP_TEXT = /\.(html?|xml|log|ya?ml|toml|ini|cfg|conf|py|kt|java|c|h|cpp|rs|go|rb|sh|ts|tsx|jsx|sql|txt|md|csv|json)$/i;
  var CRC_T = null;
  function crc32(u8) {
    if (!CRC_T) { CRC_T = []; for (var n = 0; n < 256; n++) { var c = n; for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; CRC_T[n] = c >>> 0; } }
    var x = 0xFFFFFFFF; for (var i = 0; i < u8.length; i++) x = CRC_T[(x ^ u8[i]) & 255] ^ (x >>> 8);
    return (x ^ 0xFFFFFFFF) >>> 0;
  }
  function storedZip(name, u8) {                 /* one file, method 0 (stored): no library, no compression */
    var nm = new TextEncoder().encode(name), crc = crc32(u8), n = u8.length;
    function hdr(sig, len) { var b = new DataView(new ArrayBuffer(len)); b.setUint32(0, sig, true); return b; }
    var lh = hdr(0x04034b50, 30); lh.setUint16(4, 20, true); lh.setUint16(8, 0, true); lh.setUint32(14, crc, true);
    lh.setUint32(18, n, true); lh.setUint32(22, n, true); lh.setUint16(26, nm.length, true); lh.setUint16(6, 0x0800, true);
    var ch = hdr(0x02014b50, 46); ch.setUint16(4, 20, true); ch.setUint16(6, 20, true); ch.setUint16(8, 0x0800, true);
    ch.setUint32(16, crc, true); ch.setUint32(20, n, true); ch.setUint32(24, n, true); ch.setUint16(28, nm.length, true);
    var cdOff = 30 + nm.length + n, cdLen = 46 + nm.length;
    var eo = hdr(0x06054b50, 22); eo.setUint16(8, 1, true); eo.setUint16(10, 1, true); eo.setUint32(12, cdLen, true); eo.setUint32(16, cdOff, true);
    return new Blob([lh.buffer, nm, u8, ch.buffer, nm, eo.buffer], { type: "application/zip" });
  }
  function dropBlob(file) {                      /* {blob, how}: what goes up for this file */
    var type = file.type || "";
    if (DROP_OK.test(type)) return Promise.resolve({ blob: file, how: "as is" });
    if (/^text\//.test(type) || DROP_TEXT.test(file.name)) return Promise.resolve({ blob: new Blob([file], { type: "text/plain" }), how: "as text/plain" });
    return file.arrayBuffer().then(function (ab) { return { blob: storedZip(file.name, new Uint8Array(ab)), how: "in a zip" }; });
  }
  function dropOn(pid, file) {
    var c = window.claude;
    if (file.size > DROP_MAX) return Promise.reject({ code: "too_large", message: file.name + " is over 20 MiB" });
    return Promise.all([c.use("assets"), c.use("db")]).then(function (r) {
      var as = r[0], raw = r[1];
      if (!as || !raw) throw { code: "not_granted", message: "Uploads are not available in this view." };
      var db = window.__KIT_WRAP_DB__ ? window.__KIT_WRAP_DB__(raw) : raw;
      return dropBlob(file).then(function (b) {
        return as.upload(b.blob).then(function (up) {
          var ref = db.doc("posts/" + pid);
          return ref.get().then(function (snap) {
            var d = (snap && snap.exists && snap.data()) || {};
            var drops = (Array.isArray(d.drops) ? d.drops : []).concat([{ id: up.id, name: file.name, type: file.type || "", size: file.size,
                                                                         sent: b.how, at: new Date().toISOString() }]);
            return ref.update({ drops: drops }).then(function () { return { up: up, how: b.how }; });
          });
        });
      });
    });
  }
  window.__KIT_DROP__ = { blob: dropBlob, zip: storedZip, crc32: crc32, on: dropOn };
  var dropAllowed = null;                        /* use("assets") non-null: this viewer may upload (Editors and up) */
  (window.claude && window.claude.use ? window.claude.use("assets") : Promise.resolve(null)).then(function (a) {
    dropAllowed = !!a; addDropButton();
  }, function () { dropAllowed = false; });
  function addDropButton() {
    var share = document.getElementById("ai-share");
    if (!dropAllowed || !share || document.getElementById("kit-drop")) return;
    var b = document.createElement("button");
    b.type = "button"; b.id = "kit-drop"; b.className = share.className;
    b.title = "Drop a file on this post"; b.setAttribute("aria-label", b.title);
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>';
    var inp = document.createElement("input"); inp.type = "file"; inp.multiple = true; inp.hidden = true;
    b.onclick = function () { inp.value = ""; inp.click(); };
    inp.onchange = function () {
      var pid = openPostId(), files = [].slice.call(inp.files || []);
      if (!pid || !files.length) return;
      (function next(i) {
        if (i >= files.length) return;
        note("Sending " + files[i].name + "...");
        dropOn(pid, files[i]).then(function (r) {
          note("Dropped " + files[i].name + (r.how === "as is" ? "" : " (sent " + r.how + ")") + ": the session sees it at its next board read.");
          next(i + 1);
        }, function (e) { note("Not sent: " + ((e && e.message) || (e && e.code) || "error") + "."); });
      })(0);
    };
    share.parentNode.insertBefore(b, share);
    share.parentNode.insertBefore(inp, share);
  }
  addDropButton();
  new MutationObserver(addDropButton).observe(document.documentElement, { childList: true, subtree: true });

  /* Pictures named by repository path (imgUrl -> /_api/repo-asset?path=...): an <img> request never reaches api(),
     so the src is rewritten to the asset the sync uploaded (kit_docs/_index.assets: {path: "/_blob/<id>"}). */
  var assetMap = null;
  if (window.__KIT_REPOS__) window.__KIT_REPOS__.onChange(function () { assetMap = null; });   /* each board has its pictures */
  function loadAssets() {
    if (assetMap) return Promise.resolve(assetMap);
    var c = window.claude;
    /* CL10 (his 02:22 "All the pictures don't show up here"): a post of an attached board shown under "All boards" or
       the primary board names pictures mapped in ITS index (repos/<id>/kit_docs/_index): every board's map is read,
       the shown board's last so its own pictures win. */
    return (c && c.use ? c.use("db") : Promise.resolve(null)).then(function (raw) {
      if (!raw) return {};
      var R = window.__KIT_REPOS__, act = R ? R.active() : "";
      var keys = [""].concat(R ? R.list().map(function (r) { return r.id; }) : []);
      keys.sort(function (a, b) { return (a === act) - (b === act); });
      return Promise.all(keys.map(function (k) {
        return raw.doc((k ? "repos/" + k + "/" : "") + "kit_docs/_index").get()
          .then(function (s) { return (s.exists && s.data().assets) || {}; }, function () { return {}; });
      })).then(function (maps) {
        assetMap = {};
        maps.forEach(function (m) { Object.keys(m).forEach(function (k) { assetMap[k] = m[k]; }); });
        return assetMap;
      });
    }).catch(function () { return {}; });
  }
  /* Every repo file the page names resolves to /_api/repo-asset?path=... (shim.js resolveAssetUrl), which only the local
     server serves. Here each one is rewritten to its uploaded asset (CL10: not only pictures, every file the viewers
     open: video, PDF, Office files, text) on the element that loads it, and fetch() of it (the PDF reader) is redirected. */
  var SRC_ATTRS = { IMG: "src", VIDEO: "src", AUDIO: "src", SOURCE: "src", IFRAME: "src", EMBED: "src", OBJECT: "data", A: "href" };
  function repoPath(u) {
    if (String(u || "").indexOf("/_api/repo-asset") !== 0) return "";
    var m = /[?&]path=([^&]+)/.exec(u); return m ? decodeURIComponent(m[1]) : "";
  }
  function fixEl(el) {
    var at = SRC_ATTRS[el.tagName]; if (!at) return;
    var path = repoPath(el.getAttribute(at) || ""); if (!path) return;
    loadAssets().then(function (map) {
      if (map[path]) el.setAttribute(at, map[path]);
      else if (el.tagName === "IMG") el.alt = el.alt || path + " (not mirrored)";
    });
  }
  if (window.fetch && !window.fetch.__kitAssets) {
    var origFetch = window.fetch;
    window.fetch = function (input, init) {
      var u = typeof input === "string" ? input : (input && input.url) || "";
      var path = repoPath(u.replace(/^https?:\/\/[^/]+/, ""));
      if (!path) return origFetch.apply(this, arguments);
      var self = this;
      return loadAssets().then(function (map) { return origFetch.call(self, map[path] || input, init); });
    };
    window.fetch.__kitAssets = true;
  }
  var SEL = Object.keys(SRC_ATTRS).map(function (t) { return t.toLowerCase(); }).join(",");
  new MutationObserver(function (ms) {
    ms.forEach(function (m) {
      if (m.type === "attributes") fixEl(m.target);
      (m.addedNodes || []).forEach(function (n) {
        if (n.nodeType !== 1) return;
        fixEl(n); if (n.querySelectorAll) [].forEach.call(n.querySelectorAll(SEL), fixEl);
      });
    });
  }).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ["src", "href", "data"] });

  /* =========================================================================
     Pluggable MCP Link Reader (provider-agnostic)
     Authenticated web apps (SharePoint, Gmail, Google Drive, Notion, Linear)
     block iframe embedding via frame-ancestors. Instead, matching links are
     disarmed (href -> data-mcp-href so claude.ai's frame never double-opens
     a browser tab) and opened in an OS-style movable/resizable/snappable
     reader window backed by the VIEWER's own MCP connector.
     Enabled adapters come from window.__KIT_MCP_READERS__ (set by Step 0 +
     install.py / build_artifact_page.py); if unset, all built-in adapters
     are active.
     ========================================================================= */
  var SVG_EXT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';
  var SVG_CLOSE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>';
  var SVG_PREV = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>';
  var SVG_NEXT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>';

  var CACHE_OPT = { cache: { staleTime: 60000, gcTime: 600000 } };

  /* Parse concatenated JSON objects (used by M365 search tools that emit objects back-to-back) */
  function jsonObjects(text) {
    var out = [], depth = 0, start = -1, inStr = false, esc = false;
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (inStr) { if (esc) esc = false; else if (ch === "\\") esc = true; else if (ch === '"') inStr = false; continue; }
      if (ch === '"') inStr = true;
      else if (ch === "{") { if (depth++ === 0) start = i; }
      else if (ch === "}" && --depth === 0 && start >= 0) { try { out.push(JSON.parse(text.slice(start, i + 1))); } catch (e) {} start = -1; }
    }
    return out;
  }
  function resultText(r) {
    if (!r) return "";
    if (typeof r.payload === "string") return r.payload;
    var t = (r.content || []).filter(function (b) { return b && b.type === "text"; }).map(function (b) { return b.text; }).join("\n");
    return t || (r.payload ? JSON.stringify(r.payload, null, 2) : "");
  }
  function norm(s) { return decodeURIComponent(String(s || "")).replace(/^https:\/\/[^/]+\//i, "").replace(/\/+$/, "").toLowerCase(); }

  function mcpErrorText(code, serverName, retryable) {
    var s = serverName || "this connector";
    var map = {
      server_not_connected: "Add the " + s + " connector in claude.ai Settings -> Connectors.",
      needs_reauth: "Reconnect " + s + " in claude.ai Settings -> Connectors.",
      selection_required: "Choose which " + s + " connector this board uses (claude.ai asked once).",
      not_in_manifest: s + " is not declared in this board's publish capabilities.",
      approval_required: "Reading needs your approval: click the link again and allow it.",
      blocked_by_policy: "Your organization blocks " + s + " here.",
      not_granted: "Connectors are not available in this view.",
      capability_disabled: "Connectors are not available in this view."
    };
    return map[code] || ("Could not read via " + s + " (" + (code || "error") + ")" + (retryable ? "; try again in a moment." : "."));
  }

  /* A1c: a reader never hard-codes its connector's tool name. Each adapter lists the forms it knows ({tool, arg});
     listTools(server) says which this viewer's connector carries, and describeTool() names the id argument when
     the connector publishes a schema. With no listTools (an older shell) the first form is tried. */
  var TOOLS_SEEN = new WeakMap();                 /* per mcp namespace (frozen: never written on), then per server */
  function toolNames(mcp, server) {
    if (!TOOLS_SEEN.has(mcp)) TOOLS_SEEN.set(mcp, {});
    var seen = TOOLS_SEEN.get(mcp);
    if (!seen[server]) {
      seen[server] = (mcp.listTools ? mcp.listTools(server) : Promise.reject({ code: "bad_request" })).then(function (r) {
        var names = {};
        ((r && r.servers) || []).forEach(function (sv) { (sv.tools || []).forEach(function (t) { names[t.name] = true; }); });
        return names;
      }, function () { return null; });
    }
    return seen[server];
  }
  function pickForm(mcp, server, forms) {
    return toolNames(mcp, server).then(function (names) {
      var got = names ? forms.filter(function (f) { return names[f.tool]; }) : forms.slice(0, 1);
      if (!got.length) { var e = new Error("no reader tool"); e.code = "not_in_manifest"; throw e; }
      var f = got[0];
      if (!mcp.describeTool) return f;
      return mcp.describeTool(server, f.tool).then(function (d) {
        var req = (d && d.inputSchema && d.inputSchema.required) || [];
        return req.length === 1 && !f.list ? { tool: f.tool, arg: req[0], list: f.list } : f;
      }, function () { return f; });
    });
  }
  function callForm(mcp, server, forms, id) {
    return pickForm(mcp, server, forms).then(function (f) {
      var input = {}; input[f.arg] = f.list ? [id] : id;
      return mcp.callTool(server, f.tool, input, CACHE_OPT);
    });
  }

  /* Built-in connector adapters */
  var FILE_RE = /\.(docx?|xlsx?|pptx?|pdf|txt|csv|md|json|xml|html?|rtf|odt|ods)$/i;
  var ADAPTERS = [
    {
      id: "sharepoint",
      label: "SharePoint",
      server: "Microsoft 365",
      tools: ["sharepoint_search", "read_resource"],
      match: function (href) {
        var m = /^https:\/\/[a-z0-9-]+(?:-my)?\.sharepoint\.com\/([^?#]+)/i.exec(href);
        if (!m) return null;
        var path = decodeURIComponent(m[1]).replace(/\/+$/, "");
        if (/\/(Lists|_layouts|SitePages)\//i.test("/" + path) || !FILE_RE.test(path)) return null;
        var name = path.split("/").pop();
        return { href: href, path: path, name: name, title: name };
      },
      read: function (mcp, item, page) {
        var n = page || 1;
        var q = item.name.replace(/\.[^.]+$/, "");
        var findHit = item._hit
          ? Promise.resolve(item._hit)
          : mcp.callTool(this.server, "sharepoint_search", { query: q, limit: 25 }, CACHE_OPT).then(function (r) {
              var hits = jsonObjects(resultText(r)).filter(function (x) { return x.uri && x.webUrl; });
              var want = norm(item.path);
              var hit = hits.filter(function (x) { return norm(x.webUrl) === want; })[0] || hits.filter(function (x) { return x.name === item.name; })[0];
              if (!hit) return { _notFound: "This file was not found by your Microsoft 365 search (" + hits.length + " other results)." };
              item._hit = hit;
              return hit;
            });
        var srv = this.server;
        return findHit.then(function (hit) {
          if (hit._notFound) return { text: hit._notFound };
          return mcp.callTool(srv, "read_resource", n > 1 ? { uri: hit.uri, startPage: n, endPage: n } : { uri: hit.uri, endPage: 1 }, CACHE_OPT).then(function (rr) {
            var t = resultText(rr);
            var more = /re-call with startPage=(\d+)|startPage=(\d+) to continue/.exec(t);
            var meta = (hit.lastModifiedDateTime ? "Modified " + String(hit.lastModifiedDateTime).slice(0, 16).replace("T", " ") + " · " : "") + "read with your account" + (rr && rr.cache ? " (cached " + new Date(rr.cache.storedAt).toLocaleTimeString() + ")" : "");
            return {
              title: hit.name || item.title,
              text: t || "(empty)",
              prevPage: n > 1 ? n - 1 : 0,
              nextPage: more ? Number(more[1] || more[2]) : 0,
              meta: meta
            };
          });
        });
      }
    },
    {
      id: "gmail",
      label: "Gmail",
      server: "Gmail",
      tools: ["get_thread", "get_message"],
      forms: [{ tool: "get_thread", arg: "threadId" }, { tool: "gmail_read_thread", arg: "thread_id" }],
      messageForms: [{ tool: "get_message", arg: "messageId" }, { tool: "gmail_get_message", arg: "message_id" }],
      match: function (href) {
        var m = /^https:\/\/mail\.google\.com\/mail\/u\/\d+\/[^#]*#[^/]+\/([A-Za-z0-9_-]{8,})/i.exec(href);
        if (!m) return null;
        return { href: href, id: m[1], title: "Gmail thread " + m[1].slice(0, 10) };
      },
      read: function (mcp, item) {
        var srv = this.server, ad = this;
        return callForm(mcp, srv, ad.forms, item.id).catch(function () {
          return callForm(mcp, srv, ad.messageForms, item.id);
        }).then(function (rr) {
          var t = resultText(rr);
          var objs = jsonObjects(t);
          var subj = (objs[0] && (objs[0].subject || (objs[0].messages && objs[0].messages[0] && objs[0].messages[0].subject))) || "";
          return {
            title: subj || item.title,
            text: t || "(empty)",
            meta: "read with your Gmail account" + (rr && rr.cache ? " (cached " + new Date(rr.cache.storedAt).toLocaleTimeString() + ")" : "")
          };
        });
      }
    },
    {
      id: "gdrive",
      label: "Google Drive",
      server: "Google Drive",
      tools: ["read_file_content"],
      forms: [{ tool: "read_file_content", arg: "fileId" }, { tool: "google_drive_fetch", arg: "document_ids", list: true }],
      match: function (href) {
        var m = /^https:\/\/(?:docs|drive)\.google\.com\/(?:document|spreadsheets|presentation|file)\/d\/([A-Za-z0-9_-]{10,})/i.exec(href);
        if (!m) return null;
        return { href: href, id: m[1], title: "Google Drive " + m[1].slice(0, 10) };
      },
      read: function (mcp, item) {
        return callForm(mcp, this.server, this.forms, item.id).then(function (rr) {
          var t = resultText(rr);
          var objs = jsonObjects(t);
          var nm = (objs[0] && (objs[0].title || objs[0].name)) || "";
          return {
            title: nm || item.title,
            text: t || "(empty)",
            meta: "read with your Google Drive account" + (rr && rr.cache ? " (cached " + new Date(rr.cache.storedAt).toLocaleTimeString() + ")" : "")
          };
        });
      }
    },
    {
      id: "outlook",
      label: "Outlook",
      server: "Microsoft 365",
      tools: ["outlook_email_search", "read_resource"],
      match: function (href) {
        var m = /^https:\/\/outlook\.(?:office|office365|live)\.com\/mail\/.*\/id\/([^/?#]+)/i.exec(href);
        if (!m) return null;
        return { href: href, id: decodeURIComponent(m[1]), title: "Outlook message" };
      },
      read: function (mcp, item) {
        return mcp.callTool(this.server, "read_resource", { uri: item.href }, CACHE_OPT).then(function (rr) {
          return {
            title: item.title,
            text: resultText(rr) || "(empty)",
            meta: "read with your Microsoft 365 account"
          };
        });
      }
    },
    {
      id: "notion",
      label: "Notion",
      server: "Notion",
      tools: ["notion-fetch"],
      match: function (href) {
        var m = /^https:\/\/(?:www\.)?notion\.(?:so|site)\/([^?#]+)/i.exec(href);
        if (!m) return null;
        var slug = decodeURIComponent(m[1].split("/").pop() || "Notion page").replace(/-[0-9a-f]{32}$/i, "").replace(/-/g, " ");
        return { href: href, id: href, title: slug || "Notion page" };
      },
      read: function (mcp, item) {
        return mcp.callTool(this.server, "notion-fetch", { id: item.id }, CACHE_OPT).then(function (rr) {
          return { title: item.title, text: resultText(rr) || "(empty)", meta: "read with your Notion account" };
        });
      }
    },
    {
      id: "linear",
      label: "Linear",
      server: "Linear",
      tools: ["get_issue"],
      match: function (href) {
        var m = /^https:\/\/linear\.app\/[^/]+\/issue\/([A-Z0-9]+-\d+)/i.exec(href);
        if (!m) return null;
        return { href: href, id: m[1].toUpperCase(), title: m[1].toUpperCase() };
      },
      read: function (mcp, item) {
        return mcp.callTool(this.server, "get_issue", { id: item.id }, CACHE_OPT).then(function (rr) {
          return { title: item.title, text: resultText(rr) || "(empty)", meta: "read with your Linear account" };
        });
      }
    }
  ];

  function activeAdapters() {
    var cfg = window.__KIT_MCP_READERS__;
    if (Array.isArray(cfg)) {
      if (!cfg.length) return [];
      var set = {};
      cfg.forEach(function (x) { set[String(x).toLowerCase()] = true; });
      return ADAPTERS.filter(function (ad) { return !!set[ad.id]; });
    }
    return ADAPTERS;
  }

  function matchLink(href) {
    if (!href) return null;
    var list = activeAdapters();
    for (var i = 0; i < list.length; i++) {
      var hit = list[i].match(href);
      if (hit) return { adapter: list[i], item: hit };
    }
    return null;
  }

  function openReaderWin(adapter, item) {
    var old = document.getElementById("kit-mcp-win"); if (old) old.remove();
    var w = document.createElement("section");
    w.id = "kit-mcp-win";
    w.className = "kit-tl-win";
    w.setAttribute("role", "dialog");
    w.setAttribute("aria-label", item.title || adapter.label);
    if (!window._kitMakeWindow) {
      w.style.cssText = "position:fixed;inset:max(16px,4vh) max(16px,6vw);z-index:60;display:flex;flex-direction:column;background:var(--surface,#fff);color:var(--ink,#111);border:1px solid var(--line,#ccc);border-radius:14px;box-shadow:0 18px 50px rgba(0,0,0,.35);overflow:hidden;";
    }
    var h = document.createElement("div"); h.className = "kit-tl-hdr";
    if (!window._kitMakeWindow) h.style.cssText = "display:flex;gap:8px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line,#ccc);background:var(--sunk,#f3f3f3);";
    var b = document.createElement("b"); b.textContent = item.title || adapter.label;
    b.style.cssText = "flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
    var sub = document.createElement("span"); sub.className = "tlsub"; sub.textContent = adapter.label;

    /* The ONE real external link left for this resource (so claude.ai's frame opens it only on explicit click) */
    var open = document.createElement("a");
    open.href = item.href; open.target = "_blank"; open.rel = "noopener";
    open.className = "btn small kit-icon-btn";
    open.title = "Open in " + adapter.label;
    open.setAttribute("aria-label", open.title);
    open.innerHTML = SVG_EXT;

    var close = document.createElement("button");
    close.type = "button"; close.className = "btn small kit-icon-btn";
    close.title = "Close"; close.setAttribute("aria-label", "Close");
    close.innerHTML = SVG_CLOSE;
    close.addEventListener("click", function () { w.remove(); });

    h.appendChild(b); h.appendChild(sub); h.appendChild(open); h.appendChild(close);
    var body = document.createElement("div"); body.className = "kit-tl-body";
    body.style.cssText = "flex:1;overflow:auto;overscroll-behavior:contain;padding:14px 18px;";
    var pre = document.createElement("pre");
    pre.style.cssText = "white-space:pre-wrap;word-break:break-word;font:14px/1.6 var(--text,system-ui);margin:0;max-width:72ch;";
    pre.textContent = "Reading through your " + adapter.server + " connector...";
    var foot = document.createElement("div");
    foot.style.cssText = "display:flex;gap:8px;align-items:center;padding:8px 14px;border-top:1px solid var(--line,#ccc);background:var(--sunk,#f3f3f3);";
    body.appendChild(pre); w.appendChild(h); w.appendChild(body); w.appendChild(foot);
    document.body.appendChild(w);
    if (window._kitMakeWindow) {
      window._kitMakeWindow(w, h, { minW: 360, minH: 260, winKey: "mcp_reader" });
      if (window._kitPlaceWindow) window._kitPlaceWindow(w, 720, 600, "mcp_reader", "mcp_reader", 360, 260);
    }
    document.addEventListener("keydown", function esc(e) { if (e.key === "Escape") { w.remove(); document.removeEventListener("keydown", esc); } });
    return { win: w, titleEl: b, pre: pre, foot: foot };
  }

  function showMatched(adapter, item) {
    var ui = openReaderWin(adapter, item);
    var c = window.claude;
    (c && c.use ? c.use("mcp") : Promise.resolve(null)).then(function (mcp) {
      if (!mcp) { ui.pre.textContent = "Connectors are not available in this view. Use the external link icon to open in " + adapter.label + "."; return; }
      function loadPage(n) {
        ui.pre.textContent = "Reading " + (item.title || adapter.label) + (n > 1 ? ", page " + n : "") + "...";
        return adapter.read(mcp, item, n).then(function (res) {
          if (res.title) ui.titleEl.textContent = res.title;
          ui.pre.textContent = res.text || "(empty)";
          ui.foot.textContent = "";
          if (res.prevPage) {
            var pv = document.createElement("button"); pv.type = "button"; pv.className = "btn small";
            pv.style.cssText = "display:inline-flex;align-items:center;gap:4px;";
            pv.innerHTML = SVG_PREV + "<span>Page " + res.prevPage + "</span>";
            pv.onclick = function () { loadPage(res.prevPage); };
            ui.foot.appendChild(pv);
          }
          if (res.nextPage) {
            var nx = document.createElement("button"); nx.type = "button"; nx.className = "btn small";
            nx.style.cssText = "display:inline-flex;align-items:center;gap:4px;";
            nx.innerHTML = "<span>Page " + res.nextPage + "</span>" + SVG_NEXT;
            nx.onclick = function () { loadPage(res.nextPage); };
            ui.foot.appendChild(nx);
          }
          if (res.meta) {
            var when = document.createElement("span"); when.className = "note";
            when.textContent = res.meta;
            ui.foot.appendChild(when);
          }
        });
      }
      return loadPage(1);
    }).catch(function (e) {
      var code = e && e.code;
      ui.pre.textContent = mcpErrorText(code, adapter.server, e && e.retryable) + " You can still open it in " + adapter.label + ".";
    });
  }

  /* Disarm matching links: claude.ai's frame opens a link's href on its own before/beside page handlers.
     Moving href -> data-mcp-href ensures only the reader window opens; the header external-link icon is the
     one real <a> href left. */
  function disarm(a) {
    if (a.hasAttribute("data-mcp-href") || a.closest("#kit-mcp-win")) return;
    var href = a.getAttribute("href") || "";
    var hit = matchLink(href);
    if (!hit) return;
    a.setAttribute("data-mcp-href", href);
    a.setAttribute("data-mcp-adapter", hit.adapter.id);
    if (hit.adapter.id === "sharepoint") a.setAttribute("data-sp-href", href);
    a.removeAttribute("href"); a.removeAttribute("target");
    a.setAttribute("role", "link"); a.tabIndex = 0;
    a.style.cursor = "pointer"; a.style.textDecoration = "underline"; a.style.color = "var(--ember, #b8561c)";
    a.title = "Open in reader window (" + hit.adapter.server + " connector)";
  }
  function disarmIn(n) { if (n.tagName === "A") disarm(n); else if (n.querySelectorAll) [].forEach.call(n.querySelectorAll("a[href]"), disarm); }
  new MutationObserver(function (ms) {
    ms.forEach(function (m) {
      if (m.type === "attributes" && m.target.tagName === "A") disarm(m.target);
      (m.addedNodes || []).forEach(function (n) { if (n.nodeType === 1) disarmIn(n); });
    });
  }).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ["href"] });
  disarmIn(document.documentElement);

  function openFrom(ev) {
    var a = ev.target && ev.target.closest && ev.target.closest("a[data-mcp-href]");
    if (!a) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    var hit = matchLink(a.getAttribute("data-mcp-href") || "");
    if (hit) showMatched(hit.adapter, hit.item);
  }
  window.addEventListener("click", openFrom, true);
  window.addEventListener("keydown", function (ev) { if (ev.key === "Enter") openFrom(ev); }, true);

  /* A1d: start the orchestrator from the page. When no orchestrator has written for 30 minutes (posts/_orchestrator's
     updated_at; the kit's own "stalled" bar) and none was started in the last 10, the header's button fires its
     scheduled task (Claude Code Remote fire_trigger, allowed to a page): a fresh session, 16.5 s from the tap and about
     $0.31 measured, on the owner's account. The trigger: window.__KIT_ORCH_TRIGGER__ (build --orch-trigger), else the
     one list_triggers names with "orchestrator". The fire carries no text: its text would arrive as a second turn. */
  var REMOTE = "Claude Code Remote", ALIVE_MS = 30 * 60000, AGAIN_MS = 10 * 60000;
  function orchState(db) {
    return db.doc("posts/_orchestrator").get().then(function (snap) {
      var d = (snap && snap.exists && snap.data()) || {}, now = Date.now();
      var seen = Date.parse(d.updated_at || "") || 0, asked = Date.parse(d.start_requested_at || "") || 0;
      return { running: now - seen < ALIVE_MS, starting: now - asked < AGAIN_MS, seen: d.updated_at || "", asked: d.start_requested_at || "" };
    });
  }
  function triggerOf(objs) {
    var want = window.__KIT_ORCH_TRIGGER__, list = [];
    (function walk(x) {
      if (Array.isArray(x)) return x.forEach(walk);
      if (!x || typeof x !== "object") return;
      if ((x.id || x.trigger_id) && (x.name || x.title || x.description)) list.push(x);
      Object.keys(x).forEach(function (k) { if (typeof x[k] === "object") walk(x[k]); });
    })(objs);
    var idOf = function (t) { return String(t.id || t.trigger_id); };
    if (want) return list.filter(function (t) { return idOf(t) === want; }).map(idOf)[0] || want;
    var proj = String(window.__KIT_PROJECT__ || "").toLowerCase();
    var orch = list.filter(function (t) { return /orchestrator/i.test(String(t.name || t.title || t.description)); });
    var mine = orch.filter(function (t) { return proj && String(t.name || t.title || t.description).toLowerCase().indexOf(proj) >= 0; });
    return (mine[0] || (orch.length === 1 ? orch[0] : null)) ? idOf(mine[0] || orch[0]) : "";
  }
  function startOrchestrator() {
    var c = window.claude;
    return Promise.all([c.use("mcp"), c.use("db")]).then(function (r) {
      var mcp = r[0], raw = r[1];
      if (!mcp || !raw) throw { message: "Starting a session is not available in this view." };
      var db = window.__KIT_WRAP_DB__ ? window.__KIT_WRAP_DB__(raw) : raw;
      return orchState(db).then(function (st) {
        if (st.running) return "An orchestrator is running (last write " + st.seen.slice(11, 16) + " UTC): write to it under Ask the orchestrator.";
        if (st.starting) return "An orchestrator was started at " + st.asked.slice(11, 16) + " UTC: it answers in about 20 s.";
        return mcp.callTool(REMOTE, "list_triggers", {}).then(function (lr) {
          var t = resultText(lr), id = triggerOf(lr && lr.payload ? [lr.payload] : []) || triggerOf(jsonObjects(t));
          if (!id) throw { message: "No scheduled task named for the orchestrator (install.py --orch-trigger <id>)." };
          var arg = mcp.describeTool ? mcp.describeTool(REMOTE, "fire_trigger").then(function (d) {
            var req = (d && d.inputSchema && d.inputSchema.required) || []; return req[0] || "trigger_id";
          }, function () { return "trigger_id"; }) : Promise.resolve("trigger_id");
          return arg.then(function (k) {
            var input = {}; input[k] = id;
            return mcp.callTool(REMOTE, "fire_trigger", input);
          }).then(function () {
            return db.doc("posts/_orchestrator").update({ start_requested_at: new Date().toISOString() }).then(function () {
              return "Orchestrator starting: about 20 s, on your Claude account (about $0.30 a start).";
            });
          });
        });
      });
    });
  }
  window.__KIT_ORCH_START__ = { state: orchState, trigger: triggerOf, start: startOrchestrator };
  function addStartButton() {
    var hdr = document.querySelector("header.top");
    if (!hdr || document.getElementById("kit-orch-start")) return;
    var b = document.createElement("button");
    b.type = "button"; b.id = "kit-orch-start"; b.className = "btn small kit-icon-btn";
    b.title = "Start the orchestrator (when none runs)"; b.setAttribute("aria-label", b.title);
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
    b.onclick = function () {
      b.disabled = true;
      startOrchestrator().then(function (msg) { note(msg); if (window.toast) window.toast(msg); },
        function (e) { var m = "Not started: " + mcpErrorText(e && e.code, REMOTE, e && e.retryable).replace(/\.$/, "") + ((e && !e.code && e.message) ? " (" + e.message + ")" : "") + "."; note(m); if (window.toast) window.toast(m); })
        .then(function () { b.disabled = false; });
    };
    hdr.appendChild(b);
  }
  var startAllowed = null;
  (window.claude && window.claude.use ? window.claude.use("mcp") : Promise.resolve(null)).then(function (m) {
    startAllowed = !!m; if (startAllowed) addStartButton();
  }, function () { startAllowed = false; });
  new MutationObserver(function () { if (startAllowed) addStartButton(); }).observe(document.documentElement, { childList: true, subtree: true });

  /* Public hooks for tests & custom adapters */
  window.__KIT_MCP_READER__ = {
    adapters: ADAPTERS,
    matchLink: matchLink,
    register: function (ad) { if (ad && ad.id) ADAPTERS.push(ad); },
    pickForm: pickForm
  };
  window.__KIT_SP__ = {
    spFile: function (a) { return ADAPTERS[0].match(a.getAttribute("data-mcp-href") || a.getAttribute("data-sp-href") || a.getAttribute("href") || ""); },
    jsonObjects: jsonObjects,
    norm: norm
  };
})();
