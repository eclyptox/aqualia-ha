/*
 * Aqualia dashboard cards for Home Assistant.
 *
 * Served by the aqualia integration itself (no HACS frontend repo, no
 * resource to add by hand).  Three cards share one data layer:
 *
 *   custom:aqualia-card          full panel: gauge, tiles, 30-day chart, invoice
 *   custom:aqualia-compact-card  one row: gauge, daily figure, sparkline
 *   custom:aqualia-invoice-card  latest invoice, due countdown, history
 *
 * Entities are found through the entity registry (platform + translation_key
 * of the chosen device), so they work whatever the entity_ids or the
 * language the integration was set up in.  Plain custom elements, no
 * build step and no external imports.
 */

const CARD_VERSION = "0.3.0";
const PLATFORM = "aqualia";

const KEYS = [
  "last_value",
  "today_consumption",
  "monthly_total",
  "daily_normalized",
  "avg_daily_30d",
  "ratio_vs_avg",
  "days_since_reading",
  "reading_gap_days",
  "last_reading_date",
  "total_consumption",
  "latest_invoice_amount",
  "latest_invoice_due_date",
  "pending_invoice_amount",
  "avg_invoice_amount",
  "water_price_per_m3",
];

const I18N = {
  es: {
    water: "Agua",
    meter: "Contador Aqualia",
    per_day: "L/día",
    estimated_daily: "Consumo diario estimado",
    vs_avg: "frente a tu media",
    level_low: "Por debajo de lo habitual",
    level_normal: "En tu media",
    level_high: "Por encima de lo habitual",
    level_very_high: "Muy por encima de lo habitual",
    level_unknown: "Sin media todavía",
    this_month: "Este mes",
    avg30: "Media 30 días",
    odometer: "Contador",
    price: "Precio medio",
    approx_cost: "≈ {cost}",
    read_today: "Lectura de hoy",
    read_yesterday: "Lectura de ayer",
    read_days: "Lectura de hace {n} días",
    stale: "Sin lecturas desde hace {n} días",
    no_reading: "Sin lecturas",
    api_error: "Aqualia no responde · últimos datos",
    batched: "Lectura agrupada de {n} días",
    covers_one: "Última lectura {v}",
    chart_title: "Últimos {n} días",
    estimated: "Repartido de una lectura agrupada",
    average: "Media",
    no_data: "Sin dato",
    peak: "Pico",
    invoice: "Última factura",
    invoice_title: "Factura del agua",
    vs_avg_short: "vs tu media",
    due_in: "Vence en {n} días",
    due_tomorrow: "Vence mañana",
    due_today: "Vence hoy",
    overdue: "Venció hace {n} días",
    due_on: "Vencimiento {d}",
    pending: "Pendiente",
    all_paid: "Al día",
    unpaid: "Pendiente de pago",
    history: "Histórico",
    avg_invoice: "Media {v}",
    no_invoice: "Sin facturas todavía",
    no_device:
      "No se encuentra ningún contador de Aqualia. Comprueba que la integración está configurada.",
    pick_device: "Contador",
    title: "Título",
    show_chart: "Gráfica de consumo",
    show_invoice: "Factura",
    show_tiles: "Indicadores",
    chart_days: "Días en la gráfica",
    m3: "m³",
  },
  en: {
    water: "Water",
    meter: "Aqualia meter",
    per_day: "L/day",
    estimated_daily: "Estimated daily use",
    vs_avg: "vs your average",
    level_low: "Below your usual",
    level_normal: "Right on your average",
    level_high: "Above your usual",
    level_very_high: "Well above your usual",
    level_unknown: "No average yet",
    this_month: "This month",
    avg30: "30-day average",
    odometer: "Meter",
    price: "Average price",
    approx_cost: "≈ {cost}",
    read_today: "Read today",
    read_yesterday: "Read yesterday",
    read_days: "Read {n} days ago",
    stale: "No readings for {n} days",
    no_reading: "No readings",
    api_error: "Aqualia unreachable · last known data",
    batched: "Batched reading over {n} days",
    covers_one: "Last reading {v}",
    chart_title: "Last {n} days",
    estimated: "Spread from a batched reading",
    average: "Average",
    no_data: "No data",
    peak: "Peak",
    invoice: "Latest invoice",
    invoice_title: "Water bill",
    vs_avg_short: "vs average",
    due_in: "Due in {n} days",
    due_tomorrow: "Due tomorrow",
    due_today: "Due today",
    overdue: "{n} days overdue",
    due_on: "Due {d}",
    pending: "Pending",
    all_paid: "Paid up",
    unpaid: "Awaiting payment",
    history: "History",
    avg_invoice: "Average {v}",
    no_invoice: "No invoices yet",
    no_device: "No Aqualia meter found. Check that the integration is set up.",
    pick_device: "Meter",
    title: "Title",
    show_chart: "Consumption chart",
    show_invoice: "Invoice",
    show_tiles: "Tiles",
    chart_days: "Days in chart",
    m3: "m³",
  },
};

const DAY_MS = 86400000;
let uidSeq = 0;

// ── helpers ──────────────────────────────────────────────────────────────────

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );

const num = (stateObj) => {
  if (!stateObj) return null;
  const value = parseFloat(stateObj.state);
  return Number.isFinite(value) ? value : null;
};

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());

const daysBetween = (from, to) => Math.round((startOfDay(to) - startOfDay(from)) / DAY_MS);

const parseDay = (iso) => {
  const [y, m, d] = String(iso).split("-").map(Number);
  return new Date(y, m - 1, d);
};

/** Ratio → visual level.  Thresholds tuned for daily household use. */
const levelOf = (ratio) => {
  if (ratio == null) return "unknown";
  if (ratio < 85) return "low";
  if (ratio <= 115) return "normal";
  if (ratio <= 145) return "high";
  return "very_high";
};

// ── shared styles ────────────────────────────────────────────────────────────

const STYLES = `
  :host {
    --aq-accent: #0a84ff;
    --aq-accent-2: #38bdf8;
    --aq-deep: #1d4ed8;
    --aq-good: #10b981;
    --aq-warn: #f59e0b;
    --aq-bad: #ef4444;
    --aq-fg: var(--primary-text-color, #0f172a);
    --aq-muted: var(--secondary-text-color, #64748b);
    --aq-line: var(--divider-color, rgba(127, 127, 127, 0.18));
    --aq-tint: color-mix(in srgb, var(--aq-fg) 4%, transparent);
    --aq-tint-strong: color-mix(in srgb, var(--aq-fg) 7%, transparent);
    --aq-radius: var(--ha-card-border-radius, 16px);
    display: block;
  }
  :host([data-level="high"]) { --aq-accent: #f59e0b; --aq-accent-2: #fbbf24; --aq-deep: #d97706; }
  :host([data-level="very_high"]) { --aq-accent: #ef4444; --aq-accent-2: #fb7185; --aq-deep: #b91c1c; }
  :host([data-level="low"]) { --aq-accent: #0ea5a4; --aq-accent-2: #5eead4; --aq-deep: #0f766e; }

  ha-card, .card {
    position: relative;
    overflow: hidden;
    border-radius: var(--aq-radius);
    color: var(--aq-fg);
    font-variant-numeric: tabular-nums;
    isolation: isolate;
    container-type: inline-size;
  }
  .glow {
    position: absolute; inset: -40% -20% auto auto; width: 70%; aspect-ratio: 1;
    background: radial-gradient(closest-side, color-mix(in srgb, var(--aq-accent) 22%, transparent), transparent);
    pointer-events: none; z-index: -1; transition: background .6s ease;
  }
  .wrap { padding: 18px 18px 16px; display: grid; gap: 16px; }
  .compact .wrap { padding: 12px 14px; }

  header { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .badge {
    flex: none; width: 34px; height: 34px; border-radius: 11px; display: grid; place-items: center;
    background: linear-gradient(145deg, var(--aq-accent-2), var(--aq-deep));
    box-shadow: 0 6px 16px -6px color-mix(in srgb, var(--aq-accent) 70%, transparent);
    color: #fff;
  }
  .badge svg { width: 18px; height: 18px; }
  .titles { min-width: 0; flex: 1; }
  .title { font-size: 1.05rem; font-weight: 600; letter-spacing: -0.01em; line-height: 1.2; }
  .subtitle { font-size: .78rem; color: var(--aq-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  .chip {
    display: inline-flex; align-items: center; gap: 6px; flex: none;
    padding: 4px 10px; border-radius: 999px; font-size: .74rem; font-weight: 500;
    background: var(--aq-tint-strong); color: var(--aq-fg); white-space: nowrap;
  }
  .chip .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--aq-good);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--aq-good) 25%, transparent); }
  .chip.warn .dot { background: var(--aq-warn); box-shadow: 0 0 0 3px color-mix(in srgb, var(--aq-warn) 25%, transparent); }
  .chip.bad .dot { background: var(--aq-bad); box-shadow: 0 0 0 3px color-mix(in srgb, var(--aq-bad) 25%, transparent); }
  .chip.solid-good { background: color-mix(in srgb, var(--aq-good) 16%, transparent); color: color-mix(in srgb, var(--aq-good) 80%, var(--aq-fg)); }
  .chip.solid-warn { background: color-mix(in srgb, var(--aq-warn) 18%, transparent); color: color-mix(in srgb, var(--aq-warn) 75%, var(--aq-fg)); }
  .chip.solid-bad { background: color-mix(in srgb, var(--aq-bad) 16%, transparent); color: color-mix(in srgb, var(--aq-bad) 80%, var(--aq-fg)); }

  /* hero */
  .hero { display: grid; grid-template-columns: auto 1fr; gap: 18px; align-items: center; }
  .gauge { width: 124px; height: 124px; cursor: pointer; filter: drop-shadow(0 10px 18px color-mix(in srgb, var(--aq-accent) 28%, transparent)); }
  .compact .gauge { width: 64px; height: 64px; filter: none; }
  .gauge .shell { fill: var(--ha-card-background, var(--card-background-color, #fff)); stroke: color-mix(in srgb, var(--aq-accent) 30%, var(--aq-line)); stroke-width: 2; }
  .gauge .pool { fill: var(--aq-tint); }
  .gauge .wave { animation: aq-wave 6s linear infinite; }
  .gauge .wave.back { animation-duration: 9s; animation-direction: reverse; opacity: .45; }
  .gauge .level { transition: transform 1.2s cubic-bezier(.2,.8,.2,1); }
  .gauge text { font-weight: 700; letter-spacing: -0.02em; text-anchor: middle; dominant-baseline: central; }
  .gauge .t-dark { fill: var(--aq-fg); }
  .gauge .t-light { fill: #fff; }
  .gauge .t-unit { font-size: 11px; font-weight: 600; opacity: .8; }
  @keyframes aq-wave { from { transform: translateX(0); } to { transform: translateX(-60px); } }

  .figure { display: grid; gap: 4px; min-width: 0; }
  .eyebrow { font-size: .74rem; color: var(--aq-muted); text-transform: uppercase; letter-spacing: .06em; font-weight: 600; }
  .big { font-size: 2.6rem; font-weight: 700; letter-spacing: -0.035em; line-height: 1; display: flex; align-items: baseline; gap: 6px; cursor: pointer; }
  .big small { font-size: .95rem; font-weight: 600; color: var(--aq-muted); letter-spacing: 0; }
  .compact .big { font-size: 1.6rem; }
  .delta { display: inline-flex; align-items: center; gap: 6px; font-size: .84rem; color: var(--aq-muted); flex-wrap: wrap; }
  .delta b { font-weight: 700; color: var(--aq-deep); }
  :host([data-level="low"]) .delta b { color: var(--aq-good); }
  .note { font-size: .76rem; color: var(--aq-muted); }

  /* tiles */
  .tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  @container (min-width: 560px) { .tiles { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .tile {
    background: var(--aq-tint); border-radius: 14px; padding: 12px 12px 11px; display: grid; gap: 4px;
    cursor: pointer; transition: background .2s ease, transform .2s ease; min-width: 0; align-content: start;
  }
  .tile:hover { background: var(--aq-tint-strong); transform: translateY(-1px); }
  .tile .k { font-size: .72rem; color: var(--aq-muted); display: flex; align-items: center; gap: 6px; }
  .tile .k svg { width: 14px; height: 14px; opacity: .8; }
  .tile .v { font-size: 1.22rem; font-weight: 650; letter-spacing: -0.02em; white-space: nowrap; }
  .tile .v small { font-size: .74rem; font-weight: 500; color: var(--aq-muted); margin-left: 2px; }
  .tile .s { font-size: .72rem; color: var(--aq-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  /* chart */
  .section-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
  .section-head h3 { margin: 0; font-size: .86rem; font-weight: 600; }
  .legend { display: flex; gap: 12px; font-size: .7rem; color: var(--aq-muted); }
  .legend i { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; background: var(--aq-accent); }
  .legend i.est { background: repeating-linear-gradient(135deg, var(--aq-accent) 0 2px, transparent 2px 4px); outline: 1px solid color-mix(in srgb, var(--aq-accent) 50%, transparent); }
  .legend i.avg { height: 0; border-top: 2px dashed var(--aq-muted); border-radius: 0; background: none; vertical-align: 2px; }
  .chart { position: relative; margin-top: 8px; touch-action: pan-y; }
  .chart svg { display: block; width: 100%; height: 140px; overflow: visible; }
  .chart .bar { transition: opacity .2s ease; }
  .chart:hover .bar { opacity: .55; }
  .chart .bar.on { opacity: 1; }
  .chart .avg { stroke: var(--aq-muted); stroke-width: 1.2; stroke-dasharray: 4 4; vector-effect: non-scaling-stroke; }
  .chart .grid { stroke: var(--aq-line); stroke-width: 1; vector-effect: non-scaling-stroke; }
  .axis { display: flex; justify-content: space-between; font-size: .68rem; color: var(--aq-muted); margin-top: 6px; }
  .tip {
    position: absolute; top: 0; transform: translate(-50%, calc(-100% - 6px)); pointer-events: none;
    background: color-mix(in srgb, var(--aq-fg) 88%, transparent); color: var(--ha-card-background, #fff);
    padding: 6px 9px; border-radius: 9px; font-size: .74rem; white-space: nowrap; opacity: 0;
    transition: opacity .15s ease; box-shadow: 0 8px 20px -8px rgba(0,0,0,.5); z-index: 2;
  }
  .tip b { font-size: .86rem; }
  .tip.show { opacity: 1; }

  /* invoice */
  .invoice { display: grid; gap: 12px; }
  .inv-main { display: flex; align-items: center; gap: 14px; }
  .ring { width: 58px; height: 58px; flex: none; }
  .ring .track { stroke: var(--aq-tint-strong); }
  .ring .arc { transition: stroke-dashoffset 1s cubic-bezier(.2,.8,.2,1); }
  .ring text { font-size: 15px; font-weight: 700; text-anchor: middle; dominant-baseline: central; fill: var(--aq-fg); }
  .ring .lbl { font-size: 7px; font-weight: 600; fill: var(--aq-muted); letter-spacing: .05em; }
  .inv-amount { font-size: 1.7rem; font-weight: 700; letter-spacing: -0.03em; line-height: 1.05; cursor: pointer; }
  .inv-meta { font-size: .78rem; color: var(--aq-muted); display: flex; gap: 4px 10px; align-items: center; flex-wrap: wrap; margin-top: 6px; }
  .inv-side { margin-left: auto; text-align: right; display: grid; gap: 6px; justify-items: end; }
  .bars { display: flex; align-items: flex-end; gap: 6px; height: 64px; }
  .bars .col { flex: 1; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 4px; }
  .bars .amt { font-size: .62rem; color: var(--aq-muted); white-space: nowrap; }
  .bars .b { width: min(26px, 70%); border-radius: 7px 7px 3px 3px; background: color-mix(in srgb, var(--aq-accent) 22%, transparent); min-height: 4px; transition: background .2s; }
  .bars .b.last { background: linear-gradient(180deg, var(--aq-accent-2), var(--aq-accent)); }
  .bars .b.unpaid { background: color-mix(in srgb, var(--aq-warn) 55%, transparent); }
  .bars .b:hover { background: color-mix(in srgb, var(--aq-accent) 45%, transparent); }
  .bars-axis { display: flex; gap: 6px; font-size: .62rem; color: var(--aq-muted); }
  .bars-axis span { flex: 1; text-align: center; white-space: nowrap; overflow: hidden; text-overflow: clip; }

  .divider { height: 1px; background: var(--aq-line); margin: 0 -18px; }
  .empty { padding: 20px; color: var(--aq-muted); font-size: .9rem; display: flex; gap: 12px; align-items: center; }

  /* compact */
  .row { display: grid; grid-template-columns: auto 1fr auto; gap: 14px; align-items: center; }
  .spark { width: 110px; height: 44px; overflow: visible; }

  .fade { animation: aq-in .5s cubic-bezier(.2,.8,.2,1) both; }
  .fade:nth-child(2) { animation-delay: .04s; } .fade:nth-child(3) { animation-delay: .08s; }
  .fade:nth-child(4) { animation-delay: .12s; } .fade:nth-child(5) { animation-delay: .16s; }
  @keyframes aq-in { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }

  @media (prefers-reduced-motion: reduce) {
    .gauge .wave, .fade { animation: none; }
    .gauge .level, .ring .arc { transition: none; }
  }
  @container (max-width: 340px) { .hero { grid-template-columns: 1fr; justify-items: start; } }
  @media (max-width: 380px) { .big { font-size: 2.1rem; } .gauge { width: 100px; height: 100px; } }
`;

// ── icons (Material Design Icons paths) ──────────────────────────────────────

const ICON = {
  water: "M12,20A6,6 0 0,1 6,14C6,10 12,3.25 12,3.25C12,3.25 18,10 18,14A6,6 0 0,1 12,20Z",
  calendar: "M19,19H5V8H19M16,1V3H8V1H6V3H5C3.89,3 3,3.89 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5C21,3.89 20.1,3 19,3H18V1M17,12H12V17H17V12Z",
  chart: "M16,11.78L20.24,4.45L21.97,5.45L16.74,14.5L10.23,10.75L5.46,19H22V21H2V3H4V17.54L9.5,8L16,11.78Z",
  meter: "M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M12,4A8,8 0 0,1 20,12C20,14.4 19,16.5 17.3,18C15.9,16.7 14,16 12,16C10,16 8.2,16.7 6.7,18C5,16.5 4,14.4 4,12A8,8 0 0,1 12,4M14,5.89C13.62,5.9 13.26,6.15 13.1,6.54L11.81,9.77L11.71,10C11,10.13 10.41,10.6 10.14,11.26C9.73,12.29 10.23,13.45 11.26,13.86C12.29,14.27 13.45,13.77 13.86,12.74C14.12,12.08 14,11.32 13.57,10.76L13.67,10.5L14.96,7.29L14.97,7.26C15.17,6.75 14.92,6.17 14.41,5.96C14.28,5.91 14.15,5.89 14,5.89Z",
  euro: "M15,18.5C12.49,18.5 10.32,17.08 9.24,15H15L16,13H8.58C8.53,12.67 8.5,12.34 8.5,12C8.5,11.66 8.53,11.33 8.58,11H15L16,9H9.24C10.32,6.92 12.5,5.5 15,5.5C16.61,5.5 18.09,6.09 19.23,7.07L21,5.3C19.41,3.87 17.3,3 15,3C11.08,3 7.76,5.5 6.52,9H3L2,11H6.06C6.02,11.33 6,11.66 6,12C6,12.34 6.02,12.67 6.06,13H3L2,15H6.52C7.76,18.5 11.08,21 15,21C17.31,21 19.41,20.13 21,18.7L19.22,16.93C18.09,17.91 16.62,18.5 15,18.5Z",
  receipt: "M3,22L4.5,20.5L6,22L7.5,20.5L9,22L10.5,20.5L12,22L13.5,20.5L15,22L16.5,20.5L18,22L19.5,20.5L21,22V2L19.5,3.5L18,2L16.5,3.5L15,2L13.5,3.5L12,2L10.5,3.5L9,2L7.5,3.5L6,2L4.5,3.5L3,2M18,9H6V7H18M18,13H6V11H18M18,17H6V15H18V17Z",
  alert: "M13,13H11V7H13M13,17H11V15H13M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2Z",
};

const svgIcon = (name) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="${ICON[name]}"/></svg>`;

// ── base element ─────────────────────────────────────────────────────────────

class AqualiaBaseCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._uid = `aq${++uidSeq}`;
    this._signature = "";
  }

  setConfig(config) {
    this._config = { ...this.constructor.defaults(), ...(config || {}) };
    this._signature = "";
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  get hass() {
    return this._hass;
  }

  static defaults() {
    return {};
  }

  // ── i18n / formatting ──

  get lang() {
    const language = this._hass?.locale?.language || this._hass?.language || "es";
    return language.split("-")[0];
  }

  t(key, vars = {}) {
    const dict = I18N[this.lang] || I18N.en;
    let text = dict[key] ?? I18N.en[key] ?? key;
    for (const [name, value] of Object.entries(vars)) text = text.replace(`{${name}}`, value);
    return text;
  }

  fmt(value, digits = 0) {
    if (value == null || !Number.isFinite(value)) return "—";
    return new Intl.NumberFormat(this._hass?.locale?.language || "es", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  }

  money(value) {
    if (value == null || !Number.isFinite(value)) return "—";
    return new Intl.NumberFormat(this._hass?.locale?.language || "es", {
      style: "currency",
      currency: "EUR",
    }).format(value);
  }

  date(value, options) {
    return new Intl.DateTimeFormat(this._hass?.locale?.language || "es", options).format(value);
  }

  // ── entity discovery ──

  _deviceId() {
    if (this._config.device_id) return this._config.device_id;
    const entities = this._hass?.entities || {};
    for (const entry of Object.values(entities)) {
      if (entry.platform === PLATFORM && entry.device_id) return entry.device_id;
    }
    return null;
  }

  _resolve() {
    const hass = this._hass;
    const found = {};
    const device = this._deviceId();
    for (const entry of Object.values(hass.entities || {})) {
      if (entry.platform !== PLATFORM || !entry.translation_key) continue;
      if (device && entry.device_id !== device) continue;
      if (!(entry.translation_key in found)) found[entry.translation_key] = entry.entity_id;
    }
    // Explicit overrides win (e.g. a template sensor standing in for one).
    Object.assign(found, this._config.entities || {});
    const states = {};
    for (const key of KEYS) states[key] = found[key] ? hass.states[found[key]] : undefined;
    this._ids = found;
    return states;
  }

  _moreInfo(key) {
    const entityId = this._ids?.[key];
    if (!entityId) return;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true })
    );
  }

  // ── render loop ──

  _render() {
    if (!this._hass || !this._config) return;
    const s = this._resolve();
    const signature =
      this.lang +
      KEYS.map((k) => (s[k] ? `${s[k].state}|${s[k].last_updated}` : "-")).join(",");
    if (signature === this._signature) return;
    this._signature = signature;

    const present = KEYS.some((k) => s[k]);
    const body = present
      ? this.template(s)
      : `<div class="empty">${svgIcon("alert")}<span>${esc(this.t("no_device"))}</span></div>`;
    this.shadowRoot.innerHTML = `<style>${STYLES}</style><ha-card class="${this.cardClass || ""}"><div class="glow"></div>${body}</ha-card>`;
    this.shadowRoot.querySelectorAll("[data-more]").forEach((el) => {
      el.addEventListener("click", () => this._moreInfo(el.dataset.more));
    });
    this.afterRender?.(s);
  }

  // ── shared fragments ──

  _metrics(s) {
    const ratio = num(s.ratio_vs_avg);
    const level = levelOf(ratio);
    this.dataset.level = level;
    return { ratio, level };
  }

  _freshness(s) {
    const total = s.total_consumption;
    if (total?.attributes?.api_error) {
      return `<span class="chip bad"><span class="dot"></span>${esc(this.t("api_error"))}</span>`;
    }
    const raw = s.last_reading_date?.state;
    const when = raw ? new Date(raw) : null;
    if (!when || Number.isNaN(when.getTime())) {
      return `<span class="chip warn"><span class="dot"></span>${esc(this.t("no_reading"))}</span>`;
    }
    const days = Math.max(0, daysBetween(when, new Date()));
    if (days > 7) {
      return `<span class="chip bad"><span class="dot"></span>${esc(this.t("stale", { n: days }))}</span>`;
    }
    const text =
      days === 0 ? this.t("read_today") : days === 1 ? this.t("read_yesterday") : this.t("read_days", { n: days });
    return `<span class="chip ${days > 3 ? "warn" : ""}" data-more="last_reading_date" title="${esc(
      this.date(when, { dateStyle: "full" })
    )}"><span class="dot"></span>${esc(text)}</span>`;
  }

  _header(s, title, subtitle, { icon = "water", chip = true } = {}) {
    return `<header class="fade">
      <div class="badge">${svgIcon(icon)}</div>
      <div class="titles"><div class="title">${esc(title)}</div><div class="subtitle">${esc(subtitle)}</div></div>
      ${chip ? this._freshness(s) : ""}
    </header>`;
  }

  /** Liquid gauge: fill = ratio vs the 30-day average (100 % = half full). */
  _gauge(ratio, { size = 124, label = true } = {}) {
    const id = this._uid;
    const fill = ratio == null ? 0.5 : clamp(ratio / 200, 0.08, 0.94);
    const top = 8 + (1 - fill) * 104; // circle spans y = 8…112
    const wave = "M0,0 Q15,-5 30,0 T60,0 T90,0 T120,0 T150,0 T180,0 T210,0 T240,0 V140 H0 Z";
    const text = ratio == null ? "—" : `${this.fmt(ratio)}`;
    const textEl = (cls) =>
      label
        ? `<text x="60" y="61" class="${cls}" font-size="30">${esc(text)}<tspan class="t-unit" dx="2" dy="-10">${
            ratio == null ? "" : "%"
          }</tspan></text>`
        : "";
    return `<svg class="gauge" viewBox="0 0 120 120" width="${size}" height="${size}" data-more="ratio_vs_avg" role="img"
        aria-label="${esc(this.t("vs_avg"))}: ${esc(text)} %">
      <defs>
        <clipPath id="${id}-c"><circle cx="60" cy="60" r="52"/></clipPath>
        <clipPath id="${id}-w"><rect x="0" y="${top + 1.5}" width="120" height="120"/></clipPath>
        <linearGradient id="${id}-g" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="var(--aq-accent-2)"/><stop offset="1" stop-color="var(--aq-deep)"/>
        </linearGradient>
      </defs>
      <circle cx="60" cy="60" r="57" class="shell"/>
      <g clip-path="url(#${id}-c)">
        <rect x="0" y="0" width="120" height="120" class="pool"/>
        <g class="level" style="transform: translateY(${top}px)">
          <g transform="translate(-30 2)"><path class="wave back" d="${wave}" fill="var(--aq-accent-2)"/></g>
          <path class="wave" d="${wave}" fill="url(#${id}-g)"/>
        </g>
        ${textEl("t-dark")}
        <g clip-path="url(#${id}-w)">${textEl("t-light")}</g>
      </g>
    </svg>`;
  }

  _invoiceBlock(s, { compact = false, eyebrow = true } = {}) {
    const amount = num(s.latest_invoice_amount);
    if (amount == null) {
      return `<div class="empty">${svgIcon("receipt")}<span>${esc(this.t("no_invoice"))}</span></div>`;
    }
    const attrs = s.latest_invoice_amount.attributes || {};
    const period = attrs.latest_invoice_period || "";
    const status = attrs.latest_invoice_status || "";
    const pending = num(s.pending_invoice_amount) ?? 0;
    const avg = num(s.avg_invoice_amount);
    const history = Array.isArray(attrs.invoice_history) ? attrs.invoice_history : [];

    // Due countdown ring: a full ring is a whole billing cycle (~60 days).
    const dueRaw = s.latest_invoice_due_date?.state;
    const due = dueRaw ? new Date(dueRaw) : null;
    const dueValid = due && !Number.isNaN(due.getTime());
    const daysLeft = dueValid ? daysBetween(new Date(), due) : null;
    let dueText = "";
    let tone = "good";
    if (dueValid) {
      if (pending > 0 && daysLeft < 0) {
        dueText = this.t("overdue", { n: -daysLeft });
        tone = "bad";
      } else if (pending > 0) {
        dueText =
          daysLeft === 0 ? this.t("due_today") : daysLeft === 1 ? this.t("due_tomorrow") : this.t("due_in", { n: daysLeft });
        tone = daysLeft <= 5 ? "warn" : "good";
      } else {
        dueText = this.t("due_on", { d: this.date(due, { day: "numeric", month: "short" }) });
      }
    }
    const R = 24;
    const C = 2 * Math.PI * R;
    const progress = pending > 0 && daysLeft != null ? clamp(daysLeft / 60, 0, 1) : 1;
    const ringColor = tone === "bad" ? "var(--aq-bad)" : tone === "warn" ? "var(--aq-warn)" : "var(--aq-good)";
    const ringCenter =
      pending > 0 && daysLeft != null
        ? `<text x="30" y="27">${Math.abs(daysLeft)}</text><text x="30" y="41" class="lbl">${
            this.lang === "es" ? "DÍAS" : "DAYS"
          }</text>`
        : `<path d="M21 30.5l6 6 12-13" fill="none" stroke="var(--aq-good)" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>`;
    const ring = `<svg class="ring" viewBox="0 0 60 60" aria-hidden="true">
        <circle cx="30" cy="30" r="${R}" fill="none" class="track" stroke-width="5"/>
        <circle cx="30" cy="30" r="${R}" fill="none" class="arc" stroke="${ringColor}" stroke-width="5" stroke-linecap="round"
          stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - progress)}" transform="rotate(-90 30 30)"/>
        ${ringCenter}
      </svg>`;

    const statusChip =
      pending > 0
        ? `<span class="chip solid-${tone === "bad" ? "bad" : "warn"}">${esc(this.t("pending"))} ${esc(this.money(pending))}</span>`
        : `<span class="chip solid-good">${esc(status || this.t("all_paid"))}</span>`;

    let bars = "";
    if (!compact && history.length > 1) {
      const items = history.slice(0, 6).reverse();
      const amounts = items.map((h) => h.amount || 0);
      const max = Math.max(...amounts, 1);
      // Bills hover around the same figure: start the scale below the
      // cheapest one so the differences are visible.
      const floor = Math.min(...amounts) * 0.75;
      const lastIndex = items.length - 1;
      bars = `<div>
        <div class="section-head" style="margin-bottom:8px"><h3>${esc(this.t("history"))}</h3>
          <span class="note">${avg != null ? esc(this.t("avg_invoice", { v: this.money(avg) })) : ""}</span></div>
        <div class="bars">${items
          .map(
            (h, i) =>
              `<div class="col" title="${esc(h.period || "")} · ${esc(this.money(h.amount))}"><span class="amt">${esc(
                this.fmt(h.amount, 0)
              )} €</span><div class="b ${i === lastIndex ? "last" : ""} ${h.pending > 0 ? "unpaid" : ""}" style="height:${
                Math.max(10, (((h.amount || 0) - floor) / (max - floor || 1)) * 70)
              }%"></div></div>`
          )
          .join("")}</div>
        <div class="bars-axis">${items
          .map((h) => `<span>${esc(String(h.period || "").split("/")[0].trim())}</span>`)
          .join("")}</div>
      </div>`;
    }

    return `<div class="invoice fade">
      <div class="inv-main">
        ${ring}
        <div>
          ${eyebrow ? `<div class="eyebrow">${esc(this.t("invoice"))}</div>` : ""}
          <div class="inv-amount" data-more="latest_invoice_amount">${esc(this.money(amount))}</div>
          <div class="inv-meta">${statusChip}<span>${esc(period)}</span>${
            dueText ? `<span data-more="latest_invoice_due_date">${esc(dueText)}</span>` : ""
          }</div>
        </div>
      </div>
      ${bars}
    </div>`;
  }

  getCardSize() {
    return 4;
  }
}

// ── full card ────────────────────────────────────────────────────────────────

class AqualiaCard extends AqualiaBaseCard {
  static defaults() {
    return { show_tiles: true, show_chart: true, show_invoice: true, chart_days: 30 };
  }

  static getStubConfig() {
    return { type: "custom:aqualia-card" };
  }

  static getConfigForm() {
    return configForm([
      { name: "title", selector: { text: {} } },
      {
        type: "grid",
        name: "",
        schema: [
          { name: "show_tiles", selector: { boolean: {} } },
          { name: "show_chart", selector: { boolean: {} } },
          { name: "show_invoice", selector: { boolean: {} } },
        ],
      },
      { name: "chart_days", selector: { number: { min: 7, max: 60, step: 1, mode: "slider" } } },
    ]);
  }

  getCardSize() {
    return 3 + (this._config?.show_tiles ? 2 : 0) + (this._config?.show_chart ? 3 : 0) + (this._config?.show_invoice ? 2 : 0);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  template(s) {
    const { ratio, level } = this._metrics(s);
    const c = this._config;
    const daily = num(s.daily_normalized) ?? num(s.last_value);
    const gap = num(s.reading_gap_days);
    const last = num(s.last_value);
    const monthly = num(s.monthly_total);
    const avg = num(s.avg_daily_30d);
    const total = num(s.total_consumption);
    const price = num(s.water_price_per_m3);

    const deltaText =
      ratio == null
        ? this.t("level_unknown")
        : `<b>${ratio >= 100 ? "▲" : "▼"} ${this.fmt(Math.abs(ratio - 100))} %</b> ${esc(this.t("vs_avg"))}`;
    const sub =
      gap && gap > 1
        ? this.t("batched", { n: gap })
        : last != null
          ? this.t("covers_one", { v: `${this.fmt(last)} L` })
          : "";

    const hero = `<div class="hero fade">
      ${this._gauge(ratio)}
      <div class="figure">
        <div class="eyebrow">${esc(this.t("estimated_daily"))}</div>
        <div class="big" data-more="daily_normalized">${this.fmt(daily)}<small>${esc(this.t("per_day"))}</small></div>
        <div class="delta">${deltaText}</div>
        <div class="note">${esc(this.t(`level_${level}`))}${sub ? ` · ${esc(sub)}` : ""}</div>
      </div>
    </div>`;

    const monthCost = monthly != null && price != null ? (monthly / 1000) * price : null;
    const tiles = c.show_tiles
      ? `<div class="tiles fade">
        ${this._tile("monthly_total", "calendar", this.t("this_month"), this.fmt(monthly), "L",
          monthCost != null ? this.t("approx_cost", { cost: this.money(monthCost) }) : monthly != null ? `${this.fmt(monthly / 1000, 2)} m³` : "")}
        ${this._tile("avg_daily_30d", "chart", this.t("avg30"), this.fmt(avg), this.t("per_day"),
          avg != null ? `≈ ${this.fmt((avg * 30) / 1000, 1)} m³ / 30 d` : "")}
        ${this._tile("total_consumption", "meter", this.t("odometer"), this.fmt(total != null ? total / 1000 : null, 1), this.t("m3"),
          total != null ? `${this.fmt(total)} L` : "")}
        ${price != null ? this._tile("water_price_per_m3", "euro", this.t("price"), this.fmt(price, 2), "€/m³", "") : ""}
      </div>`
      : "";

    const chart = c.show_chart ? this._chart(s, avg) : "";
    const invoice =
      c.show_invoice && s.latest_invoice_amount ? `<div class="divider"></div>${this._invoiceBlock(s)}` : "";

    return `<div class="wrap">
      ${this._header(s, c.title || this.t("water"), this.t("meter"))}
      ${hero}${tiles}${chart}${invoice}
    </div>`;
  }

  _tile(key, icon, label, value, unit, sub) {
    if (!this._ids?.[key]) return "";
    return `<div class="tile" data-more="${key}">
      <div class="k">${svgIcon(icon)}${esc(label)}</div>
      <div class="v">${esc(value)}<small>${esc(unit)}</small></div>
      ${sub ? `<div class="s">${esc(sub)}</div>` : ""}
    </div>`;
  }

  _series(s) {
    const history = s.total_consumption?.attributes?.daily_history;
    if (!Array.isArray(history) || !history.length) return null;
    const days = clamp(Number(this._config.chart_days) || 30, 7, 60);
    const byDay = new Map(history.map((p) => [p.date, p]));
    const end = parseDay(history[history.length - 1].date);
    const out = [];
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(end.getFullYear(), end.getMonth(), end.getDate() - i);
      const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      const p = byDay.get(key);
      out.push({ date: d, liters: p ? p.liters : null, estimated: !!p?.estimated });
    }
    return out;
  }

  _chart(s, avg) {
    const series = this._series(s);
    if (!series) return "";
    this._chartSeries = series;
    const W = 600;
    const H = 130;
    const n = series.length;
    const values = series.map((p) => p.liters ?? 0);
    const max = Math.max(...values, avg || 0, 1) * 1.15;
    const slot = W / n;
    const bw = Math.max(3, slot * 0.64);
    const id = this._uid;
    const bars = series
      .map((p, i) => {
        const x = i * slot + (slot - bw) / 2;
        if (p.liters == null) {
          return `<rect class="bar" data-i="${i}" x="${x}" y="${H - 3}" width="${bw}" height="3" rx="1.5" fill="var(--aq-tint-strong)"/>`;
        }
        const h = Math.max(3, (p.liters / max) * H);
        const peak = avg && p.liters > avg * 1.45;
        const fill = p.estimated ? `url(#${id}-hatch)` : peak ? `url(#${id}-peak)` : `url(#${id}-bar)`;
        return `<rect class="bar" data-i="${i}" x="${x}" y="${H - h}" width="${bw}" height="${h}" rx="${Math.min(bw / 2, 5)}" fill="${fill}"/>`;
      })
      .join("");
    const avgY = avg ? H - (avg / max) * H : null;
    const grid = [0.5, 1].map((f) => `<line class="grid" x1="0" x2="${W}" y1="${H - H * f}" y2="${H - H * f}"/>`).join("");
    const first = series[0].date;
    const mid = series[Math.floor(n / 2)].date;
    const last = series[n - 1].date;
    const label = (d) => this.date(d, { day: "numeric", month: "short" });

    return `<div class="fade">
      <div class="section-head">
        <h3>${esc(this.t("chart_title", { n }))}</h3>
        <div class="legend"><span><i class="est"></i>${esc(this.lang === "es" ? "Estimado" : "Estimated")}</span>${
          avg ? `<span><i class="avg"></i>${esc(this.t("average"))} ${this.fmt(avg)} L</span>` : ""
        }</div>
      </div>
      <div class="chart">
        <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(this.t("chart_title", { n }))}">
          <defs>
            <linearGradient id="${id}-bar" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stop-color="var(--aq-accent-2)"/><stop offset="1" stop-color="var(--aq-accent)"/>
            </linearGradient>
            <linearGradient id="${id}-peak" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stop-color="#fbbf24"/><stop offset="1" stop-color="#f97316"/>
            </linearGradient>
            <pattern id="${id}-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill="color-mix(in srgb, var(--aq-accent) 30%, transparent)"/>
              <rect width="2.6" height="6" fill="var(--aq-accent)"/>
            </pattern>
          </defs>
          ${grid}
          ${bars}
          ${avgY != null ? `<line class="avg" x1="0" x2="${W}" y1="${avgY}" y2="${avgY}"/>` : ""}
        </svg>
        <div class="tip"></div>
      </div>
      <div class="axis"><span>${esc(label(first))}</span><span>${esc(label(mid))}</span><span>${esc(label(last))}</span></div>
    </div>`;
  }

  afterRender() {
    const chart = this.shadowRoot.querySelector(".chart");
    if (!chart || !this._chartSeries) return;
    const tip = chart.querySelector(".tip");
    const bars = [...chart.querySelectorAll(".bar")];
    const series = this._chartSeries;
    const show = (event) => {
      const rect = chart.getBoundingClientRect();
      const x = clamp(event.clientX - rect.left, 0, rect.width - 1);
      const i = Math.floor((x / rect.width) * series.length);
      const p = series[i];
      if (!p) return;
      bars.forEach((b) => b.classList.toggle("on", Number(b.dataset.i) === i));
      const day = this.date(p.date, { weekday: "short", day: "numeric", month: "short" });
      const value = p.liters == null ? this.t("no_data") : `<b>${this.fmt(p.liters)} L</b>`;
      tip.innerHTML = `${esc(day)} · ${value}${p.estimated ? `<br><span style="opacity:.75">${esc(this.t("estimated"))}</span>` : ""}`;
      const slot = rect.width / series.length;
      tip.style.left = `${clamp((i + 0.5) * slot, 60, rect.width - 60)}px`;
      tip.classList.add("show");
    };
    const hide = () => {
      tip.classList.remove("show");
      bars.forEach((b) => b.classList.remove("on"));
    };
    chart.addEventListener("pointermove", show);
    chart.addEventListener("pointerdown", show);
    chart.addEventListener("pointerleave", hide);
  }
}

// ── compact card ─────────────────────────────────────────────────────────────

class AqualiaCompactCard extends AqualiaBaseCard {
  cardClass = "compact";

  static defaults() {
    return { spark_days: 14 };
  }

  static getStubConfig() {
    return { type: "custom:aqualia-compact-card" };
  }

  static getConfigForm() {
    return configForm([
      { name: "title", selector: { text: {} } },
      { name: "spark_days", selector: { number: { min: 7, max: 30, step: 1, mode: "slider" } } },
    ]);
  }

  getCardSize() {
    return 2;
  }

  getGridOptions() {
    return { columns: 6, min_columns: 6, rows: 2, min_rows: 2 };
  }

  template(s) {
    const { ratio, level } = this._metrics(s);
    const daily = num(s.daily_normalized) ?? num(s.last_value);
    const history = s.total_consumption?.attributes?.daily_history;
    const days = clamp(Number(this._config.spark_days) || 14, 7, 30);
    const points = Array.isArray(history) ? history.slice(-days).map((p) => p.liters) : [];
    const delta =
      ratio == null
        ? this.t("level_unknown")
        : `<b>${ratio >= 100 ? "▲" : "▼"} ${this.fmt(Math.abs(ratio - 100))} %</b> ${esc(this.t("vs_avg_short"))}`;
    return `<div class="wrap">
      <div class="row fade">
        ${this._gauge(ratio, { size: 64, label: false })}
        <div class="figure">
          <div class="eyebrow">${esc(this._config.title || this.t("water"))}</div>
          <div class="big" data-more="daily_normalized">${this.fmt(daily)}<small>${esc(this.t("per_day"))}</small></div>
          <div class="delta" title="${esc(this.t(`level_${level}`))}">${delta}</div>
        </div>
        ${this._spark(points)}
      </div>
    </div>`;
  }

  _spark(values) {
    if (values.length < 2) return "<span></span>";
    const W = 110;
    const H = 44;
    const max = Math.max(...values, 1);
    const step = W / (values.length - 1);
    const pts = values.map((v, i) => [i * step, H - 3 - ((v || 0) / max) * (H - 8)]);
    const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    const id = this._uid;
    const [lx, ly] = pts[pts.length - 1];
    return `<svg class="spark" viewBox="0 0 ${W} ${H}" data-more="total_consumption" aria-hidden="true">
      <defs><linearGradient id="${id}-sp" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="var(--aq-accent)" stop-opacity=".35"/><stop offset="1" stop-color="var(--aq-accent)" stop-opacity="0"/>
      </linearGradient></defs>
      <path d="${line} L${W},${H} L0,${H} Z" fill="url(#${id}-sp)"/>
      <path d="${line}" fill="none" stroke="var(--aq-accent)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${lx}" cy="${ly}" r="3.5" fill="var(--aq-accent)" stroke="var(--ha-card-background, #fff)" stroke-width="2"/>
    </svg>`;
  }
}

// ── invoice card ─────────────────────────────────────────────────────────────

class AqualiaInvoiceCard extends AqualiaBaseCard {
  static getStubConfig() {
    return { type: "custom:aqualia-invoice-card" };
  }

  static getConfigForm() {
    return configForm([{ name: "title", selector: { text: {} } }]);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  template(s) {
    return `<div class="wrap">
      ${this._header(s, this._config.title || this.t("invoice_title"), this.t("meter"), { icon: "receipt", chip: false })}
      ${this._invoiceBlock(s, { eyebrow: false })}
    </div>`;
  }
}

// ── editor schema (HA ≥ 2024.12 renders getConfigForm natively) ──────────────

function configForm(extra) {
  return {
    schema: [{ name: "device_id", selector: { device: { integration: PLATFORM } } }, ...extra],
    computeLabel: (schema) => {
      const lang = (document.querySelector("home-assistant")?.hass?.locale?.language || "es").split("-")[0];
      const dict = I18N[lang] || I18N.en;
      const keys = { device_id: "pick_device", spark_days: "chart_days" };
      return dict[keys[schema.name] || schema.name] || schema.name;
    },
  };
}

// ── registration ─────────────────────────────────────────────────────────────

const CARDS = [
  ["aqualia-card", AqualiaCard, "Aqualia", "Consumo de agua: depósito animado, indicadores, gráfica de 30 días y factura."],
  ["aqualia-compact-card", AqualiaCompactCard, "Aqualia compacta", "Consumo diario, comparación con tu media y tendencia en una fila."],
  ["aqualia-invoice-card", AqualiaInvoiceCard, "Aqualia factura", "Última factura, cuenta atrás del vencimiento e histórico."],
];

window.customCards = window.customCards || [];
for (const [tag, cls, name, description] of CARDS) {
  if (!customElements.get(tag)) customElements.define(tag, cls);
  if (!window.customCards.some((c) => c.type === tag)) {
    window.customCards.push({ type: tag, name, description, preview: true, documentationURL: "https://github.com/eclyptox/aqualia-ha#tarjetas" });
  }
}

console.info(
  `%c AQUALIA %c cards ${CARD_VERSION} `,
  "color:#fff;background:linear-gradient(90deg,#38bdf8,#1d4ed8);font-weight:700;border-radius:4px 0 0 4px;padding:2px 4px",
  "color:#1d4ed8;background:#e0f2fe;border-radius:0 4px 4px 0;padding:2px 4px"
);
