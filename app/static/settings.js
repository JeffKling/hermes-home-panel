"use strict";
// Settings book: PIN pad, contents page + section page, on-screen keyboard.
// Depends on app.js globals: cfg, $, toast. Every change saves at once; the panel reloads on close.

const Settings = (() => {
  let token = null, values = {}, about = {}, accounts = {}, cals = [], inks = [];
  let section = "appearance", dirty = false, idleTimer = null;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const SECTIONS = [
    ["appearance", "Appearance"], ["calendars", "Calendars"], ["shelf", "The Shelf"],
    ["screen", "Screen & Night"], ["location", "Place & Weather"], ["accounts", "Accounts"], ["updates", "Updates"], ["about", "About"],
  ];
  const SHELF = [
    ["modules.calendar", "Calendar", ""], ["modules.lists", "Lists", "arrives in phase 4"],
    ["modules.chores", "Chores", "arrives in phase 7"], ["modules.smart_home", "Home", "phase 8"],
    ["modules.homelab_status", "Lab", "phase 8"],
  ];

  // ---- API ------------------------------------------------------------------------
  async function api(path, opts = {}) {
    const r = await fetch(`/api/admin/${path}`, {
      method: opts.body ? "POST" : "GET",
      headers: { "Content-Type": "application/json", ...(token ? { "X-Admin-Token": token } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401 && token) { token = null; close(); toast("Settings locked"); throw new Error("locked"); }
    if (!r.ok) throw new Error(data.detail || `error ${r.status}`);
    return data;
  }

  async function save(patch, msg = "Saved") {
    try {
      const d = await api("settings", { body: { patch } });
      values = d.values; dirty = true; toast(msg);
      if ("ambient.theme" in patch) applyTheme(values["ambient.theme"]);   // show the new look right away
    } catch (e) { if (e.message !== "locked") toast(e.message); }
    render();
  }

  // ---- PIN pad ----------------------------------------------------------------------
  let pin = "";
  async function openPin() {
    let st = { pin_set: true, locked_for: 0 };
    try { st = await api("status"); } catch { /* offline */ }
    const v = $("pin-view");
    v.hidden = false;
    requestAnimationFrame(() => v.classList.add("open"));
    pin = "";
    $("pin-msg").textContent = !st.pin_set ? "No PIN yet: set one over SSH with  sudo panel-cal secret pin"
      : st.locked_for ? `Too many tries. Wait ${Math.ceil(st.locked_for / 60)} min.` : "Enter the PIN";
    drawPin();
    resetIdle(closePin, 60);
  }
  function drawPin() {
    $("pin-dots").innerHTML = Array.from({ length: Math.max(4, pin.length) }, (_, i) => `<i class="${i < pin.length ? "on" : ""}"></i>`).join("");
  }
  function closePin() {
    const v = $("pin-view");
    v.classList.remove("open");
    setTimeout(() => { v.hidden = true; }, 300);
  }
  async function pinKey(k) {
    resetIdle(closePin, 60);
    if (k === "back") pin = pin.slice(0, -1);
    else if (k === "ok") {
      if (pin.length < 4) return;
      try {
        token = (await api("unlock", { body: { pin } })).token;
        closePin(); openBook();
      } catch (e) {
        $("pin-msg").textContent = e.message; $("pin-dots").classList.add("shake");
        setTimeout(() => $("pin-dots").classList.remove("shake"), 500);
      }
      pin = "";
    } else if (pin.length < 12) pin += k;
    drawPin();
  }

  // ---- Book -------------------------------------------------------------------------
  async function openBook() {
    try {
      const d = await api("settings");
      values = d.values; about = d.about; accounts = d.accounts;
      const c = await api("calendars");
      cals = c.calendars; inks = c.inks;
    } catch (e) { toast(e.message); return; }
    dirty = false; section = "appearance";
    const v = $("set-view");
    v.hidden = false;
    requestAnimationFrame(() => v.classList.add("open"));
    render();
    resetIdle(close, 180);
  }

  function close() {
    OSK.close();
    clearTimeout(idleTimer);
    if (token) api("lock", { body: {} }).catch(() => {});
    token = null;
    const v = $("set-view");
    v.classList.remove("open");
    setTimeout(() => { v.hidden = true; if (dirty) location.reload(); }, 320);
  }

  function resetIdle(fn, secs) {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(fn, secs * 1000);
  }

  function render() {
    $("set-contents").innerHTML = `<h3 class="toc-title">Contents</h3><ol class="toc">` +
      SECTIONS.map(([k, name], i) => `<li class="${k === section ? "on" : ""}" data-sec="${k}">` +
        `<span>${name}</span><span class="dots"></span><span class="pg">${["i", "ii", "iii", "iv", "v", "vi", "vii", "viii"][i]}</span></li>`).join("") +
      `</ol>`;
    $("set-page").innerHTML = `<h2>${SECTIONS.find((s) => s[0] === section)[1]}</h2>` + PAGES[section]();
  }

  // ---- Controls ---------------------------------------------------------------------
  const row = (label, control, note = "") =>
    `<div class="set-row"><div class="set-label">${label}${note ? `<small>${note}</small>` : ""}</div><div class="set-ctl">${control}</div></div>`;
  const seg = (key, opts) => `<div class="seg">` + opts.map(([v, l]) =>
    `<button data-set="${key}" data-val='${JSON.stringify(v)}' class="${values[key] === v ? "on" : ""}">${l}</button>`).join("") + `</div>`;
  const toggle = (key, on = values[key]) => `<button class="tog ${on ? "on" : ""}" data-toggle="${key}">${on ? "Shown" : "Hidden"}</button>`;
  const stepper = (key, shown, dec, inc) =>
    `<div class="step"><button data-step="${key}" data-val='${JSON.stringify(dec)}'${dec === null ? " disabled" : ""}>&minus;</button>` +
    `<span>${shown}</span><button data-step="${key}" data-val='${JSON.stringify(inc)}'${inc === null ? " disabled" : ""}>+</button></div>`;
  const button = (act, label, cls = "") => `<button class="act ${cls}" data-act="${act}">${label}</button>`;

  const fmtHM = (hm) => {
    if (!hm) return "off";
    const [h, m] = hm.split(":").map(Number);
    return cfg.ambient.clock_24h ? hm : `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
  };
  const addMin = (hm, n) => {
    const [h, m] = (hm || "00:00").split(":").map(Number);
    const t = (h * 60 + m + n + 1440) % 1440;
    return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
  };
  const near = (list, v, dir) => {
    const i = list.indexOf(v) >= 0 ? list.indexOf(v) : list.findIndex((x) => x >= v);
    const j = i + dir;
    return j >= 0 && j < list.length ? list[j] : null;
  };

  // ---- Pages ------------------------------------------------------------------------
  const PHOTO_SECS = [10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600];
  const PAGES = {
    appearance: () => {
      const op = Math.round((values["ambient.photo_opacity"] ?? 0.32) * 100);
      const s = values["ambient.photo_interval_seconds"];
      return row("Look", seg("ambient.theme", [["parchment", "Old library"], ["", "Plain dark"]])) +
        row("Clock", seg("ambient.clock_24h", [[false, "12-hour"], [true, "24-hour"]])) +
        row("Next photo every", stepper("ambient.photo_interval_seconds", s < 60 ? `${s} sec` : `${s / 60} min`,
          near(PHOTO_SECS, s, -1), near(PHOTO_SECS, s, 1))) +
        row("Photo strength", stepper("ambient.photo_opacity", `${op}%`,
          op > 0 ? Math.max(0, op - 10) / 100 : null, op < 100 ? Math.min(100, op + 10) / 100 : null),
          "how strongly photos show through the page");
    },

    calendars: () => {
      const d = values["calendars.agenda_days"];
      return row("Agenda shows", stepper("calendars.agenda_days", `${d} day${d > 1 ? "s" : ""}`, d > 1 ? d - 1 : null, d < 7 ? d + 1 : null)) +
        `<div class="cal-list">` + cals.map((c, i) =>
          `<div class="cal-row${c.show ? "" : " off"}" style="--ink:${esc(c.ink)}">` +
          `<button class="swatch" data-cal-ink="${i}" title="Colour"></button>` +
          `<button class="cal-label" data-cal-label="${i}">${esc(c.label)}<small>${c.provider === "icloud" ? "iCloud" : "Google"}${c.label !== c.name ? " &middot; " + esc(c.name) : ""}</small></button>` +
          `<button class="tog ${c.show ? "on" : ""}" data-cal-show="${i}">${c.show ? "Shown" : "Hidden"}</button></div>`).join("") +
        `</div>` + `<div class="set-actions">${button("find-cals", "Look for new calendars")}</div>` +
        `<p class="hint">Tap a name to rename it, the diamond to change its ink.</p>`;
    },

    shelf: () => SHELF.map(([k, name, note]) => row(name, toggle(k), note)).join("") +
      `<p class="hint">Settings always stays on the shelf.</p>`,

    screen: () => {
      const on = !!values["screen.blank_start"];
      const w = values["screen.wake_minutes"];
      return row("Dark overnight", `<button class="tog ${on ? "on" : ""}" data-act="blank-toggle">${on ? "On" : "Off"}</button>`) +
        (on ? row("Screen off at", stepper("screen.blank_start", fmtHM(values["screen.blank_start"]),
                addMin(values["screen.blank_start"], -15), addMin(values["screen.blank_start"], 15))) +
              row("Back on at", stepper("screen.blank_end", fmtHM(values["screen.blank_end"]),
                addMin(values["screen.blank_end"], -15), addMin(values["screen.blank_end"], 15))) +
              row("A touch wakes it for", stepper("screen.wake_minutes", `${w} min`, w > 1 ? w - 1 : null, w < 30 ? w + 1 : null)) : "");
    },

    location: () =>
      row("Place", `<span class="val">${esc(values["location.name"])}</span>`) +
      row("Temperature", seg("location.temperature_unit", [["fahrenheit", "&deg;F"], ["celsius", "&deg;C"]])) +
      `<div class="search"><button class="field" data-act="place-type">${esc(placeQuery) || "Type a town to move the panel&hellip;"}</button>` +
      `${button("place-search", "Search")}</div>` +
      `<div class="results">${placeResults.map((p, i) => `<button data-place="${i}">${esc(p.label)}</button>`).join("")}</div>`,

    accounts: () => {
      const ic = accounts.icloud || {}, g = accounts.google || {};
      return row("iCloud", `<span class="val">${ic.connected ? esc(ic.user) : "not connected"}</span>`) +
        `<div class="form">` +
        `<button class="field" data-act="ic-user">${esc(icUser) || "Apple ID email"}</button>` +
        `<button class="field" data-act="ic-pass">${icPass ? "&bull;".repeat(icPass.length) : "App-specific password"}</button>` +
        `${button("ic-signin", ic.connected ? "Sign in again" : "Sign in")}</div>` +
        `<p class="hint">Make the password at account.apple.com &rarr; Sign-In and Security &rarr; App-Specific Passwords.</p>` +
        row("Google", `<span class="val">${g.connected ? esc(g.user) : "not connected"}</span>`) +
        `<p class="hint">To sign Google in again: over SSH, <code>sudo panel-cal auth google</code>.</p>`;
    },

    updates: () =>
        row("Automatic updates", `<button class="tog ${values["updates.auto"] ? "on" : ""}" data-toggle="updates.auto">${values["updates.auto"] ? "On" : "Off"}</button>`,
          "pulls new versions from GitHub; rolls back if one fails") +
        (values["updates.auto"]
          ? row("Check", seg("updates.every", [["15m", "Every 15 min"], ["1h", "Hourly"], ["daily", "Daily"]])) +
            (values["updates.every"] === "daily"
              ? row("Daily at", stepper("updates.at", fmtHM(values["updates.at"]), addMin(values["updates.at"], -15), addMin(values["updates.at"], 15)))
              : "")
          : "") +
        row("Last check", `<span class="val">${esc(updateLine(about.update || {}))}</span>`) +
        `<div class="set-actions">${button("update-now", "Check for updates now")}</div>`,

    about: () => {
      const sync = about.photo_sync ? new Date(about.photo_sync * 1000).toLocaleString(cfg.panel.locale || "en-US", { timeZone: cfg.panel.timezone, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "never";
      return row("Panel", `<span class="val">${esc(about.hostname)} &middot; ${esc(about.ip)}</span>`) +
        row("Version", `<span class="val">${esc(about.version)}</span>`) +
        row("Running for", `<span class="val">${about.uptime_hours} hours</span>`) +
        row("Free space", `<span class="val">${about.disk_free_gb} GB</span>`) +
        row("Photos", `<span class="val">${about.photos} from Nextcloud &middot; last sync ${esc(sync)}</span>`);

    },
  };

  function updateLine(u) {
    if (u.pending) return "checking…";
    if (!u.checked) return "not yet";
    const when = new Date(u.checked * 1000).toLocaleString(cfg.panel.locale || "en-US", { timeZone: cfg.panel.timezone, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    const what = { current: "up to date", updated: "updated", "rolled-back": "rolled back", error: "problem" }[u.result] || u.result;
    return `${when}: ${what}${u.message && u.result !== "current" ? " (" + u.message + ")" : ""}`;
  }

  // ---- Place search / iCloud form state -------------------------------------------------
  let placeQuery = "", placeResults = [], icUser = "", icPass = "";

  // ---- Clicks ---------------------------------------------------------------------------
  async function onClick(e) {
    resetIdle(close, 180);
    const b = e.target.closest("button, li[data-sec]");
    if (!b) return;
    const d = b.dataset;
    if (d.sec) { section = d.sec; OSK.close(); render(); return; }
    if (d.set) return save({ [d.set]: JSON.parse(d.val) });
    if (d.step) return save({ [d.step]: JSON.parse(d.val) });
    if (d.toggle) return save({ [d.toggle]: !values[d.toggle] });
    if (d.calShow !== undefined) { cals[+d.calShow].show = !cals[+d.calShow].show; return saveCals(); }
    if (d.calInk !== undefined) {
      const c = cals[+d.calInk];
      c.ink = inks[(inks.indexOf(c.ink) + 1) % inks.length];
      return saveCals();
    }
    if (d.calLabel !== undefined) {
      const c = cals[+d.calLabel];
      return OSK.open(c.label, { max: 30, title: `Name for ${c.name}` }, (txt) => { c.label = txt.trim() || c.name; saveCals(); });
    }
    if (d.place !== undefined) {
      const p = placeResults[+d.place];
      placeResults = []; placeQuery = "";
      const patch = { "location.name": p.name, "location.latitude": p.latitude, "location.longitude": p.longitude };
      if (p.timezone) patch["panel.timezone"] = p.timezone;
      return save(patch, `Moved to ${p.name}`);
    }
    switch (d.act) {
      case "blank-toggle":
        return save(values["screen.blank_start"] ? { "screen.blank_start": "", "screen.blank_end": "" }
          : { "screen.blank_start": "00:00", "screen.blank_end": "06:00" });
      case "find-cals":
        try {
          const c = await api("calendars?refresh=1");
          const added = c.calendars.length - cals.length;
          cals = c.calendars;
          toast(Object.keys(c.errors).length ? `Could not reach ${Object.keys(c.errors).join(", ")}` : added ? `${added} new, hidden until you show them` : "No new calendars");
          if (added) await saveCals(true);
        } catch (err) { toast(err.message); }
        return render();
      case "place-type":
        return OSK.open(placeQuery, { max: 60, title: "Town or city" }, (t) => { placeQuery = t; doPlaceSearch(); });
      case "place-search": return doPlaceSearch();
      case "ic-user":
        return OSK.open(icUser, { max: 100, title: "Apple ID email" }, (t) => { icUser = t.trim(); render(); });
      case "ic-pass":
        return OSK.open(icPass, { max: 40, title: "App-specific password", mask: true }, (t) => { icPass = t.replace(/\s/g, ""); render(); });
      case "ic-signin":
        try {
          toast("Checking with iCloud…");
          const r = await api("icloud", { body: { user: icUser, password: icPass } });
          icPass = ""; accounts.icloud = { connected: true, user: icUser }; dirty = true;
          toast(`iCloud connected: ${r.calendars} calendars`);
        } catch (err) { toast(err.message); }
        return render();
      case "reload": dirty = true; return close();
      case "update-now":
        try {
          await api("update-now", { body: {} });
          about.update = { ...(about.update || {}), pending: true };
          toast("Checking GitHub… the panel reloads if there is an update");
          setTimeout(async () => { try { about = (await api("settings")).about; render(); } catch { /* closed */ } }, 20000);
        } catch (err) { toast(err.message); }
        return render();
    }
  }

  async function doPlaceSearch() {
    if (placeQuery.trim().length < 2) { render(); return; }
    try { placeResults = (await api(`geocode?q=${encodeURIComponent(placeQuery.trim())}`)).results; if (!placeResults.length) toast("No places found"); }
    catch (e) { toast(e.message); }
    render();
  }

  async function saveCals(quiet = false) {
    try {
      await api("calendars", { body: { calendars: cals } });
      dirty = true; if (!quiet) toast("Saved");
    } catch (e) { toast(e.message); }
    render();
  }

  function init() {
    $("set-view").addEventListener("click", (e) => {
      if (e.target.id === "set-view") return close();
      if (e.target.closest("#set-close")) return close();
      onClick(e);
    });
    $("pin-view").addEventListener("click", (e) => {
      if (e.target.id === "pin-view" || e.target.closest("#pin-cancel")) return closePin();
      const k = e.target.closest("[data-pin]");
      if (k) pinKey(k.dataset.pin);
    });
  }

  return { init, open: openPin };
})();

// ---- On-screen keyboard (shared) ------------------------------------------------------------
const OSK = (() => {
  let text = "", opts = {}, done = null, shift = false, sym = false;
  const ROWS = {
    abc: ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"],
    sym: ["1234567890", "@.-_'&/:#!", "()+,?\"$%=", "*;~|<>"],
  };
  function draw() {
    const k = $("osk");
    const rows = ROWS[sym ? "sym" : "abc"].map((r) => `<div class="k-row">` + [...r].map((ch) => {
      const c = shift && !sym ? ch.toUpperCase() : ch;
      return `<button data-k="${c.replace(/"/g, "&quot;")}">${c.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</button>`;
    }).join("") + `</div>`).join("");
    k.innerHTML = `<div class="k-head"><span class="k-title">${opts.title || ""}</span>` +
      `<span class="k-text">${opts.mask ? "&bull;".repeat(text.length) : text.replace(/&/g, "&amp;").replace(/</g, "&lt;")}<i class="caret"></i></span></div>` +
      rows + `<div class="k-row k-bottom">` +
      `<button data-k="shift" class="wide ${shift ? "on" : ""}">${sym ? "" : "Shift"}</button>` +
      `<button data-k="sym" class="wide">${sym ? "abc" : "&amp;123"}</button>` +
      `<button data-k=" " class="space">space</button>` +
      `<button data-k="back" class="wide">&larr;</button>` +
      `<button data-k="cancel" class="wide">Cancel</button>` +
      `<button data-k="done" class="wide done">Done</button></div>`;
  }
  function open(initial, o, cb) {
    text = initial || ""; opts = o || {}; done = cb; shift = false; sym = false;
    draw();
    $("osk").hidden = false;
  }
  function close() { $("osk").hidden = true; done = null; }
  function key(k) {
    if (k === "done") { const cb = done; close(); if (cb) cb(text); return; }
    if (k === "cancel") return close();
    if (k === "back") text = text.slice(0, -1);
    else if (k === "shift") shift = !shift;
    else if (k === "sym") sym = !sym;
    else if (text.length < (opts.max || 100)) { text += k; if (shift) shift = false; }
    draw();
  }
  document.addEventListener("DOMContentLoaded", () => {
    $("osk").addEventListener("click", (e) => { e.stopPropagation(); const b = e.target.closest("[data-k]"); if (b) key(b.dataset.k); });
  });
  return { open, close };
})();
