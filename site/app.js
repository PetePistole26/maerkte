"use strict";
const CARDS = [
  { title: "Ölpreis", ids: ["brent", "wti"] },
  { title: "Gold", ids: ["gold"] },
  { title: "BASF-Aktie", ids: ["basf"] },
  { title: "Bitcoin", ids: ["bitcoin"] },
];
const COLORS = ["var(--s1)", "var(--s2)"];
const RELOAD_MS = 5 * 60e3, LIVE_MS = 60e3, OLD_MS = 3 * 3600e3;
let market = null, news = null, lang = "", loadFailed = false;

const $ = (id) => document.getElementById(id);
function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids);
  return n;
}
function svg(tag, attrs, text) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (text != null) n.textContent = text;
  return n;
}
const num = (v, d = 2) => v.toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
const money = (v) => num(v, v >= 10000 ? 0 : 2);
const day = (iso, o = { day: "2-digit", month: "2-digit", year: "numeric" }) =>
  new Date(iso + "T00:00:00Z").toLocaleDateString("de-DE", { ...o, timeZone: "UTC" });
// Reine Datumsangaben sind Schlusskurse, sonst Zeitpunkt des Kurses
const stamp = (t) => t.length === 10 ? `Schluss ${day(t)}`
  : new Date(t).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) + " Uhr";

function key(i) {
  const k = el("span", { className: "key" });
  k.style.background = COLORS[i];
  return k;
}

function renderCards() {
  const open = new Set([...document.querySelectorAll("details[open]")].map((d) => d.dataset.card));
  $("charts").replaceChildren(...CARDS.map((card) => {
    const assets = card.ids.map((id) => market.assets[id]).filter(Boolean);
    const box = el("article", { className: "card" }, el("h2", { textContent: card.title }));
    if (!assets.length) {
      box.append(el("p", { className: "meta", textContent: "Für diesen Wert liegen noch keine Daten vor." }));
      return box;
    }
    const multi = card.ids.length > 1;
    const color = (a) => card.ids.findIndex((id) => market.assets[id] === a);
    const quotes = el("div", { className: "quotes" });
    for (const a of assets) {
      const known = a.prev_close != null;
      const pct = !known ? 0 : (a.price / a.prev_close - 1) * 100;
      const dir = Math.abs(pct) < 0.005 ? "" : pct > 0 ? "up" : "down";
      const label = el("div", { className: "label" });
      if (multi) label.append(key(color(a)), a.name + ", ");
      label.append(a.unit);
      const change = el("div", { className: "change" }, el("span", {
        className: dir,
        textContent: !known ? "Veränderung nicht verfügbar" : `${dir === "up" ? "▲ +" : dir === "down" ? "▼ −" : ""}${num(Math.abs(pct))} %`,
      }), known ? " zum letzten Schluss" : "");
      if (a.price_usd != null) change.append(` · ${money(a.price_usd)} $`);
      quotes.append(el("div", {}, label, el("div", { className: "price", textContent: money(a.price) + " €" }), change));
    }
    const plot = el("div", { className: "plot", tabIndex: 0 });
    plot.setAttribute("role", "group");
    plot.setAttribute("aria-label", `Verlauf ${card.title}, letzte 6 Monate. Pfeiltasten zeigen einzelne Tage.`);
    const lines = assets.map((a) => ({ name: a.name, color: COLORS[color(a)], pts: a.series }));
    box.append(quotes, plot);
    for (const a of assets) {
      box.append(el("p", { className: "meta" + (a.stale ? " warn" : ""),
        textContent: `${multi ? a.name + ": " : ""}${a.stale ? "Abruf fehlgeschlagen, letzter Stand " : ""}${stamp(a.time)}, ${a.source}` }));
    }
    const details = el("details", { open: open.has(card.title) }, el("summary", { textContent: "Werte als Tabelle" }), table(lines));
    details.dataset.card = card.title;
    box.append(details);
    new ResizeObserver(() => draw(plot, lines)).observe(plot);
    return box;
  }));
}

const allDays = (lines) => [...new Set(lines.flatMap((l) => l.pts.map((p) => p[0])))].sort();

function table(lines) {
  const maps = lines.map((l) => new Map(l.pts));
  const head = el("tr", {}, el("th", { textContent: "Datum" }), ...lines.map((l) => el("th", { textContent: `${l.name} (€)` })));
  const rows = allDays(lines).reverse().map((d) => el("tr", {}, el("td", { textContent: day(d) }),
    ...maps.map((m) => el("td", { textContent: m.has(d) ? money(m.get(d)) : "–" }))));
  return el("div", { className: "scroll" }, el("table", {}, el("thead", {}, head), el("tbody", {}, ...rows)));
}

function ticks(lo, hi) {
  const raw = (hi - lo) / 4 || 1, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) * mag;
  const out = [];
  for (let i = Math.floor(lo / step); i * step < hi + step; i++) out.push(i * step);
  return { out, digits: step >= 1 && step !== 2.5 ? 0 : step >= 0.1 ? 1 : 2 };
}

function draw(plot, lines) {
  const W = plot.clientWidth, H = plot.clientHeight;
  if (!W) return;
  const days = allDays(lines), maps = lines.map((l) => new Map(l.pts));
  const values = lines.flatMap((l) => l.pts.map((p) => p[1]));
  const { out: ys, digits } = ticks(Math.min(...values), Math.max(...values));
  const y0 = ys[0], y1 = ys[ys.length - 1];
  const L = Math.max(...ys.map((v) => num(v, digits).length)) * 7 + 10, R = 10, T = 10, B = 24;
  const t = (d) => Date.parse(d), t0 = t(days[0]), t1 = t(days[days.length - 1]);
  const X = (d) => L + (t(d) - t0) / (t1 - t0 || 1) * (W - L - R);
  const Y = (v) => T + (y1 - v) / (y1 - y0) * (H - T - B);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" });
  ys.forEach((v, i) => root.append(
    svg("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: i ? "var(--grid)" : "var(--axis)" }),
    svg("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end" }, num(v, digits))));
  days.forEach((d, i) => {
    if (i && d.slice(0, 7) !== days[i - 1].slice(0, 7) && X(d) < W - 24)
      root.append(svg("text", { x: X(d), y: H - 6, "text-anchor": "middle" }, day(d, { month: "short" })));
  });
  for (const l of lines) {
    root.append(svg("path", { d: "M" + l.pts.map((p) => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("L"),
      fill: "none", stroke: l.color, "stroke-width": 2, "stroke-linejoin": "round" }));
  }
  const hover = svg("g", {}), tip = el("div", { className: "tip", hidden: true });
  root.append(hover);
  plot.replaceChildren(root, tip);

  let at = days.length - 1;
  const hide = () => { hover.replaceChildren(); tip.hidden = true; };
  const show = (i) => {
    at = Math.max(0, Math.min(days.length - 1, i));
    const d = days[at], x = X(d);
    hover.replaceChildren(svg("line", { x1: x, x2: x, y1: T, y2: H - B, stroke: "var(--axis)" }));
    tip.replaceChildren(day(d));
    lines.forEach((l, j) => {
      const v = maps[j].get(d);
      if (v == null) return;
      hover.append(svg("circle", { cx: x, cy: Y(v), r: 4, fill: l.color, stroke: "var(--surface)", "stroke-width": 2 }));
      const k = el("span", { className: "key" });
      k.style.background = l.color;
      tip.append(el("div", {}, k, el("strong", { textContent: money(v) + " €" }), l.name));
    });
    tip.hidden = false;
    const w = tip.offsetWidth;
    tip.style.left = Math.max(0, x + 12 + w > W ? x - 12 - w : x + 12) + "px";
  };
  plot.onpointermove = plot.onpointerdown = (e) => {
    const px = e.clientX - plot.getBoundingClientRect().left;
    let best = 0;
    days.forEach((d, i) => { if (Math.abs(X(d) - px) < Math.abs(X(days[best]) - px)) best = i; });
    show(best);
  };
  plot.onpointerleave = plot.onblur = hide;
  plot.onfocus = () => { if (plot.matches(":focus-visible")) show(at); };
  plot.onkeydown = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (step) { e.preventDefault(); show(at + step); }
  };
}

function renderNews() {
  const items = news.items.filter((i) => !lang || i.lang === lang).slice(0, 24);
  $("news-list").replaceChildren(...items.map((i) => el("li", {},
    el("a", { href: i.link, target: "_blank", rel: "noopener noreferrer", lang: i.lang, textContent: i.title }),
    el("div", { className: "meta", style: "margin:2px 0 0", textContent: `${i.source} · ${i.lang === "de" ? "Deutsch" : "Englisch"} · ${stamp(i.published)}` }))));
  const note = [];
  if (!items.length) note.push("Keine Nachrichten vorhanden.");
  if (news.failed.length) note.push(`Zurzeit nicht abrufbar: ${news.failed.join(", ")}.`);
  $("news-note").textContent = note.join(" ");
  $("news-note").hidden = !note.length;
}

function renderStatus() {
  const s = $("status");
  if (!market) {
    s.className = "warn";
    s.textContent = "Es konnten keine Daten geladen werden. Nächster Versuch in 5 Minuten.";
    return;
  }
  const old = Date.now() - Date.parse(market.generated_at) > OLD_MS;
  s.className = old || loadFailed ? "warn" : "";
  s.textContent = `Letzter Datenabruf: ${stamp(market.generated_at)}`
    + (old ? ". Die Daten sind älter als 3 Stunden." : "")
    + (loadFailed ? " Aktualisierung gerade nicht möglich." : "");
}

async function json(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

async function load() {
  const [m, n] = await Promise.allSettled([json("data/market.json"), json("data/news.json")]);
  loadFailed = m.status === "rejected";
  if (!loadFailed && m.value.generated_at !== market?.generated_at) {
    market = m.value;
    renderCards();
    live();
  }
  if (n.status === "fulfilled") { news = n.value; renderNews(); }
  else if (!news) { news = { items: [], failed: [] }; renderNews(); }
  renderStatus();
}

// Bitcoin wird direkt im Browser jede Minute nachgeladen; scheitert das, bleibt der letzte Stand.
async function live() {
  const btc = market?.assets.bitcoin;
  if (!btc || document.hidden) return;
  try {
    const price = Number((await json("https://api.coinbase.com/v2/prices/BTC-EUR/spot")).data.amount);
    if (!(price > 0) || market.assets.bitcoin !== btc) return;
    const today = new Date().toISOString().slice(0, 10), last = btc.series[btc.series.length - 1];
    if (last[0] < today) { btc.prev_close = last[1]; btc.series.push([today, price]); }
    else last[1] = price;
    Object.assign(btc, { price, time: new Date().toISOString(), source: "Coinbase (live)", stale: false });
    if (!document.activeElement?.closest("#charts") && !document.querySelector(".tip:not([hidden])")) renderCards();
  } catch { /* letzter Stand bleibt sichtbar, samt Uhrzeit */ }
}

$("lang").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  lang = b.dataset.lang;
  for (const x of $("lang").children) x.setAttribute("aria-pressed", String(x === b));
  if (news) renderNews();
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) load().then(live); });
load();
setInterval(load, RELOAD_MS);
setInterval(live, LIVE_MS);
