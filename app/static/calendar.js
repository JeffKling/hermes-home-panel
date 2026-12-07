"use strict";
// Calendars: the agenda on the ambient screen, and the open-book week view.
// Depends on app.js globals: cfg, LOC, $, toast.

const Cal = (() => {
  const tz = () => cfg.panel.timezone;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // YYYY-MM-DD for a Date in the panel's time zone
  const dayKey = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: tz(), year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  const addDays = (key, n) => {
    const d = new Date(key + "T12:00:00Z");
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  };
  const keyDate = (key) => new Date(key + "T12:00:00Z");   // noon UTC: safe for weekday/month names
  const fmtDay = (key, opts) => keyDate(key).toLocaleDateString(LOC(), { timeZone: "UTC", ...opts });
  const fmtTime = (iso) => new Date(iso).toLocaleTimeString(LOC(), {
    hour: "numeric", minute: "2-digit", hour12: !cfg.ambient.clock_24h, timeZone: tz(),
  }).replace(":00", "").replace(/\s?([AP])M$/i, (m, x) => x.toLowerCase() + "m");

  // Spread events over every day they touch: [{key, items:[{ev, cont}]}]
  function byDay(data, firstKey, n) {
    const days = [];
    for (let i = 0; i < n; i++) days.push({ key: addDays(firstKey, i), items: [] });
    const idx = Object.fromEntries(days.map((d, i) => [d.key, i]));
    for (const ev of data.events) {
      const sKey = ev.all_day ? ev.start : dayKey(new Date(ev.start));
      let eKey;
      if (ev.all_day) eKey = addDays(ev.end || ev.start, -1);               // end date is exclusive
      else {
        const end = new Date(ev.end || ev.start);
        eKey = dayKey(new Date(end.getTime() - 1));                         // ending at midnight = previous day
        if (eKey < sKey) eKey = sKey;
      }
      for (let k = sKey; k <= eKey; k = addDays(k, 1)) {
        if (k in idx) days[idx[k]].items.push({ ev, cont: k !== sKey });
      }
    }
    for (const d of days) d.items.sort((a, b) =>
      (b.ev.all_day || b.cont) - (a.ev.all_day || a.cont) || a.ev.start.localeCompare(b.ev.start));
    return days;
  }

  function dayName(key, todayKey) {
    if (key === todayKey) return "Today";
    if (key === addDays(todayKey, 1)) return "Tomorrow";
    return fmtDay(key, { weekday: "long" });
  }

  function row(item, cals, withLoc) {
    const { ev, cont } = item;
    const c = cals[ev.cal] || { label: "", ink: "#555" };
    const when = ev.all_day ? "all day" : cont ? "cont." : fmtTime(ev.start);
    const loc = withLoc && ev.location ? `<span class="ev-loc">${esc(ev.location.split(",")[0])}</span>` : "";
    return `<li class="ev${ev.all_day ? " allday" : ""}" style="--ink:${esc(c.ink)}">` +
      `<span class="ev-time">${when}</span><span class="ev-mark"></span>` +
      `<span class="ev-title">${esc(ev.title)}${loc}</span>` +
      `<span class="ev-cal">${esc(c.label)}</span></li>`;
  }

  const calMap = (data) => Object.fromEntries(data.calendars.map((c) => [c.key, c]));

  async function fetchRange(startKey, n) {
    const r = await fetch(`/api/calendar?start=${startKey}&days=${n}`);
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  // ---- Ambient agenda ----------------------------------------------------------
  const MAX_ROWS = 9;
  async function loadAgenda() {
    const box = $("agenda");
    if (!box) return;
    const n = (cfg.calendar && cfg.calendar.agenda_days) || 4;
    const today = dayKey(new Date());
    try {
      const data = await fetchRange(today, n);
      const cals = calMap(data);
      const now = Date.now();
      let rows = 0, more = 0, html = "";
      for (const d of byDay(data, today, n)) {
        // drop today's timed events that already ended
        const items = d.items.filter((it) => it.ev.all_day || d.key !== today || new Date(it.ev.end || it.ev.start) > now);
        if (!items.length && d.key !== today) continue;
        if (rows >= MAX_ROWS) { more += items.length; continue; }
        html += `<section class="ag-day"><h3>${dayName(d.key, today)}</h3><ul>`;
        if (!items.length) html += `<li class="ev none">Nothing scheduled</li>`;
        for (const it of items) {
          if (rows >= MAX_ROWS) { more++; continue; }
          html += row(it, cals, false); rows++;
        }
        html += `</ul></section>`;
      }
      if (more) html += `<div class="ag-more">and ${more} more &mdash; open the Calendar</div>`;
      if (Object.keys(data.errors || {}).length) html += `<div class="ag-warn">Some calendars could not be reached</div>`;
      box.innerHTML = html;
      box.hidden = !data.calendars.length;
    } catch {
      /* keep what is showing */
    }
  }

  // ---- Open-book week view -------------------------------------------------------
  let viewStart = null, idleTimer = null;
  const VIEW_DAYS = 7;

  function resetIdle() {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(close, 2 * 60 * 1000);   // back to the clock after 2 idle minutes
  }

  async function renderWeek() {
    const book = $("cal-view");
    const today = dayKey(new Date());
    const last = addDays(viewStart, VIEW_DAYS - 1);
    const sameMonth = viewStart.slice(0, 7) === last.slice(0, 7);
    $("cal-range").textContent = sameMonth
      ? `${fmtDay(viewStart, { month: "long", day: "numeric" })} – ${fmtDay(last, { day: "numeric" })}`
      : `${fmtDay(viewStart, { month: "short", day: "numeric" })} – ${fmtDay(last, { month: "short", day: "numeric" })}`;
    book.classList.add("loading");
    try {
      const data = await fetchRange(viewStart, VIEW_DAYS);
      const cals = calMap(data);
      const days = byDay(data, viewStart, VIEW_DAYS);
      const page = (list) => list.map((d) =>
        `<section class="bk-day${d.key === today ? " today" : ""}">` +
        `<h3><span class="bk-num">${fmtDay(d.key, { day: "numeric" })}</span>` +
        `<span class="bk-name">${dayName(d.key, today)}</span></h3><ul>` +
        (d.items.length ? d.items.map((it) => row(it, cals, true)).join("") : `<li class="ev none">&mdash;</li>`) +
        `</ul></section>`).join("");
      $("cal-left").innerHTML = page(days.slice(0, 3));
      $("cal-right").innerHTML = page(days.slice(3));
      $("cal-key").innerHTML = data.calendars.map((c) =>
        `<span style="--ink:${esc(c.ink)}"><i></i>${esc(c.label)}</span>`).join("");
      if (Object.keys(data.errors || {}).length) toast("Some calendars could not be reached");
    } catch {
      toast("Calendar unavailable");
    } finally {
      book.classList.remove("loading");
    }
  }

  function open() {
    viewStart = dayKey(new Date());
    $("cal-view").hidden = false;
    requestAnimationFrame(() => $("cal-view").classList.add("open"));
    resetIdle();
    renderWeek();
  }

  function close() {
    clearTimeout(idleTimer);
    const v = $("cal-view");
    v.classList.remove("open");
    setTimeout(() => { v.hidden = true; }, 350);
  }

  function step(n) {
    viewStart = addDays(viewStart, n * VIEW_DAYS);
    resetIdle();
    renderWeek();
  }

  function init() {
    $("cal-prev").addEventListener("click", () => step(-1));
    $("cal-next").addEventListener("click", () => step(1));
    $("cal-today").addEventListener("click", () => { viewStart = dayKey(new Date()); resetIdle(); renderWeek(); });
    $("cal-close").addEventListener("click", close);
    $("cal-view").addEventListener("click", (e) => { if (e.target.id === "cal-view") close(); });
    $("cal-view").addEventListener("pointerdown", resetIdle);
    loadAgenda();
    setInterval(loadAgenda, 5 * 60 * 1000);
  }

  return { init, open, loadAgenda };
})();
