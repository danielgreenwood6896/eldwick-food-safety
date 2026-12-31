import { RECORD_TYPES, DEFAULT_SETUP, ALLERGENS, dueToday, unitName, staffName, cleaningName, isoDate, minutesBetween } from "./config.js";
import * as db from "./db.js";
import { demoData } from "./demo.js";
import { SITES, siteById, makeId, makeSiteSetup, latest, versionChange, dueQuestions } from "./sites.js";

const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const TYPE = Object.fromEntries(RECORD_TYPES.map(t => [t.id, t]));
const uid = () => makeId();
const fmtTime = iso => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const fmtDate = d => new Date(d + "T12:00").toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", year: "numeric" });

let setup = null, records = [], allRecords = [], siteId = localStorage.getItem("eldwick-site") || "", user = "";

async function loadSite(id) {
  const site=siteById(id); if (!site) { siteId=""; setup=null; records=[]; return; }
  siteId=id; localStorage.setItem("eldwick-site",id);
  let stored=await db.getKV("site:"+id);
  if (!stored) { stored=makeSiteSetup(site); await db.setKV("site:"+id,stored); }
  setup=stored; setup.limits={...DEFAULT_SETUP.limits,...(setup.limits||{})};
  allRecords=await db.getAll(); records=allRecords.filter(r=>r.siteId===id);
  user=localStorage.getItem("eldwick-user:"+id)||"";
}
async function boot() {
  allRecords=await db.getAll();
  if (siteById(siteId)) await loadSite(siteId); else siteId="";
  db.persist(); window.addEventListener("hashchange", route);
  document.addEventListener("click", onClick); document.addEventListener("change", onChange);
  if ("serviceWorker" in navigator && location.protocol !== "file:") navigator.serviceWorker.register("sw.js").catch(()=>{});
  if (!location.hash || location.hash==="#welcome") location.hash=siteId ? "#today" : "#sites";
  route();
}
const saveSetup = () => db.setKV("site:"+siteId, setup);
const checkOf = (type,data,questions) => type.checklist ? checklistResult(data,questions) : type.check(data,setup);
function checklistResult(data,questions) {
  const issues=[];
  questions.forEach((q,i)=>{
    if (data['i'+i]==='No') issues.push(q.text);
    if (q.temperature && data['temp'+i]!==undefined && data['temp'+i]!=='' && ((q.min!=='' && +data['temp'+i]<+q.min)||(q.max!=='' && +data['temp'+i]>+q.max))) issues.push(q.text+' temperature outside configured range');
  });
  return {ok:!issues.length,msg:issues.length?'Not OK: '+issues.join('; '):''};
}
function route() {
  const [view,arg,arg2]=location.hash.slice(1).split("?")[0].split("/");
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("on",a.getAttribute("href")==="#"+view));
  renderHeader();
  if (!setup && !['sites','legacy'].includes(view)) { location.hash="#sites"; return; }
  const v={welcome:sitesView,sites:sitesView,legacy:legacyView,today,record,form:()=>form(arg,arg2),history,report,allergens,setup:setupView,checklists:checklistEditor}[view] || (setup?today:sitesView);
  $("#view").innerHTML=v(); window.scrollTo(0,0);
}
function renderHeader() {
  $("#site").innerHTML='<option value="">Select an area</option>'+SITES.map(s=>`<option value="${s.id}" ${s.id===siteId?'selected':''}>${esc(s.name)}</option>`).join('');
  $("#who").innerHTML='<option value="">Choose a demo recorder</option>'+(setup?.staff||[]).filter(s=>!s.left).map(s=>`<option value="${esc(s.id)}" ${s.id===user?'selected':''}>${esc(s.name)}</option>`).join('');
}
function sitesView() {
  const legacy=allRecords.filter(r=>!siteById(r.siteId)).length;
  return `<section class="intro"><p class="eyebrow">ELDWICK CREAMERY · DEVELOPMENT</p><h1>Food safety, by area.</h1><p>Choose an operational area to see its checks and records on this device.</p><p class="notice">This is a public prototype. Areas are not access-controlled. Use fictional data only.</p></section>
    <div class="site-grid">${SITES.map((s,i)=>`<button class="site-card" data-act="selectSite" data-site="${s.id}"><span class="site-number">0${i+1}</span><strong>${esc(s.name)}</strong><span>Open area →</span></button>`).join('')}</div>
    <div class="card"><b>Existing records</b><p class="muted">${legacy} unassigned record(s) remain unchanged. They are not mixed into any area.</p><a class="btn" href="#legacy">View unassigned records</a></div>`;
}
function legacyView() {
  const old=allRecords.filter(r=>!siteById(r.siteId));
  return `<div class="card"><h1>Unassigned historical records</h1><p>These pre-existing records have not been assigned to an area or changed. No migration has been performed. Export a complete backup from any area's Report page.</p><p class="muted">${old.length} record(s) · read-only view</p>${old.length?`<div class="tablewrap"><table><tr><th>Date</th><th>Activity</th><th>Result</th><th>Original site ID</th></tr>${old.map(r=>`<tr><td>${esc(r.date)}</td><td>${esc(TYPE[r.type]?.name||r.type)}</td><td>${r.ok?'OK':'FAIL'}</td><td>${esc(r.siteId||'Unassigned')}</td></tr>`).join('')}</table></div>`:''}<a class="btn" href="#sites">Choose an area</a></div>`;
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
  const due = dueToday(setup, records).filter(d=>!['opening','closing'].includes(d.type)||dueQuestions(latest(setup,d.type)).length), now = due.filter(d => !d.later), done = now.filter(d => d.done).length;
  const day = isoDate(new Date()), todays = records.filter(r => r.date === day).sort((a, b) => b.at.localeCompare(a.at));
  const fails = todays.filter(r => !r.ok && !r.voided);
  const pct = now.length ? Math.round(100 * done / now.length) : 100;
  return `<div class="area-heading"><div><p class="eyebrow">CURRENT OPERATIONAL AREA</p><h1>${esc(siteById(siteId).name)}</h1><p>Today · ${fmtDate(day)}</p></div><a class="btn" href="#sites">Switch area</a></div><div class="grid2">
  <div class="card"><h2>Today’s checks</h2>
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
  const version=t.checklist?latest(setup,t.checklist):null;
  const questions=version?dueQuestions(version):[];
  const fields=t.checklist?questions.map((q,i)=>({k:'i'+i,label:q.text,type:'yesno',required:q.mandatory})):t.fields;
  return `<div class="card narrow"><h2>${t.icon} ${esc(t.name)}</h2>
  ${!user ? `<p class="warn">Choose <b>who is recording</b> at the top of the screen first.</p>` : ""}
  ${version?`<p class="muted">${esc(siteById(siteId).name)} · checklist version ${version.version}. Questions shown are due today.</p>`:''}
  <form id="recForm" data-type="${t.id}" data-version="${version?.version||''}" autocomplete="off">
    ${t.checklist ? questions.map((q,i)=>`${fieldHtml(fields[i],preset['i'+i])}${q.instructions?`<p class="hint">${esc(q.instructions)}</p>`:''}${q.temperature?`<label class="field"><span>Temperature (°C) * ${q.min!==''||q.max!==''?`<small>Range: ${esc(q.min||'no minimum')} to ${esc(q.max||'no maximum')}</small>`:''}</span><input type="number" step="0.1" inputmode="decimal" name="temp${i}" data-req></label>`:''}${q.note?`<label class="field"><span>Explanation *</span><input name="note${i}" data-req></label>`:''}${q.photo?`<label class="field"><span>Photograph * (max 2 MB)</span><input type="file" accept="image/*" name="photo${i}" data-photo-required></label>`:''}`).join('') : fields.map(f => fieldHtml(f, preset[f.k])).join("")}
    ${t.checklist && !questions.length?'<p class="warn">No active questions are due today. Nothing can be submitted.</p>':''}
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
  for (const [k, v] of fd.entries()) if (typeof v === "string") data[k] = v;
  const t = TYPE[f.dataset.type];
  (t.fields || []).forEach(x => { if (x.type === "number" && data[x.k] !== undefined && data[x.k] !== "") data[x.k] = parseFloat(data[x.k]); });
  return data;
}
function liveCheck() {
  const f = $("#recForm"); if (!f) return;
  const t = TYPE[f.dataset.type], data = readForm(f);
  (t.fields || []).forEach(x => { if (x.showIf) { const el = f.querySelector(`[data-field="${x.k}"]`); el.hidden = !x.showIf(data); } });
  const questions=t.checklist?dueQuestions(latest(setup,t.checklist)):[];
  const fields = t.checklist ? questions.flatMap((q,i)=>[...(q.mandatory?['i'+i]:[]),...(q.temperature?['temp'+i]:[]),...(q.note?['note'+i]:[])]) : t.fields.filter(x => x.required && !(x.showIf && !x.showIf(data))).map(x => x.k);
  const complete = fields.every(k => data[k] !== undefined && data[k] !== "");
  const tempNeeded = t.id === "delivery" && data.kind && data.kind !== "Ambient" && (data.temp === undefined || data.temp === "");
  if (!complete || tempNeeded) { $("#verdict").innerHTML = ""; $("#caBox").hidden = true; return; }
  const c = checkOf(t, data, questions);
  $("#verdict").innerHTML = c.ok ? `<p class="pass">✅ Within limits</p>` : `<p class="fail">⚠️ ${esc(c.msg || "Check failed")} – a corrective action is required</p>`;
  $("#caBox").hidden = c.ok || !t.actions.length;
}

async function submitForm(f) {
  if (!user) { toast("Choose who is recording first", true); $("#who").focus(); return; }
  const t = TYPE[f.dataset.type], data = readForm(f);
  const version=t.checklist?latest(setup,t.checklist):null, questions=version?dueQuestions(version):[];
  if (version && String(version.version)!==f.dataset.version) { toast("Checklist changed. Reopen it before submitting.",true); return; }
  if (version && !questions.length) { toast("No questions are due today",true); return; }
  const missing = [...f.querySelectorAll("[data-req]")].filter(el => !el.closest("[hidden]"))
    .map(el => el.name).filter((k, i, a) => a.indexOf(k) === i).filter(k => data[k] === undefined || data[k] === "");
  if (t.id === "delivery" && data.kind !== "Ambient" && (data.temp === undefined || data.temp === "")) missing.push("temp");
  for (const input of f.querySelectorAll('[data-photo-required]')) if (!input.files[0]) missing.push(input.name);
  if (missing.length) { toast("Please fill in every field marked *", true); return; }
  for (const input of f.querySelectorAll('[data-photo-required]')) {
    const file=input.files[0]; if (!['image/png','image/jpeg','image/webp','image/gif'].includes(file.type) || file.size>2*1024*1024) { toast('Photographs must be images of 2 MB or less',true); return; }
    data[input.name]=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);});
  }
  const c = checkOf(t, data, questions);
  const action = data._action === "other" ? "" : data._action || "", note = (data._note || "").trim();
  if (!c.ok && t.actions.length && !action && !note) { toast("Record the corrective action you took", true); return; }
  const now = new Date();
  const rec = { id: uid(), siteId, type: t.id, at: now.toISOString(), date: isoDate(now), by: user, ok: c.ok, msg: c.ok ? "" : c.msg,
    action: [action, note].filter(Boolean).join(" – "), notes: data._notes || "", voided: false,
    data: Object.fromEntries(Object.entries(data).filter(([k]) => !k.startsWith("_"))) };
  if (version) { rec.data._items=questions.map(q=>q.text); rec.checklistVersion=version.version; rec.checklistSnapshot=structuredClone(version); rec.checklistQuestions=structuredClone(questions); }
  if (t.id==="temp") rec.referenceSnapshot={unitName:unitName(setup,data.unit)};
  if (t.id==="cleaning") rec.referenceSnapshot={taskName:cleaningName(setup,data.task)};
  if (t.id==="training") rec.referenceSnapshot={traineeName:staffName(setup,data.trainee)};
  await db.add(rec); records.push(rec); allRecords.push(rec);
  toast(c.ok ? "Saved ✓" : "Saved with corrective action");
  location.hash = "#today";
}

function summaryOf(r) {
  const t = TYPE[r.type];
  if (t?.checklist && Array.isArray(r.data?._items)) { const items=r.data._items; return `${items.filter((_,i)=>r.data['i'+i]==='Yes').length}/${items.length} answered Yes`; }
  if(r.type==="temp" && r.referenceSnapshot?.unitName) return `${r.referenceSnapshot.unitName}: ${r.data.temp} °C`;
  if(r.type==="cleaning" && r.referenceSnapshot?.taskName) return `${r.referenceSnapshot.taskName}${r.data.done==="No"?" – NOT DONE":""}`;
  if(r.type==="training" && r.referenceSnapshot?.traineeName) return `${r.referenceSnapshot.traineeName}: ${r.data.topic} (${r.data.trainer})`;
  try { return t.summary({ ...r.data, _checklist: t.checklist }, setup); } catch { return ""; }
}
function table(rows, showAction = true, opts = {}) {
  return `<div class="tablewrap"><table class="records"><tr><th>When</th><th>Record</th><th>Details</th><th>Result</th>${showAction ? "<th>Corrective action</th>" : ""}<th>By</th>${opts.voidBtn ? "<th></th>" : ""}</tr>
  ${rows.map(r => `<tr class="${r.voided ? "voided" : ""}">
    <td>${opts.withDate ? esc(r.date) + " " : ""}${fmtTime(r.at)}</td><td>${TYPE[r.type]?.icon || ""} ${esc(TYPE[r.type]?.name || r.type)}</td>
    <td>${esc(summaryOf(r))}${r.checklistVersion?`<br><small>Checklist v${esc(r.checklistVersion)}</small>`:''}${Array.isArray(r.checklistQuestions)?`<details open><summary>Checklist answers</summary>${r.checklistQuestions.map((q,i)=>`<div>${esc(q.text)}: <b>${esc(r.data['i'+i]||'Not answered')}</b>${r.data['temp'+i]!==undefined?` · ${esc(r.data['temp'+i])} °C`:''}${r.data['note'+i]?` · ${esc(r.data['note'+i])}`:''}${r.data['photo'+i]&&/^data:image\/(png|jpeg|webp|gif);base64,/i.test(r.data['photo'+i])?` · photo attached <img class="record-photo" src="${esc(r.data['photo'+i])}" alt="Checklist photo">`:''}</div>`).join('')}</details>`:''}${r.notes ? `<br><small>${esc(r.notes)}</small>` : ""}${r.voided ? `<br><small class="bad-t">VOIDED by ${esc(staffName(setup, r.voidBy))}: ${esc(r.voidReason)}</small>` : ""}</td>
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
  const training = live.filter(r => r.type === "training");
  const supportingTraining=records.filter(r=>r.type==='training'&&!r.voided&&(r.date<from||r.date>to));
  return `<div class="card noprint"><h2>Inspection report & backup</h2><form class="filters" id="repForm">
    <label>From <input type="date" name="from" value="${from}"></label><label>To <input type="date" name="to" value="${to}"></label><button class="btn">Update</button></form>
    <div class="row"><button class="btn primary" data-act="print">🖨️ Print / save as PDF</button><button class="btn" data-act="csv">⬇️ Export CSV</button>
    <button class="btn" data-act="backup">💾 Backup (JSON)</button><label class="btn">♻️ Restore backup<input type="file" accept=".json" id="restore" hidden></label></div>
    <p class="muted">Backup includes all areas and unassigned records. Restore adds missing records and never overwrites existing IDs or configurations. Data lives only on this device.</p></div>
  <div class="card printable">
    <div class="report-brand"><img src="eldwick-logo.webp" alt="Eldwick Creamery logo"><div><h1>Eldwick Creamery · Food Safety Hub</h1><p>Food safety inspection report</p></div></div><p><strong>Operational area: ${esc(siteById(siteId).name)}</strong></p>
    <p>${esc(setup.address)}${setup.manager ? ` · Person in charge: ${esc(setup.manager)}` : ""}<br>Period: <b>${fmtDate(from)} – ${fmtDate(to)}</b> (${days} days) · Printed ${new Date().toLocaleString()}</p>
    <div class="stats"><div><b>${live.length}</b>records</div><div><b>${fails.length}</b>failed checks</div>
      <div><b>${fails.filter(r => r.action).length}/${fails.length}</b>with corrective action</div><div><b>${tempDays}/${days}</b>days with temperature checks</div>
      <div><b>${rows.length - live.length}</b>voided entries</div></div>
    <h2>Failed checks and corrective actions</h2>${fails.length ? table(fails, true, { withDate: true }) : "<p>None in this period.</p>"}
    ${RECORD_TYPES.map(t => { const rs = rows.filter(r => r.type === t.id); return rs.length ? `<h2>${t.icon} ${esc(t.name)} (${rs.length})</h2>${table(rs, true, { withDate: true })}` : ""; }).join("")}
    <h2>Staff training in selected period</h2>${training.length ? `<table><tr><th>Date</th><th>Staff</th><th>Topic</th><th>Trainer</th></tr>${training.map(r =>
      `<tr><td>${r.date}</td><td>${esc(r.referenceSnapshot?.traineeName||staffName(setup, r.data.trainee))}</td><td>${esc(r.data.topic)}</td><td>${esc(r.data.trainer)}</td></tr>`).join("")}</table>` : "<p>No training recorded.</p>"}
    <h2>Supporting training history — outside selected period</h2><p>Older or future training records are shown separately as supporting evidence; they are not part of the selected-period totals.</p>${supportingTraining.length ? `<table><tr><th>Date</th><th>Staff</th><th>Topic</th><th>Trainer</th></tr>${supportingTraining.map(r=>`<tr><td>${esc(r.date)}</td><td>${esc(r.referenceSnapshot?.traineeName||staffName(setup,r.data.trainee))}</td><td>${esc(r.data.topic)}</td><td>${esc(r.data.trainer)}</td></tr>`).join('')}</table>` : '<p>No additional training recorded.</p>'}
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
    ? `<label class="allergen-target"><span class="sr-only">${esc(m.name)} — ${esc(a)}</span><input type="checkbox" data-allergen="${a}" data-dish="${m.id}" ${m.allergens.includes(a) ? "checked" : ""}></label>` : m.allergens.includes(a) ? "●" : ""}</td>`).join("")}
    ${editable ? `<td><button class="btn small ghost" data-act="delDish" data-id="${m.id}">Remove</button></td>` : ""}</tr>`).join("")}</table></div>`;
}
function allergens() {
  return `<div class="card noprint"><h2>Allergen matrix</h2><p class="muted">Tick the allergens in each dish (the 14 EU-regulated allergens). Print it for staff and customers.</p>
    <form class="row" id="dishForm"><input name="dish" placeholder="Dish name" required><button class="btn primary">Add dish</button><button type="button" class="btn" data-act="print">🖨️ Print</button></form>
    <div class="allergen-desktop">${allergenTable(true)}</div><div class="allergen-mobile">${setup.menu.map(m=>`<section><h3>${esc(m.name)}</h3><div class="allergen-grid">${ALLERGENS.map(a=>`<label><input type="checkbox" data-allergen="${a}" data-dish="${m.id}" ${m.allergens.includes(a)?'checked':''}> ${esc(a)}</label>`).join('')}</div><button class="btn small" data-act="delDish" data-id="${m.id}">Remove dish</button></section>`).join('')}</div></div>
  <div class="card printable printonly"><h1>${esc(setup.business)} – Allergen information</h1>${allergenTable()}<p>Please ask staff if you have an allergy. Updated ${new Date().toLocaleDateString()}.</p></div>`;
}

function listEditor(key, cols, title, help = "") {
  const rows = setup[key];
  return `<div class="card"><h2>${title}</h2>${help ? `<p class="muted">${help}</p>` : ""}
  <div class="tablewrap"><table class="edit" data-list="${key}"><tr>${cols.map(c => `<th>${c.label}</th>`).join("")}<th></th></tr>
  ${rows.map((r, i) => `<tr>${cols.map(c => `<td data-label="${esc(c.label)}">${c.options ? `<select data-i="${i}" data-k="${c.k}">${c.options.map(o => `<option ${r[c.k] === o ? "selected" : ""}>${o}</option>`).join("")}</select>`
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
  <div class="card"><h2>Opening and closing checklists</h2><p>Configure and version questions for this area.</p><a class="btn" href="#checklists">Open checklist editor</a></div>
  <div class="card"><h2>Critical limits</h2><p class="muted">Defaults follow common food safety guidance. Confirm them with your local authority or food safety management system.</p><div class="grid3">
    ${lim("fridgeMax", "Fridge max (°C)")}${lim("freezerMax", "Freezer max (°C)")}${lim("cookMin", "Cooking core min (°C)")}
    ${lim("reheatMin", "Reheating min (°C)")}${lim("hotHoldMin", "Hot holding min (°C)")}${lim("coolTarget", "Cooling target (°C)")}
    ${lim("coolMinutes", "Cooling time max (min)")}${lim("chilledDeliveryMax", "Chilled delivery max (°C)")}${lim("frozenDeliveryMax", "Frozen delivery max (°C)")}</div></div>
  <div class="card"><h2>Data</h2><div class="row"><button class="btn" data-act="demo">Load demo data</button>
    <button class="btn danger" data-act="wipe">Erase everything on this device</button></div><div id="wipeBox"></div></div>`;
}

/* ----------------------------------------------------- checklist editor */
function checklistEditor() {
  const p=new URLSearchParams(location.hash.split('?')[1]||''), kind=p.get('kind')==='closing'?'closing':'opening';
  const v=latest(setup,kind), id=p.get('edit')||'', q=v.questions.find(x=>x.id===id)||{text:'',instructions:'',active:true,mandatory:true,recurrence:'daily',temperature:false,photo:false,note:false,min:'',max:''};
  const checked=x=>x?'checked':'';
  return `<div class="card"><p class="eyebrow">${esc(siteById(siteId).name)} · DEMONSTRATION ONLY</p><h1>Checklist editor</h1><p class="notice">Anyone using this device can edit these checklists. This is not manager-restricted or authenticated. Example questions and limits must be reviewed before operational use.</p>
    <div class="row"><a class="btn ${kind==='opening'?'primary':''}" href="#checklists?kind=opening">Opening</a><a class="btn ${kind==='closing'?'primary':''}" href="#checklists?kind=closing">Closing</a></div>
    <p class="muted">Version ${v.version} · Daily questions are due every day; weekly on Monday; monthly on the first day of the month.</p>
    <div class="question-list">${v.questions.map((x,i)=>`<article class="question-row"><div><strong>${esc(x.text)}</strong><p class="muted">${x.active?'Active':'Inactive'} · ${esc(x.recurrence)} · ${x.mandatory?'mandatory':'optional'}${x.temperature?' · temperature':''}${x.photo?' · photograph':''}${x.note?' · explanation':''}</p></div><div class="row"><a class="btn small" href="#checklists?kind=${kind}&edit=${encodeURIComponent(x.id)}">Edit</a><button class="btn small" data-act="qMove" data-kind="${kind}" data-id="${x.id}" data-dir="-1" ${i===0?'disabled':''}>↑ Up</button><button class="btn small" data-act="qMove" data-kind="${kind}" data-id="${x.id}" data-dir="1" ${i===v.questions.length-1?'disabled':''}>↓ Down</button><button class="btn small" data-act="qToggle" data-kind="${kind}" data-id="${x.id}">${x.active?'Deactivate':'Reactivate'}</button></div></article>`).join('')}</div>
    <details><summary>Version history (${setup.checklists[kind].length})</summary>${[...setup.checklists[kind]].reverse().map(x=>`<details class="version"><summary>Version ${x.version} · ${esc(new Date(x.at).toLocaleString())} · ${esc(x.change)}</summary><p class="muted">${esc(x.actor)}</p><ol>${x.questions.map(y=>`<li>${esc(y.text)} — ${y.active?'active':'inactive'}, ${esc(y.recurrence)}, ${y.mandatory?'mandatory':'optional'}</li>`).join('')}</ol></details>`).join('')}</details></div>
  <div class="card narrow"><h2>${id?'Edit question':'Add a question'}</h2><form id="questionForm" data-source="${kind}" data-id="${esc(id)}" data-version="${v.version}">
    <label class="field"><span>Question *</span><input name="text" required value="${esc(q.text)}" maxlength="200"></label>
    <label class="field"><span>Instructions</span><textarea name="instructions" rows="2" maxlength="500">${esc(q.instructions||'')}</textarea></label>
    <label class="field"><span>Checklist</span><select name="kind"><option value="opening" ${kind==='opening'?'selected':''}>Opening</option><option value="closing" ${kind==='closing'?'selected':''}>Closing</option></select></label>
    <label class="field"><span>Recurrence</span><select name="recurrence">${['daily','weekly','monthly'].map(x=>`<option ${x===q.recurrence?'selected':''}>${x}</option>`).join('')}</select></label>
    <label class="checkline"><input type="checkbox" name="mandatory" ${checked(q.mandatory)}> Answer is mandatory</label>
    <label class="checkline"><input type="checkbox" name="temperature" ${checked(q.temperature)}> Require temperature reading</label>
    <div class="grid3"><label class="field"><span>Minimum °C (optional)</span><input type="number" step="0.1" name="min" value="${esc(q.min??'')}"></label><label class="field"><span>Maximum °C (optional)</span><input type="number" step="0.1" name="max" value="${esc(q.max??'')}"></label></div>
    <label class="checkline"><input type="checkbox" name="photo" ${checked(q.photo)}> Require photograph (max 2 MB)</label>
    <label class="checkline"><input type="checkbox" name="note" ${checked(q.note)}> Require explanatory note</label>
    <div class="row"><button class="btn primary" type="submit">${id?'Save new version':'Add question & create version'}</button>${id?`<a class="btn" href="#checklists?kind=${kind}">Cancel edit</a>`:''}</div></form></div>`;
}
async function freshVersion(kind,version) {
  const stored=await db.getKV('site:'+siteId);
  if (!stored || latest(stored,kind).version!==+version) { toast('Checklist changed in another tab. Reload before editing.',true); return false; }
  setup=stored; return true;
}
async function saveQuestion(f) {
  const d=new FormData(f), source=f.dataset.source, id=f.dataset.id, kind=d.get('kind');
  if (!['opening','closing'].includes(kind)||!['daily','weekly','monthly'].includes(d.get('recurrence'))) return toast('Invalid checklist selection',true);
  const text=String(d.get('text')||'').trim(), min=String(d.get('min')||''), max=String(d.get('max')||'');
  if (!text || (min!==''&&!Number.isFinite(+min)) || (max!==''&&!Number.isFinite(+max)) || (min!==''&&max!==''&&+min>+max)) return toast('Enter a question and valid temperature range',true);
  if (!await freshVersion(source,f.dataset.version)) return;
  const old=id?latest(setup,source).questions.find(x=>x.id===id):null;
  if (id&&!old) return toast('Question no longer exists; reload',true);
  const q={id:id||uid(),text,instructions:String(d.get('instructions')||'').trim(),active:old?old.active:true,mandatory:d.has('mandatory'),recurrence:d.get('recurrence'),temperature:d.has('temperature'),photo:d.has('photo'),note:d.has('note'),min,max};
  if (!id) versionChange(setup,kind,`Added question: ${text}`,qs=>qs.push(q));
  else if (source===kind) {
    const fields=['text','instructions','active','mandatory','recurrence','temperature','photo','note','min','max'];
    const diff=fields.filter(k=>old[k]!==q[k]).map(k=>`${k}: ${JSON.stringify(old[k])} → ${JSON.stringify(q[k])}`).join('; ')||'no field changes';
    versionChange(setup,source,`Edited ${old.text}: ${diff}`,qs=>{qs[qs.findIndex(x=>x.id===q.id)]=q;});
  } else {
    versionChange(setup,source,`Moved question to ${kind}: ${text}`,qs=>{const x=qs.find(y=>y.id===id);if(x)x.active=false;});
    versionChange(setup,kind,`Moved question from ${source}: ${text}`,qs=>{const i=qs.findIndex(x=>x.id===q.id);const moved={...q,active:true};if(i<0)qs.push(moved);else qs[i]=moved;});
  }
  await saveSetup(); toast('New checklist version saved'); location.hash='#checklists?kind='+kind; route();
}
async function changeQuestion(b) {
  const kind=b.dataset.kind, id=b.dataset.id, current=latest(setup,kind);
  if (!await freshVersion(kind,current.version)) return;
  const q=latest(setup,kind).questions.find(x=>x.id===id); if(!q)return;
  if(b.dataset.act==='qToggle') versionChange(setup,kind,`${q.active?'Deactivated':'Reactivated'} question: ${q.text}`,qs=>{const item=qs.find(x=>x.id===id);item.active=!item.active;});
  else versionChange(setup,kind,`Reordered question: ${q.text}`,qs=>{const i=qs.findIndex(x=>x.id===id),j=i+Number(b.dataset.dir);if(j>=0&&j<qs.length)[qs[i],qs[j]]=[qs[j],qs[i]];});
  await saveSetup(); toast('New checklist version saved'); route();
}

/* ------------------------------------------------------------------ events */
async function onClick(e) {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const act = b.dataset.act;
  if (act === "selectSite") { await loadSite(b.dataset.site); location.hash="#today"; route(); return; }
  if (act === "qMove" || act === "qToggle") { await changeQuestion(b); return; }
  if (act === "print") window.print();
  if (act === "demo") { try { const loaded=await loadDemo(); toast(loaded ? "Demo data loaded" : "Demo data already exists; no second copy added"); location.hash = "#today"; route(); } catch (error) { console.error("Demo load failed",error); toast("Demo load did not finish. Existing records were retained; retry on this device.",true); } }
  if (act === "wipe") { $("#wipeBox").innerHTML = `<p class="warn">This permanently deletes all records on this device. Type <b>ERASE</b> to confirm.</p><div class="row"><input id="wipeTxt"><button class="btn danger" data-act="wipe2">Erase</button></div>`; }
  if (act === "wipe2" && $("#wipeTxt").value === "ERASE") { await db.clearAll(); localStorage.removeItem("hkl-user"); localStorage.removeItem("eldwick-site"); location.hash = "#sites"; location.reload(); }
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
  if (act === "backup") {
    const sites={}; for(const site of SITES) { const value=await db.getKV('site:'+site.id); if(value)sites[site.id]=value; }
    const legacySetup=await db.getKV('setup'); const data={app:'haccp-kitchen-log',version:2,exported:new Date().toISOString(),sites,legacySetup,records:await db.getAll()};
    download(`eldwick-backup-${isoDate(new Date())}.json`,JSON.stringify(data,null,1),'application/json');
  }
}
async function onChange(e) {
  const t = e.target;
  if (t.id === "site") { if(t.value) { await loadSite(t.value); location.hash='#today'; route(); } else { siteId=''; setup=null; records=[];localStorage.removeItem('eldwick-site');location.hash='#sites';route(); } return; }
  if (t.id === "who") { user = t.value; localStorage.setItem("eldwick-user:"+siteId, user); if (location.hash.startsWith("#form")) route(); return; }
  if (t.closest("#recForm")) return liveCheck();
  if (t.dataset.setup) { setup[t.dataset.setup] = t.value.trim(); await saveSetup(); renderHeader(); return; }
  if (t.dataset.limit) { setup.limits[t.dataset.limit] = parseFloat(t.value); await saveSetup(); return; }
  if (t.dataset.allergen) { const m = setup.menu.find(x => x.id === t.dataset.dish); m.allergens = t.checked ? [...new Set([...m.allergens, t.dataset.allergen])] : m.allergens.filter(a => a !== t.dataset.allergen); document.querySelectorAll('[data-allergen][data-dish]').forEach(x=>{if(x.dataset.dish===t.dataset.dish&&x.dataset.allergen===t.dataset.allergen){x.checked=t.checked;x.closest('td')?.classList.toggle('has',t.checked);}}); await saveSetup(); return; }
  if (t.dataset.i !== undefined && t.closest("[data-list]")) { const k = t.closest("[data-list]").dataset.list, i = +t.dataset.i;
    if (typeof setup[k][i] === "string") setup[k][i] = t.value; else setup[k][i][t.dataset.k] = t.value; await saveSetup(); return; }
  if (t.id === "restore") { const file=t.files[0]; if(!file)return; try {
    const d=JSON.parse(await file.text()); if(d.app!=='haccp-kitchen-log'||!Array.isArray(d.records))throw new Error('Invalid backup');
    const existing=new Set((await db.getAll()).map(r=>r.id)); let added=0,skipped=0;
    for(const r of d.records) { if(!r||!r.id||existing.has(r.id)){skipped++;continue;} await db.add(r);existing.add(r.id);added++; }
    if(d.version===1 && d.setup && !(await db.getKV('setup'))) await db.setKV('setup',d.setup);
    if(d.version>=2) { if(d.legacySetup && !(await db.getKV('setup')))await db.setKV('setup',d.legacySetup); for(const site of SITES) if(d.sites?.[site.id] && !(await db.getKV('site:'+site.id))) await db.setKV('site:'+site.id,d.sites[site.id]); }
    await loadSite(siteId); toast(`Imported ${added}; skipped ${skipped} existing records. Existing configurations retained.`);route();
  } catch(err) { console.error(err); toast('Could not restore this backup',true); } }
}
document.addEventListener("input", e => { if (e.target.closest("#recForm")) liveCheck(); });
document.addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target;
  if (f.id === "recForm") return submitForm(f);
  if (f.id === "questionForm") return saveQuestion(f);
  if (f.id === "histForm" || f.id === "repForm") { const p = new URLSearchParams(new FormData(f)); location.hash = `#${f.id === "histForm" ? "history" : "report"}?${p}`; }
  if (f.id === "dishForm") { setup.menu.push({ id: uid(), name: f.dish.value.trim(), allergens: [] }); await saveSetup(); route(); }
});

/* ------------------------------------------------------------------ helpers */
async function loadDemo() {
  // Refresh after a previous partial attempt; never replace an existing record.
  allRecords=await db.getAll(); records=allRecords.filter(r=>r.siteId===siteId);
  // Old demo sets have no stable source IDs: leave them untouched rather than guessing.
  if (setup.demoLoadedV1 || records.some(r=>r.syntheticDemo && !r.demoSourceId)) return false;
  const d=demoData(), maps={};
  for(const key of ['staff','units','cleaning']) {
    maps[key]={};
    for(const item of d.setup[key]) {
      const demoKey=`eldwick-demo-v1:${key}:${item.id}`;
      let existing=setup[key].find(x=>x.demoKey===demoKey);
      if (!existing) {
        existing=structuredClone(item); existing.id=uid(); existing.demoKey=demoKey;
        // Clearly distinguish examples from similarly named existing equipment and tasks.
        if (key==='units') existing.name=`[DEMO] ${existing.name}`;
        if (key==='cleaning') existing.task=`[DEMO] ${existing.task}`;
        setup[key].push(existing);
      }
      maps[key][item.id]=existing.id;
    }
  }
  for(const key of ['suppliers','menu']) for(const item of d.setup[key]) if(!setup[key].some(x=>x.name===item.name)) setup[key].push(structuredClone(item));
  await saveSetup();
  const existingIds=new Set(allRecords.map(r=>r.id));
  for(const r of d.records) {
    const rec=structuredClone(r), sourceId=rec.id; rec.id=`eldwick-demo-v1:${siteId}:${sourceId}`;
    if (existingIds.has(rec.id)) {
      const prior=allRecords.find(x=>x.id===rec.id);
      if (!prior.syntheticDemo || prior.demoSourceId!==sourceId || prior.siteId!==siteId) throw new Error('Demo record ID collision; no existing record was changed');
      continue;
    }
    rec.demoSourceId=sourceId; rec.siteId=siteId; rec.syntheticDemo=true; rec.by=maps.staff[rec.by]||rec.by;
    if(rec.data.unit)rec.data.unit=maps.units[rec.data.unit]||rec.data.unit;
    if(rec.data.task)rec.data.task=maps.cleaning[rec.data.task]||rec.data.task;
    if(rec.data.trainee)rec.data.trainee=maps.staff[rec.data.trainee]||rec.data.trainee;
    if(['opening','closing'].includes(rec.type) && rec.data._items) {
      const questions=rec.data._items.map((text,i)=>({id:'synthetic-'+i,text,active:true,mandatory:true,recurrence:'daily'}));
      rec.checklistVersion='synthetic-demo';rec.checklistSnapshot={version:'synthetic-demo',at:rec.at,actor:'Synthetic demo generator',change:'Generated historical demo checklist',questions};rec.checklistQuestions=structuredClone(questions);
    }
    await db.add(rec); existingIds.add(rec.id);
  }
  setup.demoLoadedV1=true;
  try { await saveSetup(); } catch (error) { delete setup.demoLoadedV1; throw error; }
  allRecords=await db.getAll();records=allRecords.filter(r=>r.siteId===siteId);
  user='demo-recorder';localStorage.setItem('eldwick-user:'+siteId,user);
  return true;
}
function toCsv() {
  const head = ["site_id", "checklist_version", "date", "time", "record", "details", "result", "problem", "corrective_action", "recorded_by", "notes", "voided", "void_reason"];
  const q = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
  return [head.join(","), ...records.slice().sort((a, b) => a.at.localeCompare(b.at)).map(r => [r.siteId, r.checklistVersion||"", r.date, fmtTime(r.at), TYPE[r.type]?.name, summaryOf(r),
    r.ok ? "OK" : "FAIL", r.msg, r.action, staffName(setup, r.by), r.notes, r.voided ? "yes" : "", r.voidReason].map(q).join(","))].join("\n");
}
function download(name, text, type) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function toast(msg, bad) { const t = $("#toast"); t.textContent = msg; t.className = "show" + (bad ? " bad" : ""); clearTimeout(t._h); t._h = setTimeout(() => t.className = "", 2600); }

// expose for tests
window.__hkl = { get records() { return records; }, get allRecords() { return allRecords; }, get setup() { return setup; }, get siteId() { return siteId; }, minutesBetween };
boot();
