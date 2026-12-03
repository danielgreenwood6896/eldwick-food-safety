import { RECORD_TYPES, DEFAULT_SETUP, ALLERGENS, dueToday, unitName, staffName, cleaningName, isoDate, minutesBetween } from "./config.js";
import * as db from "./db.js";
import { demoData } from "./demo.js";

const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const TYPE = Object.fromEntries(RECORD_TYPES.map(t => [t.id, t]));
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
const fmtTime = iso => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const fmtDate = d => new Date(d + "T12:00").toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", year: "numeric" });

let setup, records = [], user = localStorage.getItem("hkl-user") || "";

/* ------------------------------------------------------------------ boot */
async function boot() {
  setup = { ...structuredClone(DEFAULT_SETUP), ...(await db.getKV("setup") || {}) };
  setup.limits = { ...DEFAULT_SETUP.limits, ...(setup.limits || {}) };
  records = await db.getAll();
  db.persist();
  window.addEventListener("hashchange", route);
  document.addEventListener("click", onClick);
  document.addEventListener("change", onChange);
  if ("serviceWorker" in navigator && location.protocol !== "file:") navigator.serviceWorker.register("sw.js").catch(() => {});
  if (new URLSearchParams(location.search).has("demo") && !setup.business) await loadDemo();
  if (!location.hash) location.hash = setup.business ? "#today" : "#welcome";
  route();
}
const saveSetup = () => db.setKV("setup", setup);
const checkOf = (type, data) => type.check({ ...data, _checklist: type.checklist }, setup);

/* ------------------------------------------------------------------ router */
function route() {
  const [view, arg, arg2] = location.hash.slice(1).split("?")[0].split("/");
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("on", a.getAttribute("href") === "#" + view));
  renderHeader();
  const v = { welcome, today, record, form: () => form(arg, arg2), history, report, allergens, setup: setupView }[view] || today;
  $("#view").innerHTML = v();
  window.scrollTo(0, 0);
}
function renderHeader() {
  $("#biz").textContent = setup.business || "HACCP Kitchen Log";
  $("#who").innerHTML = `<option value="">Who is recording?</option>` +
    setup.staff.filter(s => !s.left).map(s => `<option value="${s.id}" ${s.id === user ? "selected" : ""}>${esc(s.name)}</option>`).join("");
}

/* ------------------------------------------------------------------ views */
function welcome() {
  return `<div class="card hero"><h2>Paperless food safety records</h2>
  <p>Record fridge temperatures, deliveries, cooking, cooling, cleaning and more on this device. Failed checks force a
  corrective action, records can't be secretly changed, and you can print an inspection-ready report at any time.</p>
  <p class="muted">Your data stays on this device (no account, no internet needed after the first visit). Back it up from the Report page.</p>
  <div class="row"><a class="btn primary" href="#setup">Set up my kitchen</a><button class="btn" data-act="demo">Try it with demo data</button></div></div>`;
}

function today() {
  if (!setup.business) return welcome();
  const due = dueToday(setup, records), now = due.filter(d => !d.later), done = now.filter(d => d.done).length;
  const day = isoDate(new Date()), todays = records.filter(r => r.date === day).sort((a, b) => b.at.localeCompare(a.at));
  const fails = todays.filter(r => !r.ok && !r.voided);
  const pct = now.length ? Math.round(100 * done / now.length) : 100;
  return `<div class="grid2">
  <div class="card"><h2>Today · ${fmtDate(day)}</h2>
    <div class="progress"><div style="width:${pct}%"></div></div><p class="muted">${done} of ${now.length} checks due so far are done</p>
    <ul class="due">${due.map(d => `<li class="${d.done ? "done" : d.later ? "later" : "todo"}">
      <span>${d.done ? "✅" : d.later ? "🕒" : "⬜"} ${esc(d.label)}</span>
      ${d.done ? "" : `<a class="btn small ${d.later ? "" : "primary"}" href="#form/${d.type}/${encodeURIComponent(JSON.stringify(d.preset || {}))}">Record</a>`}</li>`).join("")}</ul>
  </div>
  <div class="card"><h2>Quick record</h2><div class="tiles">${RECORD_TYPES.map(t => `<a class="tile" href="#form/${t.id}"><span>${t.icon}</span>${esc(t.name)}</a>`).join("")}</div></div>
  <div class="card full"><h2>Today's problems ${fails.length ? `<span class="badge bad">${fails.length}</span>` : `<span class="badge good">none</span>`}</h2>
    ${fails.length ? table(fails, true) : `<p class="muted">No failed checks today.</p>`}</div>
  <div class="card full"><h2>Today's records (${todays.length})</h2>${todays.length ? table(todays) : `<p class="muted">Nothing recorded yet today.</p>`}</div>
  </div>`;
}

function record() {
  const groups = [...new Set(RECORD_TYPES.map(t => t.group))];
  return groups.map(g => `<div class="card"><h2>${g}</h2><div class="tiles">${RECORD_TYPES.filter(t => t.group === g)
    .map(t => `<a class="tile" href="#form/${t.id}"><span>${t.icon}</span>${esc(t.name)}</a>`).join("")}</div></div>`).join("");
}

function fieldHtml(f, val) {
  const name = `name="${f.k}" ${f.required ? "data-req" : ""}`;
  const opts = (list, label = x => x, value = x => x) => `<select ${name}><option value="">Choose…</option>${list.map(o =>
    `<option value="${esc(value(o))}" ${String(value(o)) === String(val ?? "") ? "selected" : ""}>${esc(label(o))}</option>`).join("")}</select>`;
  let input;
  switch (f.type) {
    case "number": input = `<input type="number" inputmode="decimal" step="${f.step}" ${name} value="${esc(val ?? "")}">`; break;
    case "time": input = `<input type="time" ${name} value="${esc(val ?? "")}">`; break;
    case "select": input = opts(f.options); break;
    case "yesno": input = `<div class="yn" data-k="${f.k}">${["Yes", "No"].map(v => `<label><input type="radio" name="${f.k}" value="${v}" ${val === v ? "checked" : ""} ${f.required ? "data-req" : ""}> ${v}</label>`).join("")}</div>`; break;
    case "unit": input = opts(setup.units, u => `${u.name} (${u.type})`, u => u.id); break;
    case "staff": input = opts(setup.staff.filter(s => !s.left), s => s.name, s => s.id); break;
    case "cleaning": input = opts(setup.cleaning, c => `${c.task} (${c.freq})`, c => c.id); break;
    case "supplier": input = `<input list="dl-sup" ${name} value="${esc(val ?? "")}" autocomplete="off"><datalist id="dl-sup">${setup.suppliers.map(s => `<option value="${esc(s.name)}">`).join("")}</datalist>`; break;
    case "menu": input = `<input list="dl-menu" ${name} value="${esc(val ?? "")}" autocomplete="off"><datalist id="dl-menu">${setup.menu.map(s => `<option value="${esc(s.name)}">`).join("")}</datalist>`; break;
    default: input = `<input type="text" ${name} value="${esc(val ?? "")}" placeholder="${esc(f.placeholder || "")}">`;
  }
  return `<label class="field" data-field="${f.k}"><span>${esc(f.label)}${f.required ? " *" : ""}</span>${input}</label>`;
}

function form(typeId, presetJson) {
  const t = TYPE[typeId]; if (!t) return record();
  let preset = {}; try { preset = JSON.parse(decodeURIComponent(presetJson || "")) || {}; } catch {}
  const fields = t.checklist ? (setup[t.checklist] || []).map((item, i) => ({ k: "i" + i, label: item, type: "yesno", required: true })) : t.fields;
  return `<div class="card narrow"><h2>${t.icon} ${esc(t.name)}</h2>
  ${!user ? `<p class="warn">Choose <b>who is recording</b> at the top of the screen first.</p>` : ""}
  <form id="recForm" data-type="${t.id}" autocomplete="off">
    ${fields.map(f => fieldHtml(f, preset[f.k])).join("")}
    <div id="verdict"></div>
    <div id="caBox" hidden><label class="field"><span>Corrective action taken *</span>
      <select name="_action"><option value="">Choose…</option>${t.actions.map(a => `<option>${esc(a)}</option>`).join("")}<option value="other">Other (describe below)</option></select></label>
      <label class="field"><span>Details</span><textarea name="_note" rows="2" placeholder="What did you do? Who was told?"></textarea></label></div>
    <label class="field"><span>Notes (optional)</span><input type="text" name="_notes"></label>
    <div class="row"><button class="btn primary" type="submit">Save record</button><a class="btn" href="#today">Cancel</a></div>
  </form></div>`;
}

function readForm(f) {
  const fd = new FormData(f), data = {};
  for (const [k, v] of fd.entries()) data[k] = v;
  const t = TYPE[f.dataset.type];
  (t.fields || []).forEach(x => { if (x.type === "number" && data[x.k] !== undefined && data[x.k] !== "") data[x.k] = parseFloat(data[x.k]); });
  return data;
}
function liveCheck() {
  const f = $("#recForm"); if (!f) return;
  const t = TYPE[f.dataset.type], data = readForm(f);
  (t.fields || []).forEach(x => { if (x.showIf) { const el = f.querySelector(`[data-field="${x.k}"]`); el.hidden = !x.showIf(data); } });
  const fields = t.checklist ? (setup[t.checklist] || []).map((_, i) => "i" + i) : t.fields.filter(x => x.required && !(x.showIf && !x.showIf(data))).map(x => x.k);
  const complete = fields.every(k => data[k] !== undefined && data[k] !== "");
  const tempNeeded = t.id === "delivery" && data.kind && data.kind !== "Ambient" && (data.temp === undefined || data.temp === "");
  if (!complete || tempNeeded) { $("#verdict").innerHTML = ""; $("#caBox").hidden = true; return; }
  const c = checkOf(t, data);
  $("#verdict").innerHTML = c.ok ? `<p class="pass">✅ Within limits</p>` : `<p class="fail">⚠️ ${esc(c.msg || "Check failed")} – a corrective action is required</p>`;
  $("#caBox").hidden = c.ok || !t.actions.length;
}

async function submitForm(f) {
  if (!user) { toast("Choose who is recording first", true); $("#who").focus(); return; }
  const t = TYPE[f.dataset.type], data = readForm(f);
  const missing = [...f.querySelectorAll("[data-req]")].filter(el => !el.closest("[hidden]"))
    .map(el => el.name).filter((k, i, a) => a.indexOf(k) === i).filter(k => data[k] === undefined || data[k] === "");
  if (t.id === "delivery" && data.kind !== "Ambient" && (data.temp === undefined || data.temp === "")) missing.push("temp");
  if (missing.length) { toast("Please fill in every field marked *", true); return; }
  const c = checkOf(t, data);
  const action = data._action === "other" ? "" : data._action || "", note = (data._note || "").trim();
  if (!c.ok && t.actions.length && !action && !note) { toast("Record the corrective action you took", true); return; }
  const now = new Date();
  const rec = { id: uid(), type: t.id, at: now.toISOString(), date: isoDate(now), by: user, ok: c.ok, msg: c.ok ? "" : c.msg,
    action: [action, note].filter(Boolean).join(" – "), notes: data._notes || "", voided: false,
    data: Object.fromEntries(Object.entries(data).filter(([k]) => !k.startsWith("_"))) };
  if (t.checklist) rec.data._items = setup[t.checklist].slice();
  await db.put(rec); records.push(rec);
  toast(c.ok ? "Saved ✓" : "Saved with corrective action");
  location.hash = "#today";
}

function summaryOf(r) {
  const t = TYPE[r.type];
  try { return t.summary({ ...r.data, _checklist: t.checklist }, setup); } catch { return ""; }
}
function table(rows, showAction = true, opts = {}) {
  return `<div class="tablewrap"><table><tr><th>When</th><th>Record</th><th>Details</th><th>Result</th>${showAction ? "<th>Corrective action</th>" : ""}<th>By</th>${opts.voidBtn ? "<th></th>" : ""}</tr>
  ${rows.map(r => `<tr class="${r.voided ? "voided" : ""}">
    <td>${opts.withDate ? esc(r.date) + " " : ""}${fmtTime(r.at)}</td><td>${TYPE[r.type]?.icon || ""} ${esc(TYPE[r.type]?.name || r.type)}</td>
    <td>${esc(summaryOf(r))}${r.notes ? `<br><small>${esc(r.notes)}</small>` : ""}${r.voided ? `<br><small class="bad-t">VOIDED by ${esc(staffName(setup, r.voidBy))}: ${esc(r.voidReason)}</small>` : ""}</td>
    <td>${r.ok ? `<span class="badge good">OK</span>` : `<span class="badge bad">FAIL</span><br><small>${esc(r.msg)}</small>`}</td>
    ${showAction ? `<td>${esc(r.action || (r.ok ? "" : "—"))}</td>` : ""}<td>${esc(staffName(setup, r.by))}</td>
    ${opts.voidBtn ? `<td>${r.voided ? "" : `<button class="btn small ghost" data-act="void" data-id="${r.id}">Void</button>`}</td>` : ""}</tr>`).join("")}</table></div>`;
}

function history() {
  const p = new URLSearchParams(location.hash.split("?")[1] || "");
  const from = p.get("from") || isoDate(new Date(Date.now() - 6 * 864e5)), to = p.get("to") || isoDate(new Date());
  const type = p.get("type") || "", fails = p.get("fails") === "1";
  const rows = records.filter(r => r.date >= from && r.date <= to && (!type || r.type === type) && (!fails || !r.ok))
    .sort((a, b) => b.at.localeCompare(a.at));
  return `<div class="card"><h2>Records</h2><form class="filters" id="histForm">
    <label>From <input type="date" name="from" value="${from}"></label><label>To <input type="date" name="to" value="${to}"></label>
    <label>Type <select name="type"><option value="">All</option>${RECORD_TYPES.map(t => `<option value="${t.id}" ${t.id === type ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select></label>
    <label class="inline"><input type="checkbox" name="fails" value="1" ${fails ? "checked" : ""}> Problems only</label>
    <button class="btn">Show</button></form>
    <p class="muted">${rows.length} records. Records cannot be edited or deleted; a mistake is voided with a reason and stays visible.</p>
    ${rows.length ? table(rows, true, { withDate: true, voidBtn: true }) : ""}</div>`;
}

function report() {
  const p = new URLSearchParams(location.hash.split("?")[1] || "");
  const from = p.get("from") || isoDate(new Date(Date.now() - 29 * 864e5)), to = p.get("to") || isoDate(new Date());
  const rows = records.filter(r => r.date >= from && r.date <= to).sort((a, b) => a.at.localeCompare(b.at));
  const live = rows.filter(r => !r.voided), fails = live.filter(r => !r.ok);
  const days = Math.round((new Date(to) - new Date(from)) / 864e5) + 1;
  const tempDays = new Set(live.filter(r => r.type === "temp").map(r => r.date)).size;
  const training = records.filter(r => r.type === "training" && !r.voided);
  return `<div class="card noprint"><h2>Inspection report & backup</h2><form class="filters" id="repForm">
    <label>From <input type="date" name="from" value="${from}"></label><label>To <input type="date" name="to" value="${to}"></label><button class="btn">Update</button></form>
    <div class="row"><button class="btn primary" data-act="print">🖨️ Print / save as PDF</button><button class="btn" data-act="csv">⬇️ Export CSV</button>
    <button class="btn" data-act="backup">💾 Backup (JSON)</button><label class="btn">♻️ Restore backup<input type="file" accept=".json" id="restore" hidden></label></div>
    <p class="muted">Back up at least weekly and keep the file somewhere safe (email it to yourself or save to cloud storage). Data lives only on this device.</p></div>
  <div class="card printable">
    <h1>${esc(setup.business)} – Food safety records</h1>
    <p>${esc(setup.address)}${setup.manager ? ` · Person in charge: ${esc(setup.manager)}` : ""}<br>Period: <b>${fmtDate(from)} – ${fmtDate(to)}</b> (${days} days) · Printed ${new Date().toLocaleString()}</p>
    <div class="stats"><div><b>${live.length}</b>records</div><div><b>${fails.length}</b>failed checks</div>
      <div><b>${fails.filter(r => r.action).length}/${fails.length}</b>with corrective action</div><div><b>${tempDays}/${days}</b>days with temperature checks</div>
      <div><b>${rows.length - live.length}</b>voided entries</div></div>
    <h2>Failed checks and corrective actions</h2>${fails.length ? table(fails, true, { withDate: true }) : "<p>None in this period.</p>"}
    ${RECORD_TYPES.map(t => { const rs = rows.filter(r => r.type === t.id); return rs.length ? `<h2>${t.icon} ${esc(t.name)} (${rs.length})</h2>${table(rs, true, { withDate: true })}` : ""; }).join("")}
    <h2>Staff training records</h2>${training.length ? `<table><tr><th>Date</th><th>Staff</th><th>Topic</th><th>Trainer</th></tr>${training.map(r =>
      `<tr><td>${r.date}</td><td>${esc(staffName(setup, r.data.trainee))}</td><td>${esc(r.data.topic)}</td><td>${esc(r.data.trainer)}</td></tr>`).join("")}</table>` : "<p>No training recorded.</p>"}
    <h2>Approved suppliers</h2>${setup.suppliers.length ? `<table><tr><th>Supplier</th><th>Products</th><th>Contact</th></tr>${setup.suppliers.map(s =>
      `<tr><td>${esc(s.name)}</td><td>${esc(s.products)}</td><td>${esc(s.contact)}</td></tr>`).join("")}</table>` : "<p>No suppliers listed.</p>"}
    <h2>Allergen information</h2>${allergenTable()}
    <p class="muted">Critical limits used: fridge ≤ ${setup.limits.fridgeMax} °C · freezer ≤ ${setup.limits.freezerMax} °C · cooking ≥ ${setup.limits.cookMin} °C ·
      reheating ≥ ${setup.limits.reheatMin} °C · hot holding ≥ ${setup.limits.hotHoldMin} °C · cooling to ≤ ${setup.limits.coolTarget} °C within ${setup.limits.coolMinutes} min.</p>
  </div>`;
}

function allergenTable(editable = false) {
  if (!setup.menu.length) return `<p class="muted">No dishes added yet.</p>`;
  return `<div class="tablewrap"><table class="allergen"><tr><th>Dish</th>${ALLERGENS.map(a => `<th class="rot"><span>${a}</span></th>`).join("")}${editable ? "<th></th>" : ""}</tr>
  ${setup.menu.map(m => `<tr><td>${esc(m.name)}</td>${ALLERGENS.map(a => `<td class="${m.allergens.includes(a) ? "has" : ""}">${editable
    ? `<input type="checkbox" data-allergen="${a}" data-dish="${m.id}" ${m.allergens.includes(a) ? "checked" : ""}>` : m.allergens.includes(a) ? "●" : ""}</td>`).join("")}
    ${editable ? `<td><button class="btn small ghost" data-act="delDish" data-id="${m.id}">Remove</button></td>` : ""}</tr>`).join("")}</table></div>`;
}
function allergens() {
  return `<div class="card noprint"><h2>Allergen matrix</h2><p class="muted">Tick the allergens in each dish (the 14 EU-regulated allergens). Print it for staff and customers.</p>
    <form class="row" id="dishForm"><input name="dish" placeholder="Dish name" required><button class="btn primary">Add dish</button><button type="button" class="btn" data-act="print">🖨️ Print</button></form>
    ${allergenTable(true)}</div>
  <div class="card printable printonly"><h1>${esc(setup.business)} – Allergen information</h1>${allergenTable()}<p>Please ask staff if you have an allergy. Updated ${new Date().toLocaleDateString()}.</p></div>`;
}

function listEditor(key, cols, title, help = "") {
  const rows = setup[key];
  return `<div class="card"><h2>${title}</h2>${help ? `<p class="muted">${help}</p>` : ""}
  <div class="tablewrap"><table class="edit" data-list="${key}"><tr>${cols.map(c => `<th>${c.label}</th>`).join("")}<th></th></tr>
  ${rows.map((r, i) => `<tr>${cols.map(c => `<td>${c.options ? `<select data-i="${i}" data-k="${c.k}">${c.options.map(o => `<option ${r[c.k] === o ? "selected" : ""}>${o}</option>`).join("")}</select>`
    : `<input data-i="${i}" data-k="${c.k}" value="${esc(typeof r === "string" ? r : r[c.k])}">`}</td>`).join("")}
    <td><button class="btn small ghost" data-act="delRow" data-list="${key}" data-i="${i}">${key === "staff" ? (r.left ? "Re-activate" : "Left") : "Remove"}</button></td></tr>`).join("")}</table></div>
  <button class="btn small" data-act="addRow" data-list="${key}">+ Add</button></div>`;
}
function setupView() {
  const L = setup.limits, lim = (k, label) => `<label class="field"><span>${label}</span><input type="number" step="0.5" data-limit="${k}" value="${L[k]}"></label>`;
  return `<div class="card"><h2>Business</h2><div class="grid3">
    <label class="field"><span>Business name *</span><input data-setup="business" value="${esc(setup.business)}"></label>
    <label class="field"><span>Address</span><input data-setup="address" value="${esc(setup.address)}"></label>
    <label class="field"><span>Person in charge</span><input data-setup="manager" value="${esc(setup.manager)}"></label></div></div>
  ${listEditor("staff", [{ k: "name", label: "Name" }, { k: "role", label: "Role" }], "Staff", "Everyone who records checks. Staff who leave are kept (marked as left) so old records still show their name.")}
  ${listEditor("units", [{ k: "name", label: "Name" }, { k: "type", label: "Type", options: ["fridge", "freezer"] }], "Fridges and freezers", "Each unit is checked twice a day.")}
  ${listEditor("suppliers", [{ k: "name", label: "Supplier" }, { k: "products", label: "Products" }, { k: "contact", label: "Contact" }], "Approved suppliers")}
  ${listEditor("cleaning", [{ k: "task", label: "Task" }, { k: "freq", label: "How often", options: ["daily", "weekly", "monthly"] }], "Cleaning schedule")}
  ${listEditor("opening", [{ k: "item", label: "Check" }], "Opening checklist")}
  ${listEditor("closing", [{ k: "item", label: "Check" }], "Closing checklist")}
  <div class="card"><h2>Critical limits</h2><p class="muted">Defaults follow common food safety guidance. Confirm them with your local authority or food safety management system.</p><div class="grid3">
    ${lim("fridgeMax", "Fridge max (°C)")}${lim("freezerMax", "Freezer max (°C)")}${lim("cookMin", "Cooking core min (°C)")}
    ${lim("reheatMin", "Reheating min (°C)")}${lim("hotHoldMin", "Hot holding min (°C)")}${lim("coolTarget", "Cooling target (°C)")}
    ${lim("coolMinutes", "Cooling time max (min)")}${lim("chilledDeliveryMax", "Chilled delivery max (°C)")}${lim("frozenDeliveryMax", "Frozen delivery max (°C)")}</div></div>
  <div class="card"><h2>Data</h2><div class="row"><button class="btn" data-act="demo">Load demo data</button>
    <button class="btn danger" data-act="wipe">Erase everything on this device</button></div><div id="wipeBox"></div></div>`;
}

/* ------------------------------------------------------------------ events */
async function onClick(e) {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const act = b.dataset.act;
  if (act === "print") window.print();
  if (act === "demo") { await loadDemo(); toast("Demo data loaded"); location.hash = "#today"; route(); }
  if (act === "wipe") { $("#wipeBox").innerHTML = `<p class="warn">This permanently deletes all records on this device. Type <b>ERASE</b> to confirm.</p><div class="row"><input id="wipeTxt"><button class="btn danger" data-act="wipe2">Erase</button></div>`; }
  if (act === "wipe2" && $("#wipeTxt").value === "ERASE") { await db.clearAll(); localStorage.removeItem("hkl-user"); location.hash = "#welcome"; location.reload(); }
  if (act === "addRow") { const k = b.dataset.list; const blank = { staff: { name: "", role: "" }, units: { name: "", type: "fridge" }, suppliers: { name: "", products: "", contact: "" }, cleaning: { task: "", freq: "daily" } }[k];
    if (blank) setup[k].push({ id: uid(), ...blank }); else setup[k].push(""); await saveSetup(); route(); }
  if (act === "delRow") { const k = b.dataset.list, i = +b.dataset.i;
    if (k === "staff") setup.staff[i].left = !setup.staff[i].left; else setup[k].splice(i, 1); await saveSetup(); route(); }
  if (act === "delDish") { setup.menu = setup.menu.filter(m => m.id !== b.dataset.id); await saveSetup(); route(); }
  if (act === "void") {
    const row = b.closest("tr"); if (row.nextElementSibling?.classList.contains("voidrow")) return;
    row.insertAdjacentHTML("afterend", `<tr class="voidrow"><td colspan="7"><div class="row"><input placeholder="Reason, e.g. entered wrong fridge" id="vr-${b.dataset.id}"><button class="btn small danger" data-act="void2" data-id="${b.dataset.id}">Confirm void</button></div></td></tr>`);
  }
  if (act === "void2") {
    const reason = $(`#vr-${b.dataset.id}`).value.trim(); if (!reason) return toast("Give a reason", true);
    if (!user) return toast("Choose who is recording first", true);
    const r = records.find(x => x.id === b.dataset.id); Object.assign(r, { voided: true, voidReason: reason, voidBy: user, voidAt: new Date().toISOString() });
    await db.put(r); toast("Record voided"); route();
  }
  if (act === "csv") download(`haccp-records-${isoDate(new Date())}.csv`, toCsv(), "text/csv");
  if (act === "backup") download(`haccp-backup-${isoDate(new Date())}.json`, JSON.stringify({ app: "haccp-kitchen-log", version: 1, exported: new Date().toISOString(), setup, records }, null, 1), "application/json");
}
async function onChange(e) {
  const t = e.target;
  if (t.id === "who") { user = t.value; localStorage.setItem("hkl-user", user); if (location.hash.startsWith("#form")) route(); return; }
  if (t.closest("#recForm")) return liveCheck();
  if (t.dataset.setup) { setup[t.dataset.setup] = t.value.trim(); await saveSetup(); renderHeader(); return; }
  if (t.dataset.limit) { setup.limits[t.dataset.limit] = parseFloat(t.value); await saveSetup(); return; }
  if (t.dataset.allergen) { const m = setup.menu.find(x => x.id === t.dataset.dish); m.allergens = t.checked ? [...m.allergens, t.dataset.allergen] : m.allergens.filter(a => a !== t.dataset.allergen); await saveSetup(); return; }
  if (t.dataset.i !== undefined && t.closest("[data-list]")) { const k = t.closest("[data-list]").dataset.list, i = +t.dataset.i;
    if (typeof setup[k][i] === "string") setup[k][i] = t.value; else setup[k][i][t.dataset.k] = t.value; await saveSetup(); return; }
  if (t.id === "restore") { const f = t.files[0]; if (!f) return; try { const d = JSON.parse(await f.text()); if (d.app !== "haccp-kitchen-log") throw 0;
    setup = d.setup; for (const r of d.records) await db.put(r); records = await db.getAll(); await saveSetup(); toast(`Restored ${d.records.length} records`); route(); } catch { toast("That is not a valid backup file", true); } }
}
document.addEventListener("input", e => { if (e.target.closest("#recForm")) liveCheck(); });
document.addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target;
  if (f.id === "recForm") return submitForm(f);
  if (f.id === "histForm" || f.id === "repForm") { const p = new URLSearchParams(new FormData(f)); location.hash = `#${f.id === "histForm" ? "history" : "report"}?${p}`; }
  if (f.id === "dishForm") { setup.menu.push({ id: uid(), name: f.dish.value.trim(), allergens: [] }); await saveSetup(); route(); }
});

/* ------------------------------------------------------------------ helpers */
async function loadDemo() {
  const d = demoData(); setup = d.setup;
  for (const r of d.records) await db.put(r);
  records = await db.getAll(); await saveSetup();
  user = setup.staff[0].id; localStorage.setItem("hkl-user", user);
}
function toCsv() {
  const head = ["date", "time", "record", "details", "result", "problem", "corrective_action", "recorded_by", "notes", "voided", "void_reason"];
  const q = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
  return [head.join(","), ...records.slice().sort((a, b) => a.at.localeCompare(b.at)).map(r => [r.date, fmtTime(r.at), TYPE[r.type]?.name, summaryOf(r),
    r.ok ? "OK" : "FAIL", r.msg, r.action, staffName(setup, r.by), r.notes, r.voided ? "yes" : "", r.voidReason].map(q).join(","))].join("\n");
}
function download(name, text, type) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function toast(msg, bad) { const t = $("#toast"); t.textContent = msg; t.className = "show" + (bad ? " bad" : ""); clearTimeout(t._h); t._h = setTimeout(() => t.className = "", 2600); }

// expose for tests
window.__hkl = { get records() { return records; }, get setup() { return setup; }, minutesBetween };
boot();
