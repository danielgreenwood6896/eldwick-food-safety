// Record types, default limits and setup. Every form, table, CSV export and report is generated from RECORD_TYPES.
export const ALLERGENS = ["Gluten", "Crustaceans", "Eggs", "Fish", "Peanuts", "Soya", "Milk", "Tree nuts",
  "Celery", "Mustard", "Sesame", "Sulphites", "Lupin", "Molluscs"];

// Default critical limits (editable in Settings - always confirm with your local food safety authority).
export const DEFAULT_LIMITS = {
  fridgeMax: 5, freezerMax: -18, hotHoldMin: 63, cookMin: 75, reheatMin: 70,
  coolTarget: 5, coolMinutes: 120, chilledDeliveryMax: 5, frozenDeliveryMax: -15,
  probeIceTol: 1, probeBoilTol: 1,
};

export const DEFAULT_SETUP = {
  business: "", address: "", manager: "",
  units: [
    { id: "u1", name: "Walk-in fridge", type: "fridge" },
    { id: "u2", name: "Prep fridge", type: "fridge" },
    { id: "u3", name: "Freezer 1", type: "freezer" },
  ],
  staff: [],
  suppliers: [],
  opening: ["Fridges and freezers at correct temperature", "Hand wash basins stocked (soap, paper towels, hot water)",
    "Work surfaces clean and sanitised", "No signs of pests", "Probe thermometer clean and working",
    "Staff fit for work and in clean uniform"],
  closing: ["Food covered, labelled and dated", "Out-of-date food discarded", "Surfaces and equipment cleaned",
    "Floors cleaned", "Bins emptied", "Fridge and freezer doors closed"],
  cleaning: [
    { id: "c1", task: "Clean and sanitise chopping boards", freq: "daily" },
    { id: "c2", task: "Clean fridge seals and shelves", freq: "weekly" },
    { id: "c3", task: "Deep clean extraction canopy and filters", freq: "monthly" },
  ],
  menu: [],  // { id, name, allergens: [] }
  limits: { ...DEFAULT_LIMITS },
};

const num = (k, label, extra = {}) => ({ k, label, type: "number", step: 0.1, required: true, ...extra });

// check(record, setup) returns { ok: boolean, msg } ; ok=false forces a corrective action
export const RECORD_TYPES = [
  {
    id: "temp", group: "Temperatures", name: "Fridge / freezer check", icon: "🧊",
    fields: [{ k: "unit", label: "Unit", type: "unit", required: true }, num("temp", "Temperature (°C)")],
    check(r, s) {
      const u = s.units.find(x => x.id === r.unit) || {}, L = s.limits;
      const max = u.type === "freezer" ? L.freezerMax : L.fridgeMax;
      return { ok: r.temp <= max, msg: `${u.type === "freezer" ? "Freezer" : "Fridge"} must be ≤ ${max} °C` };
    },
    summary: (r, s) => `${unitName(s, r.unit)}: ${r.temp} °C`,
    actions: ["Moved food to another fridge", "Discarded high-risk food", "Adjusted thermostat, re-checked in 30 min",
      "Called engineer", "Door was open, closed and re-checked"],
  },
  {
    id: "delivery", group: "Goods in", name: "Delivery check", icon: "🚚",
    fields: [
      { k: "supplier", label: "Supplier", type: "supplier", required: true },
      { k: "items", label: "Items", type: "text", required: true, placeholder: "e.g. chicken breast 5 kg, cream 2 L" },
      { k: "kind", label: "Type", type: "select", options: ["Chilled", "Frozen", "Ambient"], required: true },
      num("temp", "Temperature (°C)", { required: false, showIf: r => r.kind !== "Ambient" }),
      { k: "packaging", label: "Packaging intact and clean", type: "yesno", required: true },
      { k: "dates", label: "Use-by / best-before dates OK", type: "yesno", required: true },
      { k: "accepted", label: "Delivery accepted", type: "yesno", required: true },
    ],
    check(r, s) {
      const L = s.limits, probs = [];
      if (r.kind === "Chilled" && !(r.temp <= L.chilledDeliveryMax)) probs.push(`chilled must be ≤ ${L.chilledDeliveryMax} °C`);
      if (r.kind === "Frozen" && !(r.temp <= L.frozenDeliveryMax)) probs.push(`frozen must be ≤ ${L.frozenDeliveryMax} °C`);
      if (r.packaging === "No") probs.push("packaging damaged");
      if (r.dates === "No") probs.push("dates not OK");
      if (r.accepted === "No") probs.push("delivery rejected");
      return { ok: !probs.length, msg: probs.join(", ") };
    },
    summary: r => `${r.supplier}: ${r.items}${r.temp != null && r.temp !== "" ? ` (${r.temp} °C)` : ""}${r.accepted === "No" ? " – REJECTED" : ""}`,
    actions: ["Rejected and returned to supplier", "Accepted, used immediately", "Informed supplier in writing"],
  },
  {
    id: "cook", group: "Cooking", name: "Cooking core temperature", icon: "🔥",
    fields: [{ k: "food", label: "Food / dish", type: "menu", required: true }, num("temp", "Core temperature (°C)")],
    check: (r, s) => ({ ok: r.temp >= s.limits.cookMin, msg: `Core temperature must be ≥ ${s.limits.cookMin} °C` }),
    summary: r => `${r.food}: ${r.temp} °C`,
    actions: ["Continued cooking and re-probed", "Discarded"],
  },
  {
    id: "cool", group: "Cooking", name: "Cooling", icon: "❄️",
    fields: [
      { k: "food", label: "Food / dish", type: "menu", required: true },
      { k: "start", label: "Cooling started", type: "time", required: true },
      num("startTemp", "Start temperature (°C)"),
      { k: "end", label: "Time in fridge", type: "time", required: true },
      num("endTemp", "Temperature going into fridge (°C)"),
    ],
    check(r, s) {
      const mins = minutesBetween(r.start, r.end), L = s.limits, probs = [];
      if (mins > L.coolMinutes) probs.push(`took ${mins} min (max ${L.coolMinutes})`);
      if (r.endTemp > L.coolTarget) probs.push(`must reach ≤ ${L.coolTarget} °C`);
      return { ok: !probs.length, msg: probs.join(", ") };
    },
    summary: r => `${r.food}: ${r.startTemp} → ${r.endTemp} °C in ${minutesBetween(r.start, r.end)} min`,
    actions: ["Discarded", "Split into smaller portions, used ice bath", "Reheated to ≥ 70 °C and served immediately"],
  },
  {
    id: "reheat", group: "Cooking", name: "Reheating", icon: "♨️",
    fields: [{ k: "food", label: "Food / dish", type: "menu", required: true }, num("temp", "Core temperature (°C)")],
    check: (r, s) => ({ ok: r.temp >= s.limits.reheatMin, msg: `Reheat to ≥ ${s.limits.reheatMin} °C` }),
    summary: r => `${r.food}: ${r.temp} °C`, actions: ["Continued reheating and re-probed", "Discarded"],
  },
  {
    id: "hothold", group: "Cooking", name: "Hot holding", icon: "🍲",
    fields: [{ k: "food", label: "Food / dish", type: "menu", required: true }, num("temp", "Temperature (°C)")],
    check: (r, s) => ({ ok: r.temp >= s.limits.hotHoldMin, msg: `Hot holding must be ≥ ${s.limits.hotHoldMin} °C` }),
    summary: r => `${r.food}: ${r.temp} °C`,
    actions: ["Reheated to ≥ 70 °C", "Discarded (held below 63 °C over 2 hours)", "Turned up bain-marie"],
  },
  {
    id: "opening", group: "Daily checks", name: "Opening checks", icon: "🌅", checklist: "opening",
    fields: [], check: checklistCheck, summary: checklistSummary, actions: ["Fixed before opening", "Reported to manager"],
  },
  {
    id: "closing", group: "Daily checks", name: "Closing checks", icon: "🌙", checklist: "closing",
    fields: [], check: checklistCheck, summary: checklistSummary, actions: ["Fixed before leaving", "Reported to manager"],
  },
  {
    id: "cleaning", group: "Daily checks", name: "Cleaning sign-off", icon: "🧽",
    fields: [{ k: "task", label: "Task", type: "cleaning", required: true },
      { k: "done", label: "Completed to standard", type: "yesno", required: true }],
    check: r => ({ ok: r.done === "Yes", msg: "Task not completed" }),
    summary: (r, s) => `${cleaningName(s, r.task)}${r.done === "No" ? " – NOT DONE" : ""}`,
    actions: ["Completed later today", "Rescheduled, manager informed"],
  },
  {
    id: "probe", group: "Equipment", name: "Probe calibration", icon: "🌡️",
    fields: [{ k: "probe", label: "Probe", type: "text", required: true, placeholder: "e.g. Probe 1" },
      num("ice", "Reading in iced water (°C)"), num("boil", "Reading in boiling water (°C)")],
    check(r, s) {
      const L = s.limits, ok = Math.abs(r.ice) <= L.probeIceTol && Math.abs(r.boil - 100) <= L.probeBoilTol;
      return { ok, msg: `Must read 0 ±${L.probeIceTol} °C and 100 ±${L.probeBoilTol} °C` };
    },
    summary: r => `${r.probe}: ice ${r.ice} °C, boiling ${r.boil} °C`, actions: ["Probe replaced", "Probe sent for recalibration"],
  },
  {
    id: "pest", group: "Equipment", name: "Pest / maintenance issue", icon: "🐭",
    fields: [{ k: "kind", label: "Type", type: "select", options: ["Pest sighting", "Equipment fault", "Building / structure"], required: true },
      { k: "detail", label: "What and where", type: "text", required: true }],
    check: () => ({ ok: false, msg: "Issue reported" }),
    summary: r => `${r.kind}: ${r.detail}`, actions: ["Pest control company called", "Area cleaned and food protected", "Engineer called", "Repaired"],
  },
  {
    id: "training", group: "Staff", name: "Staff training", icon: "🎓",
    fields: [{ k: "trainee", label: "Staff member trained", type: "staff", required: true },
      { k: "topic", label: "Topic", type: "select", required: true,
        options: ["Induction / food safety basics", "Allergen awareness", "HACCP", "Cleaning and chemicals", "Personal hygiene", "Temperature control", "Other"] },
      { k: "trainer", label: "Trainer / course", type: "text", required: true }],
    check: () => ({ ok: true }), summary: (r, s) => `${staffName(s, r.trainee)}: ${r.topic} (${r.trainer})`, actions: [],
  },
];

// what must be done each day (used by the Today screen)
export function dueToday(setup, records, now = new Date()) {
  const day = isoDate(now), todays = records.filter(r => r.date === day && !r.voided), out = [];
  const pm = now.getHours() >= 12;
  for (const u of setup.units) {
    const done = todays.filter(r => r.type === "temp" && r.data.unit === u.id);
    out.push({ type: "temp", label: `${u.name} – morning check`, done: done.some(r => hourOf(r) < 12), preset: { unit: u.id } });
    out.push({ type: "temp", label: `${u.name} – afternoon check`, done: done.some(r => hourOf(r) >= 12), preset: { unit: u.id }, later: !pm });
  }
  out.push({ type: "opening", label: "Opening checks", done: todays.some(r => r.type === "opening") });
  out.push({ type: "closing", label: "Closing checks", done: todays.some(r => r.type === "closing"), later: now.getHours() < 17 });
  for (const c of setup.cleaning) {
    const since = { daily: 1, weekly: 7, monthly: 30 }[c.freq] || 1;
    const last = records.filter(r => r.type === "cleaning" && r.data.task === c.id && r.data.done === "Yes" && !r.voided)
      .map(r => r.date).sort().pop();
    const dueNow = !last || daysBetween(last, day) >= since;
    if (dueNow || (last === day)) out.push({ type: "cleaning", label: `${c.task} (${c.freq})`, done: !dueNow, preset: { task: c.id } });
  }
  const lastProbe = records.filter(r => r.type === "probe" && !r.voided).map(r => r.date).sort().pop();
  if (!lastProbe || daysBetween(lastProbe, day) >= 30) out.push({ type: "probe", label: "Monthly probe calibration", done: false });
  return out;
}

function checklistCheck(r, s) {
  const items = s[r._checklist] || [], no = items.filter((_, i) => r["i" + i] !== "Yes");
  return { ok: !no.length, msg: no.length ? `Not OK: ${no.join("; ")}` : "" };
}
function checklistSummary(r, s) {
  const items = s[r._checklist] || [], ok = items.filter((_, i) => r["i" + i] === "Yes").length;
  return `${ok}/${items.length} OK`;
}
export const unitName = (s, id) => (s.units.find(u => u.id === id) || { name: id }).name;
export const staffName = (s, id) => (s.staff.find(u => u.id === id) || { name: id }).name;
export const cleaningName = (s, id) => (s.cleaning.find(u => u.id === id) || { task: id }).task;
export function minutesBetween(a, b) {
  if (!a || !b) return 0;
  const [h1, m1] = a.split(":").map(Number), [h2, m2] = b.split(":").map(Number);
  let d = h2 * 60 + m2 - (h1 * 60 + m1); if (d < 0) d += 1440; return d;
}
export const isoDate = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
export const daysBetween = (a, b) => Math.round((new Date(b) - new Date(a)) / 86400000);
const hourOf = r => new Date(r.at).getHours();
