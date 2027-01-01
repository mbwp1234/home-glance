// Home Glance: the visual editor for the widget stacks. Plain web component, no build step.
// Reads and saves the cards through the home_glance/config and home_glance/save websocket commands.

const PAGES = [1, 2, 3];
const OFF = 0;
// What each widget size holds: S one tile, M two, L a row of three chips over four tiles.
const SIZES = {
  S: { tiles: 1, chips: 0, w: 150, h: 150, cols: 1, num: 26 },
  M: { tiles: 2, chips: 0, w: 290, h: 150, cols: 2, num: 24 },
  L: { tiles: 4, chips: 3, w: 290, h: 304, cols: 2, num: 24 },
};

// The widget's own palette: light and dark pairs.
const PALETTE = {
  ground: ["#F2F4F8", "#0B0E17"], ground2: ["#F7F8FB", "#10141F"], card: ["#FFFFFF", "#151A26"], edge: ["#E2E6EE", "#222838"],
  ink: ["#141824", "#F2F4F8"], gray: ["#5D6575", "#9AA1AE"], track: ["#E3E7EE", "#2A3142"], faint: ["#B3BAC6", "#5A6274"],
  accent: ["#2F64CC", "#7AA7FF"], green: ["#1F7F4C", "#5DDC8F"], danger: ["#B7323F", "#F26B7A"],
};
const COLORS = {
  amber: ["#A86A00", "#F2B544"], purple: ["#7442C8", "#B57BF5"], teal: ["#0B7F8C", "#2CC5D8"], green: ["#1F7F4C", "#5DDC8F"],
  cyan: ["#0A7C88", "#3DC9D6"], orange: ["#B85420", "#F28B4E"], pink: ["#B7323F", "#F26B7A"], blue: ["#2F64CC", "#7AA7FF"],
};
const ICONS = {
  waves: "M2 7c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 4-2M2 13c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 4-2M2 19c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 4-2",
  drive: "M3 5h18v6H3zM3 13h18v6H3zM7 8h.01M7 16h.01",
  thermo: "M14 14.8V4a2 2 0 0 0-4 0v10.8a4 4 0 1 0 4 0z",
  box: "M4 8h16v12H4zM2 4h20v4H2zM10 12h4",
  bot: "M12 3v3M5 9h14v10H5zM9 14h.01M15 14h.01M2 13v3M22 13v3",
  check: "M9 12l2 2 4-4M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z",
  bulb: "M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z",
  car: "M3 13l2-6h14l2 6v5H3zM3 13h18M7 18v2M17 18v2",
  cloud: "M17.5 19H7a5 5 0 1 1 1-9.9A6 6 0 0 1 19 11a4 4 0 0 1-1.5 8z",
  fork: "M7 2v20M4 2v6a3 3 0 0 0 6 0V2M17 2c-2 0-3 3-3 7s1 5 3 5v8",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z",
  bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  dot: "M12 12m-4 0a4 4 0 1 0 8 0 4 4 0 1 0-8 0",
  eyeOff: "M3 3l18 18M10.6 6.1A9 9 0 0 1 21 12a14 14 0 0 1-2.2 3M6.6 6.6A14 14 0 0 0 3 12s3 7 9 7a9 9 0 0 0 4.4-1.2",
  plus: "M12 5v14M5 12h14",
  left: "M15 18l-6-6 6-6",
  right: "M9 18l6-6-6-6",
  close: "M6 6l12 12M18 6L6 18",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
  menu: "M4 6h16M4 12h16M4 18h16",
};
// A card's look comes from its key first, then from what it reads.
const LOOKS = [
  [/lake|water|pond|river/, "waves", "cyan"], [/array|disk|nas|drive|storage/, "drive", "amber"],
  [/litter|drawer|cat/, "box", "purple"], [/vacuum|robot|mop/, "bot", "green"], [/todo|task|chore/, "check", "purple"],
  [/light|lamp/, "bulb", "amber"], [/service|car|vehicle|garage/, "car", "pink"], [/weather|outside|outdoor/, "cloud", "blue"],
  [/meal|dinner|kitchen|food/, "fork", "blue"], [/sleep|nap|night|baby/, "moon", "purple"], [/inside|temp|climate|thermo/, "thermo", "orange"],
  [/power|energy|solar|watt/, "bolt", "amber"],
];
const DOMAIN_LOOKS = { climate: ["thermo", "orange"], light: ["bulb", "amber"], vacuum: ["bot", "green"], todo: ["check", "purple"], weather: ["cloud", "blue"] };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const svg = (path, size, color, width = 2.2) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"></path></svg>`;
const blank = (page) => ({ key: "", kind: "entity", entity: "", entities: [], match: "on", attribute: "", subtract: null, label: "", page, shape: "tile" });

class HomeGlancePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._cards = null; // the cards being edited, in saved order
    this._saved = "[]"; // what the server holds, to tell when there is something to save
    this._size = "L";
    this._target = 1; // the widget new cards go to, and the one the phone shows
    this._sel = null; // index of the card in the editor, or "new"
    this._draft = null; // the card in the editor
    this._error = "";
    this._failed = false; // the cards could not be read: nothing may be edited or saved until they are
    this._status = "";
    this._drag = null;
    this._lastPaint = 0;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (!first) this._paintFeed();
    if (first) this._load();
    // A state change repaints the widgets, but never while a card is being dragged
    // (it would replace the node under the pointer) and at most every few seconds.
    else if (this._cards && !this._drag && Date.now() - this._lastPaint > 4000) this._paintStage();
  }
  set narrow(v) { const was = this._narrow; this._narrow = v; if ((this._cards || this._failed) && was !== v) this._render(); }
  set panel(v) { this._panel = v; }

  connectedCallback() {
    this._ro = new ResizeObserver(() => { const phone = this._isPhone(); if ((this._cards || this._failed) && phone !== this._phone) this._render(); });
    this._ro.observe(this);
  }
  disconnectedCallback() { this._ro?.disconnect(); }

  _isPhone() { const w = this.clientWidth || window.innerWidth; return !!this._narrow || w < 900; }
  _dark() { return !!this._hass?.themes?.darkMode; }
  _p(name) { return (PALETTE[name] || COLORS[name])[this._dark() ? 1 : 0]; }

  async _load() {
    try {
      const res = await this._hass.callWS({ type: "home_glance/config" });
      this._cards = res.cards.map((c) => ({ ...blank(1), ...c }));
      this._saved = JSON.stringify(this._cards);
      this._paused = res.feed_paused;
      this._failed = false;
      this._error = "";
      const firstPlaced = this._cards.find((c) => c.page !== OFF);
      this._sel = this._isPhone() || !firstPlaced ? null : this._cards.indexOf(firstPlaced);
      this._draft = this._sel === null ? null : { ...this._cards[this._sel] };
      if (firstPlaced) this._target = firstPlaced.page;
    } catch (err) {
      // Never an empty list here: saving one would replace every card.
      this._cards = null;
      this._failed = true;
      this._error = err.message || "Home Glance did not answer";
    }
    this._render();
  }

  // ---- the model ----------------------------------------------------------

  _dirty() { return JSON.stringify(this._cards) !== this._saved || this._sel === "new"; }

  _look(card) {
    const key = card.key.toLowerCase();
    for (const [re, icon, color] of LOOKS) if (re.test(key)) return { icon, color };
    const domain = (card.kind === "count" ? card.entities[0] : card.entity)?.split(".")[0];
    const [icon, color] = DOMAIN_LOOKS[domain] || ["dot", "teal"];
    return { icon, color };
  }

  // The card's live value, worked out the way the feed does.
  _value(card) {
    const states = this._hass?.states || {};
    if (card.kind === "count") {
      const match = card.match || "on";
      // One that cannot be read is neither on nor off, so it is left out of both numbers.
      const read = card.entities.map((e) => states[e]?.state).filter((s) => s !== undefined && (s === match || !["unavailable", "unknown"].includes(s)));
      if (!read.length) return { label: card.label || "Count", value: null, unit: "", available: false };
      return { label: card.label || "Count", value: read.filter((s) => s === match).length, unit: `of ${read.length}`, of: read.length, available: true };
    }
    const st = states[card.entity];
    if (!st) return { label: card.label || card.key || "New card", value: null, unit: "", available: false };
    let raw = card.attribute ? st.attributes[card.attribute] : st.state;
    let value = raw;
    const n = typeof raw === "number" ? raw : raw !== null && raw !== "" && !isNaN(Number(raw)) ? Number(raw) : null;
    if (n !== null) value = card.subtract !== null && card.subtract !== "" && card.subtract !== undefined ? Math.round((n - Number(card.subtract)) * 100) / 100 : n;
    const unit = card.attribute ? "" : st.attributes.unit_of_measurement || "";
    const available = !["unavailable", "unknown"].includes(st.state);
    return { label: card.label || st.attributes.friendly_name || card.entity, value, unit, available, domain: card.entity.split(".")[0] };
  }

  _fmt(v) {
    if (v === null || v === undefined) return "—"; // a missing reading never reads as a zero
    if (typeof v === "number") {
      const s = Math.abs(v) >= 100 ? String(Math.round(v)) : String(Math.round(v * 100) / 100);
      return s.replace("-", "−");
    }
    const s = String(v);
    return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
  }

  _view(card, index) {
    const v = this._value(card);
    const { icon, color } = this._look(card);
    const c = this._p(color);
    const text = v.available ? this._fmt(v.value) : "—";
    const unit = v.available ? v.unit : "";
    const short = !v.available ? "—" : card.kind === "count" ? `${text}/${v.of}` : /^°/.test(unit) ? `${text}°` : unit ? `${text} ${unit}`.trim() : text;
    let draw = "";
    if (v.available && card.kind === "count" && v.of > 0 && v.of <= 10) draw = "dots";
    else if (v.available && unit === "%" && typeof v.value === "number") draw = "bar";
    else if (v.domain === "vacuum") draw = "ring";
    return { index, card, label: v.label, text, unit, short, color: c, tint: c + (this._dark() ? "33" : "1F"), icon: ICONS[icon], draw, v };
  }

  _placed(page) { return this._cards.map((c, i) => [c, i]).filter(([c]) => c.page === page); }

  _layout(page) {
    const cap = SIZES[this._size];
    const all = this._placed(page);
    const chips = all.filter(([c]) => c.shape === "chip").slice(0, cap.chips);
    const tiles = all.filter(([c]) => c.shape !== "chip").slice(0, cap.tiles);
    const shown = new Set([...chips, ...tiles].map(([, i]) => i));
    return { chips, tiles, hidden: all.filter(([, i]) => !shown.has(i)), cap };
  }

  // Move card i to a page, before card `before` (an index) or at the end of that page.
  _move(i, page, before = null) {
    const selected = typeof this._sel === "number" ? this._cards[this._sel] : null;
    const card = { ...this._cards[i], page };
    const rest = this._cards.filter((_, j) => j !== i);
    let at = rest.length;
    if (before !== null && before !== i) {
      const target = this._cards[before];
      at = rest.indexOf(target);
    } else {
      const lastOnPage = rest.map((c) => c.page).lastIndexOf(page);
      if (lastOnPage >= 0) at = lastOnPage + 1;
    }
    rest.splice(at, 0, card);
    this._cards = rest;
    const ni = rest.indexOf(card);
    // Keep the editor on the card it had open, wherever that card now sits.
    if (selected) this._sel = this._sel === i ? ni : rest.indexOf(selected);
    return ni;
  }

  _select(i) {
    this._sel = i;
    this._draft = i === null ? null : i === "new" ? null : { ...this._cards[i] };
    this._error = "";
    if (i !== null && i !== "new" && this._cards[i].page !== OFF) this._target = this._cards[i].page;
    this._render();
  }

  _newCard(page) {
    this._sel = "new";
    this._draft = blank(page);
    this._error = "";
    this._render();
  }

  // The editor writes straight into the card, so the widgets show the change at once.
  _setField(field, value) {
    if (this._sel === "new") { this._draft[field] = value; return; }
    this._cards[this._sel] = { ...this._cards[this._sel], [field]: value };
    this._draft = { ...this._cards[this._sel] };
  }

  async _save() {
    if (!this._cards) return;
    let cards = this._cards;
    if (this._sel === "new") {
      const d = this._draft;
      if (!d.key) { this._error = "Give the card a key, such as lake"; return this._render(); }
      cards = [...cards, d];
    }
    this._status = "Saving";
    this._paintStatus();
    try {
      const res = await this._hass.callWS({ type: "home_glance/save", cards });
      this._cards = res.cards.map((c) => ({ ...blank(1), ...c }));
      this._saved = JSON.stringify(this._cards);
      if (this._sel === "new") {
        const i = this._cards.findIndex((c) => c.key === this._draft.key.trim().toLowerCase());
        this._sel = i >= 0 ? i : null;
        this._draft = i >= 0 ? { ...this._cards[i] } : null;
      }
      this._error = "";
      this._status = "Saved";
      setTimeout(() => { if (this._status === "Saved") { this._status = ""; this._paintStatus(); } }, 2000);
    } catch (err) {
      this._status = "";
      this._error = err.message || "Could not save";
    }
    this._render();
  }

  _remove() {
    if (this._sel === "new") return this._select(null);
    this._cards = this._cards.filter((_, j) => j !== this._sel);
    this._sel = null;
    this._draft = null;
    this._render();
  }

  _nudge(dir) {
    if (this._sel === null || this._sel === "new") return;
    const card = this._cards[this._sel];
    const same = this._placed(card.page).map(([, i]) => i);
    const k = same.indexOf(this._sel);
    const j = same[k + dir];
    if (j === undefined) return;
    const a = [...this._cards];
    [a[this._sel], a[j]] = [a[j], a[this._sel]];
    this._cards = a;
    this._sel = j;
    this._render();
  }

  _feedSwitch() {
    const ents = this._hass?.entities || {};
    // The light buttons have a switch too, so the feed's is found by its translation key.
    return Object.keys(ents).find((id) => ents[id].platform === "home_glance" && ents[id].translation_key === "feed" && id.startsWith("switch."));
  }

  // ---- painting -----------------------------------------------------------

  _css() {
    const p = (n) => this._p(n);
    return `
      :host { display: block; height: 100%; overflow: auto; background: ${p("ground")}; color: ${p("ink")};
        font-family: Inter, var(--ha-font-family-body, Roboto), system-ui, sans-serif; -webkit-font-smoothing: antialiased; }
      * { box-sizing: border-box; }
      button { font: inherit; color: inherit; cursor: pointer; }
      button:focus-visible, input:focus-visible { outline: 2px solid ${p("accent")}; outline-offset: 2px; }
      .wrap { display: flex; gap: 32px; padding: 36px 40px; min-height: 100%; align-items: flex-start; }
      .main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 22px; }
      .top { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; }
      .eyebrow { font-size: 12px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: ${p("gray")}; }
      h1 { margin: 4px 0 0; font-size: 30px; font-weight: 700; letter-spacing: -.01em; }
      .seg { display: flex; padding: 4px; border-radius: 12px; background: ${p("track")}; }
      .seg button { flex: 1; min-width: 48px; height: 36px; border: 0; border-radius: 9px; font-size: 14px; font-weight: 600; background: transparent; }
      .seg button[aria-pressed="true"] { background: ${p("card")}; box-shadow: 0 1px 3px rgba(0,0,0,.12); }
      .pill { display: flex; align-items: center; gap: 8px; height: 44px; padding: 0 14px; border-radius: 12px; border: 0; background: ${p("card")}; font-size: 14px; font-weight: 600; }
      .pill i { width: 9px; height: 9px; border-radius: 50%; }
      .cols { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 22px; align-items: start; }
      .col { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
      .colhead { display: flex; align-items: center; gap: 8px; }
      .badge { width: 28px; height: 28px; border: 0; padding: 0; border-radius: 50%; display: grid; place-items: center; font-size: 12px; font-weight: 700; }
      .dots { display: flex; gap: 4px; }
      .dots i { width: 6px; height: 6px; border-radius: 50%; }
      .widget { max-width: 100%; padding: 10px; border-radius: 22px; border: 2px solid transparent; background: ${p("ground2")};
        display: flex; flex-direction: column; gap: 8px; box-shadow: 0 1px 2px rgba(0,0,0,.06), 0 8px 24px rgba(20,24,36,.08); }
      .widget.drop, .shelf.drop { border-color: ${p("accent")}; border-style: dashed; }
      .chips { display: flex; gap: 6px; height: 28px; min-width: 0; }
      .chip { display: flex; align-items: center; gap: 5px; padding: 0 9px; border: 0; border-radius: 9px; font-size: 13px; font-weight: 600;
        background: ${p("card")}; white-space: nowrap; min-width: 0; overflow: hidden; }
      .grid { flex: 1; display: grid; gap: 8px; min-height: 0; grid-auto-rows: minmax(0, 1fr); }
      .tile { min-height: 0; min-width: 0; text-align: left; padding: 10px 11px; border-radius: 14px; background: ${p("card")}; border: 1px solid ${p("edge")};
        display: flex; flex-direction: column; justify-content: space-between; }
      .sel { outline: 2px solid ${p("accent")}; outline-offset: 1px; }
      .before { box-shadow: -4px 0 0 ${p("accent")}; }
      .tilehead { display: flex; align-items: center; justify-content: space-between; height: 28px; gap: 4px; }
      .ico { border-radius: 8px; display: grid; place-items: center; flex: 0 0 auto; }
      .bar { width: 10px; height: 28px; border-radius: 5px; background: ${p("track")}; display: flex; align-items: flex-end; overflow: hidden; }
      .bar i { width: 100%; }
      .ldots { display: flex; gap: 3px; flex-wrap: wrap; justify-content: flex-end; }
      .ldots i { width: 6px; height: 6px; border-radius: 50%; }
      .val { line-height: 1.1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .val small { font-size: 12px; color: ${p("gray")}; }
      .lab { font-size: 12px; color: ${p("gray")}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .empty { border-radius: 14px; border: 1.5px dashed ${p("faint")}; background: transparent; display: grid; place-items: center; color: ${p("faint")}; min-height: 0; }
      .hidden { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; padding: 8px; border-radius: 14px; border: 1.5px dashed ${p("edge")}; }
      .hid { width: 34px; height: 34px; border: 0; border-radius: 10px; display: grid; place-items: center; opacity: .6; }
      .shelf { display: flex; gap: 10px; flex-wrap: wrap; padding: 14px; border-radius: 18px; background: ${p("card")}; border: 2px solid transparent; min-height: 84px; }
      .shelfcard { display: flex; align-items: center; gap: 10px; height: 52px; padding: 0 14px 0 8px; border-radius: 14px; border: 1px solid ${p("edge")}; background: ${p("ground2")}; }
      .shelfcard span.t { display: flex; flex-direction: column; align-items: flex-start; }
      .add { width: 52px; height: 52px; border-radius: 14px; border: 1.5px dashed ${p("faint")}; background: transparent; display: grid; place-items: center; color: ${p("gray")}; }
      .side { flex: 0 0 340px; position: sticky; top: 24px; padding: 22px; border-radius: 24px; background: ${p("card")}; display: flex; flex-direction: column; gap: 16px; }
      .side.none { align-items: center; justify-content: center; min-height: 240px; color: ${p("gray")}; text-align: center; }
      .hero { display: flex; align-items: center; gap: 12px; }
      .hero .big { font-size: 28px; line-height: 1.1; }
      .hero .big small { font-size: 14px; color: ${p("gray")}; }
      label, .field { display: flex; flex-direction: column; gap: 5px; font-size: 12px; font-weight: 600; color: ${p("gray")}; min-width: 0; }
      input { height: 42px; width: 100%; padding: 0 12px; border-radius: 10px; border: 1px solid ${p("edge")}; background: ${p("ground2")}; color: ${p("ink")};
        font: inherit; font-size: 16px; font-weight: 400; }
      .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
      .ents { display: flex; flex-wrap: wrap; gap: 6px; }
      .ent { display: flex; align-items: center; gap: 4px; height: 32px; padding: 0 4px 0 10px; border-radius: 9px; background: ${p("track")}; color: ${p("ink")}; font-size: 13px; font-weight: 500; }
      .ent button { width: 24px; height: 24px; border: 0; background: transparent; display: grid; place-items: center; }
      .foot { display: flex; gap: 8px; margin-top: 4px; }
      .sq { width: 48px; height: 44px; border-radius: 12px; border: 1px solid ${p("edge")}; background: ${p("ground2")}; display: grid; place-items: center; flex: 0 0 auto; }
      .sq:disabled { opacity: .4; cursor: default; }
      .save { flex: 1; height: 44px; border-radius: 12px; border: 0; background: ${p("ink")}; color: ${p("ground")}; font-size: 14px; font-weight: 600; }
      .save:disabled { opacity: .35; cursor: default; }
      .err { font-size: 13px; color: ${p("danger")}; }
      .status { font-size: 13px; color: ${p("gray")}; min-height: 18px; }
      .menu { width: 44px; height: 44px; border: 0; border-radius: 12px; background: ${p("card")}; display: grid; place-items: center; margin-right: 4px; }
      /* phone */
      .phone { padding: 20px 16px 32px; display: flex; flex-direction: column; gap: 18px; }
      .phone .top { align-items: center; }
      .phone h1 { font-size: 22px; white-space: nowrap; }
      .phone .seg button { min-width: 40px; }
      .stage { display: flex; flex-direction: column; align-items: center; gap: 10px; }
      .pager { display: flex; gap: 2px; }
      .pager button { width: 44px; height: 30px; border: 0; padding: 0; background: transparent; display: grid; place-items: center; }
      .pager i { height: 8px; border-radius: 4px; }
      .scrim { position: fixed; inset: 0; background: rgba(8,10,16,.36); display: flex; align-items: flex-end; z-index: 5; }
      .sheet { width: 100%; max-height: 88vh; overflow: auto; padding: 12px 20px calc(24px + env(safe-area-inset-bottom)); border-radius: 26px 26px 0 0;
        background: ${p("card")}; display: flex; flex-direction: column; gap: 16px; }
      .grab { align-self: center; width: 40px; height: 5px; border-radius: 3px; background: ${p("track")}; }
      .phone .shelf { flex-wrap: nowrap; overflow-x: auto; }
      .phone .shelfcard, .phone .add { flex: 0 0 auto; }
    `;
  }

  _render() {
    this._phone = this._isPhone();
    if (!this._cards) { this._renderFailed(); return; }
    const focusId = this.shadowRoot.activeElement?.id;
    this.shadowRoot.innerHTML = `<style>${this._css()}</style>${this._phone ? this._phoneHtml() : this._deskHtml()}`;
    this._lastPaint = Date.now();
    this._bind();
    if (focusId) this.shadowRoot.getElementById(focusId)?.focus();
  }

  // The cards could not be read: say so and offer to try again, with no editor and nothing to save.
  _renderFailed() {
    this.shadowRoot.innerHTML = !this._failed ? "" : `<style>${this._css()}</style>
      ${this._phone ? "" : `<div class="wrap">`}<div class="${this._phone ? "phone" : "desk"}">
        <div class="top"><div style="display:flex;align-items:center">
          ${this._phone ? `<button class="menu" data-act="menu" aria-label="Menu">${svg(ICONS.menu, 20, this._p("ink"))}</button>` : ""}
          <div><div class="eyebrow">Home Glance</div><h1>Widget stacks</h1></div></div></div>
        <div role="alert"><h2>Your cards could not be loaded</h2><div class="err">${esc(this._error)}</div></div>
        <button class="pill" data-act="retry" style="align-self:flex-start;margin-top:16px">Try again</button>
      </div>${this._phone ? "" : "</div>"}`;
    this.shadowRoot.querySelector('[data-act="menu"]')?.addEventListener("click", () =>
      this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true })));
    this.shadowRoot.querySelector('[data-act="retry"]')?.addEventListener("click", (e) => { e.currentTarget.disabled = true; this._load(); });
  }

  // Repaint the widgets and shelf only; the editor is left alone so typing is not interrupted.
  _paintStage() {
    const stage = this.shadowRoot.getElementById("stage");
    if (!stage) return;
    stage.innerHTML = this._phone ? this._phoneStage() : this._deskStage();
    this._lastPaint = Date.now();
    this._bindStage();
    this._paintHero();
  }

  _paintHero() {
    const hero = this.shadowRoot.getElementById("hero");
    if (hero && this._draft) hero.innerHTML = this._heroHtml();
  }

  _paintStatus() {
    const el = this.shadowRoot.getElementById("status");
    if (el) el.textContent = this._status;
    const save = this.shadowRoot.getElementById("save");
    if (save) save.disabled = !this._dirty() || this._status === "Saving";
  }

  _feedOn() {
    const sw = this._feedSwitch();
    return sw ? this._hass.states[sw]?.state !== "off" : !this._paused;
  }

  // The Feed pill alone, as soon as its switch changes; the editor is left alone.
  _paintFeed() {
    const pill = this.shadowRoot.querySelector('[data-act="feed"]');
    const on = this._feedOn();
    if (!pill || pill.dataset.on === String(on)) return;
    pill.dataset.on = String(on);
    pill.setAttribute("aria-label", `Feed ${on ? "on" : "paused"}`);
    pill.innerHTML = this._feedHtml(on);
  }
  _feedHtml(on) { return `<i style="background:${on ? this._p("green") : this._p("faint")}"></i>${on ? "Feed" : "Paused"}`; }

  _header() {
    const sw = this._feedSwitch();
    const on = this._feedOn();
    return `
      <div class="top">
        <div style="display:flex;align-items:center">
          ${this._phone ? `<button class="menu" data-act="menu" aria-label="Menu">${svg(ICONS.menu, 20, this._p("ink"))}</button>` : ""}
          <div><div class="eyebrow">Home Glance</div><h1>Widget stacks</h1></div>
        </div>
        <div style="display:flex;align-items:center;gap:12px">
          <div class="seg" role="group" aria-label="Widget size">
            ${Object.keys(SIZES).map((s) => `<button data-size="${s}" aria-pressed="${this._size === s}">${s}</button>`).join("")}
          </div>
          ${this._phone ? "" : `<button class="pill" data-act="feed" data-on="${on}" ${sw ? "" : "disabled"} aria-label="Feed ${on ? "on" : "paused"}">${this._feedHtml(on)}</button>`}
        </div>
      </div>`;
  }

  _drawing(t) {
    if (t.draw === "bar") {
      const pct = Math.max(0, Math.min(100, t.v.value));
      return `<span class="bar" aria-hidden="true"><i style="height:${pct}%;background:${t.color}"></i></span>`;
    }
    if (t.draw === "dots") {
      return `<span class="ldots" aria-hidden="true">${Array.from({ length: t.v.of }, (_, j) => `<i style="background:${j < t.v.value ? t.color : this._p("track")}"></i>`).join("")}</span>`;
    }
    if (t.draw === "ring") {
      const docked = ["docked", "idle"].includes(String(t.v.value).toLowerCase());
      return `<svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="${this._p("track")}" stroke-width="3"></circle>
        <circle cx="12" cy="12" r="9" fill="none" stroke="${t.color}" stroke-width="3" stroke-linecap="round" stroke-dasharray="${docked ? "56.5 56.5" : "14 56.5"}" transform="rotate(-90 12 12)"></circle></svg>`;
    }
    return "";
  }

  _tile(t, num, extra = "") {
    const sel = this._sel === t.index ? " sel" : "";
    return `<button class="tile${sel}" data-card="${t.index}" ${this._phone ? "" : 'draggable="true"'} ${extra} aria-label="${esc(t.label)}: ${esc(t.text)} ${esc(t.unit)}">
      <span class="tilehead"><span class="ico" style="width:28px;height:28px;background:${t.tint}">${svg(t.icon, 16, t.color)}</span>${this._drawing(t)}</span>
      <span style="display:flex;flex-direction:column;gap:1px;min-width:0">
        <span class="val" style="font-size:${num}px">${esc(t.text)} <small>${esc(t.unit)}</small></span>
        <span class="lab">${esc(t.label)}</span>
      </span></button>`;
  }

  _chip(t) {
    const sel = this._sel === t.index ? " sel" : "";
    return `<button class="chip${sel}" data-card="${t.index}" ${this._phone ? "" : 'draggable="true"'} aria-label="${esc(t.label)}: ${esc(t.short)}">
      ${svg(t.icon, 15, t.color)}<span style="overflow:hidden;text-overflow:ellipsis">${esc(t.short)}</span></button>`;
  }

  _widget(page, scale = 1) {
    const { chips, tiles, cap } = this._layout(page);
    const w = Math.round(cap.w * scale), h = Math.round(cap.h * scale);
    const ring = !this._phone && this._target === page ? ` style="width:${w}px;height:${h}px;border-color:${this._p("accent")}"` : ` style="width:${w}px;height:${h}px"`;
    const empties = Math.max(0, cap.tiles - tiles.length);
    return `<div class="widget" data-page="${page}"${ring}>
      ${chips.length ? `<div class="chips">${chips.map(([c, i]) => this._chip(this._view(c, i))).join("")}</div>` : ""}
      <div class="grid" style="grid-template-columns:repeat(${cap.cols},minmax(0,1fr))">
        ${tiles.map(([c, i]) => this._tile(this._view(c, i), Math.round(cap.num * Math.min(scale, 1.1)))).join("")}
        ${Array.from({ length: empties }, () => `<button class="empty" data-new="${page}" aria-label="New card on widget ${page}">${svg(ICONS.plus, 18, "currentColor", 2)}</button>`).join("")}
      </div></div>`;
  }

  _hiddenTray(page) {
    const { hidden } = this._layout(page);
    if (!hidden.length) return "";
    return `<div class="hidden">${svg(ICONS.eyeOff, 16, this._p("gray"), 2)}
      ${hidden.map(([c, i]) => { const t = this._view(c, i);
        return `<button class="hid${this._sel === i ? " sel" : ""}" data-card="${i}" ${this._phone ? "" : 'draggable="true"'} aria-label="${esc(t.label)}, hidden at this size" style="background:${t.tint}">${svg(t.icon, 16, t.color)}</button>`; }).join("")}</div>`;
  }

  _shelf() {
    return `<div class="eyebrow">Shelf</div>
      <div class="shelf" data-page="0">
        ${this._placed(OFF).map(([c, i]) => { const t = this._view(c, i);
          return `<button class="shelfcard${this._sel === i ? " sel" : ""}" data-card="${i}" ${this._phone ? "" : 'draggable="true"'}>
            <span class="ico" style="width:34px;height:34px;border-radius:10px;background:${t.tint}">${svg(t.icon, 18, t.color)}</span>
            <span class="t"><span style="font-size:16px;font-weight:600">${esc(t.text)} <small style="font-size:12px;font-weight:400;color:${this._p("gray")}">${esc(t.unit)}</small></span>
            <span style="font-size:12px;color:${this._p("gray")}">${esc(t.label)}</span></span></button>`; }).join("")}
        <button class="add" data-new="0" aria-label="New card">${svg(ICONS.plus, 20, "currentColor", 2)}</button>
      </div>`;
  }

  _deskStage() {
    return `<div class="cols">${PAGES.map((n) => {
      const on = this._target === n;
      return `<div class="col">
        <div class="colhead">
          <button class="badge" data-target="${n}" aria-label="Widget ${n}" aria-pressed="${on}" style="background:${on ? this._p("accent") : this._p("track")};color:${on ? this._p("ground") : this._p("gray")}">${n}</button>
          <span class="dots">${PAGES.map((m) => `<i style="background:${m === n ? this._p("ink") : this._p("faint")}"></i>`).join("")}</span>
        </div>
        ${this._widget(n)}${this._hiddenTray(n)}</div>`; }).join("")}</div>
      <div style="display:flex;flex-direction:column;gap:10px">${this._shelf()}</div>`;
  }

  _phoneStage() {
    const scale = Math.min(1.25, (Math.min(this.clientWidth || 390, 520) - 32) / SIZES[this._size === "S" ? "M" : this._size].w);
    return `<div class="stage">${this._widget(this._target, scale)}
        <div class="pager" role="group" aria-label="Widget in the stack">${PAGES.map((n) => { const on = this._target === n;
          return `<button data-target="${n}" aria-label="Widget ${n}" aria-pressed="${on}"><i style="width:${on ? 22 : 8}px;background:${on ? this._p("ink") : this._p("faint")}"></i></button>`; }).join("")}</div>
      </div>
      ${this._hiddenTray(this._target)}
      <div style="display:flex;flex-direction:column;gap:8px">${this._shelf()}</div>`;
  }

  _heroHtml() {
    const d = this._draft;
    const t = this._view(d, this._sel);
    return `<span class="ico" style="width:46px;height:46px;border-radius:13px;background:${t.tint}">${svg(t.icon, 22, t.color)}</span>
      <div style="display:flex;flex-direction:column;flex:1;min-width:0">
        <span class="big">${esc(t.text)} <small>${esc(t.unit)}</small></span>
        <span class="lab" style="font-size:13px">${esc(t.label)}</span>
      </div>`;
  }

  _editorHtml() {
    const d = this._draft;
    if (!d) {
      return `${svg(ICONS.dot, 28, this._p("faint"))}<div style="font-size:14px">Pick a card</div>
        ${this._error ? `<div class="err">${esc(this._error)}</div>` : ""}`;
    }
    const isNew = this._sel === "new";
    const states = this._hass.states;
    const attrs = d.entity && states[d.entity] ? Object.keys(states[d.entity].attributes) : [];
    const seg = (field, opts) => `<div class="seg" role="group">${opts.map(([v, l]) =>
      `<button data-field="${field}" data-value="${v}" aria-pressed="${String(d[field]) === String(v)}">${l}</button>`).join("")}</div>`;
    const fields = d.kind === "count"
      ? `<div class="field">Entities
          <div class="ents">${d.entities.map((e, j) => `<span class="ent">${esc(states[e]?.attributes.friendly_name || e)}<button data-unent="${j}" aria-label="Remove ${esc(e)}">${svg(ICONS.close, 12, "currentColor", 2.6)}</button></span>`).join("")}</div>
          <input id="f-addent" list="hg-entities" placeholder="Add an entity" autocomplete="off"></div>
         <label>Count when the state is<input id="f-match" value="${esc(d.match)}"></label>`
      : `<label>Entity<input id="f-entity" list="hg-entities" value="${esc(d.entity)}" autocomplete="off"></label>
         <div class="two">
           <label>Attribute<input id="f-attribute" list="hg-attrs" value="${esc(d.attribute)}" placeholder="state" autocomplete="off"></label>
           <label>Subtract<input id="f-subtract" inputmode="decimal" value="${d.subtract ?? ""}" placeholder="—"></label>
         </div>`;
    const here = isNew ? [] : this._placed(d.page).map(([, i]) => i);
    const k = here.indexOf(this._sel);
    return `
      <div class="hero" id="hero">${this._heroHtml()}</div>
      ${isNew ? `<label>Card key<input id="f-key" value="${esc(d.key)}" placeholder="e.g. porch_temp" autocapitalize="off" autocomplete="off"></label>
        <div class="field">Reads${seg("kind", [["entity", "One entity"], ["count", "A count"]])}</div>` : ""}
      ${fields}
      <label>Label<input id="f-label" value="${esc(d.label)}" placeholder="${esc(this._value({ ...d, label: "" }).label)}"></label>
      <div class="field">Widget${seg("page", [[1, "1"], [2, "2"], [3, "3"], [0, "Off"]])}</div>
      <div class="field">Shape${seg("shape", [["tile", "Tile"], ["chip", "Chip"]])}</div>
      ${this._error ? `<div class="err" role="alert">${esc(this._error)}</div>` : ""}
      <div class="status" id="status" aria-live="polite">${esc(this._status)}</div>
      <div class="foot">
        <button class="sq" data-act="earlier" aria-label="Move earlier" ${k > 0 ? "" : "disabled"}>${svg(ICONS.left, 18, "currentColor")}</button>
        <button class="sq" data-act="later" aria-label="Move later" ${k >= 0 && k < here.length - 1 ? "" : "disabled"}>${svg(ICONS.right, 18, "currentColor")}</button>
        <button class="sq" data-act="remove" aria-label="${isNew ? "Discard" : "Delete card"}">${svg(ICONS.trash, 18, this._p("danger"), 2)}</button>
        <button class="save" id="save" data-act="save" ${this._dirty() ? "" : "disabled"}>Save</button>
      </div>
      <datalist id="hg-entities">${Object.keys(states).sort().map((e) => `<option value="${e}">`).join("")}</datalist>
      <datalist id="hg-attrs">${attrs.map((a) => `<option value="${esc(a)}">`).join("")}</datalist>`;
  }

  _deskHtml() {
    return `<div class="wrap">
      <div class="main">${this._header()}<div id="stage" style="display:flex;flex-direction:column;gap:22px">${this._deskStage()}</div></div>
      <aside class="side${this._draft ? "" : " none"}" aria-label="Card">${this._editorHtml()}</aside>
    </div>`;
  }

  _phoneHtml() {
    const dirty = this._dirty();
    return `<div class="phone">${this._header()}
      <div id="stage" style="display:flex;flex-direction:column;gap:18px">${this._phoneStage()}</div>
      ${dirty && !this._draft ? `<button class="save" data-act="save" style="height:48px">Save</button>` : ""}
      ${!this._draft && this._error ? `<div class="err" role="alert">${esc(this._error)}</div>` : ""}
      ${this._draft ? `<div class="scrim" data-act="close"><div class="sheet" role="dialog" aria-label="Card">
          <div class="grab"></div>
          <div style="display:flex;justify-content:flex-end;margin-bottom:-8px"><button class="sq" style="border-radius:50%;width:44px" data-act="close" aria-label="Close">${svg(ICONS.close, 16, "currentColor", 2.4)}</button></div>
          ${this._editorHtml()}</div></div>` : ""}
    </div>`;
  }

  // ---- events -------------------------------------------------------------

  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-size]").forEach((b) => b.addEventListener("click", () => { this._size = b.dataset.size; this._render(); }));
    root.querySelector('[data-act="menu"]')?.addEventListener("click", () =>
      this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true })));
    root.querySelector('[data-act="feed"]')?.addEventListener("click", () => {
      const sw = this._feedSwitch();
      if (sw) this._hass.callService("switch", "toggle", { entity_id: sw });
    });
    this._bindStage();
    this._bindEditor();
  }

  _bindStage() {
    const root = this.shadowRoot;
    const stage = root.getElementById("stage");
    if (!stage) return;
    stage.querySelectorAll("[data-target]").forEach((b) => b.addEventListener("click", () => { this._target = Number(b.dataset.target); this._render(); }));
    stage.querySelectorAll("[data-card]").forEach((b) => b.addEventListener("click", () => this._select(Number(b.dataset.card))));
    stage.querySelectorAll("[data-new]").forEach((b) => b.addEventListener("click", () => this._newCard(Number(b.dataset.new))));
    if (this._phone) return;

    // Drag and drop with a mouse; on a phone cards move from the sheet instead.
    stage.querySelectorAll("[draggable]").forEach((el) => {
      el.addEventListener("dragstart", (e) => { this._drag = Number(el.dataset.card); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", el.dataset.card); });
      el.addEventListener("dragend", () => { this._drag = null; stage.querySelectorAll(".drop,.before").forEach((x) => x.classList.remove("drop", "before")); });
    });
    stage.querySelectorAll("[data-page]").forEach((zone) => {
      const page = Number(zone.dataset.page);
      zone.addEventListener("dragover", (e) => {
        if (this._drag === null) return;
        e.preventDefault();
        zone.classList.add("drop");
        stage.querySelectorAll(".before").forEach((x) => x.classList.remove("before"));
        e.target.closest?.("[data-card]")?.classList.add("before");
      });
      zone.addEventListener("dragleave", (e) => { if (!zone.contains(e.relatedTarget)) zone.classList.remove("drop"); });
      zone.addEventListener("drop", (e) => {
        e.preventDefault();
        const from = this._drag;
        this._drag = null;
        if (from === null) return;
        const over = e.target.closest?.("[data-card]");
        const before = over && over.closest("[data-page]") === zone ? Number(over.dataset.card) : null;
        const ni = this._move(from, page, before === from ? null : before);
        this._sel = ni;
        this._draft = { ...this._cards[ni] };
        if (page !== OFF) this._target = page;
        this._render();
      });
    });
  }

  _bindEditor() {
    const root = this.shadowRoot;
    const on = (id, fn) => root.getElementById(id)?.addEventListener("input", (e) => fn(e.target.value));
    const live = () => { this._paintStage(); this._paintHero(); this._paintStatus(); };
    on("f-key", (v) => { this._draft.key = v.trim().toLowerCase(); this._paintHero(); });
    on("f-entity", (v) => { this._setField("entity", v.trim()); live(); });
    root.getElementById("f-entity")?.addEventListener("change", () => this._render()); // refresh the attribute list
    on("f-attribute", (v) => { this._setField("attribute", v.trim()); live(); });
    on("f-subtract", (v) => { const n = v.trim() === "" ? null : Number(v.replace("−", "-")); if (n === null || !isNaN(n)) { this._setField("subtract", n); live(); } });
    on("f-label", (v) => { this._setField("label", v); live(); });
    on("f-match", (v) => { this._setField("match", v.trim() || "on"); live(); });
    root.getElementById("f-addent")?.addEventListener("change", (e) => {
      const id = e.target.value.trim();
      if (this._hass.states[id] && !this._draft.entities.includes(id)) { this._setField("entities", [...this._draft.entities, id]); this._render(); }
      else e.target.value = "";
    });
    root.querySelectorAll("[data-unent]").forEach((b) => b.addEventListener("click", () => {
      this._setField("entities", this._draft.entities.filter((_, j) => j !== Number(b.dataset.unent))); this._render(); }));
    root.querySelectorAll("[data-field]").forEach((b) => b.addEventListener("click", () => {
      const field = b.dataset.field;
      const value = field === "page" ? Number(b.dataset.value) : b.dataset.value;
      if (field === "page" && this._sel !== "new") {
        const ni = this._move(this._sel, value);
        this._sel = ni;
        this._draft = { ...this._cards[ni] };
        if (value !== OFF) this._target = value;
      } else this._setField(field, value);
      this._render();
    }));
    root.querySelectorAll('[data-act="earlier"]').forEach((b) => b.addEventListener("click", () => this._nudge(-1)));
    root.querySelectorAll('[data-act="later"]').forEach((b) => b.addEventListener("click", () => this._nudge(1)));
    root.querySelectorAll('[data-act="remove"]').forEach((b) => b.addEventListener("click", () => this._remove()));
    root.querySelectorAll('[data-act="save"]').forEach((b) => b.addEventListener("click", () => this._save()));
    root.querySelectorAll('[data-act="close"]').forEach((b) => b.addEventListener("click", (e) => {
      if (e.target !== b && b.classList.contains("scrim")) return; // a tap inside the sheet is not a tap on the scrim
      if (this._sel === "new") { this._sel = null; this._draft = null; } else this._select(null);
      this._render();
    }));
  }
}

if (!customElements.get("home-glance-panel")) customElements.define("home-glance-panel", HomeGlancePanel);
