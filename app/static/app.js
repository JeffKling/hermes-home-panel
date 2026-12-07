"use strict";

// ---- WMO weather codes (Open-Meteo) -> label + glyph -------------------------
const WMO = {
  0: ["Clear", "☀️"], 1: ["Mostly clear", "🌤️"], 2: ["Partly cloudy", "⛅"], 3: ["Overcast", "☁️"],
  45: ["Fog", "🌫️"], 48: ["Freezing fog", "🌫️"],
  51: ["Light drizzle", "🌦️"], 53: ["Drizzle", "🌦️"], 55: ["Heavy drizzle", "🌧️"],
  56: ["Freezing drizzle", "🌧️"], 57: ["Freezing drizzle", "🌧️"],
  61: ["Light rain", "🌦️"], 63: ["Rain", "🌧️"], 65: ["Heavy rain", "🌧️"],
  66: ["Freezing rain", "🌧️"], 67: ["Freezing rain", "🌧️"],
  71: ["Light snow", "🌨️"], 73: ["Snow", "🌨️"], 75: ["Heavy snow", "❄️"], 77: ["Snow grains", "🌨️"],
  80: ["Showers", "🌦️"], 81: ["Showers", "🌧️"], 82: ["Heavy showers", "🌧️"],
  85: ["Snow showers", "🌨️"], 86: ["Snow showers", "❄️"],
  95: ["Thunderstorm", "⛈️"], 96: ["Thunderstorm, hail", "⛈️"], 99: ["Thunderstorm, hail", "⛈️"],
};
const wmo = (c) => WMO[c] || ["—", "·"];

// ---- Launcher tiles: module key -> tile, phase it arrives in ---------------
const TILES = [
  { key: "calendar", label: "Calendar", icon: "📅", phase: 2, open: () => Cal.open() },
  { key: "lists",    label: "Lists",    icon: "📝", phase: 4 },
  { key: "chores",   label: "Chores",   icon: "⭐", phase: 7 },
  { key: "smart_home", label: "Home",   icon: "💡", phase: 8 },
  { key: "homelab_status", label: "Lab", icon: "🖥️", phase: 8 },
  { key: "settings", label: "Settings", icon: "🔑", always: true, open: () => Settings.open() },
];

let cfg = { panel: { timezone: undefined, locale: "en-US" }, ambient: {}, modules: {} };
const LOC = () => cfg.panel.locale || "en-US";

const $ = (id) => document.getElementById(id);

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._h);
  toast._h = setTimeout(() => t.classList.remove("show"), 2500);
}

// ---- Clock -----------------------------------------------------------------
function tickClock() {
  const now = new Date();
  const tz = cfg.panel.timezone;
  $("time").textContent = now.toLocaleTimeString(LOC(), {
    hour: "numeric", minute: "2-digit", hour12: !cfg.ambient.clock_24h, timeZone: tz,
  }).replace(/\s?[AP]M$/i, "");
  $("date").textContent = now.toLocaleDateString(LOC(), {
    weekday: "long", month: "long", day: "numeric", timeZone: tz,
  });
}

// Shift the layout a few pixels every few minutes so nothing sits still for hours.
function drift() {
  const dx = Math.round((Math.random() - 0.5) * 24);
  const dy = Math.round((Math.random() - 0.5) * 16);
  $("ambient").style.transform = `translate(${dx}px, ${dy}px)`;
}

// ---- Weather -----------------------------------------------------------------
async function loadWeather() {
  try {
    const r = await fetch("/api/weather");
    if (!r.ok) throw new Error(r.status);
    const w = await r.json();
    const unit = cfg.ambient.temperature_unit === "celsius" ? "°C" : "°";
    const cur = w.current || {};
    const [desc, icon] = wmo(cur.weather_code);
    $("w-icon").textContent = icon;
    $("w-temp").textContent = Math.round(cur.temperature_2m) + unit;
    $("w-desc").textContent = desc + (w.stale ? " (offline)" : "");
    $("w-extra").textContent =
      `Feels ${Math.round(cur.apparent_temperature)}${unit} · Wind ${Math.round(cur.wind_speed_10m)}`;

    const d = w.daily || {};
    const days = $("w-days");
    days.innerHTML = "";
    (d.time || []).slice(1, 4).forEach((iso, i) => {
      const idx = i + 1;
      const name = new Date(iso + "T12:00:00").toLocaleDateString(LOC(), { weekday: "short" });
      const el = document.createElement("div");
      el.className = "day";
      const pop = d.precipitation_probability_max ? d.precipitation_probability_max[idx] : null;
      el.innerHTML =
        `<div>${name}</div><span class="d-icon">${wmo(d.weather_code[idx])[1]}</span>` +
        `<div>${Math.round(d.temperature_2m_max[idx])}° / <span class="muted">${Math.round(d.temperature_2m_min[idx])}°</span></div>` +
        (pop != null ? `<div class="muted">${pop}%</div>` : "");
      days.appendChild(el);
    });
    $("weather").hidden = false;
  } catch (e) {
    // Keep whatever was last shown; hide only if we never had data.
    if (!$("w-temp").textContent) $("weather").hidden = true;
  }
}

// ---- Photos ----------------------------------------------------------------
let photos = [], photoIdx = 0, front = "photo-a";

async function loadPhotos() {
  try {
    const r = await fetch("/api/photos");
    photos = (await r.json()).photos || [];
    for (let i = photos.length - 1; i > 0; i--) {          // shuffle so the order changes each day
      const j = Math.floor(Math.random() * (i + 1));
      [photos[i], photos[j]] = [photos[j], photos[i]];
    }
  } catch { photos = []; }
}

function nextPhoto() {
  if (!photos.length) return;
  const name = photos[photoIdx % photos.length];
  photoIdx++;
  const back = front === "photo-a" ? "photo-b" : "photo-a";
  const img = new Image();
  img.onload = () => {
    $(back).style.backgroundImage = `url("/photos/${name.split("/").map(encodeURIComponent).join("/")}")`;
    $(back).classList.add("show");
    $(front).classList.remove("show");
    front = back;
  };
  img.src = `/photos/${name.split("/").map(encodeURIComponent).join("/")}`;
}

// ---- Launcher ----------------------------------------------------------------
function buildLauncher() {
  const nav = $("launcher");
  nav.innerHTML = "";
  TILES.filter((t) => t.always || cfg.modules[t.key]).forEach((t) => {
    const b = document.createElement("button");
    b.className = t.open ? "tile" : "tile soon";
    b.innerHTML = `<span class="t-icon">${t.icon}</span><span>${t.label}</span>`;
    b.addEventListener("click", () => (t.open ? t.open() : toast(`${t.label} arrives in phase ${t.phase}`)));
    nav.appendChild(b);
  });
}

// ---- Theme -------------------------------------------------------------------
// The page applies the last theme before first paint (index.html), so a change must
// also remove the old class, not just add the new one.
function applyTheme(theme) {
  [...document.body.classList].filter((c) => c.startsWith("theme-")).forEach((c) => document.body.classList.remove(c));
  if (theme) document.body.classList.add(`theme-${theme}`);
  try { localStorage.setItem("panelTheme", theme || ""); } catch { /* no storage */ }
}

// ---- Boot ------------------------------------------------------------------
async function boot() {
  try {
    const r = await fetch("/api/config");
    if (r.ok) cfg = await r.json();
  } catch { /* run with defaults */ }

  applyTheme(cfg.ambient.theme);
  buildLauncher();
  if (cfg.modules.calendar && typeof Cal !== "undefined") Cal.init();
  if (typeof Settings !== "undefined") Settings.init();
  if (cfg.ambient.photo_opacity != null) document.body.style.setProperty("--photo-opacity", cfg.ambient.photo_opacity);
  tickClock();
  setInterval(tickClock, 1000);
  setInterval(drift, 3 * 60 * 1000);

  loadWeather();
  setInterval(loadWeather, 10 * 60 * 1000);

  await loadPhotos();
  nextPhoto();
  const secs = Math.max(10, cfg.ambient.photo_interval_seconds || 30);
  setInterval(nextPhoto, secs * 1000);
  setInterval(loadPhotos, 30 * 60 * 1000);   // pick up new photos without reload

  // Pick up updates: when the installed page files change, reload (checked every minute).
  let build = null;
  setInterval(async () => {
    try {
      const h = await (await fetch("/api/health", { cache: "no-store" })).json();
      if (build && h.build && h.build !== build) location.reload();
      build = h.build || build;
    } catch { /* service restarting; try again next minute */ }
  }, 60 * 1000);

  // Reload once a day at ~3:30 so code updates and memory leaks don't pile up.
  setInterval(() => {
    const n = new Date();
    if (n.getHours() === 3 && n.getMinutes() === 30) location.reload();
  }, 60 * 1000);
}
