// The dashboard: loads the prepared views (src/cyberkg/views.py), filters in the browser, draws plain SVG.
// Every name comes from data: it is inserted with textContent, never as HTML.
"use strict";

const CFG = Object.assign({ data: "data/", sparql: "/sparql", ask: "/api/ask", me: "/api/me", login: "/login" }, window.CYBERKG || {});
const $ = (id) => document.getElementById(id);
const GRADES = ["confirmed", "attributed", "claimed", "speculative", "inferred"];
const NS = "http://www.w3.org/2000/svg";
const fmt = new Intl.NumberFormat("en");
const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const countryNames = (() => { try { return new Intl.DisplayNames(["en"], { type: "region" }); } catch { return null; } })();

let DATA = null;      // {rows: [object], dict, campaigns, meta}
let WORLD = null;     // {viewBox, countries: {alpha-2: svg path}, other: [path]}, from site/world.json
let VIEW = [];        // filtered rows

// ------------------------------------------------------------------ helpers

function el(tag, attrs = {}, ...kids) {
  const e = tag.startsWith("svg:") ? document.createElementNS(NS, tag.slice(4)) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "text") e.textContent = v;
    else if (k === "class") e.setAttribute("class", v);
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null) e.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return e;
}
const name = (key) => (key && DATA.dict[key] && DATA.dict[key].name) || (key ? key.split("/").pop() : "unknown");
const country = (c) => (c && countryNames ? countryNames.of(c) || c : c || "unknown");
const pct = (a, b) => (b ? Math.round((100 * a) / b) + "%" : "–");
const median = (xs) => { if (!xs.length) return null; const s = [...xs].sort((a, b) => a - b); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const days = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);
function countBy(rows, key, many = false) {
  const m = new Map();
  for (const r of rows) for (const k of many ? r[key] : [r[key]]) if (k != null && k !== "") m.set(k, (m.get(k) || 0) + 1);
  return [...m.entries()].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
}
function techLabel(k) { const d = DATA.dict[k]; return d ? (d.extra ? d.extra + " " : "") + (d.name || "") : k.split("/").pop(); }
function victimLabel(r) {
  if (r.named) return r.victim;
  const size = r.size ? name(r.size).toLowerCase() + " " : "";
  return `${size}${r.sector ? name(r.sector).toLowerCase() : "unknown-sector"} organisation, ${country(r.country)}`;
}

// tooltip: values lead, labels follow
const tip = $("tip");
function showTip(evt, value, label, extra) {
  tip.replaceChildren(el("strong", { text: value }), el("span", { class: "k", text: label }), ...(extra ? [el("br"), el("span", { class: "k", text: extra })] : []));
  tip.hidden = false;
  const r = evt.target.getBoundingClientRect ? evt.target.getBoundingClientRect() : null;
  const x = evt.clientX ?? (r ? r.right : 0), y = evt.clientY ?? (r ? r.top : 0);
  tip.style.left = Math.min(x + 14, innerWidth - 330) + "px";
  tip.style.top = Math.max(y - 10, 4) + "px";
}
const hideTip = () => { tip.hidden = true; };
function hover(g, value, label, extra) {
  g.setAttribute("tabindex", "0");
  g.setAttribute("aria-label", `${label}: ${value}`);
  g.addEventListener("pointermove", (e) => showTip(e, value, label, extra));
  g.addEventListener("pointerleave", hideTip);
  g.addEventListener("focus", (e) => showTip(e, value, label, extra));
  g.addEventListener("blur", hideTip);
}

// a figure: title, subtitle, chart, and its table view
function card(id, title, sub, draw, table, note) {
  const fig = $(id);
  const body = el("div");
  let showTable = false;
  const btn = el("button", { type: "button", class: "toggle", "aria-pressed": "false", text: "Table" });
  const render = () => {
    body.replaceChildren();
    if (showTable) body.append(tableView(table()));
    else draw(body);
  };
  btn.addEventListener("click", () => { showTable = !showTable; btn.textContent = showTable ? "Chart" : "Table"; btn.setAttribute("aria-pressed", String(showTable)); render(); });
  fig.replaceChildren(...[el("div", { class: "head" }, el("div", {}, el("h3", { text: title }), sub ? el("p", { class: "sub", text: sub }) : null), table ? btn : null), body,
    note ? el("p", { class: "note", text: note }) : null].filter(Boolean));
  render();
}
function tableView({ head, rows, numeric = [] }) {
  if (!rows.length) return el("p", { class: "empty", text: "Nothing in the current selection." });
  return el("div", { class: "tablewrap" }, el("table", { class: "data" },
    el("thead", {}, el("tr", {}, head.map((h, i) => el("th", { class: numeric.includes(i) ? "n" : null, text: h })))),
    el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el("td", { class: numeric.includes(i) ? "n" : null, text: c ?? "–" })))))));
}
const empty = (body, text = "Nothing in the current selection.") => body.append(el("p", { class: "empty", text }));

// ------------------------------------------------------------------ charts

// a clean axis for counts: whole-number ticks, about five intervals
function axis(v) {
  const raw = Math.max(v, 1) / 5, p = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw && Number.isInteger(s)) || 10 * p);
  return { max: Math.ceil(Math.max(v, 1) / step) * step, step };
}

// ranked horizontal bars, one hue; value at the tip
function bars(body, items, { labelWidth = 170, onClick } = {}) {
  if (!items.length) return empty(body);
  const W = Math.max(body.clientWidth || 520, 320), rowH = 26, H = items.length * rowH + 22;
  const { max, step } = axis(Math.max(...items.map((d) => d.value)));
  const x0 = labelWidth, x1 = W - 56, sx = (v) => x0 + ((x1 - x0) * v) / max;
  const svg = el("svg:svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": items.map((d) => `${d.label} ${d.value}`).join("; ") });
  for (let v = 0; v <= max; v += step) {
    const x = sx(v);
    svg.append(el("svg:line", { class: "gridline", x1: x, x2: x, y1: 0, y2: H - 18 }), el("svg:text", { x, y: H - 4, "text-anchor": "middle", text: compact.format(v) }));
  }
  items.forEach((d, i) => {
    const y = i * rowH, w = Math.max(sx(d.value) - x0, 1), h = Math.min(16, rowH - 8);
    const g = el("svg:g", { class: "mark" });
    const room = Math.floor((labelWidth - 12) / 6.6);
    const label = d.label.length > room ? d.label.slice(0, room - 1) + "…" : d.label;
    g.append(
      el("svg:rect", { class: "hit", x: 0, y, width: W, height: rowH }),
      el("svg:text", { class: "lab", x: x0 - 8, y: y + rowH / 2 + 4, "text-anchor": "end", text: label }),
      el("svg:path", { class: "bar", d: roundRight(x0, y + (rowH - h) / 2, w, h, 4) }),
      el("svg:text", { class: "val", x: x0 + w + 6, y: y + rowH / 2 + 4, text: fmt.format(d.value) }));
    hover(g, fmt.format(d.value) + (d.unit ? " " + d.unit : ""), d.label, d.extra);
    if (onClick) { g.style.cursor = "pointer"; g.addEventListener("click", () => onClick(d)); g.addEventListener("keydown", (e) => { if (e.key === "Enter") onClick(d); }); }
    svg.append(g);
  });
  svg.append(el("svg:line", { class: "axis", x1: x0, x2: x0, y1: 0, y2: H - 18 }));
  body.append(svg);
}
function roundRight(x, y, w, h, r) { r = Math.min(r, w, h / 2); return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x}Z`; }
function roundTop(x, y, w, h, r) { r = Math.min(r, w / 2, h); return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`; }

// columns over time (one series); every column is its own hit target
function columns(body, items) {
  if (!items.length) return empty(body);
  const W = Math.max(body.clientWidth || 900, 320), H = 220, top = 10, bottom = 24, left = 44;
  const { max, step } = axis(Math.max(...items.map((d) => d.value)));
  const band = (W - left - 8) / items.length, bw = Math.max(1, Math.min(24, band - 2));
  const sy = (v) => top + (H - top - bottom) * (1 - v / max);
  const svg = el("svg:svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "Attacks per month" });
  for (let v = 0; v <= max; v += step) {
    const y = sy(v);
    svg.append(el("svg:line", { class: v ? "gridline" : "axis", x1: left, x2: W - 8, y1: y, y2: y }), el("svg:text", { x: left - 6, y: y + 4, "text-anchor": "end", text: compact.format(v) }));
  }
  items.forEach((d, i) => {
    const x = left + i * band, g = el("svg:g", { class: "mark" });
    g.append(el("svg:rect", { class: "hit", x, y: top, width: band, height: H - top - bottom }));
    if (d.value) g.append(el("svg:path", { class: d.partial ? "bar partial" : "bar", d: roundTop(x + (band - bw) / 2, sy(d.value), bw, sy(0) - sy(d.value), Math.min(4, bw / 2)) }));
    hover(g, fmt.format(d.value) + " attacks", d.label);
    svg.append(g);
    if (d.tick) svg.append(el("svg:text", { x: x + band / 2, y: H - 6, "text-anchor": "middle", text: d.tick }));
  });
  body.append(svg);
}

// heatmap: sequential, one hue, with a scale legend
function heatmap(body, rowKeys, colKeys, value, rowLabel, colLabel) {
  if (!rowKeys.length || !colKeys.length) return empty(body);
  const W = Math.max(body.clientWidth || 900, 320), left = 170, top = 70, ch = 22;
  const cw = Math.min(56, (W - left - 8) / colKeys.length), H = top + rowKeys.length * ch + 4;
  let max = 0;
  for (const r of rowKeys) for (const c of colKeys) max = Math.max(max, value(r, c));
  const step = (v) => (v ? Math.min(7, 1 + Math.floor((6 * v) / Math.max(max, 1))) : 0);
  const svg = el("svg:svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "Attacks by group and sector" });
  colKeys.forEach((c, j) => svg.append(el("svg:text", { class: "lab", transform: `translate(${left + j * cw + cw / 2},${top - 6}) rotate(-40)`, text: colLabel(c).slice(0, 18) })));
  rowKeys.forEach((r, i) => {
    svg.append(el("svg:text", { class: "lab", x: left - 8, y: top + i * ch + ch / 2 + 4, "text-anchor": "end", text: rowLabel(r).slice(0, 26) }));
    colKeys.forEach((c, j) => {
      const v = value(r, c), g = el("svg:g", { class: "mark" });
      g.append(el("svg:rect", { class: "cell", x: left + j * cw, y: top + i * ch, width: cw, height: ch, rx: 3,
        style: `fill: ${v ? `var(--seq-${step(v)})` : "var(--grid)"}` }));
      hover(g, fmt.format(v) + " attacks", `${rowLabel(r)} · ${colLabel(c)}`);
      svg.append(g);
    });
  });
  body.append(svg, el("div", { class: "scale" }, "Fewer", ...[1, 2, 3, 4, 5, 6, 7].map((s) => el("span", { class: "sw", style: `background: var(--seq-${s})` })), "More",
    el("span", { text: ` (darkest = ${fmt.format(max)})` })));
}

// choropleth: one hue, darker = more attacks, on a log scale (a few countries dominate); a scale legend below
// Regions (UN M49 groupings, as used by most attack trackers). Europe also counts Cyprus, Turkey and the three
// South Caucasus states; Iran counts with the Middle East. Antarctica and uninhabited territories have no region.
const REGION_NAMES = { europe: "Europe", "north-america": "North America", "latin-america": "Latin America",
  "asia-pacific": "Asia-Pacific", "middle-east-africa": "Middle East and Africa" };
const REGION = Object.fromEntries(Object.entries({
  europe: "AD AL AM AT AX AZ BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GE GG GI GR HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM TR UA VA XK",
  "north-america": "BM CA GL PM US",
  "latin-america": "AG AI AR AW BB BL BO BQ BR BS BZ CL CO CR CU CW DM DO EC FK GD GF GP GT GY HN HT JM KN KY LC MF MQ MS MX NI PA PE PR PY SR SV SX TC TT UY VC VE VG VI",
  "asia-pacific": "AF AS AU BD BN BT CC CK CN CX FJ FM GU HK ID IN IO JP KG KH KI KP KR KZ LA LK MH MM MN MO MP MV MY NC NF NP NR NU NZ PF PG PH PK PN PW SB SG TH TJ TK TL TM TO TV TW UM UZ VN VU WF WS",
  "middle-east-africa": "AE AO BF BH BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW IL IQ IR JO KE KM KW LB LR LS LY MA MG ML MR MU MW MZ NA NE NG OM PS QA RE RW SA SC SD SH SL SN SO SS ST SY SZ TD TG TN TZ UG YE YT ZA ZM ZW",
}).flatMap(([region, codes]) => codes.split(" ").map((c) => [c, region])));

function worldMap(body, counts, onClick, region) {
  if (!WORLD) return empty(body, "The map could not be loaded.");
  const max = Math.max(0, ...counts.values());
  const edges = [1, 2, 3, 4, 5, 6, 7].map((k) => Math.max(k, Math.ceil(max ** ((k - 1) / 7))));
  const step = (v) => { let s = 0; for (let k = 0; k < 7; k++) if (v >= edges[k]) s = k + 1; return s; };
  const svg = el("svg:svg", { viewBox: WORLD.viewBox, width: "100%", role: "img", "aria-label": "Attacks by country of the victim; the table view lists them" });
  for (const d of WORLD.other) svg.append(el("svg:path", { class: "land none", d }));
  for (const [code, d] of Object.entries(WORLD.countries)) {
    const v = counts.get(code) || 0, g = el("svg:g", { class: "mark" });
    const outside = region && REGION[code] !== region;
    g.append(el("svg:path", { class: "land" + (v ? "" : " none") + (outside ? " outside" : ""), d, style: v ? `fill: var(--seq-${step(v)})` : null, "data-code": code }));
    hover(g, v ? fmt.format(v) + " attacks" : "no attacks", country(code));
    if (v && onClick) { g.style.cursor = "pointer"; g.addEventListener("click", () => onClick(code)); g.addEventListener("keydown", (e) => { if (e.key === "Enter") onClick(code); }); }
    else g.removeAttribute("tabindex");
    svg.append(g);
  }
  const used = edges.filter((e, i) => i === 0 || e > edges[i - 1] && e <= max);
  body.append(svg);
  if (region) {  // zoom to the region; shapes that wrap round the map (Russia, Pacific islands) are left out of the frame
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const probe = el("svg:path", {});
    svg.append(probe);
    for (const p of svg.querySelectorAll("path[data-code]")) {
      if (REGION[p.dataset.code] !== region) continue;
      let b = null;  // each country's largest land mass only: France's frame is not stretched to French Guiana
      for (const ring of p.getAttribute("d").split(/(?=M)/)) {
        probe.setAttribute("d", ring);
        const r = probe.getBBox();
        if (!b || r.width * r.height > b.width * b.height) b = r;
      }
      if (!b || !b.width || b.width > 300) continue;
      x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height);
    }
    probe.remove();
    if (x1 > x0) {
      const [, , VW, VH] = WORLD.viewBox.split(" ").map(Number), ratio = VH / VW, pad = 12;
      let w = x1 - x0 + 2 * pad, h = y1 - y0 + 2 * pad;
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      if (h / w > ratio) w = h / ratio; else h = w * ratio;  // keep the whole map's proportions
      svg.setAttribute("viewBox", `${cx - w / 2} ${cy - h / 2} ${w} ${h}`);
    }
  }
  if (max) body.append(el("div", { class: "scale" }, el("span", { class: "sw", style: "background: var(--grid)" }), "none",
    ...used.map((e, i) => [el("span", { class: "sw", style: `background: var(--seq-${step(e)})` }), (i === used.length - 1 && e < max ? `${fmt.format(e)}–${fmt.format(max)}` : fmt.format(e))]).flat(),
    el("span", { text: "attacks (log scale)" })));
}

function meters(body, items) {
  if (!items.length) return empty(body);
  body.append(el("div", { class: "meter" }, items.flatMap((d) => [
    el("span", { text: d.label }),
    el("span", { class: "track", role: "img", "aria-label": `${d.label}: ${d.value} of ${d.total}` }, el("span", { class: "fill", style: `width:${d.total ? (100 * d.value) / d.total : 0}%` })),
    el("span", { class: "n", text: pct(d.value, d.total) })])));
}

// ------------------------------------------------------------------ filters

function readFilters() {
  return { from: +$("f-from").value, to: +$("f-to").value, sector: $("f-sector").value, country: $("f-country").value,
    type: $("f-type").value, group: $("f-group").value.trim().toLowerCase(), grade: $("f-grade").value, named: $("f-named").checked,
    region: ($("filters").querySelector("input[name=region]:checked") || {}).value || "" };
}
function apply() {
  const f = readFilters();
  const gradeMax = f.grade ? GRADES.indexOf(f.grade) : 9;
  const groupKeys = f.group ? new Set(Object.entries(DATA.dict).filter(([k, v]) => k.startsWith("group/") && (v.name || "").toLowerCase().includes(f.group)).map(([k]) => k)) : null;
  const keep = (r) => {
    const y = r.date ? +r.date.slice(0, 4) : null;
    if (y != null && (y < f.from || y > f.to)) return false;
    if (f.sector && r.sector !== f.sector) return false;
    if (f.country && r.country !== f.country) return false;
    if (f.type && !r.types.includes(f.type)) return false;
    if (groupKeys && !r.groups.some((g) => groupKeys.has(g))) return false;
    if (f.grade && !(r.victim_grade && GRADES.indexOf(r.victim_grade) <= gradeMax)) return false;
    if (f.named && !r.named) return false;
    return true;
  };
  const inSelection = DATA.rows.filter(keep);  // every filter but the region: the tabs show these per region
  VIEW = f.region ? inSelection.filter((r) => REGION[r.country] === f.region) : inSelection;
  const perRegion = new Map(countBy(inSelection.filter((r) => REGION[r.country]).map((r) => ({ region: REGION[r.country] })), "region"));
  for (const lab of $("f-region").querySelectorAll("label")) {
    const v = lab.querySelector("input").value, n = v ? perRegion.get(v) || 0 : inSelection.length;
    lab.querySelector(".n").textContent = fmt.format(n);
  }
  const q = new URLSearchParams(Object.entries(f).filter(([k, v]) => v && v !== true && k !== "grade").map(([k, v]) => [k, String(v)]));
  if (f.grade !== "confirmed") q.set("grade", f.grade);
  if (f.named) q.set("named", "1");
  try { history.replaceState(null, "", (q.toString() ? "?" + q : location.pathname) + location.hash); } catch { /* sandboxed viewers */ }
  renderAll();
}
function fillSelect(sel, entries) { for (const [v, t] of entries) sel.append(el("option", { value: v, text: t })); }
function setupFilters() {
  const years = [...new Set(DATA.rows.map((r) => r.date && +r.date.slice(0, 4)).filter(Boolean))].sort();
  const lo = Math.min(2020, ...years), hi = Math.max(...years, new Date().getFullYear());
  for (let y = lo; y <= hi; y++) { $("f-from").append(el("option", { value: y, text: y })); $("f-to").append(el("option", { value: y, text: y })); }
  $("f-from").value = lo; $("f-to").value = hi;
  fillSelect($("f-sector"), countBy(DATA.rows, "sector").map(([k]) => [k, name(k)]).sort((a, b) => a[1].localeCompare(b[1])));
  fillSelect($("f-country"), countBy(DATA.rows, "country").map(([k]) => [k, country(k)]).sort((a, b) => a[1].localeCompare(b[1])));
  fillSelect($("f-type"), countBy(DATA.rows, "types", true).map(([k]) => [k, name(k)]));
  for (const [k] of countBy(DATA.rows, "groups", true).slice(0, 500)) $("groups").append(el("option", { value: name(k) }));
  const q = new URLSearchParams(location.search);
  for (const k of ["from", "to", "sector", "country", "type", "group", "grade"]) if (q.get(k)) $("f-" + k).value = q.get(k);
  for (const [v, t] of [["", "Whole world"], ...Object.entries(REGION_NAMES)]) {
    $("f-region").append(el("label", {}, el("input", { type: "radio", name: "region", value: v, checked: (q.get("region") || "") === v ? "" : null }),
      el("span", { class: "t", text: t }), el("span", { class: "n" })));
  }
  $("f-region").addEventListener("change", (e) => {  // a country outside the chosen region is cleared
    const c = $("f-country").value;
    if (e.target.value && c && REGION[c] !== e.target.value) $("f-country").value = "";
  });
  // ADR 0006: confirmed claims by default; readers include the lower grades themselves
  $("f-grade").value = q.has("grade") ? q.get("grade") : "confirmed";
  $("f-named").checked = q.get("named") === "1";
  $("filters").addEventListener("change", apply);
  $("f-group").addEventListener("input", debounce(apply, 250));
  $("filters").addEventListener("reset", () => setTimeout(() => {
    $("f-from").value = lo; $("f-to").value = hi; $("f-grade").value = "confirmed";
    $("f-region").querySelector("input[value='']").checked = true; apply();
  }));
  $("filters").addEventListener("submit", (e) => e.preventDefault());
}
function debounce(f, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => f(...a), ms); }; }

// ------------------------------------------------------------------ the views

function renderAll() {
  const R = VIEW, n = R.length;
  // KPIs
  const named = R.filter((r) => r.named).length;
  const groups = new Set(R.flatMap((r) => r.groups)).size;
  const strong = R.filter((r) => r.victim_grade === "confirmed" || r.victim_grade === "attributed").length;
  const ai = R.filter((r) => r.ai_agents).length;
  const head = headline(R);
  $("kpis").replaceChildren(
    tile(head.label, fmt.format(head.value), head.sub, true),
    tile("Victim named", pct(named, n), `${fmt.format(named)} confirmed by a non-leak-site source`),
    tile("Victim confirmed or attributed", pct(strong, n), "the others are only claimed, mostly on leak sites"),
    tile("Attacker groups", fmt.format(groups), "after merging aliases and rebrands"),
    tile("AI involvement known", fmt.format(ai), `${pct(ai, n)} of attacks; unknown is not "no"`));

  // Q1
  const months = new Map();
  for (const r of R) if (r.date) { const m = r.date.slice(0, 7); months.set(m, (months.get(m) || 0) + 1); }
  const f = readFilters(), series = [];
  for (let y = f.from; y <= f.to; y++) for (let m = 1; m <= 12; m++) {
    const key = `${y}-${String(m).padStart(2, "0")}`;
    if (y === f.to && key > (DATA.meta.last_date || "9999").slice(0, 7)) break;
    const partial = key === (DATA.meta.last_date || "").slice(0, 7);
    series.push({ label: monthName(key) + (partial ? ", so far" : ""), value: months.get(key) || 0, tick: m === 1 ? String(y) : null, key, partial });
  }
  const byCountry = new Map(countBy(R, "country"));
  card("c-map", "Where the victims are", "Attacks by the victim's country. Click a country to filter.",
    (b) => worldMap(b, byCountry, (code) => { $("f-country").value = code; apply(); }, f.region),
    () => ({ head: ["Country", "Attacks"], rows: [...byCountry].map(([k, v]) => [country(k), v]), numeric: [1] }),
    R.some((r) => !r.country) ? `${fmt.format(R.filter((r) => !r.country).length)} attacks (${pct(R.filter((r) => !r.country).length, n)}) have no known country and are not on the map.` : "Every attack in this selection has a known country.");

  card("c-month", "Attacks per month", "By date of attack; if unknown, by leak-site listing or disclosure date.",
    (b) => columns(b, series), () => ({ head: ["Month", "Attacks"], rows: series.map((d) => [d.key, d.value]), numeric: [1] }),
    `${pct(R.filter((r) => r.date_kind === "attack").length, n)} of these have a reported attack date. The last bar, in a darker shade, is the month so far; recent months fill in as reports arrive.`);

  const topGroups = countBy(R, "groups", true).slice(0, 12);
  card("c-groups", "Most active groups", "Attacks attributed or claimed, any evidence grade.",
    (b) => bars(b, topGroups.map(([k, v]) => ({ label: name(k), value: v, key: k })), { onClick: (d) => { $("f-group").value = d.label; apply(); } }),
    () => ({ head: ["Group", "Attacks"], rows: topGroups.map(([k, v]) => [name(k), v]), numeric: [1] }),
    `${pct(R.filter((r) => r.groups.length).length, n)} of attacks have a named group. Click a group to filter.`);

  const topCountries = countBy(R, "country").slice(0, 12);
  card("c-countries", "Most affected countries", "Country of the victim.",
    (b) => bars(b, topCountries.map(([k, v]) => ({ label: country(k), value: v, key: k })), { onClick: (d) => { $("f-country").value = d.key; apply(); } }),
    () => ({ head: ["Country", "Attacks"], rows: topCountries.map(([k, v]) => [country(k), v]), numeric: [1] }));

  const hg = topGroups.slice(0, 10).map(([k]) => k), hs = countBy(R, "sector").slice(0, 12).map(([k]) => k);
  const cell = new Map();
  for (const r of R) for (const g of r.groups) if (r.sector) cell.set(g + "|" + r.sector, (cell.get(g + "|" + r.sector) || 0) + 1);
  card("c-heat", "Which groups hit which sectors", "The ten most active groups in this selection, by sector of the victim.",
    (b) => heatmap(b, hg, hs, (g, s) => cell.get(g + "|" + s) || 0, name, name),
    () => ({ head: ["Group", ...hs.map(name)], rows: hg.map((g) => [name(g), ...hs.map((s) => cell.get(g + "|" + s) || 0)]), numeric: hs.map((_, i) => i + 1) }));

  // Q2
  const vulnRows = countBy(R, "vulns", true).slice(0, 15).map(([k, v]) => {
    const first = R.filter((r) => r.vulns.includes(k) && r.date).map((r) => r.date).sort()[0];
    const pub = DATA.dict[k] && DATA.dict[k].extra;
    return { key: k, label: name(k), value: v, first, pub, delay: pub && first ? days(pub, first) : null };
  });
  card("c-vulns", "Vulnerabilities behind the most attacks", "CVEs reported as exploited in an attack.",
    (b) => bars(b, vulnRows.map((d) => ({ ...d, extra: d.delay != null ? `first attack ${d.delay} days after publication` : null }))),
    () => ({ head: ["CVE", "Attacks", "Published", "First attack", "Days"], rows: vulnRows.map((d) => [d.label, d.value, d.pub, d.first, d.delay]), numeric: [1, 4] }),
    `${pct(R.filter((r) => r.vulns.length).length, n)} of attacks name a vulnerability. Days: from the CVE's publication to the first attack seen here.`);
  const entry = countBy(R, "entry", true).slice(0, 10);
  card("c-entry", "Entry points", "How the attackers got in, where reported.",
    (b) => bars(b, entry.map(([k, v]) => ({ label: name(k), value: v }))),
    () => ({ head: ["Entry point", "Attacks"], rows: entry.map(([k, v]) => [name(k), v]), numeric: [1] }),
    `${pct(R.filter((r) => r.entry.length).length, n)} of attacks report an entry point.`);

  // Q3
  const inView = new Set(R.map((r) => r.id));
  const camps = DATA.campaigns.map((c) => ({ ...c, here: c.attacks.filter((a) => inView.has(a)).length })).filter((c) => c.here).slice(0, 50);
  card("c-campaigns", "Proposed campaigns", "Attacks linked by a rule: the same vulnerability and group within 30 days, or a shared supplier. Proposals for review, not reported facts.",
    (b) => camps.length ? b.append(tableView({ head: ["Campaign", "Attacks here", "All attacks", "Rule", "Evidence"],
      rows: camps.map((c) => [c.name || c.id, c.here, c.attacks.length, c.rules.join(", "), c.grade]), numeric: [1, 2] })) : empty(b, "No proposed campaign in this selection."),
    null);

  // Q4
  const techs = countBy(R, "techniques", true).slice(0, 15);
  const tf = $("f-type").value;
  card("c-techniques", "Most common techniques", tf ? `MITRE ATT&CK techniques in ${name(tf).toLowerCase()} attacks.` : "MITRE ATT&CK techniques; choose a type above to compare types.",
    (b) => bars(b, techs.map(([k, v]) => ({ label: techLabel(k), value: v })), { labelWidth: 230 }),
    () => ({ head: ["Technique", "Attacks"], rows: techs.map(([k, v]) => [techLabel(k), v]), numeric: [1] }),
    `${pct(R.filter((r) => r.techniques.length).length, n)} of attacks report a technique.`);
  const types = countBy(R, "types", true);
  card("c-types", "Types of attack", "An attack can have several types (ADR 0010).",
    (b) => bars(b, types.map(([k, v]) => ({ label: name(k), value: v, key: k })), { onClick: (d) => { $("f-type").value = d.key; apply(); } }),
    () => ({ head: ["Type", "Attacks"], rows: types.map(([k, v]) => [name(k), v]), numeric: [1] }));

  // Q5
  const fields = [["records", "Records leaked"], ["downtime_days", "Downtime"], ["ransom_usd", "Ransom demanded"], ["ransom_paid_usd", "Ransom paid"], ["disclosed", "Disclosure date"], ["techniques", "Technique"], ["groups", "Attacker group"]];
  const known = fields.map(([k, label]) => ({ label, value: R.filter((r) => Array.isArray(r[k]) ? r[k].length : r[k] != null).length, total: n }));
  card("c-known", "How much is known", "Share of attacks in this selection where each field is reported.",
    (b) => meters(b, known), () => ({ head: ["Field", "Known", "Of"], rows: known.map((d) => [d.label, d.value, d.total]), numeric: [1, 2] }),
    "Impact is rarely reported; the figures beside cover only the attacks where it is.");
  const bySector = countBy(R, "sector").slice(0, 12).map(([s, v]) => {
    const rs = R.filter((r) => r.sector === s), nums = (k) => rs.map((r) => r[k]).filter((x) => x != null);
    return [name(s), v, nums("records").length ? compact.format(nums("records").reduce((a, b) => a + b, 0)) : null,
      nums("downtime_days").length ? median(nums("downtime_days")) : null, nums("ransom_usd").length ? "$" + compact.format(median(nums("ransom_usd"))) : null,
      `${nums("records").length}/${nums("downtime_days").length}/${nums("ransom_usd").length}`];
  });
  card("c-impact", "Impact by sector", "Where reported. Known for: records / downtime / ransom.",
    (b) => b.append(tableView({ head: ["Sector", "Attacks", "Records leaked", "Median downtime (days)", "Median ransom", "Known for"], rows: bySector, numeric: [1, 2, 3, 4] })), null);

  // Q6
  const delays = new Map();
  for (const r of R) if (r.date_kind === "attack" && r.date && r.disclosed && r.country) {
    const d = days(r.date, r.disclosed);
    if (d >= 0) (delays.get(r.country) || delays.set(r.country, []).get(r.country)).push(d);
  }
  const delayRows = [...delays.entries()].filter(([, v]) => v.length >= 3).map(([c, v]) => ({ label: country(c), value: median(v), unit: "days (median)", extra: `${v.length} attacks`, n: v.length }))
    .sort((a, b) => b.value - a.value).slice(0, 20);
  card("c-delay", "Days from attack to public disclosure", "Median per country, where both dates are reported (countries with at least 3 such attacks).",
    (b) => bars(b, delayRows), () => ({ head: ["Country", "Median days", "Attacks"], rows: delayRows.map((d) => [d.label, d.value, d.n]), numeric: [1, 2] }),
    `Both dates are known for ${pct([...delays.values()].reduce((a, v) => a + v.length, 0), n)} of attacks.`);

  // Q7
  const aiRows = R.filter((r) => r.ai_agents || r.swarm.length).slice(0, 100);
  card("c-ai", "Attacks with AI agents", "Where a source reports AI agents: how many, the human role, who directed them, and how strong the evidence is.",
    (b) => aiRows.length ? b.append(tableView({ head: ["Date", "Victim", "Agents", "Human role", "Directed by", "Evidence"],
      rows: aiRows.map((r) => [r.date, victimLabel(r), name(r.ai_agents), name(r.human_role), name(r.directed_by), r.ai_grade]) })) : empty(b, "No attack with AI involvement in this selection."),
    null, "The cases found so far are checked against their original reports one by one; see the methods page.");

  explorer();
}

// the last full month of the selection and its change on the month before; the current month counts as "so far"
function monthName(key) { return new Date(key + "-01T00:00:00Z").toLocaleDateString("en", { month: "long", year: "numeric", timeZone: "UTC" }); }
function shiftMonth(key, by) { const d = new Date(key + "-01T00:00:00Z"); d.setUTCMonth(d.getUTCMonth() + by); return d.toISOString().slice(0, 7); }
function headline(R) {
  const f = readFilters(), latest = (DATA.meta.last_date || new Date().toISOString()).slice(0, 7);
  const current = f.to >= +latest.slice(0, 4) ? latest : null;  // a month still running
  const full = current ? shiftMonth(current, -1) : `${f.to}-12`, before = shiftMonth(full, -1);
  const count = (k) => R.filter((r) => r.date && r.date.startsWith(k)).length;
  const v = count(full), p = count(before);
  const change = p ? Math.round((100 * (v - p)) / p) : null;
  const prev = monthName(before).split(" ")[0];
  const parts = [change == null ? `none in ${prev}` : change ? `${change > 0 ? "up" : "down"} ${Math.abs(change)}% on ${prev}` : `as many as in ${prev}`];
  if (current) parts.push(`${fmt.format(count(current))} so far in ${monthName(current).split(" ")[0]}`);
  parts.push(`${fmt.format(R.length)} in this selection`);
  return { label: `Attacks in ${monthName(full)}, the last full month`, value: v, sub: parts.join(" · ") };
}

function tile(label, value, sub, hero) {
  return el("div", { class: "tile" + (hero ? " hero" : "") }, el("div", { class: "label", text: label }), el("div", { class: "value", text: value }), el("div", { class: "sub", text: sub }));
}

// ------------------------------------------------------------------ explorer and details

let page = 0, search = "";
function explorer() {
  const fig = $("c-explorer");
  const q = search.toLowerCase();
  const rows = q ? VIEW.filter((r) => [victimLabel(r), ...r.groups.map(name), ...r.vulns.map(name)].join(" ").toLowerCase().includes(q)) : VIEW;
  const per = 50, pages = Math.max(1, Math.ceil(rows.length / per));
  page = Math.min(page, pages - 1);
  const input = el("input", { type: "search", placeholder: "Search victim, group or CVE", value: search, "aria-label": "Search attacks" });
  input.addEventListener("input", debounce(() => { search = input.value; page = 0; explorer(); const i = fig.querySelector("input"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }, 250));
  const tbody = el("tbody");
  for (const r of rows.slice(page * per, page * per + per)) {
    const tr = el("tr", { class: "click", tabindex: "0" },
      el("td", { class: "n", text: r.date || "–" }),
      el("td", {}, el("span", { class: "victim" }, r.logo ? el("img", { src: logoUrl(r.logo), alt: "", loading: "lazy" }) : el("span", { class: "glyph", "aria-hidden": "true", text: (name(r.sector) || "?").slice(0, 2) }),
        el("span", { class: r.named ? null : "anon", text: victimLabel(r) }))),
      el("td", { text: r.types.map(name).join(", ") || "–" }),
      el("td", { text: r.groups.map(name).join(", ") || "–" }),
      el("td", {}, r.victim_grade ? el("span", { class: "grade " + r.victim_grade, text: r.victim_grade }) : "–"),
      el("td", { class: "n", text: r.sources }));
    tr.addEventListener("click", () => detail(r));
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") detail(r); });
    tbody.append(tr);
  }
  const prev = el("button", { type: "button", class: "toggle", text: "Previous", disabled: page === 0 ? "" : null, onclick: () => { page--; explorer(); } });
  const next = el("button", { type: "button", class: "toggle", text: "Next", disabled: page >= pages - 1 ? "" : null, onclick: () => { page++; explorer(); } });
  fig.replaceChildren(el("div", { class: "head" }, el("div", {}, el("h3", { text: "Attack explorer" }), el("p", { class: "sub", text: "Click an attack for its facts, sources and evidence." }))),
    el("div", { class: "explorer-tools" }, input, el("span", { class: "note", text: `${fmt.format(rows.length)} attacks` })),
    rows.length ? el("div", { class: "tablewrap" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, ["Date", "Victim", "Type", "Group", "Evidence for the victim", "Sources"].map((h, i) => el("th", { class: i === 0 || i === 5 ? "n" : null, text: h })))), tbody)) : el("p", { class: "empty", text: "No attack matches." }),
    el("div", { class: "pager" }, prev, `Page ${page + 1} of ${pages}`, next));
}
function logoUrl(path) { return /^logos\/[\w.-]+$/.test(path) ? (CFG.logos || "") + path : ""; }

async function sparql(query) {
  const r = await fetch(CFG.sparql, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/sparql-results+json" }, body: new URLSearchParams({ query }) });
  if (!r.ok) throw new Error(`SPARQL ${r.status}`);
  return (await r.json()).results.bindings.map((b) => Object.fromEntries(Object.entries(b).map(([k, v]) => [k, v.value])));
}
function setHash(h) { try { history.replaceState(null, "", location.pathname + location.search + (h ? "#" + h : "")); } catch { /* sandboxed viewers */ } }
function closeDetail() { $("detail").hidden = true; setHash(""); }
async function detail(r) {
  const box = $("detail"), body = $("detail-body");
  setHash("attack=" + encodeURIComponent(r.id));
  const copy = el("button", { type: "button", class: "toggle", text: "Copy link" });
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(location.href); copy.textContent = "Link copied"; } catch { copy.textContent = location.href; }
  });
  const caveat = r.victim_grade === "claimed" || r.victim_grade === "speculative"
    ? el("p", { class: "caveat", text: r.victim_grade === "claimed" ? "Not confirmed: only the attackers' claim, listed on a leak site." : "Not confirmed: the sources only suspect it." }) : null;
  body.replaceChildren(...[el("h3", { text: victimLabel(r) }), el("p", { class: "sub", text: [r.date, r.types.map(name).join(", "), r.groups.map(name).join(", ")].filter(Boolean).join(" · ") }),
    caveat, el("p", {}, copy), el("p", { class: "note", text: "Loading the claims…" })].filter(Boolean));
  box.hidden = false;
  $("detail-close").focus();
  const iri = DATA.meta.id_base + r.id;
  if (!/^[\w:/.#-]+$/.test(iri)) return;
  const q = `PREFIX cy: <${DATA.meta.id_base.replace(/id\/$/, "ns#")}> PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?p ?o ?oname ?grade ?speaker ?src ?srcname ?url ?quote ?date WHERE {
  GRAPH ?c { <${iri}> ?p ?o } ?c cy:evidenceGrade ?grade ; cy:source ?src .
  OPTIONAL { ?c cy:speaker ?speaker } OPTIONAL { ?c cy:quote ?quote } OPTIONAL { ?o rdfs:label|cy:nameMentioned ?oname }
  OPTIONAL { ?src rdfs:label ?srcname } OPTIONAL { ?src cy:url ?url } OPTIONAL { ?c cy:retrieved ?date }
} LIMIT 300`;
  let rows;
  try { if (!CFG.sparql) throw new Error("no endpoint"); rows = await sparql(q); } catch (e) {
    body.lastChild.textContent = "The claims could not be loaded (the SPARQL endpoint is not reachable from this page)."; return;
  }
  body.lastChild.remove();
  const byFact = new Map();
  for (const x of rows) {
    const p = x.p.split(/[#/]/).pop(), o = x.oname || (x.o.startsWith(DATA.meta.vocab_base) ? name(x.o.slice(DATA.meta.vocab_base.length))
      : x.o.includes("/anon/") ? "not named (only a leak site lists it)" : x.o.split("/").pop());
    const key = p + "|" + o;
    (byFact.get(key) || byFact.set(key, { p, o, claims: [] }).get(key)).claims.push(x);
  }
  for (const f of byFact.values()) {
    const div = el("div", { class: "claim" }, el("strong", { text: `${f.p}: ${f.o}` }));
    for (const c of f.claims) {
      const g = c.grade.split("/").pop();
      const src = c.url && /^https?:\/\//.test(c.url) ? el("a", { href: c.url, rel: "noopener nofollow", target: "_blank", text: c.srcname || c.url }) : el("span", { text: c.srcname || "source withheld" });
      div.append(el("div", {}, el("span", { class: "grade " + g, text: g }), " ", c.speaker ? c.speaker.split("/").pop() + " · " : "", src, c.date ? ` (retrieved ${c.date.slice(0, 10)})` : ""));
      if (c.quote) div.append(el("p", { class: "q", text: "“" + c.quote + "”" }));
    }
    body.append(div);
  }
  if (!byFact.size) body.append(el("p", { class: "note", text: "No claims found for this attack." }));
}

// ------------------------------------------------------------------ ask

async function setupAsk() {
  if (!CFG.ask) {  // GitHub Pages: sign-in and asking happen on the Space
    const box = $("ask").querySelector(".ask");
    box.replaceChildren(CFG.askPage ? el("p", {}, "The graph agent runs on the project's Hugging Face Space: ", el("a", { href: CFG.askPage, text: "ask it there" }), ".")
      : el("p", { class: "note", text: "The graph agent is not available in this preview." }));
    return;
  }
  $("login").href = CFG.login;
  try {
    const me = await (await fetch(CFG.me, { credentials: "include" })).json();
    if (me.user) $("ask-who").textContent = me.invited ? `Signed in as ${me.user}; ${me.left_today} questions left today.` : `Signed in as ${me.user}, who is not on the invite list: use your own Hugging Face token.`;
  } catch { /* the page is served without the agent (GitHub Pages): asking still works with the Space's address */ }
  $("ask-go").addEventListener("click", async () => {
    const out = $("ask-out"), key = $("ask-key").value.trim(), question = $("ask-q").value.trim();
    if (!question) return;
    out.textContent = "Searching the graph… (this can take a minute)";
    try {
      const r = await fetch(CFG.ask, { method: "POST", credentials: "include", headers: Object.assign({ "Content-Type": "application/json" }, key ? { "X-HF-Token": key } : {}), body: JSON.stringify({ question }) });
      const d = await r.json();
      if (!r.ok) { out.textContent = d.error || `Error ${r.status}`; return; }
      out.replaceChildren(...[el("p", { text: d.answer || "(no answer)" }),
        el("p", { class: "note" }, "Evidence: ", d.grade ? el("span", { class: "grade " + d.grade, text: d.grade }) : "not stated", ` · ${d.steps} steps, ${d.seconds} s`),
        d.citations && d.citations.length ? el("details", {}, el("summary", { text: `${d.citations.length} citations` }), el("ul", {}, d.citations.map((c) => el("li", { text: c })))) : null,
        d.error ? el("p", { class: "note", text: d.error }) : null].filter(Boolean));
    } catch (e) { out.textContent = "The agent is not reachable from this page."; }
  });
}

// ------------------------------------------------------------------ start

// attacks.json, format 2 (views.encode): column by column; few-valued columns as indexes into their values
function decodeRows(a) {
  const cols = Object.entries(a.columns).map(([c, e]) => [c,
    "c" in e ? () => e.c : "v" in e ? (k) => e.v[e.i[k]] : e.prefix ? (k) => e.prefix + e.a[k] : (k) => e.a[k]]);
  return Array.from({ length: a.n }, (_, k) => Object.fromEntries(cols.map(([c, f]) => [c, f(k)])));
}

async function main() {
  document.body.classList.add("loading");
  try {
    const get = async (f) => { const r = await fetch(CFG.data + f); if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.json(); };
    const [attacks, campaigns, meta] = await Promise.all([get("attacks.json"), get("campaigns.json"), get("meta.json")]);
    WORLD = await fetch("world.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
    DATA = { rows: decodeRows(attacks), dict: attacks.dict, campaigns, meta };
  } catch (e) {
    $("meta").textContent = "The data could not be loaded: " + e.message;
    document.body.classList.remove("loading");
    return;
  }
  const m = DATA.meta;
  if (CFG.notice) $("meta").before(el("p", { class: "notice", text: CFG.notice }));
  $("meta").textContent = `${fmt.format(m.attacks)} attacks from ${m.first_date || "?"} to ${m.last_date || "?"}, ${fmt.format(m.named_victims)} with a named victim. Updated ${m.generated.slice(0, 10)}.`;
  if (CFG.sparql) $("sparql-link").href = CFG.sparql; else $("sparql-link").remove();
  setupFilters();
  apply();
  setupAsk();
  $("detail-close").addEventListener("click", closeDetail);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("detail").hidden) closeDetail(); });
  const linked = decodeURIComponent((location.hash.match(/^#attack=(.+)$/) || [])[1] || "");
  const row = linked && DATA.rows.find((r) => r.id === linked);
  if (row) detail(row);
  let w = innerWidth;
  addEventListener("resize", debounce(() => { if (Math.abs(innerWidth - w) > 40) { w = innerWidth; renderAll(); } }, 200));
  document.body.classList.remove("loading");
}
main();
