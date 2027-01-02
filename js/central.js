// Separate central development mode. No IndexedDB/localStorage migration or sync.
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names = {'bistro-foh':'Bistro Front of House','bistro-boh':'Bistro Back of House','deli':'The Deli','creamery':'Eldwick Creamery'};
const S = {token:null,user:null,area:'',screen:'areas',generation:0,editor:null,from:'',to:'',query:'',licensingFilters:{from:'',to:'',q:'',type:''},makesheetTemplates:[],diaryEquipment:[],diaryRecords:[],diaryTemperatureSlots:[],diaryLastTemperatures:{},weeklyPeriodStart:'',fourWeeklyPeriodStart:'',practiceName:'',practicePin:''};
const label = id => names[id] || id;
const isManager = () => S.user && ['admin','manager'].includes(S.user.role);
const canWrite = () => S.user && ['admin','manager','staff'].includes(S.user.role);
const e = esc;
let messageTimer;
function message(text, bad=false) { const n=$('#message'); n.textContent=text; n.className=bad?'error':''; clearTimeout(messageTimer); if(text) messageTimer=setTimeout(()=>{n.textContent='';},8000); }
function ukToday() { return new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/London',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()); }
function dateMinus(day,n) { const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()-n);return d.toISOString().slice(0,10); }
function ukTime(iso) { if(!iso)return '—'; const d=new Date(iso);return Number.isNaN(d.getTime())?String(iso):new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',dateStyle:'medium',timeStyle:'short'}).format(d); }
function due(q) { const now=new Date(), wk=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',weekday:'long'}).format(now), day=Number(new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',day:'numeric'}).format(now)); return q.active && (q.recurrence==='daily'||(q.recurrence==='weekly'&&wk==='Monday')||(q.recurrence==='monthly'&&day===1)); }
function resetSession() { S.token=null; S.user=null; S.area=''; S.editor=null; S.from=''; S.to=''; S.query=''; S.licensingFilters={from:'',to:'',q:'',type:''}; S.userEdit=null; S.equipmentEdit=null; S.taskEdit=null; S.resetSecret=null; S.completeTaskId=null; S.dailyDay=null; S.dailyArea=null; S.notificationRules=null; S.practiceName=''; S.practicePin=''; S.screen='areas'; S.generation++; }
async function api(path, method='GET', payload) {
  const opts={method,cache:'no-store',headers:{Accept:'application/json'}};
  if(S.token) opts.headers.Authorization='Bearer '+S.token;
  if(payload!==undefined){opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(payload);}
  let response;
  try { response=await fetch('/api'+path,opts); } catch { throw new Error('Cannot reach the central server. No local fallback or automatic retry was used.'); }
  if(response.status===401 && S.user){resetSession(); chrome(); loginView(); throw new Error('Session ended. Please sign in again.');}
  if(!response.ok) { let info={}; try { info=await response.json(); } catch {} const extra=Array.isArray(info.blockers)?` · ${info.blockers.join('; ')}`:'';const error=new Error((info.error || `Server error (${response.status})`)+extra);error.status=response.status;throw error; }
  return response.status===204?null:response.json();
}
function chrome() {
  if(document.body.dataset.demoReadOnly==='true'){
    const signingIn=!S.user;
    $('.brand small').textContent=signingIn?'FOOD SAFETY HUB · READ-ONLY DEMONSTRATION':'FOOD SAFETY HUB · CENTRAL DEVELOPMENT';
    $('.prototype').hidden=signingIn;
    document.title=signingIn?'Eldwick Creamery | Read-only demonstration':'Eldwick Creamery | Food Safety Hub · central development';
  }
  if(!S.user){$('#account').innerHTML='';$('#nav').hidden=true;$('#nav').innerHTML='';return;}
  $('#account').innerHTML=`<div><b>${e(S.user.display_name)}</b><small> · ${e(S.user.role.toUpperCase())}</small></div><label>Area<select id="area-select" aria-label="Operational area"><option value="">Select an area</option>${S.user.areas.map(a=>`<option value="${e(a)}" ${a===S.area?'selected':''}>${e(label(a))}</option>`).join('')}</select></label><button class="btn small" data-action="logout">Log out</button>`;
  const links=[['today',"Today's Diary"],...(canWrite()?[['record','New record']]:[['checklists','Checklists']]),['records','Records & Reports'],...(S.area==='creamery'?[['makesheets','Makesheets & Batches']]:[]),...(S.area==='bistro-foh'?[['licensing','Licensing & Incidents']]:[]),...(S.user.demo_read_only?[['weekly-reviews','Weekly review']]:[]),...(isManager()?[['admin','Administration']]:[]),...(S.user.overall_review_officer||S.user.demo_read_only?[['four-weekly-reviews','Four-week review']]:[])];
  $('#nav').hidden=false;$('#nav').innerHTML=links.map(([id,name])=>`<a href="#${id}" data-screen="${id}" class="${(S.screen===id||id==='records'&&S.screen==='report')?'on':''}">${name}</a>`).join('');
}
function loginView() {
  if(document.body.dataset.demoReadOnly==='true'){
    $('#view').innerHTML=`<section class="card narrow hero"><p class="eyebrow">READ-ONLY DEMONSTRATION</p><h1>Sign in</h1><p>Choose your name to sign in.</p><form id="demo-login-form"><div class="practice-accounts" aria-label="Demonstration accounts"><button type="button" class="practice-account" data-demo-name="Marlon" aria-pressed="false"><strong>Marlon</strong></button><button type="button" class="practice-account" data-demo-name="Louisa" aria-pressed="false"><strong>Louisa</strong></button></div><div id="demo-password-fields" hidden><label class="field"><span id="selected-demo-name">Password</span><input name="password" type="password" autocomplete="current-password" required></label><button class="btn primary" type="submit">Sign in</button></div></form></section>`;
    return;
  }
  $('#view').innerHTML=`<section class="card narrow hero"><p class="eyebrow">CENTRAL DEVELOPMENT</p><h1>Sign in</h1><p>Use synthetic development accounts only. This is not the public, browser-local prototype.</p><form id="login-form"><label class="field"><span>Email</span><input name="email" type="text" inputmode="email" placeholder="Email or practice username" autocomplete="username" required></label><label class="field"><span>Password</span><input name="password" type="password" autocomplete="current-password" required></label><button class="btn primary" type="submit">Sign in</button></form><p class="muted">Sessions are held in this tab's memory. Reloading requires a new sign-in.</p><details><summary>Set or reset your password</summary><p>Use the single-use token issued by an authorised administrator.</p><form id="reset-password-form"><label class="field"><span>Reset token</span><input name="token" type="password" autocomplete="off" required></label><label class="field"><span>New password (at least 12 characters)</span><input name="password" type="password" autocomplete="new-password" minlength="12" required></label><button class="btn" type="submit">Set password</button></form></details></section>`;
  fetch('/api/practice-accounts',{headers:{Accept:'application/json'},cache:'no-store'}).then(r=>r.ok?r.json():null).then(accounts=>{
    if(!Array.isArray(accounts)||!accounts.length)return;
    $('#view').innerHTML=`<section class="card narrow hero practice-login"><p class="eyebrow">FICTIONAL PRACTICE MODE</p><h1>Staff sign in</h1><form id="practice-pin-form" data-practice="true"><label class="field"><span>Find staff member</span><input id="practice-search" type="search" placeholder="Search staff" autocomplete="off"></label><div class="practice-accounts" aria-label="Fictional staff members">${accounts.map(account=>`<button type="button" class="practice-account" data-practice-name="${e(account.name)}"><strong>${e(account.name)}</strong><small>${e(account.role)}</small></button>`).join('')}</div><label class="field pin-field"><span id="selected-practice-name">Choose a staff member</span><input id="practice-pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" minlength="4" autocomplete="one-time-code" aria-label="Four-digit PIN" disabled></label></form><p class="muted">Demonstration only. PINs are masked and never logged.</p></section>`;
  }).catch(()=>{});
}
function areasView(){return `<section class="intro"><p class="eyebrow">CENTRAL DEVELOPMENT</p><h1>Choose your area</h1><p>Only areas authorised to your account are listed.</p></section><div class="site-grid">${S.user.areas.map(a=>`<button class="site-card" data-action="select-area" data-area="${e(a)}"><strong>${e(label(a))}</strong><span>Open area →</span></button>`).join('')||'<p>No areas are assigned to this account.</p>'}</div>`;}
function heading(title,detail='') {return `${adminBackLink()}<div class="area-heading"><div><p class="eyebrow">${e(label(S.area))}</p><h1>${e(title)}</h1>${detail?`<p>${e(detail)}</p>`:''}</div></div>`;}
async function recordsFor(area,from,to) {
  let offset=0, all=[];
  for(let i=0;i<202;i++){
    const page=await api(`/areas/${encodeURIComponent(area)}/records?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}&offset=${offset}`);
    all.push(...page.records); if(page.next_offset===null)return all;
    if(page.next_offset<=offset || page.next_offset>100000) throw new Error('Report exceeds the server pagination limit. Narrow the date range.');
    offset=page.next_offset;
  }
  throw new Error('Report pagination limit reached. Narrow the date range.');
}
function bohTemperatureForm(slot,item,period,lastTemperature,records){
  const entry=records.find(record=>record.activity==='temperature'&&record.temperature_slot_id===slot.slot_id&&record.reading_day===ukToday()&&record.reading_period===period);
  if(entry)return `<div class="temperature-slot-reading"><strong>${e(entry.data.temperature_c)} °C</strong><span>${e(ukTime(entry.submitted_at))} · ${e(entry.display_name)} · ${entry.passed?'Within approved limits':'Problem recorded'}</span>${entry.corrective_action?`<span>Action: ${e(entry.corrective_action)}</span>`:''}</div>`;
  if(!slot.confirmed||!item||!item.active||!item.config_version_id)return '<p class="warn">Provisional mapping: an authorised manager must confirm the actual configured equipment before recording.</p>';
  const range=[item.min_c===null?null:Number(item.min_c),item.max_c===null?null:Number(item.max_c)];
  return `<form class="diary-entry-form temperature-form" data-equipment="${e(item.id)}" data-min="${range[0]??''}" data-max="${range[1]??''}" data-reading-period="${period}" data-temperature-slot="${e(slot.slot_id)}">
    <p class="temperature-label">${period==='opening'?'Opening':'Closing'} reading · ${e(slot.label)}</p>${temperaturePicker(lastTemperature)}
    <p class="muted">${Number.isFinite(lastTemperature)?`Last saved ${e(lastTemperature)} °C is preselected, not a fresh measurement.`:'No previous reading; take a thermometer reading now.'}</p>
    <label class="checkline temperature-confirm"><input type="checkbox" name="confirm_current_reading" required>I have just taken this reading from the thermometer.</label>
    <p class="fail temperature-limit-warning" hidden>Outside the approved limit — choose Report a Problem and record the corrective action.</p>
    <label class="checkline problem-toggle"><input type="checkbox" name="report_problem">Report a Problem</label>
    <div class="temperature-exception" hidden><label class="field"><span>Immediate corrective action *</span><textarea name="action" maxlength="2000" required disabled></textarea></label>${exceptionFields()}</div>
    <button class="btn primary temperature-save" type="submit" disabled>Save ${period} reading</button></form>`;
}
function bistroTemperatureTable(slots,equipment,records,lastByEquipment){
  const rows=slots.map(slot=>{
    const item=equipment.find(value=>value.id===slot.equipment_id);
    const choices=equipment.filter(value=>value.active&&value.config_version_id&&(slot.slot_type==='fridge'?/fridge|chiller|cooler/i.test(value.category||''):/freezer/i.test(value.category||'')));
    const mappingForm=isManager()?`<details class="temperature-slot-config"><summary>Configure this row</summary><form class="boh-temperature-slot-form" data-slot="${e(slot.slot_id)}">
      <label class="field"><span>Row label</span><input name="label" maxlength="200" value="${e(slot.label)}" required></label>
      <label class="field"><span>Configured ${e(slot.slot_type)} equipment</span><select name="equipment_id"><option value="">Not linked</option>${choices.map(choice=>`<option value="${e(choice.id)}" ${choice.id===slot.equipment_id?'selected':''}>${e(choice.name)} · ${e(choice.category)}</option>`).join('')}</select></label>
      <label class="checkline"><input type="checkbox" name="confirmed" ${slot.confirmed?'checked':''}>I have confirmed this is the actual unit on the paper table</label>
      <label class="field"><span>Reason for mapping change</span><textarea name="reason" maxlength="2000" required></textarea></label>
      <button class="btn primary small" type="submit">Save row mapping</button></form></details>`:'';
    const state=slot.confirmed&&item?.active&&item?.config_version_id
      ?`Linked to ${e(item.name)} · approved limits ${item.min_c===null?'—':e(item.min_c)} to ${item.max_c===null?'—':e(item.max_c)} °C`
      :`<span class="warn">${e(slot.label)} · not confirmed</span>`;
    const opening=records.find(record=>record.activity==='temperature'&&record.temperature_slot_id===slot.slot_id&&record.reading_day===ukToday()&&record.reading_period==='opening');
    const closing=records.find(record=>record.activity==='temperature'&&record.temperature_slot_id===slot.slot_id&&record.reading_day===ukToday()&&record.reading_period==='closing');
    const reading=(entry)=>entry?`<strong>${e(entry.data.temperature_c)} °C</strong><span>${e(ukTime(entry.submitted_at))} · ${e(entry.display_name)} · ${entry.passed?'Within limits':'Problem recorded'}</span>`:'<p class="muted">Enter with the checklist above</p>';
    return `<tr><th scope="row">${e(slot.label)}<small class="temperature-slot-equipment">${state}</small>${mappingForm}</th><td>${slot.confirmed&&item?reading(opening):'<p class="muted">Awaiting confirmed mapping</p>'}</td><td>${slot.confirmed&&item?reading(closing):'<p class="muted">Awaiting confirmed mapping</p>'}</td></tr>`;
  }).join('');
  return `<section class="card spaced-top"><h2>Bistro BOH fridge and freezer temperatures</h2><p class="muted">Paper-table rows are provisional until an authorised manager links and confirms each actual configured unit. Each opening and closing measurement is recorded once and re-used in reports.</p><div class="temperature-table-wrap"><table class="temperature-table"><thead><tr><th>Equipment row</th><th>Opening</th><th>Closing</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}
function templateStageFields(template){
  return (template?.process_steps||[]).map(step=>`<details class="batch-stage" data-step-id="${e(step.step_id)}"><summary>${e(step.title)}</summary><input type="hidden" name="stage-id" value="${e(step.step_id)}"><p>${e(step.description||'')}</p><p class="muted">${step.temperature_target_celsius!==null?`Template temperature target: ${e(step.temperature_target_celsius)} °C${step.temperature_tolerance!==null?` ± ${e(step.temperature_tolerance)} °C`:''} · `:''}${step.ph_target!==null?`Template pH target: ${e(step.ph_target)}${step.ph_tolerance!==null?` ± ${e(step.ph_tolerance)}`:''}`:''}</p>${step.substeps?.length?`<ul>${step.substeps.map(item=>`<li>${e(item.description)}</li>`).join('')}</ul>`:''}<label class="field"><span>Stage status</span><select name="stage-status"><option value="not_started">Not started</option><option value="in_progress">In progress</option><option value="recorded">Recorded</option><option value="not_applicable">Not applicable</option></select></label><div class="grid2"><label class="field"><span>Actual start</span><input type="datetime-local" name="stage-start"></label><label class="field"><span>Actual completion</span><input type="datetime-local" name="stage-end"></label></div>${step.temperature_target_celsius!==null?`<div class="grid2"><label class="field"><span>Actual temperature (°C)</span><input type="number" step="any" inputmode="decimal" name="actual-temperature"></label><label class="field"><span>Temperature observation time</span><input type="datetime-local" name="temperature-observed-at"></label></div>`:''}${step.ph_target!==null?`<div class="grid2"><label class="field"><span>Actual pH</span><input type="number" min="0" max="14" step="any" name="actual-ph"></label><label class="field"><span>pH observation time</span><input type="datetime-local" name="ph-observed-at"></label></div>`:''}<label class="field"><span>Actual observation</span><textarea name="stage-notes" maxlength="2000"></textarea></label></details>`).join('');
}
function templateIngredientFields(template){
  return (template?.ingredients||[]).map(item=>`<details class="batch-ingredient" data-name="${e(item.name)}" data-unit="${e(item.unit)}" data-category="${e(item.category)}" data-optional="${item.is_optional?'true':'false'}"><summary>${e(item.name)}${item.is_optional?' · optional':''}</summary>${item.preparation_notes?`<p>${e(item.preparation_notes)}</p>`:''}${item.is_optional?'<label class="checkline"><input type="checkbox" data-use-ingredient>Include this addition</label>':''}<div class="batch-ingredient-fields" ${item.is_optional?'hidden':''}><div class="grid2"><label class="field"><span>Actual quantity (${e(item.unit)})</span><input type="number" min="0.0001" step="any" data-actual-quantity ${item.is_optional?'disabled':''} ${item.is_optional?'':'required'}></label><label class="field"><span>Supplier lot number</span><input maxlength="200" data-actual-lot ${item.is_optional?'disabled':''} ${item.is_optional?'':'required'}></label><label class="field"><span>Addition time</span><input type="datetime-local" data-actual-time ${item.is_optional?'disabled':''} ${item.is_optional?'':'required'}></label></div></div></details>`).join('');
}
function batchDataForm(config,templates){
  const template=templates[0];
  if(!template)return '';
  const fields=config?.fields||[];
  const custom=fields.map(field=>`<label class="field"><span>${e(field.label)}${field.required?' *':''}</span><input name="custom-${e(field.id)}" type="${field.type==='date'?'date':field.type==='datetime'?'datetime-local':['number','temperature','ph'].includes(field.type)?'number':'text'}" ${['number','temperature','ph'].includes(field.type)?'step="any"':''} ${field.required?'required':''}></label>`).join('');
  return `<form id="creamery-batch-form" class="operational-form"><h3>Start a makesheet</h3><label class="field"><span>Cheese recipe template</span><select name="recipe_template_id" id="batch-recipe-template" required>${templates.map(item=>opt(item.recipe_id,`${item.cheese_type.name} · ${item.name} · v${item.version}`,template.recipe_id)).join('')}</select></label><label class="field"><span>Batch product</span><input name="product" value="${e(template.name)}" readonly required></label><div class="grid2"><label class="field"><span>Batch number *</span><input name="batch_number" maxlength="100" required></label><label class="field"><span>Production date *</span><input name="make_date" type="date" required></label><label class="field"><span>Responsible cheesemaker *</span><input name="responsible_cheesemaker" maxlength="200" required></label><label class="field"><span>Milk source *</span><input name="milk_source" maxlength="300" required></label><label class="field"><span>Milk lot *</span><input name="milk_lot" maxlength="200" required></label><label class="field"><span>Milk intake reference *</span><input name="milk_intake_reference" maxlength="200" required></label><label class="field"><span>Milk volume *</span><input name="milk_quantity" type="number" min="0.001" step="any" required></label><label class="field"><span>Volume unit *</span><input name="milk_unit" maxlength="40" value="L" required></label></div><label class="field"><span>Makesheet reference</span><input name="makesheet_reference" maxlength="500"></label>
    <details open><summary>Actual ingredients and traceability</summary><div id="batch-template-ingredients">${templateIngredientFields(template)}</div></details>
    <details open><summary>Actual process stages and readings</summary><div id="batch-template-steps">${templateStageFields(template)}</div></details>
    <details><summary>Milk treatment</summary><label class="field"><span>Treatment recorded</span><input name="treatment" maxlength="120" placeholder="Enter actual treatment, or leave blank"></label><div class="grid2"><label class="field"><span>Actual temperature (°C)</span><input name="treatment_temperature" type="number" step="any"></label><label class="field"><span>Start time</span><input name="treatment_started" type="datetime-local"></label><label class="field"><span>Completion time</span><input name="treatment_completed" type="datetime-local"></label></div><label class="field"><span>Notes</span><textarea name="treatment_notes" maxlength="2000"></textarea></label></details>
    <details><summary>Salting, yield and maturation</summary><fieldset class="makesheet-entry"><legend>Salting entry</legend><div class="grid2"><label class="field"><span>Method</span><input name="salting_method" maxlength="200"></label><label class="field"><span>Actual quantity</span><input name="salting_quantity" type="number" min="0.0001" step="any"></label><label class="field"><span>Unit</span><input name="salting_unit" maxlength="40"></label><label class="field"><span>Observed at</span><input name="salting_observed_at" type="datetime-local"></label></div></fieldset><div class="grid2"><label class="field"><span>Actual yield</span><input name="yield_quantity" type="number" min="0" step="any"></label><label class="field"><span>Yield unit</span><input name="yield_unit" maxlength="40"></label><label class="field"><span>Number of cheeses</span><input name="number_of_cheeses" type="number" min="0" step="1"></label><label class="field"><span>Ageing location</span><input name="ageing_location" maxlength="200"></label></div><fieldset class="makesheet-entry"><legend>Rind treatment, if applicable</legend><label class="field"><span>Treatment</span><input name="rind_treatment" maxlength="500"></label><label class="field"><span>Observed at</span><input name="rind_treatment_time" type="datetime-local"></label><label class="field"><span>Notes</span><textarea name="rind_treatment_notes" maxlength="2000"></textarea></label></fieldset><fieldset class="makesheet-entry"><legend>Batch loss, if any</legend><div class="grid2"><label class="field"><span>Quantity lost</span><input name="loss_quantity" type="number" min="0.0001" step="any"></label><label class="field"><span>Unit</span><input name="loss_unit" maxlength="40"></label><label class="field"><span>Reason</span><input name="loss_reason" maxlength="1000"></label><label class="field"><span>Recorded at</span><input name="loss_recorded_at" type="datetime-local"></label></div></fieldset><label class="field"><span>Maturation observation</span><textarea name="maturation_observation" maxlength="2000"></textarea></label><label class="field"><span>Observation time</span><input name="maturation_observed_at" type="datetime-local"></label><label class="field"><span>Deviation, if any</span><textarea name="deviation_description" maxlength="2000"></textarea></label><label class="field"><span>Deviation time</span><input name="deviation_observed_at" type="datetime-local"></label><label class="field"><span>Corrective action, if any</span><textarea name="corrective_action" maxlength="2000"></textarea></label><label class="field"><span>Action recorded at</span><input name="corrective_action_recorded_at" type="datetime-local"></label></details>
    ${custom?`<details><summary>Additional configured fields</summary>${custom}</details>`:''}<label class="field"><span>Batch status</span><select name="status"><option value="in_progress">In progress</option><option value="on_hold">On hold</option><option value="awaiting_review">Awaiting review</option></select></label><button class="btn primary" type="submit">Save makesheet</button></form>`;
}
function batchRevisionForm(batch){
  const record=batch.record;
  const measurements=record.measurements.map((item,index)=>`<label class="field"><span>${e(item.label)} · ${e(item.unit)}</span><input type="number" step="any" data-measurement-index="${index}" value="${e(item.value)}" required></label>`).join('');
  return `<details><summary>Append a corrected batch version</summary><form class="creamery-batch-revision-form" data-batch="${e(batch.id)}" data-base-version="${e(batch.version)}" data-record="${e(JSON.stringify(record))}"><label class="field"><span>Correction reason</span><textarea name="correction_reason" maxlength="2000" required></textarea></label><div class="grid2"><label class="field"><span>Production date</span><input name="make_date" type="date" value="${e(record.make_date)}" required></label><label class="field"><span>Milk source</span><input name="milk_source" maxlength="300" value="${e(record.milk_source)}" required></label><label class="field"><span>Milk lot</span><input name="milk_lot" maxlength="200" value="${e(record.milk_lot||'')}"></label><label class="field"><span>Milk volume</span><input name="milk_quantity" type="number" min="0.001" step="any" value="${e(record.milk_quantity)}" required></label><label class="field"><span>Milk intake reference</span><input name="milk_intake_reference" maxlength="200" value="${e(record.milk_intake_reference)}" required></label><label class="field"><span>Ageing location</span><input name="ageing_location" maxlength="200" value="${e(record.ageing_location||'')}"></label><label class="field"><span>Actual yield</span><input name="yield_quantity" type="number" min="0" step="any" value="${e(record.yield?.quantity??'')}"></label><label class="field"><span>Yield unit</span><input name="yield_unit" maxlength="40" value="${e(record.yield?.unit||'')}"></label><label class="field"><span>Number of cheeses</span><input name="number_of_cheeses" type="number" min="0" step="1" value="${e(record.number_of_cheeses??'')}"></label><label class="field"><span>Batch status</span><select name="status">${['in_progress','on_hold','awaiting_review'].map(value=>opt(value,value.replaceAll('_',' '),record.status)).join('')}</select></label></div><fieldset><legend>Recorded measurements</legend>${measurements||'<p class="muted">This batch has no measurement values to correct.</p>'}</fieldset><button class="btn primary small" type="submit">Save corrected version</button></form></details>`;
}
function hydrateBatchCorrectionForms(){
  document.querySelectorAll('.creamery-batch-revision-form').forEach(form=>{
    const details=form.closest('details');
    if(!details||!form.elements.record)return;
    const record=JSON.parse(form.elements.record.value);
    details.outerHTML=batchRevisionForm({id:form.dataset.batch,version:Number(form.dataset.baseVersion),record});
  });
}
async function makesheetsView(){
  const [batches,configs,templates]=await Promise.all([
    api('/areas/creamery/batches'),api('/areas/creamery/batch-configuration'),api('/areas/creamery/makesheet-templates'),
  ]);
  S.makesheetTemplates=templates;
  return `${heading('Makesheets & Batches','Creamery production records and recipe-specific process sheets.')}${creameryBatchSection(batches,configs,templates)}`;
}
function creameryBatchSection(batches,configs,templates){
  const config=configs[0]||null;
  const templateForm=isManager()?`<details class="card"><summary>Create or revise a cheese recipe template</summary><form id="creamery-template-form"><input type="hidden" name="template_key"><input type="hidden" name="base_version" value="0"><div class="grid2"><label class="field"><span>Cheese type name</span><input name="cheese_name" maxlength="160" required></label><label class="field"><span>Milk type</span><input name="milk_type" maxlength="100" required></label><label class="field"><span>Cheese description</span><input name="cheese_description" maxlength="2000"></label><label class="field"><span>Texture</span><input name="texture" maxlength="100"></label><label class="field"><span>Flavor profile</span><input name="flavor_profile" maxlength="500"></label><label class="field"><span>Ageing minimum (days)</span><input name="aging_time_min" type="number" min="0" step="1"></label><label class="field"><span>Ageing maximum (days)</span><input name="aging_time_max" type="number" min="0" step="1"></label><label class="field"><span>Recipe name</span><input name="recipe_name" maxlength="160" required></label><label class="field"><span>Expected yield</span><input name="yield_amount" type="number" min="0" step="any"></label><label class="field"><span>Yield unit</span><input name="yield_unit" maxlength="40"></label><label class="field"><span>Difficulty (1 to 5)</span><input name="difficulty_level" type="number" min="1" max="5" step="1"></label><label class="field"><span>Estimated total time (minutes)</span><input name="total_time_minutes" type="number" min="0" step="1"></label></div><label class="field"><span>Recipe description</span><textarea name="recipe_description" maxlength="3000"></textarea></label><label class="field"><span>Recipe notes</span><textarea name="recipe_notes" maxlength="3000"></textarea></label><label class="field"><span>Ingredient specifications (JSON list)</span><textarea name="ingredients" required>[]</textarea></label><label class="field"><span>Process steps, actual targets and substeps (JSON list)</span><textarea name="process_steps" required>[]</textarea></label><button class="btn primary" type="submit">Save template version</button><button class="btn" type="button" data-action="template-form-reset">Clear template form</button></form></details>`:'';
  const templateCards=templates.length?templates.map(template=>`<article class="record-entry recipe-template"><h3>${e(template.cheese_type.name)} · ${e(template.name)} <small>v${e(template.version)}</small></h3><p>${e(template.cheese_type.milk_type)} · ${e(template.recipe.description||'')}</p><p>Ingredients: ${template.ingredients.map(item=>`${e(item.name)} ${e(item.quantity)} ${e(item.unit)}${item.is_optional?' (optional)':''}`).join('; ')||'None listed'}</p><details><summary>Process stages</summary><ol>${template.process_steps.map(step=>`<li><strong>${e(step.title)}</strong>${step.description?` · ${e(step.description)}`:''}${step.temperature_target_celsius!==null?` · target ${e(step.temperature_target_celsius)} °C`:''}${step.ph_target!==null?` · target pH ${e(step.ph_target)}`:''}${step.substeps.length?`<ul>${step.substeps.map(substep=>`<li>${e(substep.description)}</li>`).join('')}</ul>`:''}</li>`).join('')}</ol></details>${isManager()?`<button class="btn small" data-action="template-revise" data-template="${e(JSON.stringify(template))}">Revise template</button>`:''}</article>`).join(''):'<p class="muted">No cheese recipe templates have been configured. An authorised manager must enter the approved makesheets before production can be recorded.</p>';
  const records=batches.length?batches.map(batch=>{
    const record=batch.record;
    const template=batch.recipe_template||templates.find(item=>item.recipe_id===batch.recipe_template_id);
    const stageName=id=>template?.process_steps.find(step=>step.step_id===id)?.title||'Production stage';
    const latestReview=batch.latest_review;
    return `<article class="record-entry creamery-batch" id="batch-${e(batch.id)}"><h3>${e(batch.cheese_type_name||record.product)} · ${e(batch.batch_number)}</h3><p>${e(record.make_date)} · ${e(record.status.replaceAll('_',' '))} · makesheet v${e(batch.version)}</p><p>Recipe: ${e(batch.recipe_name||'Not selected')} · Cheesemaker: ${e(record.responsible_cheesemaker)}</p><p>Milk: ${e(record.milk_source)} · lot ${e(record.milk_lot||record.milk_intake_reference)} · ${e(record.milk_quantity)} ${e(record.milk_unit)}</p><p>Recorded by ${e(batch.recorded_by)} · ${e(ukTime(batch.recorded_at))}</p><details><summary>Completed makesheet details</summary><h4>Actual additions</h4><ul>${record.additions.map(item=>`<li>${e(item.name)} · ${e(item.quantity)} ${e(item.unit)} · lot ${e(item.lot_number||'not recorded')} · ${e(ukTime(item.observed_at))}</li>`).join('')||'<li>None recorded</li>'}</ul><h4>Measurements</h4><ul>${record.measurements.map(item=>`<li>${e(item.label)} · ${e(item.value)} ${e(item.unit)} · ${e(ukTime(item.observed_at))}</li>`).join('')||'<li>None recorded</li>'}</ul><h4>Process stages</h4><ul>${record.processing_stages.map(item=>`<li>${e(stageName(item.stage_id))} · ${e(item.status.replaceAll('_',' '))} · ${e(item.notes||'')}</li>`).join('')||'<li>None recorded</li>'}</ul><p>Milk treatment: ${e(record.pasteurisation?.treatment||'Not recorded')} · Ageing location: ${e(record.ageing_location||'Not recorded')}</p><p>Yield: ${e(record.yield?`${record.yield.quantity} ${record.yield.unit}`:'Not recorded')} · Cheese count: ${e(record.number_of_cheeses??'Not recorded')}</p><p>Salting: ${record.salting.map(item=>`${e(item.method)} ${e(item.quantity)} ${e(item.unit)}`).join('; ')||'Not recorded'}</p><p>Rind treatments: ${record.rind_treatments?.map(item=>`${e(item.treatment)} · ${e(ukTime(item.observed_at))} · ${e(item.notes)}`).join('; ')||'Not recorded'}</p><p>Deviations: ${record.deviations.map(item=>e(item.description)).join('; ')||'None recorded'} · Corrective actions: ${record.corrective_actions.map(item=>e(item.action)).join('; ')||'None recorded'}</p></details><p class="${latestReview?.outcome==='requires_follow_up'?'warn':'muted'}">Manager review: ${e(latestReview?`${latestReview.outcome.replaceAll('_',' ')} · ${latestReview.reviewer_name} · ${ukTime(latestReview.created_at)}`:'Not reviewed')}</p><button class="btn small" data-action="generate-pdf" data-document-type="creamery_makesheet" data-source-record-id="${e(batch.id)}" data-source-version="${e(batch.version)}">Archive makesheet PDF</button><button class="btn small" data-action="creamery-batch-history" data-id="${e(batch.id)}">Version and review history</button><div class="batch-history-content"></div>${canWrite()?`<details><summary>Append a corrected batch version</summary><form class="creamery-batch-revision-form" data-batch="${e(batch.id)}" data-base-version="${e(batch.version)}"><label class="field"><span>Correction reason</span><textarea name="correction_reason" maxlength="2000" required></textarea></label><label class="field"><span>Corrected makesheet data (JSON)</span><textarea name="record" required>${e(JSON.stringify(record,null,2))}</textarea></label><button class="btn primary small" type="submit">Save corrected version</button></form></details>`:''}${isManager()?`<form class="creamery-batch-review-form" data-batch="${e(batch.id)}"><label class="field"><span>Manager outcome</span><select name="outcome"><option value="reviewed">Reviewed</option><option value="requires_follow_up">Requires follow-up</option></select></label><label class="field"><span>Review comments</span><textarea name="comments" maxlength="4000" required></textarea></label><button class="btn primary" type="submit">Record manager review</button></form>`:''}</article>`;
  }).join(''):'<p class="muted">No batch makesheets recorded.</p>';
  const configForm=isManager()?`<details><summary>Additional field configuration · version ${e(config?.version||0)}</summary><form id="creamery-batch-config-form" data-base-version="${config?.version||0}"><label class="field"><span>Additional fields (JSON list)</span><textarea name="fields" required>${e(JSON.stringify(config?.fields||[],null,2))}</textarea></label><label class="field"><span>Additional stages (JSON list)</span><textarea name="stages" required>${e(JSON.stringify(config?.stages||[],null,2))}</textarea></label><label class="field"><span>Change reason</span><textarea name="change_note" maxlength="2000" required></textarea></label><button class="btn primary" type="submit">Save additional fields</button></form></details>`:'';
  return `<section class="creamery-makesheets"><h2>Makesheets & Batches</h2>${templateForm}<section class="card"><h3>Cheese recipe templates</h3>${templateCards}</section>${canWrite()?(templates.length?batchDataForm(config,templates):'') : ''}${configForm}<section class="card"><h3>Recorded batches</h3>${records}</section></section>`;
}
function batchPayload(form,config,templates){
  const parse=(name)=>{try{return JSON.parse(form.elements[name].value);}catch(error){if(error instanceof SyntaxError)throw new Error(`${name.replaceAll('_',' ')} must be valid JSON.`);throw error;}};
  const dateTime=(value)=>value?new Date(value).toISOString():null;
  const custom_fields={};
  for(const field of config?.fields||[]){
    const input=form.elements[`custom-${field.id}`];
    if(!input)continue;
    custom_fields[field.id]=input.value===''?null:['number','temperature','ph'].includes(field.type)?input.valueAsNumber:field.type==='datetime'&&input.value?dateTime(input.value):input.value;
  }
  const selectedTemplate=templates.find(item=>item.recipe_id===form.elements.recipe_template_id.value);
  if(!selectedTemplate)throw new Error('Choose an active cheese recipe template.');
  const processing_stages=[...form.querySelectorAll('.batch-stage')].map(stage=>({
    stage_id:stage.querySelector('[name="stage-id"]').value,
    status:stage.querySelector('[name="stage-status"]').value,
    notes:stage.querySelector('[name="stage-notes"]').value,
    started_at:dateTime(stage.querySelector('[name="stage-start"]').value),
    completed_at:dateTime(stage.querySelector('[name="stage-end"]').value),
  }));
  const measurements=[];
  for(const [index,stage] of [...form.querySelectorAll('.batch-stage')].entries()){
    const templateStep=selectedTemplate.process_steps[index];
    const temperature=stage.querySelector('[name="actual-temperature"]');
    const temperatureTime=stage.querySelector('[name="temperature-observed-at"]');
    if(temperature?.value!==''){
      if(!temperatureTime.value)throw new Error(`Enter the observation time for ${templateStep.title} temperature.`);
      measurements.push({kind:'temperature',label:templateStep.title+' temperature',value:temperature.valueAsNumber,unit:'C',observed_at:dateTime(temperatureTime.value)});
    }
    const ph=stage.querySelector('[name="actual-ph"]');
    const phTime=stage.querySelector('[name="ph-observed-at"]');
    if(ph?.value!==''){
      if(!phTime.value)throw new Error(`Enter the observation time for ${templateStep.title} pH.`);
      measurements.push({kind:'ph',label:templateStep.title+' pH',value:ph.valueAsNumber,unit:'pH',observed_at:dateTime(phTime.value)});
    }
  }
  const additions=[...form.querySelectorAll('.batch-ingredient')].flatMap(row=>{
    const include=row.dataset.optional!=='true'||row.querySelector('[data-use-ingredient]').checked;
    if(!include)return [];
    const timestamp=row.querySelector('[data-actual-time]').value;
    if(!timestamp)throw new Error(`Enter the actual addition time for ${row.dataset.name}.`);
    return [{name:row.dataset.name,category:row.dataset.category,quantity:row.querySelector('[data-actual-quantity]').valueAsNumber,unit:row.dataset.unit,lot_number:row.querySelector('[data-actual-lot]').value,observed_at:dateTime(timestamp)}];
  });
  const treatment=form.elements.treatment.value.trim();
  const treatmentValues=[form.elements.treatment_temperature.value,form.elements.treatment_started.value,form.elements.treatment_completed.value,form.elements.treatment_notes.value].some(Boolean);
  const pasteurisation=treatment||treatmentValues?{treatment:treatment||'Not specified',actual_temperature_c:form.elements.treatment_temperature.value===''?null:form.elements.treatment_temperature.valueAsNumber,started_at:dateTime(form.elements.treatment_started.value),completed_at:dateTime(form.elements.treatment_completed.value),notes:form.elements.treatment_notes.value}:null;
  const optionalEntry=(values,error)=>{
    if(!values.some(Boolean))return [];
    if(values.some(value=>!value))throw new Error(error);
    return [values];
  };
  const salting=optionalEntry([
    form.elements.salting_method.value.trim(),form.elements.salting_quantity.value,
    form.elements.salting_unit.value.trim(),form.elements.salting_observed_at.value,
  ],'Complete each salting field when recording salt.').map(([method,quantity,unit,observed_at])=>({method,quantity:Number(quantity),unit,observed_at:dateTime(observed_at)}));
  const batch_losses=optionalEntry([
    form.elements.loss_quantity.value,form.elements.loss_unit.value.trim(),
    form.elements.loss_reason.value.trim(),form.elements.loss_recorded_at.value,
  ],'Complete each batch-loss field when recording a loss.').map(([quantity,unit,reason,recorded_at])=>({quantity:Number(quantity),unit,reason,recorded_at:dateTime(recorded_at)}));
  const maturation_observations=optionalEntry([
    form.elements.maturation_observation.value.trim(),form.elements.maturation_observed_at.value,
  ],'Enter the observation time for the maturation note.').map(([observation,observed_at])=>({observation,observed_at:dateTime(observed_at)}));
  const deviations=optionalEntry([
    form.elements.deviation_description.value.trim(),form.elements.deviation_observed_at.value,
  ],'Enter the time for the deviation.').map(([description,observed_at])=>({description,observed_at:dateTime(observed_at)}));
  const corrective_actions=optionalEntry([
    form.elements.corrective_action.value.trim(),form.elements.corrective_action_recorded_at.value,
  ],'Enter when the corrective action was recorded.').map(([action,recorded_at])=>({action,recorded_at:dateTime(recorded_at)}));
  const rind_treatments=optionalEntry([
    form.elements.rind_treatment.value.trim(),form.elements.rind_treatment_time.value,form.elements.rind_treatment_notes.value.trim(),
  ],'Complete each rind-treatment field or leave them all blank.').map(([treatment,observed_at,notes])=>({treatment,observed_at:dateTime(observed_at),notes}));
  const quantity=form.elements.yield_quantity.value;
  return {
    recipe_template_id:form.elements.recipe_template_id.value,
    batch_number:form.elements.batch_number.value,product:form.elements.product.value,make_date:form.elements.make_date.value,
    responsible_cheesemaker:form.elements.responsible_cheesemaker.value,milk_source:form.elements.milk_source.value,
    milk_quantity:form.elements.milk_quantity.valueAsNumber,milk_unit:form.elements.milk_unit.value,milk_lot:form.elements.milk_lot.value,
    milk_intake_reference:form.elements.milk_intake_reference.value,pasteurisation,measurements,additions,
    processing_stages,salting,yield:quantity===''?null:{quantity:Number(quantity),unit:form.elements.yield_unit.value},
    number_of_cheeses:form.elements.number_of_cheeses.value===''?null:Number(form.elements.number_of_cheeses.value),
    ageing_location:form.elements.ageing_location.value,batch_losses,
    rind_treatments,maturation_observations,deviations,corrective_actions,
    status:form.elements.status.value,custom_fields,makesheet_reference:form.elements.makesheet_reference.value,
  };
}
function batchHistoryHtml(detail){
  return `<section class="batch-history"><h4>Recorded versions</h4>${detail.versions.map(version=>`<article class="record-entry"><strong>Version ${e(version.version)}</strong> · ${e(ukTime(version.recorded_at))} · ${e(version.recorded_by_name)}${version.recipe_name?` · ${e(version.recipe_name)}`:''}${version.correction_reason?`<p>Correction reason: ${e(version.correction_reason)}</p>`:''}<p>${e(version.record.product)} · ${e(version.record.status.replaceAll('_',' '))} · Milk lot ${e(version.record.milk_lot||version.record.milk_intake_reference)}</p></article>`).join('')}<h4>Manager reviews</h4>${detail.reviews.map(review=>`<p>${e(review.outcome.replaceAll('_',' '))} · ${e(review.reviewer_name)} · ${e(ukTime(review.created_at))} · ${e(review.comments)}</p>`).join('')||'<p>No manager reviews recorded.</p>'}<h4>Linked records</h4>${detail.links.length?`<ul>${detail.links.map(link=>`<li>${e(link.link_type)} · ${e(link.reference)} · ${e(link.linked_by_name)} · ${e(ukTime(link.linked_at))}</li>`).join('')}</ul>`:'<p>No linked records yet.</p>'}</section>`;
}
async function legacyTodayView(area) {
  const today=ukToday();
  const [opening,closing,records,tasks,schedule]=await Promise.all(['opening','closing'].map(k=>api(`/areas/${encodeURIComponent(area)}/checklists/${k}`)).concat([recordsFor(area,today,today),api(`/areas/${encodeURIComponent(area)}/tasks/today`),api(`/areas/${encodeURIComponent(area)}/schedule`)]));
  const checklist=(kind,versions)=>checklistCard(kind,versions,records);
  S.diaryRecords=records;
  S.diaryTemperatureSlots=[];
  let temperatureHtml='';
  if(area==='bistro-boh'){
    const [slots,equipment]=await Promise.all([
      api('/areas/bistro-boh/temperature-slots'),
      api('/areas/bistro-boh/equipment'),
    ]);
    S.diaryTemperatureSlots=slots;
    S.diaryEquipment=equipment;
    const mapped=slots.filter(slot=>slot.equipment_id).map(slot=>slot.equipment_id);
    const readings=await Promise.all([...new Set(mapped)].map(async id=>[id,(await api(`/areas/bistro-boh/equipment/${encodeURIComponent(id)}/latest-temperature`)).temperature_c]));
    S.diaryLastTemperatures=Object.fromEntries(readings);
    temperatureHtml=bistroTemperatureTable(slots,equipment,records,S.diaryLastTemperatures);
  }
  const weekday=new Date(today+'T12:00:00Z').getUTCDay();
  const closedByWeekday=schedule.closed_weekdays.includes((weekday+6)%7);
  const closedPeriod=schedule.closure_periods?.find(p=>p.active&&p.start_day<=today&&p.end_day>=today);
  const closed=closedByWeekday||schedule.holidays.includes(today)||Boolean(closedPeriod);
  const reopenYesterday=closedPeriod?false:false;
  const closureBanner=closed?`<section class="card warn"><h2>Closed</h2><p>${e(closedPeriod?.reason||'Area closure')}</p><p>Routine checks are not overdue while the area is closed. Approved monitoring remains mandatory where equipment or food is in use.</p></section>`:'';
  return `${heading('Today',`UK date: ${today}`)}${closureBanner}<div class="grid2">${checklist('opening',opening)}${checklist('closing',closing)}</div>${temperatureHtml}<section class="card spaced-top"><h2>Assigned task list</h2><p class="muted">UK deadlines and completion status. A closed area cannot accept task completions.</p>${tasks.length?tasks.map(t=>`<article class="record-entry"><strong>${e(t.title)}</strong> · ${e(t.status)} · ${e(t.deadline||'No deadline')} UK ${canWrite()&&!['COMPLETE','CLOSED'].includes(t.status)?`<button class="btn small" data-action="task-complete" data-id="${e(t.id)}">Complete task</button>`:''}</article>`).join(''):'<p>No tasks due today.</p>'}</section>`;
}
const adminScreens=[
  ['checklists','Safe methods & checklists'],['incidents','Incidents'],['weekly-reviews','Weekly reviews'],['approvals','Safety approvals'],
  ['staff','Staff'],['equipment','Equipment'],['tasks','Tasks'],['schedule','Schedules'],
  ['notifications','Notifications'],['daily-reports','Daily reports'],['audit','Audit details'],
];
function administrationView(){
  const links=adminScreens.filter(([id])=>id!=='approvals'||isManager()).concat(S.user.role==='admin'?[['overall-officers','Overall review officers'],['settings','Settings']]:[]);
  return `${heading('Administration','Configuration and management controls for authorised managers and owners.')}<section class="card"><div class="admin-links">${links.map(([id,title])=>`<a class="admin-link" href="#${id}" data-screen="${id}"><strong>${e(title)}</strong><span>Open →</span></a>`).join('')}</div></section>`;
}
function adminBackLink(){
  return isManager()&&S.screen!=='admin'&&adminScreens.some(([id])=>id===S.screen)?'<div class="admin-back"><a href="#admin" data-screen="admin">← Administration</a></div>':'';
}
function diaryFrequencyCount(frequency){
  const value=String(frequency||'').toLowerCase().replace(/-/g,' ').replace(/\s+/g,' ').trim();
  if(['daily','once daily','once per day','once a day'].includes(value))return 1;
  if(['twice daily','twice per day','twice a day'].includes(value))return 2;
  const match=value.match(/^([1-9]\d?)\s*(?:times?\s*)?(?:per|a)\s*day$/)||value.match(/^([1-9]\d?)\s*(?:times?\s*)?daily$/);
  return match?Number(match[1]):null;
}
function exceptionFields(){
  return `<div class="diary-exception-fields" hidden>
    <label class="field"><span>What went wrong? *</span><textarea name="problem" maxlength="2000" required disabled></textarea></label>
    <label class="field"><span>Affected food or equipment (enter “None known” if none) *</span><input name="affected" maxlength="1000" required disabled></label>
    <label class="field"><span>Follow-up / next step *</span><textarea name="follow_up" maxlength="2000" required disabled></textarea></label>
    <label class="field"><span>Follow-up status</span><select name="follow_up_status" required disabled><option value="completed">Immediate issue dealt with; no outstanding follow-up</option><option value="outstanding">Outstanding — manager follow-up required</option></select></label>
  </div>`;
}
function setExceptionVisibility(container,visible){
  const section=container?.querySelector('.diary-exception-fields');
  if(!section)return;
  section.hidden=!visible;
  section.querySelectorAll('input,textarea,select').forEach(field=>{field.disabled=!visible;});
}
function updateDiaryExceptionFields(target){
  const temperature=target.closest('.temperature-form');
  if(temperature){
    const value=temperature.elements.temperature.valueAsNumber;
    const min=temperature.dataset.min===''?null:Number(temperature.dataset.min);
    const max=temperature.dataset.max===''?null:Number(temperature.dataset.max);
    const failed=Number.isFinite(value)&&(min!==null&&value<min||max!==null&&value>max);
    const panel=temperature.querySelector('.temperature-exception');
    const warning=temperature.querySelector('.temperature-limit-warning');
    const report=temperature.elements.report_problem.checked;
    if(warning)warning.hidden=!failed;
    panel.hidden=!report;
    setExceptionVisibility(temperature,report);
    panel.querySelectorAll('input,textarea,select').forEach(field=>{field.disabled=!report;});
    return;
  }
  const form=target.closest('#task-complete-form');
  if(form){
    const taskTemperature=form.elements.temperature_c;
    const taskValue=taskTemperature?taskTemperature.valueAsNumber:NaN;
    const taskMin=form.dataset.min===''?null:Number(form.dataset.min);
    const taskMax=form.dataset.max===''?null:Number(form.dataset.max);
    const taskOutOfRange=Number.isFinite(taskValue)&&(taskMin!==null&&taskValue<taskMin||taskMax!==null&&taskValue>taskMax);
    const failed=form.elements.passed.value==='no'||taskOutOfRange;
    setExceptionVisibility(form,failed&&S.area==='deli');
  }
}
function exceptionData(form){
  return {problem:form.elements.problem.value,affected:form.elements.affected.value,follow_up:form.elements.follow_up.value,follow_up_status:form.elements.follow_up_status.value};
}
function updateTemperatureFormState(form){
  const input=form?.elements.temperature;
  const confirm=form?.elements.confirm_current_reading;
  const submit=form?.querySelector('.temperature-save');
  if(!input||!confirm||!submit)return;
  const value=input.valueAsNumber;
  const valid=Number.isFinite(value)&&Math.abs(value*10-Math.round(value*10))<=1e-8;
  submit.disabled=!(valid&&confirm.checked);
}
function updateTemperatureWheel(form){
  const wheel=form?.querySelector('[data-temperature-wheel]');
  const inline=form?.classList?.contains('boh-inline-temperature');
  const input=inline?form.querySelector('[data-temperature-input]'):form?.elements?.temperature;
  if(!wheel||!input)return;
  const value=input.value===''?null:input.valueAsNumber;
  const current=Number.isFinite(value)?value:null;
  const currentLabel=wheel.querySelector('[data-wheel-current]');
  currentLabel.textContent=current===null?'Choose a temperature':`${current.toFixed(1)} °C`;
  wheel.querySelectorAll('[data-wheel-offset]').forEach(item=>{
    item.textContent=current===null?'':`${(current+Number(item.dataset.wheelOffset)/10).toFixed(1)} °C`;
  });
  if(current===null){
    wheel.removeAttribute('aria-valuenow');
    wheel.setAttribute('aria-valuetext','No temperature selected');
  }else{
    wheel.setAttribute('aria-valuenow',String(current));
    wheel.setAttribute('aria-valuetext',`${current.toFixed(1)} degrees Celsius`);
  }
  if(!inline)updateTemperatureFormState(form);
  if(inline){
    const confirm=form.querySelector('[data-inline-confirm]');
    if(confirm)confirm.checked=false;
    updateInlineTemperatureState(form);
  }
}
function updateInlineTemperatureState(row){
  if(!row)return;
  const input=row.querySelector('[data-temperature-input]');
  const confirm=row.querySelector('[data-inline-confirm]');
  const report=row.querySelector('[data-inline-report]');
  const exception=row.querySelector('.boh-inline-exception');
  const warning=row.querySelector('.boh-temperature-warning');
  const status=row.querySelector('.boh-temperature-status');
  const value=input?.value===''?null:input?.valueAsNumber;
  const min=row.dataset.min===''?null:Number(row.dataset.min);
  const max=row.dataset.max===''?null:Number(row.dataset.max);
  const out=Number.isFinite(value)&&((min!==null&&value<min)||(max!==null&&value>max));
  if(warning){
    warning.hidden=!out;
    warning.textContent=out?'Outside the approved limits — corrective action is required.':'';
  }
  if(out&&report&&!report.checked){
    report.checked=true;
  }
  if(exception){
    const visible=Boolean(report?.checked);
    exception.hidden=!visible;
    exception.querySelectorAll('textarea,input,select').forEach(field=>{field.disabled=!visible;});
  }
  if(status){
    if(!Number.isFinite(value))status.textContent='No actual reading entered · required';
    else if(!confirm?.checked)status.textContent=`${value.toFixed(1)} °C · confirm fresh measurement`;
    else status.textContent=out?`${value.toFixed(1)} °C · outside limits`:`${value.toFixed(1)} °C · confirmed`;
  }
}
function stepTemperature(form,steps){
  const inline=form?.closest?.('.boh-inline-temperature');
  const input=inline?.querySelector('[data-temperature-input]')||form?.elements?.temperature;
  if(!input||!Number.isInteger(steps))return;
  const current=input.value===''?0:input.valueAsNumber;
  const tenths=Math.round(current*10)+steps;
  if(!Number.isFinite(current)||!Number.isSafeInteger(tenths))return;
  input.value=(tenths/10).toFixed(1);
  input.dispatchEvent(new Event('input',{bubbles:true}));
}
function temperaturePicker(previousTemperature=null){
  const initial=Number.isFinite(previousTemperature)?Math.round(previousTemperature*10)/10:null;
  const selected=initial===null?'':initial.toFixed(1);
  const label=initial===null?'Choose a temperature':`${initial.toFixed(1)} °C`;
  const selectedValue=initial===null?'':` aria-valuenow="${initial}"`;
  const accessibleValue=initial===null?'No temperature selected':`${initial.toFixed(1)} degrees Celsius`;
  return `<div class="temperature-picker">
    <div class="temperature-wheel" data-temperature-wheel role="spinbutton" tabindex="0" aria-label="Measured temperature in degrees Celsius" aria-orientation="vertical"${selectedValue} aria-valuetext="${accessibleValue}">
      <span class="temperature-wheel-neighbour" data-wheel-offset="-2" aria-hidden="true">${initial===null?'':`${(initial-.2).toFixed(1)} °C`}</span>
      <span class="temperature-wheel-neighbour" data-wheel-offset="-1" aria-hidden="true">${initial===null?'':`${(initial-.1).toFixed(1)} °C`}</span>
      <strong class="temperature-wheel-current" data-wheel-current>${label}</strong>
      <span class="temperature-wheel-neighbour" data-wheel-offset="1" aria-hidden="true">${initial===null?'':`${(initial+.1).toFixed(1)} °C`}</span>
      <span class="temperature-wheel-neighbour" data-wheel-offset="2" aria-hidden="true">${initial===null?'':`${(initial+.2).toFixed(1)} °C`}</span>
    </div>
    <div class="temperature-wheel-controls" aria-label="Temperature adjustment">
      <button class="btn" type="button" data-temperature-step="-10" aria-label="Decrease temperature by 1 degree">−1°</button>
      <button class="btn" type="button" data-temperature-step="-1" aria-label="Decrease temperature by 0.1 degrees">−0.1°</button>
      <button class="btn" type="button" data-temperature-step="1" aria-label="Increase temperature by 0.1 degrees">+0.1°</button>
      <button class="btn" type="button" data-temperature-step="10" aria-label="Increase temperature by 1 degree">+1°</button>
    </div>
  </div>
  <p class="muted">Swipe up to increase or down to decrease. The wheel also works with arrow keys.</p>
  <details class="temperature-direct-entry"><summary>Type a temperature instead</summary>
    <label class="field"><span>Temperature in °C</span><input type="number" step="0.1" inputmode="decimal" name="temperature" data-temperature-input value="${selected}"></label>
  </details>`;
}
function addDictationControls(){
  document.querySelectorAll('textarea:not([data-dictation-ready])').forEach(textarea=>{
    textarea.dataset.dictationReady='true';
    const field=textarea.closest('label')||textarea.parentElement;
    if(!field)return;
    const toolbar=document.createElement('div');
    toolbar.className='dictation-toolbar';
    const button=document.createElement('button');
    button.type='button';
    button.className='btn small dictation-button';
    button.textContent='Microphone';
    const status=document.createElement('span');
    status.className='dictation-status';
    status.setAttribute('aria-live','polite');
    const recognitionCtor=window.SpeechRecognition||window.webkitSpeechRecognition;
    button.addEventListener('click',()=>{
      if(!recognitionCtor){
        status.textContent='Dictation unavailable; you can continue typing normally.';
        return;
      }
      if(!window.confirm('Speech recognition may send audio to the browser provider. No audio is stored by this application. Continue for this fictional record?')){
        status.textContent='Dictation cancelled.';
        return;
      }
      const recognition=new recognitionCtor();
      recognition.continuous=false;recognition.interimResults=true;recognition.lang='en-GB';
      let transcript='';
      status.textContent='Listening…';
      button.classList.add('listening');
      recognition.onresult=event=>{
        transcript=Array.from(event.results).map(result=>result[0].transcript).join('');
        status.textContent=`Recognised: ${transcript} — review or edit before submitting`;
      };
      recognition.onend=()=>{
        button.classList.remove('listening');
        if(!transcript){status.textContent='No speech recognised; no text was changed.';return;}
        const separator=textarea.value.trim()?' ':'';
        textarea.value=`${textarea.value.trim()}${separator}${transcript}`;
        textarea.dispatchEvent(new Event('input',{bubbles:true}));
        status.textContent='Recognised text added; review or edit it before submitting.';
      };
      recognition.onerror=event=>{
        button.classList.remove('listening');
        status.textContent=event.error==='not-allowed'?'Microphone permission denied; typing is available.':'Dictation unavailable; typing is available.';
      };
      try{recognition.start();}catch(error){status.textContent='Dictation could not start; typing is available.';button.classList.remove('listening');}
    });
    toolbar.append(button,status);
    field.append(toolbar);
  });
}
function checklistCard(kind,versions,records){
  const version=versions[0],questions=version?version.questions.filter(due):[];
  const entry=records.filter(r=>r.activity===kind).sort((a,b)=>b.submitted_at.localeCompare(a.submitted_at))[0];
  const openingEntry=records.filter(r=>r.activity==='opening').sort((a,b)=>b.submitted_at.localeCompare(a.submitted_at))[0];
  const closingEntry=records.filter(r=>r.activity==='closing').sort((a,b)=>b.submitted_at.localeCompare(a.submitted_at))[0];
  const labelText=kind==='opening'?'Opening':'Closing';
  let state=!version?'Not configured':!questions.length?'No checks due':entry?(entry.passed?'Completed':'Problem recorded'):'Not started';
  const checksDue=Boolean(version&&questions.length);
  const open=kind==='opening'?(checksDue&&!entry):(checksDue&&!closingEntry&&Boolean(openingEntry?.passed));
  return `<details class="card diary-checks diary-check-section" data-check-kind="${e(kind)}" ${open?'open':''}><summary class="diary-check-heading"><span><p class="eyebrow">${e(labelText.toUpperCase())} CHECKS</p><strong>${e(labelText)} Checks</strong></span><span class="diary-status diary-section-status ${entry?.passed?'good':entry?'bad':''}">${e(state)}</span></summary><div class="diary-check-content">
    ${!version?`<p class="warn">No ${e(labelText.toLowerCase())} checklist is configured. An authorised manager must configure and approve it.</p>`:!questions.length?'<p class="muted">No active questions are due today.</p>':entry?`<p class="muted">Recorded by ${e(entry.display_name)} · ${e(ukTime(entry.submitted_at))}${entry.passed?'':' · problem and corrective action recorded'}</p>`:canWrite()?checklistForm(kind,version,questions):'<p class="muted">No checks have been recorded today.</p>'}
      ${entry&&!entry.passed?`<p class="warn">A failed check is recorded. Review its corrective action and follow-up below.</p>`:''}
      ${entry?`<details class="diary-entry-details"><summary>View completed checks</summary>${recordHtml(entry,versions,[])}</details>`:''}
  </div></details>`;
}
function bohInlineTemperatureSection(period){
  if(!S.diaryTemperatureSlots.length)return '<p class="warn">No BOH temperature units are configured.</p>';
  const rows=S.diaryTemperatureSlots.map(slot=>{
    const item=S.diaryEquipment.find(value=>value.id===slot.equipment_id);
    if(!slot.confirmed||!item||!item.active||!item.config_version_id){
      return `<div class="boh-inline-temperature" data-slot="${e(slot.slot_id)}" data-equipped="false"><strong>${e(slot.label)}</strong><p class="warn">No approved unit mapping or temperature limits are configured.</p></div>`;
    }
    const last=S.diaryLastTemperatures[item.id];
    const range=[item.min_c===null?null:Number(item.min_c),item.max_c===null?null:Number(item.max_c)];
    return `<div class="boh-inline-temperature" data-slot="${e(slot.slot_id)}" data-equipment="${e(item.id)}" data-min="${range[0]??''}" data-max="${range[1]??''}" data-equipped="true">
      <div class="boh-inline-temperature-head"><strong>${e(item.name)}</strong><span class="boh-temperature-status" aria-live="polite">Previous: ${Number.isFinite(last)?`${last.toFixed(1)} °C`:'not recorded'} · fresh reading required</span></div>
      <p class="muted">Approved limits: ${range[0]===null?'none':`${e(range[0])} °C`} to ${range[1]===null?'none':`${e(range[1])} °C`}</p>
      ${temperaturePicker(Number.isFinite(last)?last:null)}
      <label class="checkline"><input type="checkbox" data-inline-confirm required>I have just taken this reading from the thermometer.</label>
      <p class="boh-temperature-warning" hidden></p>
      <label class="checkline"><input type="checkbox" data-inline-report>Report a problem</label>
      <div class="boh-inline-exception" hidden>
        <label class="field"><span>Immediate corrective action *</span><textarea data-inline-action maxlength="2000" required disabled></textarea></label>
        <label class="field"><span>What went wrong? *</span><textarea data-inline-problem maxlength="2000" required disabled></textarea></label>
        <label class="field"><span>Affected food or equipment *</span><input data-inline-affected maxlength="1000" required disabled></label>
        <label class="field"><span>Follow-up / next step *</span><textarea data-inline-follow-up maxlength="2000" required disabled></textarea></label>
        <label class="field"><span>Follow-up status</span><select data-inline-follow-status required disabled><option value="completed">Immediate issue dealt with; no outstanding follow-up</option><option value="outstanding">Outstanding — manager follow-up required</option></select></label>
      </div>
    </div>`;
  }).join('');
  return `<details class="boh-inline-temperatures" open><summary>Check fridge/freezer temperatures · ${period==='opening'?'opening':'closing'} readings</summary><div class="boh-inline-temperature-list">${rows}</div></details>`;
}
function checklistForm(kind,version,questions){
  const isEligible=q=>!q.temperature&&!q.temperature_period&&!q.note&&!q.photo&&q.min==null&&q.max==null&&!q.safety_critical;
  const eligible=questions.filter(isEligible).length;
  const fields=questions.map((q,i)=>{
    const linkedReadingsReady=true;
    return `<fieldset class="question-row checklist-item" data-question="${i}" data-problem-active="false"><legend><b>${e(q.text)}</b></legend>${q.instructions?`<p>${e(q.instructions)}</p>`:''}
    ${q.temperature_period?bohInlineTemperatureSection(q.temperature_period):''}
    <div class="checklist-item-actions"><button class="btn primary checklist-mark-complete" type="button" data-action="checklist-toggle-complete" data-completed="false" data-eligible="${isEligible(q)}" data-temperature-ready="${linkedReadingsReady}" aria-pressed="false" ${linkedReadingsReady?'':'disabled'}>Mark complete</button><button class="btn danger" type="button" data-action="checklist-toggle-problem" aria-expanded="false">Report a problem</button></div>
    ${q.temperature?`<label class="field"><span>Measured temperature (°C) · required${q.min!==null||q.max!==null?` · approved range ${q.min===null?'—':e(q.min)} to ${q.max===null?'—':e(q.max)} °C`:''}</span><input type="number" step="any" inputmode="decimal" data-temperature required></label>`:''}
    ${q.note?'<label class="field"><span>Explanatory note · required by this approved check</span><textarea data-note maxlength="2000" required></textarea></label>':''}
    ${q.photo?'<label class="field"><span>Photograph · required by this approved check (PNG, JPEG, GIF or WebP; max 2 MB)</span><input type="file" data-photo accept="image/png,image/jpeg,image/gif,image/webp" required></label>':''}
    <div class="check-problem-fields" data-check-problem hidden>
      <label class="field"><span>What went wrong? *</span><textarea data-problem maxlength="2000" required disabled></textarea></label>
      <label class="field"><span>Affected food or equipment (enter “None known” if none) *</span><input data-affected maxlength="1000" required disabled></label>
      <label class="field"><span>Immediate corrective action *</span><textarea data-corrective-action maxlength="2000" required disabled></textarea></label>
      <label class="field"><span>Follow-up / next step *</span><textarea data-follow-up maxlength="2000" required disabled></textarea></label>
      <label class="field"><span>Follow-up status</span><select data-follow-up-status required disabled><option value="completed">Immediate issue dealt with; no outstanding follow-up</option><option value="outstanding">Outstanding — manager follow-up required</option></select></label>
      <button class="btn small" type="button" data-action="checklist-clear-problem" hidden>Clear this problem report</button>
    </div>
  </fieldset>`;
  }).join('');
  return `<form class="checklist-entry-form" data-kind="${e(kind)}" data-version="${e(version.id)}" data-question-count="${questions.length}">
    <div class="checklist-toolbar"><button class="btn primary" type="button" data-action="checklist-mark-all" ${eligible?'':'disabled'}>Mark all routine checks complete</button><output class="checklist-progress" aria-live="polite">0 of ${questions.length} checks marked complete</output></div>
    ${fields}<button class="btn primary checklist-submit" type="submit">Complete Checks</button>
  </form>`;
}
function updateChecklistProgress(form){
  const buttons=[...form.querySelectorAll('[data-action="checklist-toggle-complete"]')];
  const complete=buttons.filter(button=>button.dataset.completed==='true').length;
  const problems=buttons.filter(button=>button.closest('.checklist-item')?.dataset.problemActive==='true').length;
  const output=form.querySelector('.checklist-progress');
  if(output)output.textContent=`${complete} of ${form.dataset.questionCount} checks marked complete`;
  const section=form.closest('.diary-check-section');
  const status=section?.querySelector('.diary-section-status');
  if(status&&!section.querySelector('.diary-entry-details')){
    const state=problems?'Problem recorded':complete||problems?'In progress':'Not started';
    status.textContent=state;
    status.className=`diary-status diary-section-status ${problems?'bad':''}`;
  }
}
function temperatureReadingsDone(period){
  if(!['opening','closing'].includes(period)||S.diaryTemperatureSlots.length!==5)return false;
  return S.diaryTemperatureSlots.every(slot=>slot.confirmed&&slot.equipment_id&&S.diaryRecords.some(record=>
    record.activity==='temperature'&&record.temperature_slot_id===slot.slot_id&&record.equipment_id===slot.equipment_id&&record.reading_day===ukToday()&&record.reading_period===period
  ));
}
function setChecklistComplete(button,complete){
  const row=button.closest('.checklist-item');
  if(!row||row.dataset.problemActive==='true')return;
  button.dataset.completed=String(complete);
  button.setAttribute('aria-pressed',String(complete));
  button.textContent=complete?'Completed ✓':'Mark complete';
  button.classList.toggle('completed',complete);
  updateChecklistProgress(button.form);
}
function openChecklistProblem(button){
  const row=button.closest('.checklist-item');
  if(!row)return;
  row.dataset.problemActive='true';
  const complete=row.querySelector('[data-action="checklist-toggle-complete"]');
  complete.disabled=true;
  complete.dataset.completed='false';
  complete.setAttribute('aria-pressed','false');
  complete.textContent='Problem reported';
  complete.classList.remove('completed');
  button.textContent='Problem details open';
  button.setAttribute('aria-expanded','true');
  const section=row.querySelector('[data-check-problem]');
  section.hidden=false;
  section.querySelectorAll('input,textarea,select').forEach(field=>{field.disabled=false;});
  row.querySelector('[data-action="checklist-clear-problem"]').hidden=false;
  updateChecklistProgress(button.form);
}
function clearChecklistProblem(button){
  const row=button.closest('.checklist-item');
  if(!row)return;
  row.dataset.problemActive='false';
  const complete=row.querySelector('[data-action="checklist-toggle-complete"]');
  complete.disabled=complete.dataset.temperatureReady!=='true';
  complete.textContent='Mark complete';
  const report=row.querySelector('[data-action="checklist-toggle-problem"]');
  report.textContent='Report a problem';
  report.setAttribute('aria-expanded','false');
  const section=row.querySelector('[data-check-problem]');
  section.hidden=true;
  section.querySelectorAll('input,textarea').forEach(field=>{field.value='';field.disabled=true;});
  section.querySelectorAll('select').forEach(field=>{field.selectedIndex=0;field.disabled=true;});
  row.querySelector('[data-action="checklist-clear-problem"]').hidden=true;
  updateChecklistProgress(button.form);
}
function temperatureCard(item,records,lastTemperature){
  const history=records.filter(r=>r.activity==='temperature'&&r.equipment_id===item.id).sort((a,b)=>a.submitted_at.localeCompare(b.submitted_at));
  const required=diaryFrequencyCount(item.monitoring_frequency);
  const range=[item.min_c===null?null:Number(item.min_c),item.max_c===null?null:Number(item.max_c)];
  return `<section class="card temperature-card"><div class="diary-card-head"><div><p class="eyebrow">REQUIRED MEASUREMENT</p><h2>${e(item.name)}</h2></div><span class="diary-status ${required&&history.length>=required?'good':''}">${required?`${history.length}/${required} readings`:'Frequency needs review'}</span></div>
    <p class="muted">Approved limits: ${range[0]===null?'no minimum':`${e(range[0])} °C`} to ${range[1]===null?'no maximum':`${e(range[1])} °C`} · Monitoring frequency: ${e(item.monitoring_frequency||'Not configured')}</p>
    ${required===null?`<p class="warn">The monitoring frequency is blank or not an explicit daily count. Ask a manager to verify the approved frequency; satisfactory sign-off is blocked until it is clear.</p>`:''}
    ${history.map(r=>`<p class="${r.passed?'pass':'fail'}">${e(r.data.temperature_c)} °C · ${e(ukTime(r.submitted_at))} · ${e(r.display_name)}${r.passed?'':` · Action: ${e(r.corrective_action)}`}</p>`).join('')}
    ${canWrite()&&(!required||history.length<required)?`<form class="diary-entry-form temperature-form" data-equipment="${e(item.id)}" data-min="${range[0]??''}" data-max="${range[1]??''}">
      <p class="temperature-label">Measured temperature *</p>${temperaturePicker(lastTemperature)}
      <p class="muted temperature-confirm-hint">${Number.isFinite(lastTemperature)?'Starts from the last recorded reading. Check the thermometer; this value is not a new reading.':'No previous reading. Measure now using the thermometer.'}</p>
      <label class="checkline temperature-confirm"><input type="checkbox" name="confirm_current_reading" required>I have just taken this reading from the thermometer.</label>
      <p class="fail temperature-limit-warning" hidden>Outside the approved limit — choose Report a Problem and record the corrective action.</p>
      <label class="checkline problem-toggle"><input type="checkbox" name="report_problem">Report a Problem</label>
      <div class="temperature-exception" hidden>
        <label class="field"><span>Immediate corrective action *</span><textarea name="action" maxlength="2000" required disabled></textarea></label>${exceptionFields()}
      </div>
      <button class="btn primary temperature-save" type="submit" disabled>Save reading</button></form>`:''}
  </section>`;
}
function diaryProblemForm(){
  return `<details class="card diary-problem"><summary class="btn danger">Report a problem</summary><form id="diary-problem-form" class="diary-entry-form">
    <label class="field"><span>What went wrong? *</span><textarea name="problem" maxlength="2000" required></textarea></label>
    <label class="field"><span>Affected food or equipment (enter “None known” if none) *</span><input name="affected" maxlength="1000" required></label>
    <label class="field"><span>Immediate corrective action *</span><textarea name="action" maxlength="2000" required></textarea></label>
    <label class="field"><span>Follow-up / next step *</span><textarea name="follow_up" maxlength="2000" required></textarea></label>
    <label class="field"><span>Follow-up status</span><select name="follow_up_status"><option value="completed">Immediate issue dealt with; no outstanding follow-up</option><option value="outstanding">Outstanding — manager follow-up required</option></select></label>
    <div class="toolbar"><button class="btn primary" type="submit">Save problem</button><button class="btn" type="button" data-action="close-problem">Cancel</button></div>
  </form></details>`;
}
function diaryPrintView(area,day,records,opening,closing,equipment,incidents){
  const versions=[...opening,...closing];
  const order=['opening','temperature','task','diary_problem','closing','diary_signoff'];
  const rows=records.slice().sort((a,b)=>order.indexOf(a.activity)-order.indexOf(b.activity)||a.submitted_at.localeCompare(b.submitted_at));
  const sections=rows.map(r=>{
    const cls=r.passed?'pass':'fail';
    const action=r.corrective_action?`<p><b>Corrective action:</b> ${e(r.corrective_action)}</p>`:'';
    const data=r.data||{};
    if(['opening','closing'].includes(r.activity)){
      const version=versions.find(v=>v.id===r.checklist_version_id);
      const answers=Object.entries(data.answers||{}).map(([id,a])=>{const q=version?.questions.find(x=>x.id===id);return `<li>${e(q?.text||id)}: ${e(a.answer||'Not answered')}${a.temperature_c!==undefined?` · ${e(a.temperature_c)} °C`:''}</li>`}).join('');
      const issue=data.exception?`<p><b>Problem:</b> ${e(data.exception.problem)} · <b>Affected:</b> ${e(data.exception.affected)} · <b>Follow-up:</b> ${e(data.exception.follow_up)} (${e(data.exception.follow_up_status)})</p>`:'';
      return `<article class="diary-print-entry"><h3>${e(r.activity==='opening'?'Opening checks':'Closing checks')} — <span class="${cls}">${r.passed?'Satisfactory':'Problem recorded'}</span></h3><p>${e(r.display_name)} · ${e(ukTime(r.submitted_at))} · checklist version ${e(r.checklist_version??'—')}</p><ul>${answers}</ul>${issue}${action}</article>`;
    }
    if(r.activity==='temperature'){
      const x=data.exception;
      return `<article class="diary-print-entry"><h3>Temperature — ${e(data.equipment_name_at_reading||r.equipment_id)} · <span class="${cls}">${e(data.temperature_c)} °C</span></h3><p>${e(r.display_name)} · ${e(ukTime(r.submitted_at))} · approved limits ${e(data.limits_at_reading?.min_c??'no minimum')} to ${e(data.limits_at_reading?.max_c??'no maximum')} °C</p>${action}${x?`<p><b>Problem:</b> ${e(x.problem)} · <b>Affected:</b> ${e(x.affected)} · <b>Follow-up:</b> ${e(x.follow_up)} (${e(x.follow_up_status)})</p>`:''}</article>`;
    }
    if(r.activity==='diary_problem'){
      return `<article class="diary-print-entry"><h3>Problem — <span class="fail">Recorded</span></h3><p>${e(r.display_name)} · ${e(ukTime(r.submitted_at))}</p><p><b>What happened:</b> ${e(data.problem)} · <b>Affected:</b> ${e(data.affected)}</p>${action}<p><b>Follow-up:</b> ${e(data.follow_up)} (${e(data.follow_up_status)})</p></article>`;
    }
    if(r.activity==='diary_signoff'){
      return `<article class="diary-print-entry"><h3>Manager review — <span class="${cls}">${e(data.review_outcome)}</span></h3><p>Reviewed by ${e(r.display_name)} · ${e(ukTime(r.submitted_at))}</p><p><b>Outstanding matters:</b> ${e(data.outstanding_issues||'None recorded')}</p>${data.system_blockers?.length?`<ul>${data.system_blockers.map(x=>`<li>${e(x)}</li>`).join('')}</ul>`:''}</article>`;
    }
    return `<article class="diary-print-entry"><h3>${e(r.activity)} — <span class="${cls}">${r.passed?'Satisfactory':'Problem recorded'}</span></h3><p>${e(r.display_name)} · ${e(ukTime(r.submitted_at))}</p>${action}<p>${e(JSON.stringify(data))}</p></article>`;
  }).join('');
  const openIncidents=incidents.filter(i=>!['RESOLVED','CLOSED'].includes(i.status));
  return `<section class="card diary-print"><div class="diary-print-header"><div><p class="eyebrow">ELDWICK CREAMERY · FOOD SAFETY HUB</p><h1>Daily food safety diary</h1><p><b>Business:</b> Eldwick Creamery · <b>Area:</b> ${e(label(area))} · <b>Date:</b> ${e(day)}</p></div><span class="diary-watermark">SFBB-aligned digital diary<br>Not an official FSA-issued document</span></div>
    <h2>Daily checks and records</h2>${sections||'<p>No records entered for this date.</p>'}
    <h2>Outstanding / unresolved matters</h2>${openIncidents.length?`<ul>${openIncidents.map(i=>`<li>${e(i.category)} · ${e(i.description)} · ${e(i.status)} · ${e(i.reporter_name)} · ${e(ukTime(i.reported_at))}</li>`).join('')}</ul>`:'<p>No unresolved incidents currently recorded.</p>'}
    <p class="muted">Generated from the original area-scoped records and checklist versions. Times shown in UK local time.</p>
  </section>`;
}
async function todayView(area) {
  if(area!=='deli') return legacyTodayView(area);
  const day=ukToday();
  const [opening,closing,records,equipment,tasks,incidents,schedule]=await Promise.all([
    api(`/areas/${encodeURIComponent(area)}/checklists/opening`),api(`/areas/${encodeURIComponent(area)}/checklists/closing`),
    recordsFor(area,day,day),api(`/areas/${encodeURIComponent(area)}/equipment`),
    api(`/areas/${encodeURIComponent(area)}/tasks/today`),api(`/areas/${encodeURIComponent(area)}/incidents`),
    api(`/areas/${encodeURIComponent(area)}/schedule`),
  ]);
  const units=equipment.filter(x=>x.active&&(x.min_c!==null||x.max_c!==null));
  const previousReadings=await Promise.all(units.map(async item=>[
    item.id,(await api(`/areas/${encodeURIComponent(area)}/equipment/${encodeURIComponent(item.id)}/latest-temperature`)).temperature_c
  ]));
  const latestTemperatureByEquipment=Object.fromEntries(previousReadings);
  S.diaryEquipment=units;S.diaryRecords=records;
  const openingHtml=checklistCard('opening',opening,records),closingHtml=checklistCard('closing',closing,records);
  const tempHtml=units.length?units.map(x=>temperatureCard(x,records,latestTemperatureByEquipment[x.id])).join(''):'<section class="card warn"><h2>Temperature controls need configuration</h2><p>No active Deli equipment with an approved temperature limit is configured. An authorised manager must confirm the controls before satisfactory sign-off is available.</p></section>';
  const dueTasks=tasks.filter(t=>t.status!=='CLOSED');
  const taskHtml=dueTasks.length?`<section class="card"><h2>Other checks due today</h2>${dueTasks.map(t=>`<article class="record-entry"><strong>${e(t.title)}</strong> · ${e(t.status)} · ${e(t.deadline||'No deadline')} UK${t.instructions?`<p>${e(t.instructions)}</p>`:''}${canWrite()&&!['COMPLETE','CLOSED'].includes(t.status)?`<button class="btn small" data-action="task-complete" data-id="${e(t.id)}">Complete check</button>`:''}</article>`).join('')}</section>`:'<section class="card"><h2>Other checks due today</h2><p class="muted">No additional configured tasks are due today.</p></section>';
  const unresolved=incidents.filter(i=>!['RESOLVED','CLOSED'].includes(i.status));
  const signoff=records.find(r=>r.activity==='diary_signoff');
  const checkStatus=kind=>{const record=records.filter(r=>r.activity===kind).sort((a,b)=>b.submitted_at.localeCompare(a.submitted_at))[0];return record?(record.passed?'Completed':'Problem recorded'):'Not completed';};
  const readingStatus=units.map(item=>{const needed=diaryFrequencyCount(item.monitoring_frequency),count=records.filter(r=>r.activity==='temperature'&&r.equipment_id===item.id).length;return `${item.name}: ${needed===null?`${count} recorded · frequency needs review`:`${count}/${needed} readings`}`;});
  const taskStatus=dueTasks.length?dueTasks.map(task=>`${task.title}: ${task.status==='COMPLETE'?'Completed':task.status.toLowerCase()}`):['No other checks due'];
  const completionHtml=`<section class="card diary-completion"><h2>Completion status</h2><ul><li>Opening: ${e(checkStatus('opening'))}</li>${readingStatus.map(item=>`<li>${e(item)}</li>`).join('')}<li>Other checks: ${e(taskStatus.join('; '))}</li><li>Closing: ${e(checkStatus('closing'))}</li><li>Optional Deli manager note: ${signoff?e(signoff.data.review_outcome==='satisfactory'?'Recorded · satisfactory':'Recorded · outstanding matters'):'Not recorded; daily completion does not require it'}</li></ul></section>`;
  const signoffHtml=signoff?`<section class="card diary-signoff"><h2>Optional daily manager note</h2><p class="${signoff.passed?'pass':'warn'}">${e(signoff.data.review_outcome==='satisfactory'?'Recorded — satisfactory':'Recorded — outstanding matters')}</p><p>Recorded by ${e(signoff.display_name)} · ${e(ukTime(signoff.submitted_at))}</p>${signoff.data.outstanding_issues?`<p><b>Outstanding issues:</b> ${e(signoff.data.outstanding_issues)}</p>`:''}${signoff.data.system_blockers?.length?`<ul>${signoff.data.system_blockers.map(x=>`<li>${e(x)}</li>`).join('')}</ul>`:''}</section>`:isManager()?`<form id="diary-signoff-form" class="card diary-signoff"><h2>Optional daily manager note</h2><p>This is not required for daily submission and does not replace the weekly review. A satisfactory note is blocked by missing required checks or unresolved matters.</p><label class="field"><span>Review outcome</span><select name="outcome" required><option value="">Choose review outcome</option><option value="satisfactory">Satisfactory — no outstanding matters</option><option value="outstanding">Reviewed — outstanding matter(s)</option></select></label><label class="field"><span>Outstanding issues / note (required when outstanding)</span><textarea name="outstanding_issues" maxlength="2000"></textarea></label><button class="btn primary" type="submit">Save optional daily note</button></form>`:'<section class="card diary-signoff"><h2>Optional daily manager note</h2><p class="muted">No manager signature is required for daily submission.</p></section>';
  return `${heading("Today's Diary",`The Deli · ${day} · Recorder: ${S.user.display_name}`)}
    <p class="notice">Confirm a check only after it has been physically completed. Required measurements cannot be replaced by a satisfactory confirmation.</p>
    ${completionHtml}
    <div class="diary-grid">${openingHtml}${closingHtml}</div>
    <section class="diary-section"><h2>Required temperature measurements</h2>${tempHtml}</section>
    ${taskHtml}
    <section class="card"><h2>Problems and follow-up</h2>${records.filter(r=>['diary_problem','temperature'].includes(r.activity)&&(!r.passed||r.activity==='diary_problem')).map(r=>`<article class="record-entry"><strong>${e(r.activity==='temperature'?r.data.equipment_name_at_reading||'Temperature exception':'Reported problem')}</strong> · ${e(ukTime(r.submitted_at))}<p>${e(r.data.exception?.problem||r.data.problem||'Outside approved temperature limit')}</p><p>Action: ${e(r.corrective_action||'—')} · Follow-up: ${e(r.data.exception?.follow_up||r.data.follow_up||'—')} (${e(r.data.exception?.follow_up_status||r.data.follow_up_status||'Review required')})</p></article>`).join('')||'<p class="muted">No problems recorded today.</p>'}${unresolved.length?`<p class="warn">${unresolved.length} incident(s) remain unresolved. Review them in Administration before satisfactory sign-off.</p>`:''}${canWrite()?diaryProblemForm():''}</section>
    ${signoffHtml}
    <div class="diary-screen-actions"><button class="btn primary" data-action="print-diary">Print today’s SFBB-aligned diary</button></div>
    <div class="diary-print-container">${diaryPrintView(area,day,records,opening,closing,units,incidents)}</div>`;
}
async function render(){
  const gen=++S.generation; chrome(); document.body.classList.toggle('deli-diary',Boolean(S.user&&S.area==='deli'&&S.screen==='today')); if(!S.user){loginView();return;}
  if(S.screen==='four-weekly-reviews'&&(S.user.overall_review_officer||S.user.demo_read_only)){
    $('#view').innerHTML='<section class="card">Loading consolidated review…</section>';
    try {const html=await fourWeeklyReviewView();if(gen===S.generation&&S.user){$('#view').innerHTML=html;addDictationControls();}}
    catch(err){if(gen===S.generation&&S.user)$('#view').innerHTML=`<section class="card"><h1>Unable to load</h1><p class="bad-t">${e(err.message)}</p><button class="btn" data-action="refresh">Try again</button></section>`;message(err.message,true);}
    return;
  }
  if(!S.area||S.screen==='areas'){$('#view').innerHTML=areasView();return;}
  const area=S.area;$('#view').innerHTML='<section class="card">Loading central records…</section>';
  try {
    let html;
    if(S.screen==='today') html=await todayView(area);
    else if(S.screen==='admin'&&isManager()) html=administrationView();
    else if(S.screen==='weekly-reviews'&&(isManager()||S.user.demo_read_only)) html=await weeklyReviewView(area);
    else if(S.screen==='licensing'&&area==='bistro-foh') html=await licensingView();
    else if(S.screen==='makesheets'&&area==='creamery') html=await makesheetsView();
    else if(S.screen==='overall-officers'&&S.user.role==='admin') html=await overallOfficersView();
    else if(S.screen==='checklists') html=await checklistView(area);
    else if(S.screen==='record') html=await recordView(area);
    else if(S.screen==='incidents'&&isManager()) html=await incidentView(area);
    else if(S.screen==='approvals'&&isManager()) html=await approvalsView(area);
    else if(S.screen==='staff'&&isManager()) html=await staffView();
    else if(S.screen==='equipment'&&isManager()) html=await equipmentView(area);
    else if(S.screen==='tasks'&&isManager()) html=await tasksView(area);
    else if(S.screen==='schedule'&&isManager()) html=await scheduleView(area);
    else if(S.screen==='notifications'&&isManager()) html=await notificationsView(area);
    else if(S.screen==='daily-reports'&&isManager()) html=await dailyReportsView(area);
    else if(S.screen==='audit'&&isManager()) html=await auditView(area);
    else if(S.screen==='settings'&&S.user.role==='admin') html=await settingsView();
    else if(S.screen==='task-complete'&&canWrite()) html=await taskCompletionView(area);
    else if(S.screen==='records'||S.screen==='report') html=await recordsView(area,true);
    else html=areasView();
    if(gen===S.generation && area===S.area && S.user){$('#view').innerHTML=html;if(S.screen==='licensing')document.querySelectorAll('#licensing-config-form input[type="number"]').forEach(input=>{input.min='0';const label=input.closest('label')?.querySelector('span');if(label&&!label.textContent.includes('0 = not configured'))label.textContent+=' (0 = not configured)';});if(S.screen==='makesheets')hydrateBatchCorrectionForms();addDictationControls();}
  }catch(err){if(gen===S.generation && S.user) $('#view').innerHTML=`<section class="card"><h1>Unable to load</h1><p class="bad-t">${e(err.message)}</p><button class="btn" data-action="refresh">Try again</button></section>`;message(err.message,true);}
}
function questionSummary(q){return `<li>${e(q.text)} ${q.active?'':'<strong>(inactive)</strong>'} · ${e(q.recurrence)}${q.mandatory?' · mandatory':''}${q.temperature?' · temperature':''}${q.temperature_period?` · linked ${e(q.temperature_period)} BOH readings`:''}${q.safety_critical?' · safety-critical':''}${q.note?' · note required':''}${q.photo?' · photo required':''}${q.instructions?`<br><small>${e(q.instructions)}</small>`:''}${q.temperature||q.min!=null||q.max!=null?`<br><small>Limits: ${q.min==null?'—':e(q.min)} to ${q.max==null?'—':e(q.max)} °C</small>`:''}</li>`;}
async function checklistView(area){
  const [opening,closing]=await Promise.all(['opening','closing'].map(k=>api(`/areas/${encodeURIComponent(area)}/checklists/${k}`)));
  const listing=(kind,versions)=>`<section class="card"><h2>${kind==='opening'?'Opening':'Closing'} checklist</h2>${isManager()?`<button class="btn" data-action="edit-checklist" data-kind="${kind}">${versions.length?'Edit and publish new version':'Create checklist'}</button>`:''}${versions.length?versions.map(v=>`<details ${v===versions[0]?'open':''}><summary>Version ${v.version} · ${e(ukTime(v.created_at))} · ${e(v.change_note)}</summary><ul>${v.questions.map(questionSummary).join('')}</ul></details>`).join(''):'<p>No version published for this area.</p>'}</section>`;
  return `${heading('Checklists','Critical changes require independent approval.')}${isManager()?'<p><a href="#" data-screen="approvals">View drafts and approvals</a></p>':''}${listing('opening',opening)}${listing('closing',closing)}${S.editor&&S.editor.area===area?editorHtml():''}`;
}
function editorHtml(){
  const ed=S.editor;
  const questions=ed.questions.map((q,i)=>`<div class="editor-question"><h3>Question ${i+1}</h3>
    <label class="field"><span>Question</span><input required maxlength="500" data-q="${i}" data-prop="text" value="${e(q.text)}"></label>
    <label class="field"><span>Instructions</span><textarea maxlength="2000" data-q="${i}" data-prop="instructions">${e(q.instructions)}</textarea></label>
    <label class="field"><span>Recurrence</span><select data-q="${i}" data-prop="recurrence"><option value="daily" ${q.recurrence==='daily'?'selected':''}>Daily</option><option value="weekly" ${q.recurrence==='weekly'?'selected':''}>Weekly · Monday</option><option value="monthly" ${q.recurrence==='monthly'?'selected':''}>Monthly · first day</option></select></label>
    ${[['active','Active'],['mandatory','Answer mandatory'],['temperature','Require temperature'],['note','Require explanatory note on every submission'],['photo','Require photo'],['safety_critical','Safety-critical control (second approval required)']].map(([p,t])=>`<label class="checkline"><input type="checkbox" data-q="${i}" data-prop="${p}" ${q[p]?'checked':''}>${t}</label>`).join('')}
    ${S.area==='bistro-boh'?`<label class="field"><span>Require linked paper-table readings</span><select data-q="${i}" data-prop="temperature_period"><option value="" ${!q.temperature_period?'selected':''}>No linked temperature requirement</option><option value="opening" ${q.temperature_period==='opening'?'selected':''}>Opening readings for all five BOH rows</option><option value="closing" ${q.temperature_period==='closing'?'selected':''}>Closing readings for all five BOH rows</option></select></label>`:''}
    <div class="grid2"><label class="field"><span>Minimum °C (optional)</span><input type="number" step="any" data-q="${i}" data-prop="min" value="${q.min===null?'':e(q.min)}"></label><label class="field"><span>Maximum °C (optional)</span><input type="number" step="any" data-q="${i}" data-prop="max" value="${q.max===null?'':e(q.max)}"></label></div>
    <div class="toolbar"><button type="button" class="btn small" data-action="move-up" data-index="${i}" ${i===0?'disabled':''}>Move up</button><button type="button" class="btn small" data-action="move-down" data-index="${i}" ${i===ed.questions.length-1?'disabled':''}>Move down</button><button type="button" class="btn small" data-action="remove-question" data-index="${i}">Remove question</button></div></div>`).join('');
  return `<section class="card" id="editor"><h2>Edit ${e(ed.kind)} checklist</h2><p>Based on version ${ed.base}. Deactivation keeps a question in the new version as inactive. Removal omits it from the proposed version; historical versions and completed records remain unchanged. Removing a mandatory question requires independent approval.</p><form id="editor-form">${questions}<button class="btn" type="button" data-action="add-question">Add question</button><label class="field"><span>Describe this change</span><textarea name="change" maxlength="2000" required>${e(ed.change)}</textarea></label><div class="toolbar"><button class="btn primary" type="submit">Publish new version</button><button class="btn" type="button" data-action="cancel-editor">Discard draft</button></div></form></section>`;
}
async function openEditor(kind){
  const area=S.area;
  const versions=await api(`/areas/${encodeURIComponent(area)}/checklists/${kind}`);
  if(area!==S.area) return;
  const latest=versions[0]; S.editor={area,kind,base:latest?latest.version:0,questions:latest?structuredClone(latest.questions):[],change:''};
  await render(); document.querySelector('#editor')?.scrollIntoView({behavior:'smooth'});
}
function updateEditor(input){
  if(!S.editor)return;
  if(input.name==='change'){S.editor.change=input.value;return;}
  if(input.dataset.q===undefined||!input.dataset.prop)return;
  const q=S.editor.questions[Number(input.dataset.q)], p=input.dataset.prop;
  if(!q || !['text','instructions','recurrence','active','mandatory','temperature','temperature_period','note','photo','safety_critical','min','max'].includes(p))return;
  q[p]=p==='temperature_period'?(input.value||null):input.type==='checkbox'?input.checked:(['min','max'].includes(p)?(input.value===''?null:Number(input.value)):input.value);
  if(p==='temperature'&&q.temperature)q.temperature_period=null;
  if(p==='temperature_period'&&q.temperature_period)q.temperature=false;
}
function fileData(file){return new Promise((resolve,reject)=>{if(!file||file.size>2*1024*1024)return reject(new Error('Photo must be present and no larger than 2 MB.'));if(!['image/png','image/jpeg','image/gif','image/webp'].includes(file.type))return reject(new Error('Choose a PNG, JPEG, GIF or WebP image.'));const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(new Error('Could not read photograph.'));r.readAsDataURL(file);});}
async function submitChecklist(form){
  if(!canWrite()||!S.user.areas.includes(S.area))throw new Error('Checklist submission is not authorised.');
  const area=S.area,kind=form.dataset.kind,versions=await api(`/areas/${encodeURIComponent(area)}/checklists/${encodeURIComponent(kind)}`);
  const v=versions[0];
  if(!v||v.id!==form.dataset.version)throw new Error('Checklist changed. Reload the diary before submitting.');
  const qs=v.questions.filter(due),answer={},failedItems=[],temperatures=[];
  for(let i=0;i<qs.length;i++){
    const q=qs[i],row=form.querySelector(`[data-question="${i}"]`);
    const checked=row.querySelector('[data-action="checklist-toggle-complete"]').dataset.completed==='true';
    const reported=row.dataset.problemActive==='true';
    const answerValue=reported?'No':checked?'Yes':null;
    if(q.mandatory&&!answerValue)throw new Error('Complete every required check or report a problem against the check that needs attention.');
    if(q.temperature_period){
      const unitRows=row.querySelectorAll('.boh-inline-temperature[data-equipped="true"]');
      const configuredRowCount=row.querySelectorAll('.boh-inline-temperature').length;
      if(configuredRowCount!==5||unitRows.length!==5)throw new Error('All five BOH units need approved equipment mappings and limits before checks can be completed.');
      for(const unit of unitRows){
        const input=unit.querySelector('[data-temperature-input]');
        const confirmation=unit.querySelector('[data-inline-confirm]');
        const report=unit.querySelector('[data-inline-report]');
        if(!input||input.value==='')throw new Error(`Enter an actual temperature for ${unit.querySelector('strong').textContent}.`);
        if(!confirmation.checked)throw new Error(`Confirm that you have just measured ${unit.querySelector('strong').textContent}.`);
        const temperature=input.valueAsNumber;
        if(!Number.isFinite(temperature))throw new Error(`Enter a valid temperature for ${unit.querySelector('strong').textContent}.`);
        if(Math.abs(temperature*10-Math.round(temperature*10))>1e-8)throw new Error('Temperature readings must use 0.1 °C increments.');
        const min=unit.dataset.min===''?null:Number(unit.dataset.min),max=unit.dataset.max===''?null:Number(unit.dataset.max);
        const outOfRange=(min!==null&&temperature<min)||(max!==null&&temperature>max);
        if(outOfRange&&!report.checked)throw new Error(`The reading for ${unit.querySelector('strong').textContent} is outside its approved limits. Report a problem and record corrective action.`);
        if(report.checked){
          const exception={
            problem:unit.querySelector('[data-inline-problem]').value,
            affected:unit.querySelector('[data-inline-affected]').value,
            follow_up:unit.querySelector('[data-inline-follow-up]').value,
            follow_up_status:unit.querySelector('[data-inline-follow-status]').value,
          };
          const correctiveAction=unit.querySelector('[data-inline-action]').value;
          if(!exception.problem.trim()||!exception.affected.trim()||!exception.follow_up.trim()||!correctiveAction.trim())throw new Error(`Complete the corrective-action fields for ${unit.querySelector('strong').textContent}.`);
          temperatures.push({equipment_id:unit.dataset.equipment,temperature_c:temperature,reading_confirmed:true,exception,corrective_action:correctiveAction});
          failedItems.push({question:`${unit.querySelector('strong').textContent} temperature`,exception,corrective_action:correctiveAction});
        }else{
          if(outOfRange)throw new Error(`The reading for ${unit.querySelector('strong').textContent} is outside limits and must be reported.`);
          temperatures.push({equipment_id:unit.dataset.equipment,temperature_c:temperature,reading_confirmed:true});
        }
      }
    }
    const a={answer:answerValue};
    let outOfRange=false;
    if(q.temperature){
      a.temperature_c=Number(row.querySelector('[data-temperature]').value);
      outOfRange=(q.min!==null&&a.temperature_c<q.min)||(q.max!==null&&a.temperature_c>q.max);
    }
    if(q.note)a.note=row.querySelector('[data-note]').value;
    if(q.photo)a.photo=await fileData(row.querySelector('[data-photo]').files[0]);
    if(reported){
      const exception={
        problem:row.querySelector('[data-problem]').value,
        affected:row.querySelector('[data-affected]').value,
        follow_up:row.querySelector('[data-follow-up]').value,
        follow_up_status:row.querySelector('[data-follow-up-status]').value,
      };
      const correctiveAction=row.querySelector('[data-corrective-action]').value;
      if(!exception.problem.trim()||!exception.affected.trim()||!exception.follow_up.trim()||!correctiveAction.trim())throw new Error('Describe the problem, affected food or equipment, corrective action, and follow-up for each failed check.');
      a.exception=exception;
      a.corrective_action=correctiveAction;
      failedItems.push({question:q.text,exception,corrective_action:correctiveAction});
    }else if(outOfRange){
      throw new Error('A measurement is outside its approved limit. Report a problem against that check and record the corrective action.');
    }
    answer[q.id]=a;
  }
  const data={answers:answer};
  if(temperatures.length)data.temperatures=temperatures;
  if(failedItems.length){
    data.exception={
      problem:`${failedItems.length} checklist item(s) reported; see the individual checks.`,
      affected:'See the individual reported checks.',
      follow_up:'See the individual reported checks.',
      follow_up_status:failedItems.some(item=>item.exception.follow_up_status==='outstanding')?'outstanding':'completed',
    };
  }
  const action=failedItems.length?'See the corrective action recorded against each failed check.':'';
  const submissionId=crypto.randomUUID();
  const saved=await api(`/areas/${encodeURIComponent(area)}/records`,'POST',{activity:kind,checklist_version_id:v.id,data,corrective_action:action,submission_id:submissionId});
  S.screen='today';await render();message(`Checks recorded at ${ukTime(saved.submitted_at)}. ${saved.passed?'Satisfactory.':'Problem and corrective action recorded.'}`);
}
async function recordView(area){
  if(!canWrite())throw new Error('This account is read-only.');
  const equipment=(await api(`/areas/${encodeURIComponent(area)}/equipment`)).filter(x=>x.active);
  const options=equipment.map(x=>`<option value="${e(x.id)}">${e(x.name)} · limits ${x.min_c===null?'—':e(x.min_c)} to ${x.max_c===null?'—':e(x.max_c)} °C</option>`).join('');
  const nowDate=ukToday();
  const delivery=`<form id="delivery-form" class="operational-form"><h2>Delivery record</h2><p class="muted">Date and time are recorded automatically in UK local time. Employee: ${e(S.user.display_name)}</p><label class="field"><span>Supplier *</span><input name="supplier" maxlength="200" required></label><label class="field"><span>Product / delivery description *</span><textarea name="description" maxlength="2000" required></textarea></label><label class="field"><span>Batch / reference</span><input name="batch" maxlength="200"></label><label class="field"><span>Delivery condition *</span><select name="delivery_condition" required><option value="">Choose condition</option><option value="satisfactory">Satisfactory</option><option value="damaged">Damaged</option><option value="unacceptable">Unacceptable</option><option value="quarantined">Quarantined</option></select></label><label class="checkline"><input type="checkbox" name="temperature_required"> Probe temperature required by approved procedure</label><label class="field"><span>Measured temperature °C</span><input name="temperature_c" type="number" step="any"></label><label class="field"><span>Outcome *</span><select name="outcome" required><option value="">Choose outcome</option><option value="accepted">Accepted</option><option value="rejected">Rejected</option><option value="quarantined">Quarantined</option></select></label><label class="field"><span>Stock disposition</span><input name="stock_disposition" maxlength="500"></label><label class="field"><span>Corrective action (required when rejected or quarantined)</span><textarea name="corrective_action" maxlength="2000"></textarea></label><button type="submit" class="btn primary">Save delivery</button></form>`;
  const waste=`<form id="waste-form" class="operational-form"><h2>Food waste</h2><p class="muted">Area: ${e(label(area))} · Date and time recorded automatically · Employee: ${e(S.user.display_name)}</p><label class="field"><span>Food / product *</span><input name="food" maxlength="500" required></label><div class="grid2"><label class="field"><span>Quantity *</span><input name="quantity" type="number" min="0.001" step="any" required></label><label class="field"><span>Unit *</span><input name="unit" maxlength="50" placeholder="kg, portions, litres" required></label></div><label class="field"><span>Reason *</span><input name="reason" maxlength="500" required></label><label class="field"><span>Disposal method</span><input name="disposal_method" maxlength="500"></label><label class="field"><span>Linked incident ID, if food safety is involved</span><input name="incident_id" maxlength="200"></label><label class="field"><span>Corrective action</span><textarea name="corrective_action" maxlength="2000"></textarea></label><button type="submit" class="btn primary">Save waste entry</button></form>`;
  const probe=`<form id="probe-calibration-form" class="operational-form"><h2>Probe calibration</h2><p class="muted">Record the approved tolerance supplied for this probe and test method. Example limits are never assumed.</p><label class="field"><span>Probe identity *</span><input name="probe_identity" maxlength="200" required></label><label class="field"><span>Test method *</span><input name="test_method" maxlength="500" required></label><label class="field"><span>Actual readings °C *</span><textarea name="readings" placeholder="Separate readings with commas, for example 0.1, -0.1" required></textarea></label><label class="checkline"><input type="checkbox" name="use_range"> Use an approved minimum / maximum tolerance range</label><div class="grid2"><label class="field"><span>± approved tolerance °C</span><input name="approved_tolerance" type="number" min="0" step="any"></label><label class="field"><span>Minimum acceptable reading °C</span><input name="min_tolerance" type="number" step="any"></label><label class="field"><span>Maximum acceptable reading °C</span><input name="max_tolerance" type="number" step="any"></label></div><label class="field"><span>Corrective action (required for fail)</span><textarea name="corrective_action" maxlength="2000"></textarea></label><label class="checkline"><input type="checkbox" name="recheck_required"> Recheck required</label><label class="field"><span>Recheck date / time</span><input name="recheck_at" type="datetime-local"></label><button type="submit" class="btn primary">Save calibration</button></form>`;
  const service=area==='bistro-boh'?`<form id="service-temperature-form" class="operational-form"><h2>Bistro BOH service temperature</h2><p class="muted">A measurement is mandatory. Satisfactory ticks are not accepted.</p><label class="field"><span>Product / dish *</span><input name="product" maxlength="500" required></label><label class="field"><span>Process *</span><select name="process" required><option value="">Choose process</option><option>Cooking</option><option>Reheating</option><option>Cooling</option><option>Hot holding</option><option>Other approved process</option></select></label><label class="field"><span>Batch / reference</span><input name="batch" maxlength="200"></label><label class="field"><span>Actual temperature °C *</span><input name="temperature_c" type="number" step="any" required></label><div class="grid2"><label class="field"><span>Approved minimum °C</span><input name="approved_min_c" type="number" step="any"></label><label class="field"><span>Approved maximum °C</span><input name="approved_max_c" type="number" step="any"></label></div><label class="field"><span>Approved limit / procedure reference</span><input name="approved_limit" maxlength="500"></label><label class="field"><span>Corrective action (required for exception)</span><textarea name="corrective_action" maxlength="2000"></textarea></label><button type="submit" class="btn primary">Save service temperature</button></form>`:'';
  const equipmentForm=area==='bistro-boh'
    ?'<section class="card"><h2>Bistro BOH equipment temperature</h2><p>Use the mapped opening or closing row on Today so the fresh, confirmed reading is recorded once against the correct unit.</p></section>'
    :`<section class="card"><h2>Equipment temperature</h2>${equipment.length?`<form id="temperature-form"><label class="field"><span>Equipment</span><select name="equipment" required><option value="">Choose equipment</option>${options}</select></label><label class="field"><span>Temperature °C</span><input name="temperature" type="number" step="any" required></label><label class="field"><span>Corrective action · required if outside the equipment limits</span><textarea name="action" maxlength="2000"></textarea></label><button type="submit" class="btn primary">Save temperature</button></form>`:'<p>No active equipment is configured for this area.</p>'}</section>`;
  return `${heading('Operational records',`${e(label(area))} · ${e(nowDate)} UK`)}<section class="card"><p>All entries are authenticated to ${e(S.user.display_name)} and recorded automatically. SFBB-aligned digital records are not official FSA-issued forms.</p></section><section class="card">${delivery}</section><section class="card">${waste}</section><section class="card">${probe}</section>${service?`<section class="card">${service}</section>`:''}${equipmentForm}`;
}
function detailsOf(record,versions,equipment){
  const data=record.data||{}, fields=[];
  if(data.answers && typeof data.answers==='object'){
    const v=versions.find(x=>x.id===record.checklist_version_id);
    for(const [id,a] of Object.entries(data.answers)){
      const q=v?.questions.find(q=>q.id===id), parts=[a.answer||'No answer'];
      if(a.temperature_c!==undefined)parts.push(`${a.temperature_c} °C`);
      if(a.note)parts.push(`Note: ${a.note}`);
      fields.push([q?.text||id,parts.join(' · ')]);
      if(a.photo && /^data:image\/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$/.test(a.photo)) fields.push(['Photograph',a.photo,true]);
    }
  }
  if(data.exception&&typeof data.exception==='object'){
    fields.push(['Problem',data.exception.problem],['Affected food or equipment',data.exception.affected],['Follow-up',`${data.exception.follow_up} (${data.exception.follow_up_status})`]);
  }
  if(!data.answers||typeof data.answers!=='object'){
    for(const [key,value] of Object.entries(data)){
      if(key==='exception')continue;
      if(key==='equipment_id')fields.push(['Equipment',equipment.find(x=>x.id===value)?.name||value]);
      else fields.push([key,typeof value==='object'?JSON.stringify(value):String(value)]);
    }
  }
  return fields;
}
function recordHtml(r,versions,equipment){
  if(r.activity==='opening'||r.activity==='closing')return completedChecklistHtml(r,versions);
  const details=detailsOf(r,versions,equipment);
  return `<article class="record-entry"><h3>${e(r.activity)} · ${r.author_status==='unverified_import'?'<span class="bad-t">Unverified import</span>':r.passed?'<span class="pass">Passed</span>':'<span class="bad-t">Problem</span>'}</h3><dl><dt>Submitted</dt><dd>${e(ukTime(r.submitted_at))} UK <small>(${e(r.submitted_at)} UTC)</small></dd><dt>Employee</dt><dd>${e(r.display_name)}${r.author_status==='unverified_import'?' · import operator; original author unverified':''}</dd>${r.original_at?`<dt>Original date</dt><dd>${e(ukTime(r.original_at))} UK · unverified import</dd>`:''}${r.checklist_version!==null?`<dt>Checklist version</dt><dd>${e(r.checklist_version)} · ${e(r.checklist_version_id)}</dd>`:''}${details.map(([k,v,img])=>`<dt>${e(k)}</dt><dd>${img?`<img src="${e(v)}" alt="Attached record photograph">`:e(v)}</dd>`).join('')}<dt>Corrective action</dt><dd>${e(r.corrective_action||'None recorded')}</dd>${(r.corrections||[]).map(c=>`<dt>Linked correction</dt><dd>${e(c.correction)}\nReason: ${e(c.reason)}\n${e(ukTime(c.created_at))} UK · user ${e(c.user_id)}</dd>`).join('')}</dl></article>`;
}
function auditDetailsHtml(record){
  if(!isManager())return '';
  return `<details class="audit-details"><summary>Audit details</summary><dl>
    <dt>Record ID</dt><dd>${e(record.id||'—')}</dd>
    <dt>Recorded by user ID</dt><dd>${e(record.user_id||'—')}</dd>
    <dt>Submitted timestamp (UTC)</dt><dd>${e(record.submitted_at||'—')}</dd>
    <dt>Checklist version</dt><dd>${e(record.checklist_version??'—')}</dd>
    <dt>Checklist version ID</dt><dd>${e(record.checklist_version_id||'—')}</dd>
    ${record.author_status?`<dt>Author status</dt><dd>${e(record.author_status)}</dd>`:''}
    ${(record.corrections||[]).map(c=>`<dt>Linked correction</dt><dd>${e(c.correction)} · reason: ${e(c.reason)} · ${e(c.created_at)} · user ${e(c.user_id)}</dd>`).join('')}
  </dl></details>`;
}
function completedChecklistHtml(record,versions){
  const data=record.data||{},answers=data.answers||{};
  const version=versions.find(item=>item.id===record.checklist_version_id);
  const rows=Object.entries(answers).map(([id,answer])=>{
    const question=version?.questions.find(item=>item.id===id);
    const result=String(answer.answer||'').toLowerCase();
    const good=result==='yes'||answer.answer===true;
    const bad=result==='no'||answer.answer===false;
    const status=good?'✓ Done':bad?'✗ Needs attention':'Recorded';
    const temperature=answer.temperature_c!==undefined?`<p>Measured temperature: ${e(answer.temperature_c)} °C</p>`:'';
    const note=answer.note?`<p>Note: ${e(answer.note)}</p>`:'';
    const photo=typeof answer.photo==='string'&&/^data:image\/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$/.test(answer.photo)?`<img class="completed-check-photo" src="${e(answer.photo)}" alt="Photo attached to this check">`:'';
    const issue=answer.exception?`<section class="completed-check-exception"><p><strong>Problem:</strong> ${e(answer.exception.problem)}</p><p><strong>Affected:</strong> ${e(answer.exception.affected)}</p><p><strong>Corrective action:</strong> ${e(answer.corrective_action||'—')}</p><p><strong>Follow-up:</strong> ${e(answer.exception.follow_up)} · ${e(answer.exception.follow_up_status)}</p></section>`:'';
    return `<article class="completed-check-row"><strong class="completed-check-description">${e(question?.text||'Recorded check')}</strong><span class="completed-check-status ${good?'good':bad?'bad':''}">${status}</span>${temperature}${note}${photo}${issue}</article>`;
  }).join('');
  const exception=data.exception||{};
  const issue=!record.passed?`<section class="completed-check-exception"><h4>Problem and corrective action</h4>
    ${exception.problem?`<p><strong>What went wrong:</strong> ${e(exception.problem)}</p>`:''}
    ${exception.affected?`<p><strong>Affected food or equipment:</strong> ${e(exception.affected)}</p>`:''}
    <p><strong>Corrective action:</strong> ${e(record.corrective_action||'No corrective action was recorded.')}</p>
    ${exception.follow_up?`<p><strong>Follow-up:</strong> ${e(exception.follow_up)}${exception.follow_up_status?` · ${exception.follow_up_status==='outstanding'?'Manager follow-up required':'Completed'}`:''}</p>`:''}
  </section>`:'';
  return `<article class="completed-checklist"><p class="completed-check-meta">Recorded by ${e(record.display_name)} · ${e(ukTime(record.submitted_at))}</p>
    <div class="completed-check-rows">${rows||'<p>No check answers are available.</p>'}</div>${issue}${auditDetailsHtml(record)}</article>`;
}
function operationalRecordText(r){
  const d=r.data||{};
  const rows=[];
  const add=(label,value)=>{if(value!==undefined&&value!==null&&value!=='')rows.push([label,String(value)]);};
  if(r.record_type==='delivery'){
    add('Supplier',d.supplier);add('Product / delivery',d.description);add('Batch / reference',d.batch);
    add('Delivery condition',d.delivery_condition);add('Probe temperature required',d.temperature_required?'Yes':'No');
    add('Measured temperature',d.temperature_c!==null&&d.temperature_c!==undefined?`${d.temperature_c} °C`:null);
    add('Outcome',d.outcome);add('Stock disposition',d.stock_disposition);
  }else if(r.record_type==='food_waste'){
    add('Food / product',d.food);add('Quantity',d.quantity!==undefined?`${d.quantity} ${d.unit||''}`.trim():null);
    add('Reason',d.reason);add('Disposal method',d.disposal_method);add('Linked incident',d.incident_id);
  }else if(r.record_type==='probe_calibration'){
    add('Probe identity',d.probe_identity);add('Test method',d.test_method);
    add('Actual readings',Array.isArray(d.readings)?d.readings.map(v=>`${v} °C`).join(', '):null);
    add('Approved ± tolerance',d.approved_tolerance!==null&&d.approved_tolerance!==undefined?`${d.approved_tolerance} °C`:null);
    add('Approved range',d.min_tolerance!==null&&d.min_tolerance!==undefined&&d.max_tolerance!==null&&d.max_tolerance!==undefined?`${d.min_tolerance} to ${d.max_tolerance} °C`:null);
    add('Recheck required',d.recheck_required?'Yes':'No');add('Recheck date / time',d.recheck_at);
  }else if(r.record_type==='service_temperature'){
    add('Process',d.process);add('Product / dish',d.product);add('Batch / reference',d.batch);
    add('Measured temperature',d.temperature_c!==undefined?`${d.temperature_c} °C`:null);
    add('Approved minimum',d.approved_min_c!==null&&d.approved_min_c!==undefined?`${d.approved_min_c} °C`:null);
    add('Approved maximum',d.approved_max_c!==null&&d.approved_max_c!==undefined?`${d.approved_max_c} °C`:null);
    add('Procedure reference',d.approved_limit);
  }else{
    add('Equipment',d.equipment_name_at_reading||d.equipment_id);add('Temperature',d.temperature_c!==undefined?`${d.temperature_c} °C`:null);
  }
  return rows;
}
async function recordsView(area,report){
  if(!S.to){S.to=ukToday();S.from=dateMinus(S.to,30);}
  const [records,opening,closing,equipment,operational,archivesList]=await Promise.all([
    recordsFor(area,S.from,S.to),
    api(`/areas/${encodeURIComponent(area)}/checklists/opening`),
    api(`/areas/${encodeURIComponent(area)}/checklists/closing`),
    api(`/areas/${encodeURIComponent(area)}/equipment`),
    api(`/areas/${encodeURIComponent(area)}/operational-records?from=${encodeURIComponent(S.from)}&to=${encodeURIComponent(S.to)}`),
    api('/archives')
  ]);
  const versions=[...opening,...closing], query=S.query.trim().toLowerCase();
  const selected=query?records.filter(r=>{const values=detailsOf(r,versions,equipment).filter(x=>!x[2]).flat().join(' ');return [r.activity,r.display_name,r.corrective_action,values,...(r.corrections||[]).map(x=>x.correction+' '+x.reason)].join(' ').toLowerCase().includes(query);}):records;
  const filter=`<form id="filter-form" class="card no-print"><div class="filters"><label>From<input type="date" name="from" value="${e(S.from)}" required></label><label>To<input type="date" name="to" value="${e(S.to)}" required></label><label>Search records<input type="search" name="query" value="${e(S.query)}" placeholder="Optional text"></label><button class="btn primary" type="submit">Apply filters</button>${report?'<button class="btn" type="button" data-action="print">Print / save PDF</button>':''}${canWrite()?'<button class="btn" type="button" data-action="generate-pdf">Generate and archive PDF</button>':''}</div></form>`;
  const folders=['Daily Diaries','Temperature Logs','Delivery Records','Service Temperature Records','Probe Calibration','Food Waste','Cleaning and Other Checks','Weekly Manager Reviews','Four-weekly Overall Reviews','Exceptions and Corrective Actions'];
  const folderLinks=folders.map(title=>`<li>${e(title)}</li>`).join('');
  const operationalTitles={delivery:'Delivery record',service_temperature:'Service temperature',food_waste:'Food waste',probe_calibration:'Probe calibration',equipment_temperature:'Equipment temperature'};
  const operationalHtml=operational.records.length?operational.records.map(r=>{
    const fields=operationalRecordText(r);
    return `<article class="record-entry sfbb-record"><h3>${e(operationalTitles[r.record_type]||r.record_type.replaceAll('_',' '))} · ${r.passed?'Satisfactory':'Exception'}</h3><dl><dt>Date and time</dt><dd>${e(ukTime(r.recorded_at))} UK</dd><dt>Employee</dt><dd>${e(r.display_name)}</dd>${fields.map(([k,v])=>`<dt>${e(k)}</dt><dd>${e(v)}</dd>`).join('')}<dt>Corrective action / follow-up</dt><dd>${e(r.corrective_action||'None required')}</dd></dl></article>`;
  }).join(''):'<p>No operational records for this period.</p>';
  const areaArchives=archivesList.filter(item=>item.area_id===area);
  const archiveHtml=areaArchives.length?areaArchives.map(item=>`<article class="record-entry"><strong>${e(item.document_type.replaceAll('_',' '))}</strong> · version ${e(item.version)} · ${e(ukTime(item.generated_at))}<br><small>SHA-256 ${e(item.sha256)}</small>${S.user.demo_read_only?'':`<br><button class="btn small" data-action="archive-download" data-id="${e(item.id)}">Open / download PDF</button>`}</article>`).join(''):'<p>No archived PDFs yet.</p>';
  return `${heading(report?'Inspection report':'Records & Reports','SFBB-aligned digital records — not official FSA-issued forms.')}${filter}<nav class="card sfbb-folder" aria-label="Record sections"><h2>Food safety record folder</h2><ol>${folderLinks}</ol></nav><section class="card"><h2>Private Inspection Folder</h2>${archiveHtml}</section><section class="card report-only"><div class="report-heading"><img src="/central-assets/eldwick-logo.webp" alt=""><div><h1>Eldwick Creamery · Food Safety Hub</h1><p>SFBB-aligned digital record · ${e(label(area))}</p></div></div><p><b>Area:</b> ${e(label(area))} · <b>Period:</b> ${e(S.from)} to ${e(S.to)} (UK)${query?` · <b>Search:</b> ${e(S.query)}`:''}</p><h2>Completed operational records</h2>${operationalHtml}<h2>Daily and existing records</h2><p class="muted">${selected.length} matching record(s). Generated ${e(ukTime(new Date().toISOString()))} UK. Synthetic development data only.</p>${selected.length?selected.map(r=>recordHtml(r,versions,equipment)).join(''):'<p>No records match this selection.</p>'}</section>`;
}
// Job 3C: central-only administration. All permissions remain server-enforced.
const weekdays=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];
const opt=(value,text,selected)=>`<option value="${e(value)}" ${String(value)===String(selected??'')?'selected':''}>${e(text)}</option>`;
const boolbox=(name,text,checked)=>`<label class="checkline"><input type="checkbox" name="${e(name)}" ${checked?'checked':''}>${e(text)}</label>`;
const ffield=(name,title,value='',type='text',extra='')=>`<label class="field"><span>${e(title)}</span><input name="${e(name)}" type="${e(type)}" value="${e(value??'')}" ${extra}></label>`;
const assignedOptions=(users,selected)=>opt('','Unassigned',selected)+users.map(u=>opt(u.id,`${u.display_name} · ${u.role}`,selected)).join('');
const activeUsers=(users,area)=>users.filter(u=>u.active&&u.role!=='eho'&&(u.role==='admin'||u.areas.includes(area)));
async function approvalsView(area){
 const [proposals,grants,users,opening,closing]=await Promise.all([api(`/areas/${encodeURIComponent(area)}/checklist-proposals`),api(`/areas/${encodeURIComponent(area)}/approval-grants`),S.user.role==='admin'?api('/users'):Promise.resolve([]),api(`/areas/${encodeURIComponent(area)}/checklists/opening`),api(`/areas/${encodeURIComponent(area)}/checklists/closing`)]);
 const compare=(p)=>{if(Array.isArray(p.questions)){const old=(p.kind==='opening'?opening:closing).find(v=>v.version===p.base_version);return `<h4>Current version ${e(p.base_version)}</h4><ul>${old?old.questions.map(questionSummary).join(''):'<li>No published version</li>'}</ul><h4>Proposed version</h4><ul>${p.questions.map(questionSummary).join('')}</ul>`;}const fields=p.kind==='equipment'?['name','min_c','max_c','active','monitoring_frequency']:['title','min_c','max_c','requires_temperature','safety_critical','instructions','active','mandatory','deadline','recurrence'];return `<div class="table-wrap"><table><thead><tr><th>Setting</th><th>Current when drafted</th><th>Proposed</th></tr></thead><tbody>${fields.map(k=>`<tr><td>${e(k.replaceAll('_',' '))}</td><td>${e(p.baseline?.[k]??'—')}</td><td>${e(p.questions[k]??'—')}</td></tr>`).join('')}</tbody></table></div>`};
 const cards=proposals.map(p=>`<article class="record-entry"><h3>${e(p.kind)} · ${e(p.status.toUpperCase())}</h3><p>Proposed by ${e(p.proposer_name)} · ${e(ukTime(p.proposed_at))} · ${e(p.change_note)}</p>${p.submitted_at?`<p>Submitted ${e(ukTime(p.submitted_at))}</p>`:''}<details><summary>Compare current and proposed configuration</summary>${compare(p)}</details>${p.status==='draft'&&p.proposed_by===S.user.id?`<button class="btn" data-action="proposal-submit" data-id="${e(p.id)}">Submit for approval</button>`:''}${p.status==='pending'&&p.can_decide?`<button class="btn" data-action="proposal-decision" data-id="${e(p.id)}" data-decision="approved">Approve</button> <button class="btn" data-action="proposal-decision" data-id="${e(p.id)}" data-decision="rejected">Reject</button>`:''}${p.decision_note?`<p>Decision by ${e(p.approver_name)} · ${e(ukTime(p.decided_at))}: ${e(p.decision_note)}</p>`:''}</article>`).join('');
 const managers=users.filter(u=>u.role==='manager'&&u.active&&u.areas.includes(area));
 const authority=S.user.role==='admin'?`<section class="card"><h2>Manager approval authority</h2><p>Only an owner may grant authority. Managers can approve only assigned areas, never their own proposals.</p>${managers.map(u=>`<p>${e(u.display_name)} · ${grants.some(g=>g.user_id===u.id)?'Authorised':'Not authorised'} <button class="btn small" data-action="approval-grant" data-id="${e(u.id)}" data-enabled="${grants.some(g=>g.user_id===u.id)?'1':'0'}">${grants.some(g=>g.user_id===u.id)?'Revoke':'Grant'}</button></p>`).join('')||'<p>No managers assigned.</p>'}</section>`:'';
 return `${heading('Safety approvals','Area filter: use the operational area selector. Drafts need submission by their author. Superseded drafts must be recreated.')}${authority}<section class="card"><h2>Proposals and decisions</h2>${cards||'<p>No proposals.</p>'}</section>`;
}
async function staffView(){
  const users=await api('/users');const u=S.userEdit||{id:'',email:'',display_name:'',role:'staff',areas:[S.area],expires_at:''};
  const roles=S.user.role==='admin'?['staff','manager','eho','admin']:['staff'];
  const rows=users.map(x=>`<article class="record-entry"><strong>${e(x.display_name)}</strong> · ${e(x.role)} · ${x.active?'Active':'Inactive'}<br><small>${e(x.email)} · ${e(x.areas.map(label).join(', ')||'No areas')}</small><div class="toolbar"><button class="btn small" data-action="user-edit" data-id="${e(x.id)}">Edit</button>${x.id!==S.user.id?`<button class="btn small" data-action="user-toggle" data-id="${e(x.id)}" data-active="${x.active?'1':'0'}" data-role="${e(x.role)}">${x.active?'Deactivate':'Reactivate'}</button>`:''}${x.active?`<button class="btn small" data-action="user-reset" data-id="${e(x.id)}">Initiate reset</button>`:''}</div></article>`).join('');
  return `${heading('Staff management','Development accounts only. Access and changes are checked by the server.')}${S.resetSecret?`<div class="card warn"><strong>Single-use reset token</strong><p>Send through a secure channel. Development prototype only; automated delivery is not implemented.</p><code class="wide-text">${e(S.resetSecret)}</code><button class="btn small" data-action="dismiss-reset">Dismiss</button></div>`:''}<section class="card"><h2>${u.id?'Edit employee':'Add employee'}</h2><p>New accounts cannot sign in until a reset token is issued and a password is set.</p><form id="user-form">${ffield('display_name','Display name',u.display_name,'text','required maxlength="100"')}${ffield('email','Email',u.email,'email','required maxlength="254"')}<label class="field"><span>Role</span><select name="role">${roles.map(r=>opt(r,r,u.role)).join('')}</select></label><fieldset><legend>Authorised areas</legend>${S.user.areas.map(a=>boolbox('area',label(a),u.areas.includes(a)).replace('name="area"','name="area" value="'+e(a)+'"')).join('')}</fieldset>${!u.id&&S.user.role==='admin'?ffield('expires_at','Inspector expiry in UTC (e.g. 2027-06-01T12:00:00Z)',u.expires_at,'text'):''}<div class="toolbar"><button class="btn primary" type="submit">${u.id?'Save employee':'Add employee'}</button>${u.id?'<button class="btn" type="button" data-action="user-cancel">Cancel edit</button>':''}</div></form></section><section class="card"><h2>Accounts</h2>${rows||'<p>No accounts available.</p>'}</section>`;
}
async function equipmentView(area){
 const [items,all]=await Promise.all([api(`/areas/${encodeURIComponent(area)}/equipment`),api('/users')]);const users=activeUsers(all,area);const x=S.equipmentEdit||{name:'',category:'Fridge',details:'',min_c:null,max_c:null,monitoring_frequency:'',assigned_user_id:null,active:true};
 const rows=items.map(i=>`<article class="record-entry"><strong>${e(i.name)}</strong> · ${e(i.category)} · ${i.active?'Active':'Inactive'}<p>Limits: ${i.min_c??'—'} to ${i.max_c??'—'} °C · ${e(i.monitoring_frequency||'Frequency not set')}</p><div class="toolbar"><button class="btn small" data-action="equipment-edit" data-id="${e(i.id)}">Edit</button><button class="btn small" data-action="equipment-toggle" data-id="${e(i.id)}" data-active="${i.active?'1':'0'}">${i.active?'Deactivate':'Activate'}</button><button class="btn small" data-action="equipment-history" data-name="${e(i.name)}">View history</button></div></article>`).join('');
 return `${heading('Equipment','Changing or deactivating equipment does not erase readings.')}<section class="card"><h2>${x.id?'Edit equipment':'Add equipment'}</h2><form id="equipment-form">${ffield('name','Equipment name',x.name,'text','required maxlength="100"')}${ffield('category','Category (choose or add your own)',x.category,'text','required maxlength="80" list="categories"')}<datalist id="categories"><option>Fridge</option><option>Freezer</option><option>Display refrigeration</option><option>Hot holding</option><option>Cooking equipment</option><option>Temperature probe</option><option>Other</option></datalist>${ffield('details','Details',x.details,'text','maxlength="2000"')}<div class="grid2">${ffield('min_c','Minimum °C',x.min_c,'number','step="any"')}${ffield('max_c','Maximum °C',x.max_c,'number','step="any"')}</div>${ffield('monitoring_frequency','Monitoring frequency',x.monitoring_frequency,'text','maxlength="100"')}${ffield('change_reason','Reason for safety-limit or monitoring change', '', 'text','maxlength="2000"')}<label class="field"><span>Responsible person</span><select name="assigned_user_id">${assignedOptions(users,x.assigned_user_id)}</select></label><div class="toolbar"><button class="btn primary" type="submit">${x.id?'Save equipment':'Add equipment'}</button>${x.id?'<button class="btn" type="button" data-action="equipment-cancel">Cancel edit</button>':''}</div></form></section><section class="card"><h2>Area equipment</h2>${rows||'<p>No equipment configured.</p>'}</section>`;
}
const taskDefaults=()=>({title:'',category:'opening',recurrence:'daily',deadline:'10:00',instructions:'',priority:'normal',mandatory:true,sort_order:0,weekdays:[],anchor_date:'',interval_days:null,assigned_user_id:null,assigned_role:null,requires_temperature:false,requires_photo:false,requires_note:false,min_c:null,max_c:null,active:true});
async function tasksView(area){
 const [items,all]=await Promise.all([api(`/areas/${encodeURIComponent(area)}/tasks`),api('/users')]);const users=activeUsers(all,area),x=S.taskEdit||taskDefaults();
 const categories=['opening','afternoon','closing','cleaning','temperature','delivery','maintenance','other'];const recurrences=['daily','weekdays','weekly','monthly','four_weekly','quarterly','annually','custom'];
 const list=items.map(i=>`<article class="record-entry"><strong>${e(i.title)}</strong> · ${e(i.category)} · ${i.active?'Active':'Inactive'}<p>${e(i.recurrence)} · due ${e(i.deadline||'not set')} UK · order ${e(i.sort_order)}</p><div class="toolbar"><button class="btn small" data-action="task-edit" data-id="${e(i.id)}">Edit</button><button class="btn small" data-action="task-toggle" data-id="${e(i.id)}" data-active="${i.active?'1':'0'}">${i.active?'Deactivate':'Activate'}</button></div></article>`).join('');
 return `${heading('Tasks','Deadlines are stored as UK local wall time; completion snapshots preserve task details.')}<section class="card"><h2>${x.id?'Edit task':'Create task'}</h2><form id="task-form">${ffield('title','Task title',x.title,'text','required maxlength="200"')}<label class="field"><span>Category</span><select name="category">${categories.map(v=>opt(v,v,x.category)).join('')}</select></label><label class="field"><span>Frequency</span><select name="recurrence">${recurrences.map(v=>opt(v,v.replaceAll('_',' '),x.recurrence)).join('')}</select></label><fieldset><legend>Weekdays for selected weekdays or weekly</legend>${weekdays.map((v,i)=>boolbox('weekday',v,x.weekdays.includes(i)).replace('name="weekday"',`name="weekday" value="${i}"`)).join('')}</fieldset>${ffield('anchor_date','Start date / recurrence anchor',x.anchor_date,'date')}${ffield('interval_days','Custom interval in days',x.interval_days,'number','min="1" max="3660"')}${ffield('deadline','Deadline (UK local time, optional)',x.deadline,'time')}${ffield('instructions','Instructions',x.instructions,'text','maxlength="2000"')}<label class="field"><span>Priority</span><select name="priority">${['low','normal','high'].map(v=>opt(v,v,x.priority)).join('')}</select></label>${ffield('sort_order','Order (lower numbers first)',x.sort_order,'number','step="1"')}<label class="field"><span>Assigned person (or role below)</span><select name="assigned_user_id">${assignedOptions(users,x.assigned_user_id)}</select></label><label class="field"><span>Assigned role</span><select name="assigned_role">${[['','Anyone'],['staff','Staff'],['manager','Manager'],['admin','Owner']].map(([v,t])=>opt(v,t,x.assigned_role)).join('')}</select></label>${boolbox('mandatory','Mandatory',x.mandatory)}${boolbox('requires_temperature','Require temperature',x.requires_temperature)}${boolbox('safety_critical','Safety-critical task',x.safety_critical)}${boolbox('requires_photo','Require photograph',x.requires_photo)}${boolbox('requires_note','Require explanatory note',x.requires_note)}<div class="grid2">${ffield('min_c','Minimum °C',x.min_c,'number','step="any"')}${ffield('max_c','Maximum °C',x.max_c,'number','step="any"')}</div>${ffield('change_reason','Reason for safety-critical task change','','text','maxlength="2000"')}<div class="toolbar"><button type="submit" class="btn primary">${x.id?'Save task':'Create task'}</button>${x.id?'<button type="button" class="btn" data-action="task-cancel">Cancel edit</button>':''}</div></form></section><section class="card"><h2>Area tasks</h2>${list||'<p>No tasks configured.</p>'}</section>`;
}
async function scheduleView(area){
 const x=await api(`/areas/${encodeURIComponent(area)}/schedule`);
 const periodLines=x.closure_periods?.filter(p=>p.active).map(p=>`${p.start_day}|${p.end_day}|${p.reason}`).join('\n')||'';
 return `${heading('Schedules','Set regular closed days and inclusive closure periods for this area.')}<form id="schedule-form" class="card"><fieldset><legend>Regular closed days</legend>${weekdays.map((v,i)=>boolbox('closed',v,x.closed_weekdays.includes(i)).replace('name="closed"',`name="closed" value="${i}"`)).join('')}</fieldset><label class="field"><span>Planned closure / holiday dates, one YYYY-MM-DD per line</span><textarea name="holidays" rows="5">${e(x.holidays.join('\n'))}</textarea></label><label class="field"><span>Inclusive closure periods, one per line: YYYY-MM-DD|YYYY-MM-DD|Reason</span><textarea name="closure_periods" rows="5" placeholder="2027-01-10|2027-01-12|Planned refurbishment">${e(periodLines)}</textarea></label><p class="muted">Closure changes are audited. A closure applies only to ${e(label(area))}. Equipment procedures may still require monitoring.</p><button type="submit" class="btn primary">Save schedule</button></form>`;
}
async function taskCompletionView(area){
 const tasks=await api(`/areas/${encodeURIComponent(area)}/tasks/today`),t=tasks.find(x=>x.id===S.completeTaskId);
 if(!t||t.status==='COMPLETE'||t.status==='CLOSED')throw new Error('Task is not available to complete.');
 return `${heading('Complete task',t.title)}<form class="card" id="task-complete-form" data-min="${t.min_c??''}" data-max="${t.max_c??''}"><p>${e(t.instructions||'No additional instructions.')} · deadline ${e(t.deadline||'not set')} UK</p><label class="field"><span>Result</span><select name="passed" required><option value="">Choose result</option><option value="yes">Satisfactory</option><option value="no">Problem</option></select></label>${t.requires_temperature?ffield('temperature_c','Temperature °C','','number','step="any" required'):''}${t.requires_note?'<label class="field"><span>Explanatory note</span><textarea name="note" required maxlength="2000"></textarea></label>':''}${t.requires_photo?'<label class="field"><span>Photograph</span><input name="photo" type="file" accept="image/png,image/jpeg,image/gif,image/webp" required></label>':''}<label class="field"><span>Immediate corrective action (required for a problem)</span><textarea name="action" maxlength="2000"></textarea></label>${area==='deli'?exceptionFields():''}<button class="btn primary" type="submit">Save task completion</button></form>`;
}

async function notificationsView(area){
 const [rules,outbox,users]=await Promise.all([api(`/areas/${encodeURIComponent(area)}/notification-rules`),api(`/areas/${encodeURIComponent(area)}/notification-outbox`),api('/users')]);
 S.notificationRules=rules;const allowed=users.filter(u=>u.active&&['manager','admin'].includes(u.role)&&(u.role==='admin'||u.areas.includes(area)));
 const events=outbox.map(x=>`<article class="record-entry"><strong>${e(x.kind)}</strong> · ${e(x.recipient_email)} · ${e(x.delivery_state)}<p>Trigger ${e(ukTime(x.trigger_at))}; captured ${e(ukTime(x.created_at))}</p><ul>${(x.payload.tasks||[]).map(t=>`<li>${e(t.title)} · ${e(t.responsible)} · ${e(t.deadline||'No deadline')} · ${e(t.status)} · <a href="${e(t.link)}">Open task</a></li>`).join('')}</ul></article>`).join('');
 return `${heading('Notifications','Development outbox only. No real email or push delivery is configured.')}<section class="card"><form id="notification-form">${boolbox('enabled','Enable area alerts',rules.enabled)}${ffield('morning_time','Morning check time (UK)',rules.morning_time,'time','required')}${ffield('afternoon_time','Afternoon check time (UK)',rules.afternoon_time,'time','required')}<p>All active managers assigned to this area are recipients. ${S.user.role==='admin'?'Optional additional authorised recipients:':'Only the owner can change additional recipients.'}</p>${S.user.role==='admin'?allowed.map(u=>boolbox('recipient',`${u.display_name} · ${u.role}`,rules.extra_recipients.includes(u.id)).replace('name="recipient"',`name="recipient" value="${e(u.id)}"`)).join(''):''}<button class="btn primary" type="submit">Save notification rules</button></form>${S.user.role==='admin'?'<p><button class="btn" data-action="run-jobs">Run scheduler at current time</button></p>':''}</section><section class="card"><h2>Captured area alerts</h2>${events||'<p>No alerts captured.</p>'}</section>`;
}
async function dailyReportsView(area){
 const path=S.user.role==='admin'?'/daily-reports':`/daily-reports?area=${encodeURIComponent(area)}`;const reports=await api(path);
 if(!reports.length)return `${heading('Daily reports','Immutable snapshots, generated at the configured time.')}<section class="card"><p>No daily report has been generated.</p>${S.user.role==='admin'?'<button class="btn" data-action="run-jobs">Run scheduler at current time</button>':''}</section>`;
 let report=reports.find(r=>r.report_day===S.dailyDay)||reports[0];S.dailyDay=report.report_day;
 const selectedArea=S.user.role==='admin'?(S.dailyArea||'all'):area;
 const areas=selectedArea==='all'?report.areas:report.areas.filter(x=>x.area===selectedArea);
 const cards=areas.map(a=>`<section class="card"><h2>${e(label(a.area))}</h2><p>Opening: <strong>${e(a.categories.opening)}</strong> · Afternoon: <strong>${e(a.categories.afternoon)}</strong> · Closing: <strong>${e(a.categories.closing)}</strong></p><h3>Tasks</h3>${a.tasks.length?'<ul>'+a.tasks.map(t=>`<li>${e(t.title)} · ${e(t.status)} · ${e(t.deadline||'No deadline')}${t.late?' · late':''}</li>`).join('')+'</ul>':'<p>No scheduled tasks.</p>'}<h3>Temperature exceptions</h3>${a.temperature_exceptions.length?'<ul>'+a.temperature_exceptions.map(x=>`<li>${e(x.description.equipment_name_at_reading||'Equipment')} · ${e(x.description.temperature_c)} °C · limits ${e(x.description.limits_at_reading?.min_c??'—')} to ${e(x.description.limits_at_reading?.max_c??'—')} °C · ${e(x.corrective_action)}</li>`).join('')+'</ul>':'<p>No recorded exceptions.</p>'}<h3>Corrective actions</h3>${a.corrective_actions.length?'<ul>'+a.corrective_actions.map(x=>`<li>${e(x.activity)} · ${e(x.action)}</li>`).join('')+'</ul>':'<p>No recorded corrective actions.</p>'}<h3>Manager escalations</h3>${a.escalations.length?'<ul>'+a.escalations.map(x=>`<li>${e(x.kind)} · ${e(x.recipient)} · ${e(x.state)}</li>`).join('')+'</ul>':'<p>No captured escalations.</p>'}<h3>Incidents not closed</h3>${a.unresolved_incidents===null?'<p>Not tracked at generation.</p>':(a.unresolved_incidents||[]).length?'<ul>'+a.unresolved_incidents.map(x=>`<li>${e(x.category)} · ${e(x.status)} · ${e(x.description)}</li>`).join('')+'</ul>':'<p>None recorded.</p>'}</section>`).join('');
 return `${heading('Daily report',`Snapshot generated ${ukTime(report.generated_at)} · ${report.source_period}`)}<form id="daily-filter-form" class="card no-print"><label class="field"><span>Report date</span><select name="day">${reports.map(r=>opt(r.report_day,r.report_day,report.report_day)).join('')}</select></label>${S.user.role==='admin'?`<label class="field"><span>Report area</span><select name="area">${opt('all','All areas',selectedArea)}${report.areas.map(a=>opt(a.area,label(a.area),selectedArea)).join('')}</select></label>`:''}<div class="toolbar"><button class="btn" type="submit">Apply filters</button><button class="btn" type="button" data-action="print">Print / save as PDF</button></div></form><div class="card report-heading"><img src="/central-assets/eldwick-logo.webp" alt=""><div><h2>Eldwick Creamery · Food Safety Hub</h2><p>Daily management report · ${e(report.report_day)}</p></div></div><p>Fictional development data only. Historical snapshots are fixed at generation.</p><section class="card"><h2>Overall task summary</h2>${['COMPLETE','INCOMPLETE','OVERDUE','CLOSED','TIME_UNAVAILABLE'].map(status=>`${e(status)}: ${areas.flatMap(a=>a.tasks).filter(t=>t.status===status).length}`).join(' · ')} · LATE: ${areas.flatMap(a=>a.tasks).filter(t=>t.late).length}</section>${cards}<section class="card"><h2>Limitations</h2><ul>${report.limitations.map(x=>`<li>${e(x)}</li>`).join('')}</ul></section>`;
}
function completedWeekMonday(weeksAgo){
  const date=new Date(`${ukToday()}T12:00:00Z`),weekday=(date.getUTCDay()+6)%7;
  date.setUTCDate(date.getUTCDate()-weekday-weeksAgo*7);
  return date.toISOString().slice(0,10);
}
function reviewStatusLabel(status){
  return status==='reviewed_with_outstanding'?'Reviewed; outstanding work remains':'Reviewed';
}
function reviewActionsForm(actions,findings){
  return `<section class="card"><h2>Management actions</h2><p>Outstanding actions are tracked separately from food-safety exceptions. Mark an existing action complete only after verifying it is complete.</p>${actions.length?`<ul>${actions.map(action=>`<li>${e(label(action.area_id)||'All areas')}: ${e(action.description)} · opened by ${e(action.actor_name)} · ${e(ukTime(action.created_at))}<label class="checkline"><input type="checkbox" name="completed_action_ids" value="${e(action.action_id)}"> Mark complete</label></li>`).join('')}</ul>`:'<p>No open management actions.</p>'}<label class="field"><span>New outstanding management actions (one per line)${findings.length?' *':''}</span><textarea name="outstanding_actions" maxlength="8000" ${findings.length?'required':''}></textarea></label>${findings.length?'<label class="checkline"><input type="checkbox" name="acknowledge_outstanding" required> I reviewed the incomplete or unresolved findings and recorded follow-up action(s).</label>':'<label class="checkline"><input type="checkbox" name="acknowledge_outstanding"> I reviewed the findings and outstanding work.</label>'}</section>`;
}
function areaReviewSummary(area){
  const statuses=Object.entries(area.completion_summary).map(([category,counts])=>`<li><strong>${e(category)}</strong>: ${Object.entries(counts).map(([status,count])=>`${e(status)} ${e(count)}`).join(' · ')}</li>`).join('');
  const incomplete=area.incomplete_checks.map(x=>`<li>${e(x.date)} · ${e(x.category)} · ${e(x.status)}${x.title?` · ${e(x.title)}`:''}</li>`).join('');
  const exceptions=area.exceptions.map(x=>`<li>${e(x.activity)} · ${e(x.problem)} · ${e(x.display_name)} · ${e(ukTime(x.submitted_at))}<br>Action: ${e(x.corrective_action||'None recorded')} · follow-up ${e(x.follow_up_status)}</li>`).join('');
  const temps=area.temperature_readings?.length?area.temperature_readings.map(x=>`<li>${e(x.equipment||'Equipment')} · ${e(x.temperature_c??'—')} °C · ${x.passed?'Satisfactory':'Problem recorded'} · ${e(ukTime(x.submitted_at))} · ${e(x.display_name)}${x.limits_at_reading?` · limits ${e(x.limits_at_reading.min_c??'—')} to ${e(x.limits_at_reading.max_c??'—')} °C`:''}${x.corrective_action?` · Action: ${e(x.corrective_action)}`:''}</li>`).join(''):'';
  const equipment=area.equipment_readings?.length?area.equipment_readings.map(x=>`<li>${e(x.equipment)} · monitored ${e(x.monitoring_frequency||'not configured')} · limits ${e(x.current_limits.min_c??'—')} to ${e(x.current_limits.max_c??'—')} °C</li>`).join(''):'';
  const incidents=area.unresolved_incidents.map(x=>`<li>${e(x.category)} · ${e(x.status)} · ${e(x.description)} · reported ${e(ukTime(x.reported_at))}</li>`).join('');
  const changes=area.procedure_changes.map(x=>`<li>${e(x.source)} · ${e(x.entity)} · ${e(JSON.stringify(x.change))} · ${e(ukTime(x.created_at))}</li>`).join('');
  return `<section class="card"><h2>${e(area.area_name)}</h2><h3>Completion by category</h3><ul>${statuses}</ul><h3>Outstanding checks</h3>${incomplete?`<ul>${incomplete}</ul>`:'<p>None identified.</p>'}<h3>Exceptions and corrective actions</h3>${exceptions?`<ul>${exceptions}</ul>`:'<p>No failed records in this period.</p>'}<h3>All equipment readings</h3>${temps?`<ul>${temps}</ul>`:'<p>No temperature readings recorded.</p>'}<h3>Configured equipment</h3>${equipment?`<ul>${equipment}</ul>`:'<p>No equipment is configured.</p>'}<h3>Outstanding incidents</h3>${incidents?`<ul>${incidents}</ul>`:'<p>None currently unresolved.</p>'}<h3>Procedure changes</h3>${changes?`<ul>${changes}</ul>`:'<p>No recorded procedure changes in this period.</p>'}</section>`;
}
function reviewHistory(history){
  return `<section class="card"><h2>Immutable review history</h2>${history.length?history.map(review=>`<article class="record-entry"><strong>${e(reviewStatusLabel(review.status))}</strong> · ${e(review.reviewer_name)} · ${e(ukTime(review.submitted_at))}<p>${e(review.comments)}</p>${review.summary?.outstanding_management_actions?.length?`<p>${review.summary.outstanding_management_actions.length} open management action(s) in this snapshot.</p>`:''}</article>`).join(''):'<p>No review has been recorded for this period.</p>'}</section>`;
}
async function weeklyReviewView(area){
  if(!S.weeklyPeriodStart)S.weeklyPeriodStart=completedWeekMonday(1);
  const url=`/areas/${encodeURIComponent(area)}/weekly-reviews?week_start=${encodeURIComponent(S.weeklyPeriodStart)}`;
  const result=await api(url),summary=result.summary,actions=summary.outstanding_management_actions||[];
  return `${heading('Weekly area review',`${label(area)} · completed UK week ${summary.period_start} to ${summary.period_end}`)}
    <form id="weekly-period-form" class="card no-print">${ffield('week_start','Week starting Monday',S.weeklyPeriodStart,'date','required')}<div class="toolbar"><button class="btn" type="submit">Load week</button>${S.user.demo_read_only?'':`<button class="btn primary" type="button" data-action="generate-pdf" data-document-type="weekly_manager_review" data-period-start="${e(S.weeklyPeriodStart)}" data-period-end="${e(summary.period_end)}">Archive weekly PDF</button>`}</div></form>
    ${areaReviewSummary(summary)}
    <section class="card"><h2>Review findings</h2>${summary.findings.length?`<ul>${summary.findings.map(x=>`<li>${e(x.kind.replaceAll('_',' '))} · ${e(JSON.stringify(x))}</li>`).join('')}</ul>`:'<p>No incomplete checks, unresolved exceptions, or open incidents identified by the snapshot.</p>'}</section>
    ${S.user.demo_read_only?'':`<form id="weekly-review-form" class="no-print"><section class="card"><h2>Manager review and sign-off</h2><p>Signing records that you reviewed this completed week; it does not mark missing or unresolved work satisfactory.</p><label class="field"><span>Reviewer comments *</span><textarea name="comments" required maxlength="4000"></textarea></label></section>
      ${reviewActionsForm(actions,summary.findings)}
      <button class="btn primary" type="submit">Save immutable weekly review</button></form>`}
    ${reviewHistory(result.history)}`;
}
async function fourWeeklyReviewView(){
  if(!S.fourWeeklyPeriodStart)S.fourWeeklyPeriodStart=completedWeekMonday(4);
  const result=await api(`/four-weekly-reviews?period_start=${encodeURIComponent(S.fourWeeklyPeriodStart)}`);
  const summary=result.summary,actions=summary.outstanding_management_actions||[];
  const areas=summary.areas.map(areaReviewSummary).join('');
  const overdue=summary.overdue_weekly_reviews.map(item=>`<li>${e(item.area_name)} · ${e(item.week_start)}–${e(item.week_end)} · ${e(item.status)}${item.reviewer_name?` · ${e(item.reviewer_name)} · ${e(ukTime(item.submitted_at))}`:''}</li>`).join('');
  return `<div class="area-heading"><div><p class="eyebrow">ALL FOUR OPERATIONAL AREAS</p><h1>Four-weekly accountable-officer review</h1><p>${e(result.officer_name)} · completed UK weeks ${e(summary.period_start)} to ${e(summary.period_end)}</p></div></div>
    <form id="four-weekly-period-form" class="card no-print">${ffield('period_start','First Monday of the four-week period',S.fourWeeklyPeriodStart,'date','required')}<div class="toolbar"><button class="btn" type="submit">Load period</button>${S.user.demo_read_only?'':`<button class="btn primary" type="button" data-action="generate-pdf" data-document-type="four_weekly_owner_review" data-period-start="${e(S.fourWeeklyPeriodStart)}" data-period-end="${e(summary.period_end)}">Archive four-weekly PDF</button>`}</div></form>
    <section class="card"><h2>Consolidated completion summary by area</h2>${summary.completion_by_area.map(area=>`<article class="record-entry"><strong>${e(area.area_name)}</strong><ul>${Object.entries(area.completion_summary).map(([category,counts])=>`<li>${e(category)}: ${Object.entries(counts).map(([status,count])=>`${e(status)} ${e(count)}`).join(' · ')}</li>`).join('')}</ul></article>`).join('')}</section>
    ${areas}
    <section class="card"><h2>Overdue weekly reviews</h2>${overdue?`<ul>${overdue}</ul>`:'<p>All weekly reviews in this period are recorded.</p>'}</section>
    <section class="card"><h2>Consolidated findings</h2>${summary.findings.length?`<ul>${summary.findings.map(x=>`<li>${e(x.kind.replaceAll('_',' '))} · ${e(JSON.stringify(x))}</li>`).join('')}</ul>`:'<p>No incomplete or unresolved work was identified by the snapshot.</p>'}</section>
    ${S.user.demo_read_only?'':`<form id="four-weekly-review-form" class="no-print"><section class="card"><h2>Overall review and sign-off</h2><p>Only explicitly authorized Daniel or Laura accounts can submit. This records that the review was completed; it never converts outstanding work into a satisfactory result.</p><label class="field"><span>Reviewer comments *</span><textarea name="comments" required maxlength="4000"></textarea></label></section>
      ${reviewActionsForm(actions,summary.findings)}
      <button class="btn primary" type="submit">Save immutable four-week review</button></form>`}
    ${reviewHistory(result.history)}`;
}
async function overallOfficersView(){
  const [users,officers]=await Promise.all([api('/users'),api('/overall-review/officers')]);
  const eligible=users.filter(user=>user.active&&user.role!=='eho');
  return `${heading('Overall review officers','Only the account explicitly assigned to Daniel or Laura can submit the four-weekly review. This grant does not change area access or daily-check permissions.')}
    <section class="card"><h2>Authorize an existing account</h2><form id="overall-officers-form"><label class="field"><span>Officer</span><select name="officer_name" required>${opt('','Choose officer','')}${['Daniel','Laura'].map(name=>opt(name,name,'')).join('')}</select></label><label class="field"><span>Existing account</span><select name="user_id" required>${opt('','Choose account','')}${eligible.map(user=>opt(user.id,`${user.display_name} · ${user.email} · ${user.role}`,'' )).join('')}</select></label><p>Do not use a shared account. Only select the named officer’s individually attributable account.</p><button class="btn primary" type="submit">Authorize account</button></form></section>
    <section class="card"><h2>Current authorizations</h2>${officers.length?officers.map(officer=>`<article class="record-entry"><strong>${e(officer.officer_name)}</strong> · ${e(officer.display_name)} · ${e(officer.email)}<p>Authorized ${e(ukTime(officer.authorized_at))}</p><button class="btn small" data-action="overall-officer-revoke" data-name="${e(officer.officer_name)}">Revoke authorization</button></article>`).join(''):'<p>No Daniel or Laura account is currently authorized.</p>'}</section>`;
}
async function licensingView(){
  const params=new URLSearchParams();
  const {from:start,to:end,q:search,type:kind}=S.licensingFilters;
  if(start)params.set('from',start);
  if(end)params.set('to',end);
  if(search)params.set('q',search);
  if(kind)params.set('type',kind);
  const [config,items,archives]=await Promise.all([
    api('/areas/bistro-foh/licensing/configuration'),
    api(`/areas/bistro-foh/licensing/records${params.size?'?'+params:''}`),
    api('/archives'),
  ]);
  const accepted=config.accepted_id_methods.map(value=>opt(value,value,'')).join('');
  const ageItems=items.filter(item=>item.record_type==='age_verification');
  const incidentItems=items.filter(item=>item.record_type==='licensing_incident');
  const outstanding=items.filter(item=>item.record_type==='licensing_incident'&&item.payload.follow_up_status==='outstanding');
  const eventHistory=item=>item.events.length?`<details><summary>Correction and follow-up history (${item.events.length})</summary><ul>${item.events.map(event=>`<li>${e(event.event_type.replaceAll('_',' '))} · ${e(event.status||'')} · ${e(event.note)} · ${e(event.actor_name)} · ${e(ukTime(event.created_at))}</li>`).join('')}</ul></details>`:'<p class="muted">No corrections or follow-up events.</p>';
  const managerEvent=item=>isManager()?`<details><summary>Add correction note or follow-up</summary><form class="licensing-event-form" data-id="${e(item.id)}"><label class="field"><span>Event</span><select name="event_type"><option value="follow_up">Follow-up</option><option value="correction">Correction note</option></select></label><label class="field"><span>Status</span><select name="status"><option value="">Not applicable</option><option value="outstanding">Outstanding</option><option value="completed">Completed</option></select></label><label class="field"><span>Note</span><textarea name="note" maxlength="2000" required></textarea></label><button class="btn primary" type="submit">Append history</button></form></details>`:'';
  const ageHtml=ageItems.map(item=>`<article class="record-entry licensing-entry"><h3>${e(item.payload.sale_outcome==='refused'?'Sale refused':'Sale completed')} · Challenge 25 ${e(item.payload.challenge_outcome.replaceAll('_',' '))}</h3><p>${e(ukTime(item.occurred_at))} · ${e(item.employee_name)}</p><p>ID checked: ${item.payload.id_checked?'Yes':'No'} · Method: ${e(item.payload.verification_method||'Not recorded')}</p>${item.payload.refusal_reason?`<p>Reason: ${e(item.payload.refusal_reason)}</p>`:''}${item.payload.notes?`<p>${e(item.payload.notes)}</p>`:''}${eventHistory(item)}${managerEvent(item)}</article>`).join('');
  const incidentHtml=incidentItems.map(item=>`<article class="record-entry licensing-entry"><h3>${e(item.payload.category)} · ${e(item.payload.follow_up_status==='outstanding'?'Action outstanding':'Follow-up complete')}</h3><p>${e(ukTime(item.occurred_at))} · ${e(item.employee_name)} · Management notified: ${item.payload.management_notified?'Yes':'No'}</p><p>${e(item.payload.description)}</p><p>Action taken: ${e(item.payload.action_taken)}</p><p>Follow-up: ${e(item.payload.follow_up)}</p>${item.payload.notes?`<p>Notes: ${e(item.payload.notes)}</p>`:''}${eventHistory(item)}${managerEvent(item)}</article>`).join('');
  const archiveItems=archives.filter(item=>item.area_id==='bistro-foh'&&item.document_type.startsWith('licensing_'));
  return `${heading('Licensing & Incidents','Bistro Front of House only. Record no customer names, photographs or unnecessary personal details.')}
    <section class="card"><h2>Policy configuration</h2><p>Enter the actual premises licence and approved policy. No conditions are prefilled. Reference: <a href="${e(config.statutory_guidance)}" target="_blank" rel="noreferrer">Home Office section 182 statutory guidance</a>.</p><p class="muted">Digital identity methods require an explicit approved policy and suitable provider verification; a phone screen alone is not sufficient.</p>${isManager()?`<details><summary>Configure licensing policy · version ${e(config.version)}</summary><form id="licensing-config-form"><label class="field"><span>Actual premises licence conditions</span><textarea name="premises_licence_conditions" maxlength="5000">${e(config.premises_licence_conditions)}</textarea></label><label class="field"><span>Challenge 25 policy</span><textarea name="challenge25_policy" maxlength="5000">${e(config.challenge25_policy)}</textarea></label><label class="field"><span>Accepted identification methods (one per line)</span><textarea name="accepted_id_methods" maxlength="1500">${e(config.accepted_id_methods.join('\n'))}</textarea></label><label class="field"><span>Incident categories (one per line)</span><textarea name="incident_categories" maxlength="2000" required>${e(config.incident_categories.join('\n'))}</textarea></label><label class="field"><span>Escalation rules</span><textarea name="escalation_rules" maxlength="5000">${e(config.escalation_rules)}</textarea></label><label class="field"><span>Training requirements</span><textarea name="training_requirements" maxlength="5000">${e(config.training_requirements)}</textarea></label><div class="grid2"><label class="field"><span>Training review days (0 = not configured)</span><input name="training_review_days" type="number" min="0" max="3650" value="${e(config.training_review_days)}" required></label><label class="field"><span>Retention days (0 = not configured)</span><input name="retention_days" type="number" min="0" max="36500" value="${e(config.retention_days)}" required></label></div><label class="field"><span>Approved digital ID policy/provider requirements, if applicable</span><textarea name="digital_id_policy" maxlength="5000">${e(config.digital_id_policy)}</textarea></label><button class="btn primary" type="submit">Save configuration version</button></form></details>`:`<p>Policy version ${e(config.version)} · ${config.configured?'configured':'awaiting authorised configuration'}</p><p>${e(config.premises_licence_conditions||'Actual licence conditions have not been entered.')}</p>`}</section>
    ${canWrite()?`<section class="card"><h2>Challenge 25 and refusal register</h2><form id="licensing-age-form"><div class="grid2"><label class="field"><span>Challenge 25 check</span><select name="challenge_outcome" required><option value="">Choose outcome</option><option value="passed">Passed</option><option value="failed">Failed</option><option value="unable_to_verify">Unable to verify</option></select></label><label class="field"><span>Identification checked</span><select name="id_checked" required><option value="">Choose</option><option value="yes">Yes</option><option value="no">No</option></select></label><label class="field"><span>Verification method</span><select name="verification_method"><option value="">Not recorded</option>${accepted}</select></label><label class="field"><span>Sale outcome</span><select name="sale_outcome" required><option value="">Choose outcome</option><option value="completed">Sale completed</option><option value="refused">Sale refused</option></select></label></div><label class="field"><span>Reason for refusal (required if refused)</span><input name="refusal_reason" maxlength="1000"></label><label class="field"><span>Optional notes</span><textarea name="notes" maxlength="2000"></textarea></label><button class="btn primary" type="submit">Save age-check record</button></form></section>
    <section class="card"><h2>Alcohol-related incident</h2><p>Choose a category to open the report fields.</p><div class="licensing-categories">${config.incident_categories.map(category=>`<button class="btn" type="button" data-licensing-category="${e(category)}">${e(category)}</button>`).join('')}</div><form id="licensing-incident-form"><label class="field"><span>Incident category</span><select name="category" required><option value="">Choose category</option>${config.incident_categories.map(category=>opt(category,category,'')).join('')}</select></label><div id="licensing-incident-fields" hidden><label class="field"><span>Description</span><textarea name="description" maxlength="3000" required></textarea></label><label class="field"><span>Action taken</span><textarea name="action_taken" maxlength="2000" required></textarea></label><label class="checkline"><input name="management_notified" type="checkbox">Management notified</label><label class="field"><span>Follow-up</span><textarea name="follow_up" maxlength="2000" required></textarea></label><label class="field"><span>Follow-up status</span><select name="follow_up_status"><option value="outstanding">Outstanding</option><option value="completed">Completed</option></select></label><label class="field"><span>Optional notes</span><textarea name="notes" maxlength="2000"></textarea></label><button class="btn primary" type="submit">Save incident report</button></div></form></section>`:''}
    <section class="card"><h2>Licensing registers</h2><form id="licensing-filter-form" class="filters"><label>From<input name="from" id="licensing-from" type="date" value="${e(start)}"></label><label>To<input name="to" id="licensing-to" type="date" value="${e(end)}"></label><label>Register<select name="type" id="licensing-type"><option value="">All</option><option value="age_verification" ${kind==='age_verification'?'selected':''}>Age checks and refusals</option><option value="licensing_incident" ${kind==='licensing_incident'?'selected':''}>Licensing incidents</option></select></label><label>Search<input name="q" id="licensing-search" type="search" value="${e(search)}"></label><button class="btn" type="submit">Search</button></form><h3>Age verification and refusals</h3>${ageHtml||'<p class="muted">No matching age-check records.</p>'}<h3>Alcohol-related incidents</h3>${incidentHtml||'<p class="muted">No matching licensing incidents.</p>'}<h3>Outstanding management actions</h3>${outstanding.map(item=>`<p>${e(item.payload.category)} · ${e(item.employee_name)} · ${e(item.payload.follow_up)}</p>`).join('')||'<p class="muted">No outstanding actions.</p>'}</section>
    <section class="card"><h2>Inspection Folder · licensing PDFs</h2><form class="licensing-pdf-form"><label class="field"><span>From</span><input name="from" type="date" required value="${e(start||ukToday())}"></label><label class="field"><span>To</span><input name="to" type="date" required value="${e(end||ukToday())}"></label><label class="field"><span>PDF register</span><select name="document_type"><option value="licensing_age_register">Age checks and refusals</option><option value="licensing_incident_register">Alcohol-related incidents</option></select></label><button class="btn primary" type="submit">Archive PDF</button></form>${archiveItems.map(item=>`<article class="record-entry"><strong>${e(item.title)}</strong> · v${e(item.version)} · ${e(ukTime(item.generated_at))}<p>SHA-256 ${e(item.sha256)}</p><button class="btn small" data-action="archive-download" data-id="${e(item.id)}">Open archived PDF</button></article>`).join('')||'<p class="muted">No licensing PDFs archived yet.</p>'}</section>`;
}
async function incidentView(area){
 const [incidents,equipment]=await Promise.all([api(`/areas/${encodeURIComponent(area)}/incidents`),api(`/areas/${encodeURIComponent(area)}/equipment`)]);
 const items=incidents.map(i=>`<article class="record-entry"><h3>${e(i.category)} · ${e(i.status)}</h3><p>${e(i.description)}</p><p>Reported by ${e(i.reporter_name)} · ${e(ukTime(i.reported_at))} UK</p><p>Affected: ${e(i.affected||'Not specified')} · Action: ${e(i.corrective_action||'None recorded')}</p><details><summary>Follow-up history</summary><ul>${i.history.map(x=>`<li>${e(x.status)} · ${e(x.note)} · ${e(x.actor_name)} · ${e(ukTime(x.created_at))}</li>`).join('')}</ul></details>${isManager()&&i.status!=='CLOSED'?`<form class="incident-followup" data-id="${e(i.id)}"><label class="field"><span>Status</span><select name="status">${['OPEN','UNDER INVESTIGATION','AWAITING ACTION','RESOLVED','CLOSED'].map(x=>opt(x,x,i.status)).join('')}</select></label><label class="field"><span>Follow-up / reason (required)</span><textarea name="note" maxlength="2000" required></textarea></label><button class="btn primary" type="submit">Save follow-up</button></form>`:''}</article>`).join('');
 return `${heading('Incident register','Incidents remain visible until a manager resolves and closes them.')}${canWrite()?`<section class="card"><h2>Report an incident</h2><form id="incident-form">${ffield('category','Category','','text','required maxlength="100"')}<label class="field"><span>Description</span><textarea name="description" required maxlength="3000"></textarea></label>${ffield('affected','Affected food or equipment','','text','maxlength="1000"')}<label class="field"><span>Equipment (optional)</span><select name="equipment_id">${opt('','Not applicable','')}${equipment.map(x=>opt(x.id,x.name,'')).join('')}</select></label><label class="field"><span>Immediate corrective action</span><textarea name="action" maxlength="2000"></textarea></label><button class="btn primary" type="submit">Report incident</button></form></section>`:''}<section class="card"><h2>History</h2>${items||'<p>No incidents recorded.</p>'}</section>`;
}
async function auditView(area){
 const events=await api(S.user.role==='admin'?'/audit':`/areas/${encodeURIComponent(area)}/audit`);
 return `${heading('Audit history','Latest 500 events. This is not a tamper-proof external audit log.')}<section class="card">${events.map(x=>`<article class="record-entry"><strong>${e(x.event)}</strong> · ${e(ukTime(x.created_at))} UK<p>Area: ${e(label(x.area_id)||'System')} · Actor: ${e(x.actor_id||'—')} · Entity: ${e(x.entity_id||'—')}</p><small>${e(x.detail)}</small></article>`).join('')||'<p>No audit events.</p>'}</section>`;
}
async function settingsView(){
 const x=await api('/daily-report-settings');return `${heading('Settings','Development scheduler must be run by a private supervisor; it is not installed or deployed.')}<form id="settings-form" class="card">${ffield('report_time','Daily report time (UK)',x.report_time,'time','required')}<button class="btn primary" type="submit">Save settings</button></form>`;
}

async function selectArea(area){
  if(!S.user?.areas.includes(area))throw new Error('Area not authorised.');
  S.area=area;S.editor=null;S.userEdit=null;S.equipmentEdit=null;S.taskEdit=null;S.screen='today';await render();
}
async function action(button){
  const what=button.dataset.action;
  if(what==='template-revise'){
    const template=JSON.parse(button.dataset.template);
    const form=$('#creamery-template-form');
    form.elements.template_key.value=template.template_key;
    form.elements.base_version.value=template.version;
    form.elements.cheese_name.value=template.cheese_type.name;
    form.elements.cheese_description.value=template.cheese_type.description;
    form.elements.milk_type.value=template.cheese_type.milk_type;
    form.elements.texture.value=template.cheese_type.texture;
    form.elements.flavor_profile.value=template.cheese_type.flavor_profile;
    form.elements.aging_time_min.value=template.cheese_type.aging_time_min??'';
    form.elements.aging_time_max.value=template.cheese_type.aging_time_max??'';
    form.elements.recipe_name.value=template.name;
    form.elements.recipe_description.value=template.description;
    form.elements.yield_amount.value=template.yield_amount??'';
    form.elements.yield_unit.value=template.yield_unit;
    form.elements.difficulty_level.value=template.difficulty_level??'';
    form.elements.total_time_minutes.value=template.total_time_minutes??'';
    form.elements.recipe_notes.value=template.notes;
    form.elements.ingredients.value=JSON.stringify(template.ingredients.map(item=>({name:item.name,category:item.category,unit:item.unit,quantity:item.quantity,preparation_notes:item.preparation_notes,optional:Boolean(item.is_optional),substitution_notes:item.substitution_notes})),null,2);
    form.elements.process_steps.value=JSON.stringify(template.process_steps.map(item=>({title:item.title,description:item.description,estimated_time_minutes:item.estimated_time_minutes,temperature_target_celsius:item.temperature_target_celsius,temperature_tolerance:item.temperature_tolerance,humidity_target_percent:item.humidity_target_percent,humidity_tolerance:item.humidity_tolerance,ph_target:item.ph_target,ph_tolerance:item.ph_tolerance,substeps:item.substeps.map(step=>step.description)})),null,2);
    const details=form.closest('details');details.open=true;form.scrollIntoView({behavior:'smooth',block:'start'});
    return;
  }
  if(what==='template-form-reset'){
    $('#creamery-template-form').reset();
    $('#creamery-template-form').elements.template_key.value='';
    $('#creamery-template-form').elements.base_version.value='0';
    return;
  }
  if(what==='creamery-batch-history'){
    const detail=await api(`/areas/creamery/batches/${encodeURIComponent(button.dataset.id)}`);
    const target=button.closest('.creamery-batch')?.querySelector('.batch-history-content');
    if(target)target.innerHTML=batchHistoryHtml(detail);
    return;
  }
  if(what==='checklist-mark-all'){
    const form=button.closest('.checklist-entry-form');
    form?.querySelectorAll('[data-action="checklist-toggle-complete"][data-eligible="true"]').forEach(item=>{
      if(item.closest('.checklist-item')?.dataset.problemActive!=='true')setChecklistComplete(item,true);
    });
    return;
  }
  if(what==='checklist-toggle-complete'){
    setChecklistComplete(button,button.dataset.completed!=='true');
    return;
  }
  if(what==='checklist-toggle-problem'){
    openChecklistProblem(button);
    return;
  }
  if(what==='checklist-clear-problem'){
    clearChecklistProblem(button);
    return;
  }
  if(what==='generate-pdf'){
    const saved=await api(`/areas/${encodeURIComponent(S.area)}/archives/generate`,'POST',{
      document_type:button.dataset.documentType||'inspection_record',
      period_start:button.dataset.periodStart||S.from,
      period_end:button.dataset.periodEnd||S.to,
      source_record_id:button.dataset.sourceRecordId||undefined,
      source_version:button.dataset.sourceVersion?Number(button.dataset.sourceVersion):undefined,
    });
    await render();
    message(`PDF archived with SHA-256 ${saved.sha256}.`);
    return;
  }
  if(what==='archive-download'){
    const response=await fetch(`/api/archives/${encodeURIComponent(button.dataset.id)}/download`,{
      headers:{Authorization:'Bearer '+S.token},
      cache:'no-store',
    });
    if(!response.ok)throw new Error('The archived PDF could not be opened.');
    const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download=`${button.dataset.id}.pdf`;document.body.append(link);link.click();link.remove();URL.revokeObjectURL(url);
    return;
  }
  if(what==='logout'){try{await api('/logout','POST');}finally{resetSession();await render();message('Signed out.');}return;}
  if(what==='select-area')return selectArea(button.dataset.area);
  if(what==='refresh')return render();
  if(what==='today'){S.screen='today';return render();}
  if(what==='print-diary'){window.print();return;}
  if(what==='close-problem'){button.closest('details')?.removeAttribute('open');return;}
  if(what==='edit-checklist')return openEditor(button.dataset.kind);
  if(what==='cancel-editor'){S.editor=null;return render();}
  if(what==='add-question'){
    if(S.editor.questions.length>=100)throw new Error('At most 100 questions are allowed.');
    S.editor.questions.push({id:crypto.randomUUID(),text:'',instructions:'',recurrence:'daily',active:true,mandatory:true,temperature:false,temperature_period:null,note:false,photo:false,min:null,max:null});return render();
  }
  if(what==='move-up'||what==='move-down'){
    const i=Number(button.dataset.index), j=i+(what==='move-up'?-1:1), q=S.editor.questions;
    if(j>=0&&j<q.length)[q[i],q[j]]=[q[j],q[i]];return render();
  }
  if(what==='proposal-submit'){await api(`/areas/${encodeURIComponent(S.area)}/checklist-proposals/${encodeURIComponent(button.dataset.id)}/submit`,'POST',{});await render();message('Submitted for independent approval.');return;}
  if(what==='approval-grant'){await api(`/areas/${encodeURIComponent(S.area)}/approval-grants`,'POST',{user_id:button.dataset.id,enabled:button.dataset.enabled!=='1'});await render();message('Approval authority updated.');return;}
  if(what==='proposal-decision'){
    const note=prompt('Reason for '+button.dataset.decision+' (required):');if(!note?.trim())return;
    try { await api(`/areas/${encodeURIComponent(S.area)}/checklist-proposals/${encodeURIComponent(button.dataset.id)}/decision`,'POST',{decision:button.dataset.decision,note});await render();message('Decision recorded.'); }
    catch(err){if(err.status!==409)throw err;await render();message('This proposal changed while you were reviewing it. The latest status and details are shown; no decision was resubmitted.',true);}
    return;
  }
  if(what==='remove-question'){
    if(!isManager())throw new Error('Only authorised managers can remove checklist questions.');
    const i=Number(button.dataset.index),question=S.editor?.questions[i];
    if(!question)throw new Error('This question is no longer in the draft.');
    if(!confirm(`Remove "${question.text}" from this draft? This is not deactivation. Historical checklist versions and completed records will remain unchanged. Removing a mandatory question requires independent approval.`))return;
    S.editor.questions.splice(i,1);return render();
  }
  if(what==='run-jobs'){const result=await api('/jobs/run','POST',{});await render();message(`Scheduler ran: ${result.captured} captured; ${result.report_created?'report created':'no new report'}. No email sent.`);return;}
  if(what==='dismiss-reset'){S.resetSecret=null;return render();}
  if(what==='user-cancel'){S.userEdit=null;return render();}
  if(what==='equipment-cancel'){S.equipmentEdit=null;return render();}
  if(what==='task-cancel'){S.taskEdit=null;return render();}
  if(what==='user-edit'){const users=await api('/users');S.userEdit=users.find(x=>x.id===button.dataset.id);return render();}
  if(what==='user-toggle'){
    if(!confirm((button.dataset.active==='1'?'Deactivate':'Reactivate')+' this account?'))return;
    if(button.dataset.active!=='1'&&button.dataset.role==='eho')throw new Error('Inspector reactivation requires a future expiry via the API.');
    await api(`/users/${encodeURIComponent(button.dataset.id)}/${button.dataset.active==='1'?'deactivate':'reactivate'}`,'POST',{});await render();message('Account updated. Reactivation requires a new password reset.');return;
  }
  if(what==='user-reset'){const out=await api(`/users/${encodeURIComponent(button.dataset.id)}/reset-token`,'POST',{});S.resetSecret=out.token;await render();return;}
  if(what==='equipment-edit'){const items=await api(`/areas/${encodeURIComponent(S.area)}/equipment`);S.equipmentEdit=items.find(x=>x.id===button.dataset.id);return render();}
  if(what==='equipment-toggle'){
    if(!confirm((button.dataset.active==='1'?'Deactivate':'Activate')+' this equipment?'))return;
    const reason=prompt('Reason (required for safety-controlled equipment):')||'';const out=await api(`/areas/${encodeURIComponent(S.area)}/equipment/${encodeURIComponent(button.dataset.id)}/edit`,'POST',{active:button.dataset.active!=='1',change_reason:reason});await render();message(out?.status==='draft'?'Draft created: open Approvals to submit.':'Equipment updated.');return;
  }
  if(what==='equipment-history'){S.query=button.dataset.name;S.screen='records';return render();}
  if(what==='task-edit'){const items=await api(`/areas/${encodeURIComponent(S.area)}/tasks`);S.taskEdit=items.find(x=>x.id===button.dataset.id);return render();}
  if(what==='task-toggle'){
    if(!confirm((button.dataset.active==='1'?'Deactivate':'Activate')+' this task?'))return;
    const reason=prompt('Reason (required for safety-critical tasks):')||'';const out=await api(`/areas/${encodeURIComponent(S.area)}/tasks/${encodeURIComponent(button.dataset.id)}/edit`,'POST',{active:button.dataset.active!=='1',change_reason:reason});await render();message(out?.status==='draft'?'Draft created: open Approvals to submit.':'Task updated.');return;
  }
  if(what==='task-complete'){S.completeTaskId=button.dataset.id;S.screen='task-complete';return render();}
  if(what==='overall-officer-revoke'){
    if(!confirm(`Revoke ${button.dataset.name}'s four-week review authorization? Existing signed reviews remain unchanged.`))return;
    await api(`/overall-review/officers/${encodeURIComponent(button.dataset.name)}`,'DELETE');
    await render();message('Overall review authorization revoked.');return;
  }
  if(what==='print'){window.print();return;}
}
document.addEventListener('input',event=>{
  if(event.target.closest('#editor-form'))updateEditor(event.target);
  if(event.target.matches('[data-temperature-input]')){
    const row=event.target.closest('.boh-inline-temperature');
    if(row){
      const confirm=row.querySelector('[data-inline-confirm]');
      if(confirm)confirm.checked=false;
      updateTemperatureWheel(row);
      updateInlineTemperatureState(row);
    }
  }
  if(event.target.matches('.temperature-form [data-temperature-input]')){
    event.target.form.elements.confirm_current_reading.checked=false;
    updateTemperatureWheel(event.target.form);
    updateTemperatureFormState(event.target.form);
  }
  updateDiaryExceptionFields(event.target);
});
document.addEventListener('change',event=>{
  if(event.target.closest('#editor-form'))updateEditor(event.target);
  const inlineRow=event.target.closest('.boh-inline-temperature');
  if(inlineRow&&(event.target.matches('[data-inline-confirm],[data-inline-report]')||event.target.matches('[data-temperature-input]')))updateInlineTemperatureState(inlineRow);
  if(event.target.matches('[name=report_problem]'))setExceptionVisibility(event.target.form,event.target.checked);
  if(event.target.matches('[name=confirm_current_reading]'))updateTemperatureFormState(event.target.form);
  if(event.target.matches('#licensing-incident-form [name=category]'))$('#licensing-incident-fields').hidden=!event.target.value;
  if(event.target.matches('#licensing-age-form [name=challenge_outcome]')){
    const sale=event.target.form.elements.sale_outcome;
    if(event.target.value==='failed'||event.target.value==='unable_to_verify'){
      sale.value='refused';
      event.target.form.elements.refusal_reason.required=true;
    }
    sale.querySelector('[value="completed"]').disabled=event.target.value==='failed'||event.target.value==='unable_to_verify';
  }
  if(event.target.matches('#licensing-age-form [name=sale_outcome]'))event.target.form.elements.refusal_reason.required=event.target.value==='refused';
  if(event.target.matches('#licensing-age-form [name=id_checked]')){
    event.target.form.elements.verification_method.required=event.target.value==='yes';
    if(event.target.value==='no'){
      const sale=event.target.form.elements.sale_outcome;
      sale.value='refused';
      sale.querySelector('[value="completed"]').disabled=true;
      event.target.form.elements.refusal_reason.required=true;
    }else{
      const sale=event.target.form.elements.sale_outcome;
      sale.querySelector('[value="completed"]').disabled=sale.value==='refused'&&event.target.form.elements.challenge_outcome.value==='failed';
    }
  }
  if(event.target.matches('#batch-recipe-template')){
    const template=S.makesheetTemplates.find(item=>item.recipe_id===event.target.value);
    if(template){
      event.target.form.elements.product.value=template.name;
      $('#batch-template-ingredients').innerHTML=templateIngredientFields(template);
      $('#batch-template-steps').innerHTML=templateStageFields(template);
    }
  }
  if(event.target.matches('.batch-stage [name="stage-status"]')){
    const recorded=event.target.value==='recorded';
    for(const field of event.target.closest('.batch-stage').querySelectorAll('[name="actual-temperature"],[name="temperature-observed-at"],[name="actual-ph"],[name="ph-observed-at"]'))field.required=recorded;
  }
  if(event.target.matches('.batch-ingredient [data-use-ingredient]')){
    const row=event.target.closest('.batch-ingredient');
    row.querySelector('.batch-ingredient-fields').hidden=!event.target.checked;
    row.querySelectorAll('.batch-ingredient-fields input').forEach(input=>{input.disabled=!event.target.checked;input.required=event.target.checked;});
  }
  updateDiaryExceptionFields(event.target);
  if(event.target.id==='area-select'){
    if(!event.target.value){S.area='';S.editor=null;S.screen='areas';render();}
    else selectArea(event.target.value).catch(err=>message(err.message,true));
  }
});
document.addEventListener('keydown',event=>{
  const wheel=event.target.closest?.('[data-temperature-wheel]');
  if(!wheel)return;
  const steps={ArrowUp:1,ArrowDown:-1,PageUp:10,PageDown:-10}[event.key];
  if(steps===undefined)return;
  event.preventDefault();
  stepTemperature(wheel.closest('.temperature-form')||wheel.closest('.boh-inline-temperature'),steps);
});
document.addEventListener('pointerdown',event=>{
  const wheel=event.target.closest?.('[data-temperature-wheel]');
  if(!wheel||event.button!==0)return;
  wheel.setPointerCapture?.(event.pointerId);
  wheel.dataset.pointerId=String(event.pointerId);
  wheel.dataset.pointerY=String(event.clientY);
});
document.addEventListener('pointermove',event=>{
  const wheel=event.target.closest?.('[data-temperature-wheel]');
  if(!wheel||wheel.dataset.pointerId!==String(event.pointerId))return;
  const last=Number(wheel.dataset.pointerY);
  const steps=Math.trunc((last-event.clientY)/26);
  if(!steps)return;
  event.preventDefault();
  stepTemperature(wheel.closest('.temperature-form')||wheel.closest('.boh-inline-temperature'),steps);
  wheel.dataset.pointerY=String(last-steps*26);
});
for(const name of ['pointerup','pointercancel'])document.addEventListener(name,event=>{
  const wheel=event.target.closest?.('[data-temperature-wheel]');
  if(wheel?.dataset.pointerId===String(event.pointerId)){
    delete wheel.dataset.pointerId;
    delete wheel.dataset.pointerY;
  }
});
document.addEventListener('click',async event=>{
  const demoAccount=event.target.closest('[data-demo-name]');
  if(demoAccount){
    const form=$('#demo-login-form');
    if(!form||form.dataset.submitting==='true')return;
    const emails={Marlon:'marlon-demo@example.test',Louisa:'louisa-demo@example.test'};
    const email=emails[demoAccount.dataset.demoName];
    if(!email)return;
    form.dataset.email=email;
    document.querySelectorAll('[data-demo-name]').forEach(button=>{
      button.classList.toggle('selected',button===demoAccount);
      button.setAttribute('aria-pressed',String(button===demoAccount));
    });
    $('#selected-demo-name').textContent=`${demoAccount.dataset.demoName}'s password`;
    $('#demo-password-fields').hidden=false;
    form.elements.password.value='';form.elements.password.focus();
    return;
  }
  const licensingCategory=event.target.closest('[data-licensing-category]');
  if(licensingCategory){
    const form=$('#licensing-incident-form');
    form.elements.category.value=licensingCategory.dataset.licensingCategory;
    $('#licensing-incident-fields').hidden=false;
    form.elements.description.focus();
    return;
  }
  const practice=event.target.closest('[data-practice-name]');
  if(practice){
    S.practiceName=practice.dataset.practiceName;
    S.practicePin='';
    document.querySelectorAll('.practice-account').forEach(button=>button.classList.toggle('selected',button===practice));
    $('#selected-practice-name').textContent=`${S.practiceName} · fictional identity`;
    const pin=$('#practice-pin');
    pin.value='';pin.disabled=false;pin.focus();
    return;
  }
  const temperatureStep=event.target.closest('[data-temperature-step]');
  if(temperatureStep){
    stepTemperature(temperatureStep.closest('.temperature-form')||temperatureStep.closest('.boh-inline-temperature'),Number(temperatureStep.dataset.temperatureStep));
    return;
  }
  const nav=event.target.closest('[data-screen]');if(nav){event.preventDefault();S.editor=null;S.screen=nav.dataset.screen;await render();return;}
  const button=event.target.closest('[data-action]');if(!button)return;
  button.disabled=true;try{await action(button);}catch(err){message(err.message,true);}finally{button.disabled=false;}
});
document.addEventListener('input',event=>{
  if(event.target.id==='practice-search'){
    const query=event.target.value.trim().toLowerCase();
    document.querySelectorAll('.practice-account').forEach(button=>{
      button.hidden=!button.textContent.toLowerCase().includes(query);
    });
  }
  if(event.target.id==='practice-pin'){
    const digits=event.target.value.replace(/\D/g,'').slice(0,4);
    event.target.value=digits;
    S.practicePin=digits;
    if(digits.length===4)submitPracticeLogin();
  }
});
async function submitPracticeLogin(){
  const form=$('#practice-pin-form');
  if(!form||form.dataset.submitting==='true'||!S.practiceName||S.practicePin.length!==4)return;
  form.dataset.submitting='true';
  const pin=$('#practice-pin');pin.disabled=true;
  try{
    const logged=await api('/login','POST',{email:S.practiceName,password:S.practicePin});
    S.practicePin='';pin.value='';S.token=logged.token;S.user=logged.user;S.area='';
    S.screen=S.user.areas.length===1?'today':'areas';
    if(S.user.areas.length===1)S.area=S.user.areas[0];
    await render();message(`Signed in as fictional ${S.user.display_name}.`);
  }catch(error){
    S.practicePin='';pin.value='';pin.disabled=false;pin.focus();
    form.dataset.submitting='false';
    message(error.status===429?'Too many attempts. Wait before retrying.':'PIN not accepted. Try again.',true);
  }
}
document.addEventListener('submit',async event=>{
  const form=event.target;event.preventDefault();
  if(form.id==='demo-login-form'){
    if(form.dataset.submitting==='true')return;
    form.dataset.submitting='true';
  }
  if(form.classList.contains('checklist-entry-form')){
    if(form.dataset.submitting==='true')return;
    form.dataset.submitting='true';
  }
  const button=form.querySelector('[type="submit"]');if(button)button.disabled=true;
  try {
    if(form.id==='demo-login-form'){
      if(!form.dataset.email)throw new Error('Choose your name before signing in.');
      let logged;
      try{logged=await api('/login','POST',{email:form.dataset.email,password:form.elements.password.value});}
      finally{form.elements.password.value='';}
      S.token=logged.token;S.user=logged.user;S.area='';S.screen='areas';
      await render();message(`Signed in as ${S.user.display_name}.`);
    }else if(form.id==='practice-pin-form'){
      await submitPracticeLogin();
    }else if(form.id==='licensing-config-form'){
      const lines=name=>form.elements[name].value.split('\n').map(value=>value.trim()).filter(Boolean);
      await api('/areas/bistro-foh/licensing/configuration','POST',{
        premises_licence_conditions:form.elements.premises_licence_conditions.value,
        challenge25_policy:form.elements.challenge25_policy.value,
        accepted_id_methods:lines('accepted_id_methods'),incident_categories:lines('incident_categories'),
        escalation_rules:form.elements.escalation_rules.value,training_requirements:form.elements.training_requirements.value,
        training_review_days:Number(form.elements.training_review_days.value||0),retention_days:Number(form.elements.retention_days.value||0),
        digital_id_policy:form.elements.digital_id_policy.value,
      });
      await render();message('Licensing policy version saved.');
    }else if(form.id==='licensing-age-form'){
      await api('/areas/bistro-foh/licensing/records','POST',{
        record_type:'age_verification',challenge_outcome:form.elements.challenge_outcome.value,
        id_checked:form.elements.id_checked.value==='yes',verification_method:form.elements.verification_method.value||null,
        sale_outcome:form.elements.sale_outcome.value,refusal_reason:form.elements.refusal_reason.value,notes:form.elements.notes.value,
      });
      await render();message('Age-check record saved.');
    }else if(form.id==='licensing-incident-form'){
      await api('/areas/bistro-foh/licensing/records','POST',{
        record_type:'licensing_incident',category:form.elements.category.value,description:form.elements.description.value,
        action_taken:form.elements.action_taken.value,management_notified:form.elements.management_notified.checked,
        follow_up:form.elements.follow_up.value,follow_up_status:form.elements.follow_up_status.value,notes:form.elements.notes.value,
      });
      await render();message('Licensing incident saved.');
    }else if(form.classList.contains('licensing-event-form')){
      await api(`/areas/bistro-foh/licensing/records/${encodeURIComponent(form.dataset.id)}/events`,'POST',{
        event_type:form.elements.event_type.value,status:form.elements.status.value,note:form.elements.note.value,
      });
      await render();message('History event appended.');
    }else if(form.classList.contains('licensing-pdf-form')){
      const saved=await api('/areas/bistro-foh/archives/generate','POST',{
        document_type:form.elements.document_type.value,period_start:form.elements.from.value,period_end:form.elements.to.value,
      });
      await render();message(`Licensing PDF archived with SHA-256 ${saved.sha256}.`);
    }else if(form.id==='licensing-filter-form'){
      S.licensingFilters={from:form.elements.from.value,to:form.elements.to.value,q:form.elements.q.value.trim(),type:form.elements.type.value};
      await render();
    }else if(form.id==='incident-form'){
      await api(`/areas/${encodeURIComponent(S.area)}/incidents`,'POST',{category:form.elements.category.value,description:form.elements.description.value,affected:form.elements.affected.value,equipment_id:form.elements.equipment_id.value||null,corrective_action:form.elements.action.value});await render();message('Incident reported.');
    }else if(form.classList.contains('incident-followup')){
      await api(`/areas/${encodeURIComponent(S.area)}/incidents/${encodeURIComponent(form.dataset.id)}/events`,'POST',{status:form.elements.status.value,note:form.elements.note.value});await render();message('Incident follow-up recorded.');
    }else if(form.id==='reset-password-form'){
      await api('/reset-password','POST',{token:form.elements.token.value,password:form.elements.password.value});form.reset();message('Password set. Sign in with your email.');
    }else if(form.id==='login-form'){
      const logged=await api('/login','POST',{email:form.elements.email.value,password:form.elements.password.value});
      form.elements.password.value='';S.token=logged.token;S.user=logged.user;S.area='';S.screen='areas';
      if(S.user.areas.length===1){S.area=S.user.areas[0];S.screen='today';}
      const query=new URLSearchParams(location.search), linkedArea=query.get('area'), linkedTask=query.get('task');
      if(linkedArea&&S.user.areas.includes(linkedArea)){
        S.area=linkedArea;S.screen='today';
        if(linkedTask&&canWrite()){S.completeTaskId=linkedTask;S.screen='task-complete';}
        else if(query.get('view')==='daily-reports'&&isManager())S.screen='daily-reports';
        history.replaceState(null,'',location.pathname);
      }
      await render();message('Signed in to the central development server.');
    }else if(form.id==='creamery-template-form'){
      const parse=name=>{try{return JSON.parse(form.elements[name].value);}catch(error){if(error instanceof SyntaxError)throw new Error(`${name.replaceAll('_',' ')} must be valid JSON.`);throw error;}};
      const num=name=>form.elements[name].value===''?null:Number(form.elements[name].value);
      const saved=await api('/areas/creamery/makesheet-templates','POST',{
        template_key:form.elements.template_key.value||null,base_version:Number(form.elements.base_version.value),
        cheese_type:{name:form.elements.cheese_name.value,description:form.elements.cheese_description.value,milk_type:form.elements.milk_type.value,texture:form.elements.texture.value,flavor_profile:form.elements.flavor_profile.value,aging_time_min:num('aging_time_min'),aging_time_max:num('aging_time_max')},
        recipe:{name:form.elements.recipe_name.value,description:form.elements.recipe_description.value,yield_amount:num('yield_amount'),yield_unit:form.elements.yield_unit.value,difficulty_level:num('difficulty_level'),total_time_minutes:num('total_time_minutes'),notes:form.elements.recipe_notes.value},
        ingredients:parse('ingredients'),process_steps:parse('process_steps'),
      });
      await render();message(`Recipe template v${saved.version} saved.`);
    }else if(form.id==='creamery-batch-config-form'){
      const parse=name=>{try{return JSON.parse(form.elements[name].value);}catch(error){if(error instanceof SyntaxError)throw new Error(`${name} must be valid JSON.`);throw error;}};
      const out=await api('/areas/creamery/batch-configuration','POST',{base_version:Number(form.dataset.baseVersion),fields:parse('fields'),stages:parse('stages'),change_note:form.elements.change_note.value});
      await render();message(`Batch configuration version ${out.version} saved.`);
    }else if(form.id==='creamery-batch-form'){
      const configs=await api('/areas/creamery/batch-configuration');
      const saved=await api('/areas/creamery/batches','POST',batchPayload(form,configs[0]||null,S.makesheetTemplates));
      await render();message(`Batch record saved as version ${saved.version}.`);
    }else if(form.classList.contains('creamery-batch-review-form')){
      await api(`/areas/creamery/batches/${encodeURIComponent(form.dataset.batch)}/reviews`,'POST',{outcome:form.elements.outcome.value,comments:form.elements.comments.value});
      await render();message('Manager review appended to the makesheet history.');
    }else if(form.classList.contains('creamery-batch-revision-form')){
      const record=JSON.parse(form.dataset.record);
      record.make_date=form.elements.make_date.value;record.milk_source=form.elements.milk_source.value;
      record.milk_lot=form.elements.milk_lot.value;record.milk_quantity=form.elements.milk_quantity.valueAsNumber;
      record.milk_intake_reference=form.elements.milk_intake_reference.value;record.ageing_location=form.elements.ageing_location.value;
      record.yield=form.elements.yield_quantity.value===''?null:{quantity:form.elements.yield_quantity.valueAsNumber,unit:form.elements.yield_unit.value};
      record.number_of_cheeses=form.elements.number_of_cheeses.value===''?null:Number(form.elements.number_of_cheeses.value);
      record.status=form.elements.status.value;
      form.querySelectorAll('[data-measurement-index]').forEach(input=>{record.measurements[Number(input.dataset.measurementIndex)].value=input.valueAsNumber;});
      const saved=await api(`/areas/creamery/batches/${encodeURIComponent(form.dataset.batch)}/versions`,'POST',{base_version:Number(form.dataset.baseVersion),record,correction_reason:form.elements.correction_reason.value});
      await render();message(`Batch record version ${saved.version} saved.`);
    }else if(form.classList.contains('creamery-batch-link-form')){
      await api(`/areas/creamery/batches/${encodeURIComponent(form.dataset.batch)}/links`,'POST',{link_type:form.elements.link_type.value,reference:form.elements.reference.value,linked_record_id:form.elements.linked_record_id.value||null});
      await render();message('Batch link recorded.');
    }else if(form.classList.contains('boh-temperature-slot-form')){
      await api(`/areas/bistro-boh/temperature-slots/${encodeURIComponent(form.dataset.slot)}`,'POST',{label:form.elements.label.value,equipment_id:form.elements.equipment_id.value||null,confirmed:form.elements.confirmed.checked,reason:form.elements.reason.value});
      await render();message('Bistro BOH temperature-row mapping saved.');
    }else if(form.classList.contains('checklist-entry-form'))await submitChecklist(form);
    else if(form.id==='diary-signoff-form'){
      if(S.area!=='deli'||!isManager())throw new Error('Only an authorised Deli manager or owner may sign off.');
      const saved=await api('/areas/deli/diary-signoffs','POST',{outcome:form.elements.outcome.value,outstanding_issues:form.elements.outstanding_issues.value});
      await render();message(`Diary review saved by ${S.user.display_name} at ${ukTime(saved.submitted_at)}.`);
    }else if(form.id==='diary-problem-form'){
      if(S.area!=='deli'||!canWrite())throw new Error('Problem reporting is not authorised.');
      const saved=await api('/areas/deli/records','POST',{activity:'diary_problem',data:{problem:form.elements.problem.value,affected:form.elements.affected.value,follow_up:form.elements.follow_up.value,follow_up_status:form.elements.follow_up_status.value},corrective_action:form.elements.action.value});
      await render();message(`Problem saved at ${ukTime(saved.submitted_at)}.`);
    }else if(form.id==='delivery-form'){
      const payload={
        supplier:form.elements.supplier.value,description:form.elements.description.value,batch:form.elements.batch.value,
        delivery_condition:form.elements.delivery_condition.value,temperature_required:form.elements.temperature_required.checked,
        temperature_c:form.elements.temperature_c.value===''?null:Number(form.elements.temperature_c.value),
        outcome:form.elements.outcome.value,stock_disposition:form.elements.stock_disposition.value,
        corrective_action:form.elements.corrective_action.value,
      };
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/deliveries`,'POST',payload);
      await render();message(`Delivery saved at ${ukTime(saved.submitted_at)} · ${saved.passed?'Accepted.':'Rejected or quarantined.'}`);
    }else if(form.id==='waste-form'){
      const payload={
        food:form.elements.food.value,quantity:Number(form.elements.quantity.value),unit:form.elements.unit.value,
        reason:form.elements.reason.value,disposal_method:form.elements.disposal_method.value,
        incident_id:form.elements.incident_id.value||null,corrective_action:form.elements.corrective_action.value,
      };
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/food-waste`,'POST',payload);
      await render();message(`Food waste entry saved at ${ukTime(saved.submitted_at)}.`);
    }else if(form.id==='probe-calibration-form'){
      const readings=form.elements.readings.value.split(',').map(x=>Number(x.trim())).filter(x=>Number.isFinite(x));
      const payload={
        probe_identity:form.elements.probe_identity.value,test_method:form.elements.test_method.value,
        readings,approved_tolerance:form.elements.approved_tolerance.value===''?null:Number(form.elements.approved_tolerance.value),
        min_tolerance:form.elements.min_tolerance.value===''?null:Number(form.elements.min_tolerance.value),
        max_tolerance:form.elements.max_tolerance.value===''?null:Number(form.elements.max_tolerance.value),
        corrective_action:form.elements.corrective_action.value,recheck_required:form.elements.recheck_required.checked,
        recheck_at:form.elements.recheck_at.value||null,
      };
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/probe-calibrations`,'POST',payload);
      await render();message(`Probe calibration saved at ${ukTime(saved.submitted_at)} · ${saved.passed?'Passed.':'Failed — corrective action recorded.'}`);
    }else if(form.id==='service-temperature-form'){
      const payload={
        process:form.elements.process.value,product:form.elements.product.value,batch:form.elements.batch.value,
        temperature_c:Number(form.elements.temperature_c.value),
        approved_min_c:form.elements.approved_min_c.value===''?null:Number(form.elements.approved_min_c.value),
        approved_max_c:form.elements.approved_max_c.value===''?null:Number(form.elements.approved_max_c.value),
        approved_limit:form.elements.approved_limit.value,corrective_action:form.elements.corrective_action.value,
      };
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/service-temperatures`,'POST',payload);
      await render();message(`Service temperature saved at ${ukTime(saved.submitted_at)} · ${saved.passed?'Within limit.':'Exception — corrective action recorded.'}`);
    }else if(form.classList.contains('temperature-form')){
      const equipment=S.diaryEquipment.find(x=>x.id===form.dataset.equipment);
      if(!equipment)throw new Error('Equipment configuration changed. Reload the diary.');
      if(!form.elements.confirm_current_reading.checked)throw new Error('Take a fresh thermometer reading and confirm it before saving.');
      const temperature=form.elements.temperature.valueAsNumber;
      if(!Number.isFinite(temperature)||Math.abs(temperature*10-Math.round(temperature*10))>1e-8)throw new Error('Choose or enter a temperature in 0.1 °C increments.');
      const failed=(equipment.min_c!==null&&temperature<equipment.min_c)||(equipment.max_c!==null&&temperature>equipment.max_c);
      const reportProblem=form.elements.report_problem.checked;
      if(failed&&!reportProblem)throw new Error('The reading is outside the approved limit. Choose Report a Problem and record the corrective action.');
      if(reportProblem&&!failed)throw new Error('The reading is within the approved limit; uncheck Report a Problem.');
      const data={equipment_id:equipment.id,temperature_c:temperature};
      const correctiveAction=reportProblem?form.elements.action.value:'';
      if(reportProblem)data.exception=exceptionData(form);
      if(S.area==='bistro-boh')Object.assign(data,{reading_period:form.dataset.readingPeriod,reading_confirmed:true,temperature_slot_id:form.dataset.temperatureSlot});
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/records`,'POST',{activity:'temperature',data,corrective_action:correctiveAction});
      await render();message(`Temperature reading saved at ${ukTime(saved.submitted_at)}. ${saved.passed?'Within approved limits.':'Exception and corrective action recorded.'}`);
    }else if(form.id==='temperature-form'||form.id==='activity-form'){
      const temperature=form.id==='temperature-form';
      const payload=temperature?{activity:'temperature',data:{equipment_id:form.elements.equipment.value,temperature_c:form.elements.temperature.valueAsNumber},corrective_action:form.elements.action.value}:{activity:form.elements.activity.value,data:{description:form.elements.description.value,passed:form.elements.passed.value==='yes'},corrective_action:form.elements.action.value};
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/records`,'POST',payload);
      S.screen='today';await render();message(`Saved centrally at ${ukTime(saved.submitted_at)}. ${saved.passed?'Passed.':'Problem recorded with corrective action.'}`);
    }else if(form.id==='editor-form'){
      const ed=S.editor;if(!ed.questions.length)throw new Error('Add at least one question.');
      if(ed.questions.some(q=>q.min!==null&&q.max!==null&&q.min>q.max))throw new Error('Minimum cannot exceed maximum.');
      const out=await api(`/areas/${encodeURIComponent(ed.area)}/checklists/${ed.kind}`,'POST',{base_version:ed.base,questions:ed.questions,change:ed.change});
      S.editor=null;await render();message(out.status==='draft'?'Draft saved. Open Approvals to submit it for independent review.':`Published checklist version ${out.version}.`);
    }else if(form.id==='notification-form'){
      const extra=S.user.role==='admin'?[...form.querySelectorAll('[name=recipient]:checked')].map(x=>x.value):S.notificationRules.extra_recipients;
      await api(`/areas/${encodeURIComponent(S.area)}/notification-rules`,'POST',{enabled:form.elements.enabled.checked,morning_time:form.elements.morning_time.value,afternoon_time:form.elements.afternoon_time.value,extra_recipients:extra});await render();message('Notification rules saved.');
    }else if(form.id==='settings-form'){
      await api('/daily-report-settings','POST',{report_time:form.elements.report_time.value});await render();message('Settings saved.');
    }else if(form.id==='daily-filter-form'){
      S.dailyDay=form.elements.day.value;S.dailyArea=form.elements.area?.value||S.area;await render();
    }else if(form.id==='weekly-period-form'){
      S.weeklyPeriodStart=form.elements.week_start.value;await render();
    }else if(form.id==='four-weekly-period-form'){
      S.fourWeeklyPeriodStart=form.elements.period_start.value;await render();
    }else if(form.id==='weekly-review-form'||form.id==='four-weekly-review-form'){
      const weekly=form.id==='weekly-review-form';
      const period=weekly?S.weeklyPeriodStart:S.fourWeeklyPeriodStart;
      const actions=form.elements.outstanding_actions.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
      const completed=[...form.querySelectorAll('[name=completed_action_ids]:checked')].map(x=>x.value);
      const payload={
        [weekly?'week_start':'period_start']:period,
        comments:form.elements.comments.value,
        outstanding_actions:actions,
        completed_action_ids:completed,
        acknowledge_outstanding:form.elements.acknowledge_outstanding.checked,
      };
      const saved=weekly
        ?await api(`/areas/${encodeURIComponent(S.area)}/weekly-reviews`,'POST',payload)
        :await api('/four-weekly-reviews','POST',payload);
      await render();message(`${weekly?'Weekly':'Four-week'} review saved by ${S.user.display_name} at ${ukTime(saved.submitted_at)} · ${reviewStatusLabel(saved.status)}.`);
    }else if(form.id==='overall-officers-form'){
      await api('/overall-review/officers','POST',{officer_name:form.elements.officer_name.value,user_id:form.elements.user_id.value});
      await render();message('Overall review officer authorization recorded.');
    }else if(form.id==='user-form'){
      const payload={display_name:form.elements.display_name.value,email:form.elements.email.value,role:form.elements.role.value,areas:[...form.querySelectorAll('[name=area]:checked')].map(x=>x.value)};
      if(!S.userEdit&&payload.role==='eho')payload.expires_at=form.elements.expires_at.value;
      const endpoint=S.userEdit?`/users/${encodeURIComponent(S.userEdit.id)}/edit`:'/users';const out=await api(endpoint,'POST',payload);
      S.userEdit=null;if(out?.id){const token=await api(`/users/${encodeURIComponent(out.id)}/reset-token`,'POST',{});S.resetSecret=token.token;}await render();message('Employee saved.');
    }else if(form.id==='equipment-form'){
      const num=n=>form.elements[n].value===''?null:Number(form.elements[n].value);
      const payload={name:form.elements.name.value,category:form.elements.category.value,details:form.elements.details.value,min_c:num('min_c'),max_c:num('max_c'),monitoring_frequency:form.elements.monitoring_frequency.value,assigned_user_id:form.elements.assigned_user_id.value||null,change_reason:form.elements.change_reason.value};
      const base=`/areas/${encodeURIComponent(S.area)}/equipment`,url=S.equipmentEdit?`${base}/${encodeURIComponent(S.equipmentEdit.id)}/edit`:base;
      const out=await api(url,'POST',payload);S.equipmentEdit=null;await render();message(out?.status==='draft'?'Draft created: open Approvals to submit.':'Equipment saved.');
    }else if(form.id==='task-form'){
      const num=n=>form.elements[n].value===''?null:Number(form.elements[n].value);
      const payload={title:form.elements.title.value,category:form.elements.category.value,recurrence:form.elements.recurrence.value,deadline:form.elements.deadline.value||null,instructions:form.elements.instructions.value,priority:form.elements.priority.value,sort_order:Number(form.elements.sort_order.value),weekdays:[...form.querySelectorAll('[name=weekday]:checked')].map(x=>Number(x.value)),anchor_date:form.elements.anchor_date.value||null,interval_days:num('interval_days'),assigned_user_id:form.elements.assigned_user_id.value||null,assigned_role:form.elements.assigned_role.value||null,mandatory:form.elements.mandatory.checked,requires_temperature:form.elements.requires_temperature.checked,safety_critical:form.elements.safety_critical.checked,change_reason:form.elements.change_reason.value,requires_photo:form.elements.requires_photo.checked,requires_note:form.elements.requires_note.checked,min_c:num('min_c'),max_c:num('max_c')};
      const base=`/areas/${encodeURIComponent(S.area)}/tasks`,url=S.taskEdit?`${base}/${encodeURIComponent(S.taskEdit.id)}/edit`:base;
      const out=await api(url,'POST',payload);S.taskEdit=null;await render();message(out?.status==='draft'?'Draft created: open Approvals to submit.':'Task and deadline saved.');
    }else if(form.id==='schedule-form'){
      const closurePeriods=[];
      const existing=(await api(`/areas/${encodeURIComponent(S.area)}/schedule`)).closure_periods||[];
      for(const line of form.elements.closure_periods.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)){
        const [start,end,...reasonParts]=line.split('|');
        const reason=reasonParts.join('|').trim();
        if(!start||!end||!reason)throw new Error('Each closure period must use start|end|reason.');
        const match=existing.find(p=>p.start_day===start&&p.end_day===end&&p.active);
        closurePeriods.push({id:match?.id||undefined,start_day:start,end_day:end,reason,active:true});
      }
      await api(`/areas/${encodeURIComponent(S.area)}/schedule`,'POST',{
        closed_weekdays:[...form.querySelectorAll('[name=closed]:checked')].map(x=>Number(x.value)),
        holidays:form.elements.holidays.value.split(/\s+/).filter(Boolean),
        closure_periods:closurePeriods,
      });await render();message('Schedule and closure periods saved.');
    }else if(form.id==='task-complete-form'){
      const payload={passed:form.elements.passed.value==='yes',corrective_action:form.elements.action.value};
      if(form.elements.note)payload.note=form.elements.note.value;if(form.elements.temperature_c)payload.temperature_c=form.elements.temperature_c.valueAsNumber;if(form.elements.photo)payload.photo=await fileData(form.elements.photo.files[0]);
      if(S.area==='deli'&&!payload.passed)payload.exception=exceptionData(form);
      await api(`/areas/${encodeURIComponent(S.area)}/tasks/${encodeURIComponent(S.completeTaskId)}/complete`,'POST',payload);S.completeTaskId=null;S.screen='today';await render();message('Task completion saved centrally.');
    }else if(form.id==='filter-form'){
      if(form.elements.from.value>form.elements.to.value)throw new Error('From date must not be after To date.');
      S.from=form.elements.from.value;S.to=form.elements.to.value;S.query=form.elements.query.value;await render();
    }
  }catch(err){message(err.message,true);}finally{
    if(button)button.disabled=false;
    if(form.id==='demo-login-form')form.dataset.submitting='false';
    if(form.classList.contains('checklist-entry-form'))form.dataset.submitting='false';
  }
});
render();
