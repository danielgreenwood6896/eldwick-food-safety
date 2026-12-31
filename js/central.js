// Separate central development mode. No IndexedDB/localStorage migration or sync.
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names = {'bistro-foh':'Bistro Front of House','bistro-boh':'Bistro Back of House','deli':'The Deli','creamery':'Eldwick Creamery'};
const S = {token:null,user:null,area:'',screen:'areas',generation:0,editor:null,formVersion:null,from:'',to:'',query:''};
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
function resetSession() { S.token=null; S.user=null; S.area=''; S.editor=null; S.formVersion=null; S.screen='areas'; S.generation++; }
async function api(path, method='GET', payload) {
  const opts={method,cache:'no-store',headers:{Accept:'application/json'}};
  if(S.token) opts.headers.Authorization='Bearer '+S.token;
  if(payload!==undefined){opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(payload);}
  let response;
  try { response=await fetch('/api'+path,opts); } catch { throw new Error('Cannot reach the central server. No local fallback or automatic retry was used.'); }
  if(response.status===401 && S.user){resetSession(); chrome(); loginView(); throw new Error('Session ended. Please sign in again.');}
  if(!response.ok) { let info={}; try { info=await response.json(); } catch {} throw new Error(info.error || `Server error (${response.status})`); }
  return response.status===204?null:response.json();
}
function chrome() {
  if(!S.user){$('#account').innerHTML='';$('#nav').hidden=true;$('#nav').innerHTML='';return;}
  $('#account').innerHTML=`<div><b>${e(S.user.display_name)}</b><small> · ${e(S.user.role.toUpperCase())}</small></div><label>Area<select id="area-select" aria-label="Operational area"><option value="">Select an area</option>${S.user.areas.map(a=>`<option value="${e(a)}" ${a===S.area?'selected':''}>${e(label(a))}</option>`).join('')}</select></label><button class="btn small" data-action="logout">Log out</button>`;
  const links=[['areas','Areas'],['today','Today'],...(canWrite()?[['record','Record']]:[]),['records','Records'],['report','Report'],['checklists','Checklists']];
  $('#nav').hidden=false;$('#nav').innerHTML=links.map(([id,name])=>`<a href="#${id}" data-screen="${id}" class="${S.screen===id?'on':''}">${name}</a>`).join('');
}
function loginView() { $('#view').innerHTML=`<section class="card narrow hero"><p class="eyebrow">CENTRAL DEVELOPMENT</p><h1>Sign in</h1><p>Use synthetic development accounts only. This is not the public, browser-local prototype.</p><form id="login-form"><label class="field"><span>Email</span><input name="email" type="email" autocomplete="username" required></label><label class="field"><span>Password</span><input name="password" type="password" autocomplete="current-password" required></label><button class="btn primary" type="submit">Sign in</button></form><p class="muted">Sessions are held in this tab's memory. Reloading requires a new sign-in.</p></section>`; }
function areasView(){return `<section class="intro"><p class="eyebrow">CENTRAL DEVELOPMENT</p><h1>Choose your area</h1><p>Only areas authorised to your account are listed.</p></section><div class="site-grid">${S.user.areas.map(a=>`<button class="site-card" data-action="select-area" data-area="${e(a)}"><strong>${e(label(a))}</strong><span>Open area →</span></button>`).join('')||'<p>No areas are assigned to this account.</p>'}</div>`;}
function heading(title,detail='') {return `<div class="area-heading"><div><p class="eyebrow">${e(label(S.area))}</p><h1>${e(title)}</h1>${detail?`<p>${e(detail)}</p>`:''}</div></div>`;}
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
async function todayView(area) {
  const today=ukToday();
  const [opening,closing,records,tasks]=await Promise.all(['opening','closing'].map(k=>api(`/areas/${encodeURIComponent(area)}/checklists/${k}`)).concat([recordsFor(area,today,today),api(`/areas/${encodeURIComponent(area)}/tasks`)]));
  const checklist=(kind,versions)=>{const v=versions[0], qs=v?v.questions.filter(due):[], done=records.filter(r=>r.activity===kind).length;
    return `<div class="card"><h2>${kind==='opening'?'Opening':'Closing'} checks</h2><p>${v?`Version ${v.version} · ${qs.length} question(s) due today`:'Not yet configured'}</p><p class="muted">${done} submission(s) today. Review the records to assess completion.</p>${canWrite()&&qs.length?`<button class="btn primary" data-action="complete" data-kind="${kind}">Complete ${kind} checks</button>`:''}</div>`;};
  return `${heading('Today',`UK date: ${today}`)}<div class="grid2">${checklist('opening',opening)}${checklist('closing',closing)}</div><section class="card spaced-top"><h2>Assigned task list</h2><p class="muted">Task recurrence and completion tracking are not yet integrated.</p>${tasks.length?'<ul>'+tasks.map(t=>`<li>${e(t.title)} · ${e(t.recurrence)}</li>`).join('')+'</ul>':'<p>No tasks listed.</p>'}</section>`;
}
async function render(){
  const gen=++S.generation; chrome(); if(!S.user){loginView();return;}
  if(!S.area||S.screen==='areas'){$('#view').innerHTML=areasView();return;}
  const area=S.area;$('#view').innerHTML='<section class="card">Loading central records…</section>';
  try {
    let html;
    if(S.screen==='today') html=await todayView(area);
    else if(S.screen==='checklists') html=await checklistView(area);
    else if(S.screen==='complete') html=await completionView(area,S.formVersion);
    else if(S.screen==='record') html=await recordView(area);
    else if(S.screen==='records'||S.screen==='report') html=await recordsView(area,S.screen==='report');
    else html=areasView();
    if(gen===S.generation && area===S.area && S.user) $('#view').innerHTML=html;
  }catch(err){if(gen===S.generation && S.user) $('#view').innerHTML=`<section class="card"><h1>Unable to load</h1><p class="bad-t">${e(err.message)}</p><button class="btn" data-action="refresh">Try again</button></section>`;message(err.message,true);}
}
function questionSummary(q){return `<li>${e(q.text)} ${q.active?'':'<strong>(inactive)</strong>'} · ${e(q.recurrence)}${q.mandatory?' · mandatory':''}${q.temperature?' · temperature':''}${q.note?' · note required':''}${q.photo?' · photo required':''}${q.instructions?`<br><small>${e(q.instructions)}</small>`:''}${q.temperature?`<br><small>Limits: ${q.min===null?'—':e(q.min)} to ${q.max===null?'—':e(q.max)} °C</small>`:''}</li>`;}
async function checklistView(area){
  const [opening,closing]=await Promise.all(['opening','closing'].map(k=>api(`/areas/${encodeURIComponent(area)}/checklists/${k}`)));
  const listing=(kind,versions)=>`<section class="card"><h2>${kind==='opening'?'Opening':'Closing'} checklist</h2>${isManager()?`<button class="btn" data-action="edit-checklist" data-kind="${kind}">${versions.length?'Edit and publish new version':'Create checklist'}</button>`:''}${versions.length?versions.map(v=>`<details ${v===versions[0]?'open':''}><summary>Version ${v.version} · ${e(ukTime(v.created_at))} · ${e(v.change_note)}</summary><ul>${v.questions.map(questionSummary).join('')}</ul></details>`).join(''):'<p>No version published for this area.</p>'}</section>`;
  return `${heading('Checklists',isManager()?'Changes publish a new immutable server version.':'Published versions and question history.')}${listing('opening',opening)}${listing('closing',closing)}${S.editor&&S.editor.area===area?editorHtml():''}`;
}
function editorHtml(){
  const ed=S.editor;
  const questions=ed.questions.map((q,i)=>`<div class="editor-question"><h3>Question ${i+1}</h3>
    <label class="field"><span>Question</span><input required maxlength="500" data-q="${i}" data-prop="text" value="${e(q.text)}"></label>
    <label class="field"><span>Instructions</span><textarea maxlength="2000" data-q="${i}" data-prop="instructions">${e(q.instructions)}</textarea></label>
    <label class="field"><span>Recurrence</span><select data-q="${i}" data-prop="recurrence"><option value="daily" ${q.recurrence==='daily'?'selected':''}>Daily</option><option value="weekly" ${q.recurrence==='weekly'?'selected':''}>Weekly · Monday</option><option value="monthly" ${q.recurrence==='monthly'?'selected':''}>Monthly · first day</option></select></label>
    ${[['active','Active'],['mandatory','Answer mandatory'],['temperature','Require temperature'],['note','Require explanatory note on every submission'],['photo','Require photo']].map(([p,t])=>`<label class="checkline"><input type="checkbox" data-q="${i}" data-prop="${p}" ${q[p]?'checked':''}>${t}</label>`).join('')}
    <div class="grid2"><label class="field"><span>Minimum °C (optional)</span><input type="number" step="any" data-q="${i}" data-prop="min" value="${q.min===null?'':e(q.min)}"></label><label class="field"><span>Maximum °C (optional)</span><input type="number" step="any" data-q="${i}" data-prop="max" value="${q.max===null?'':e(q.max)}"></label></div>
    <div class="toolbar"><button type="button" class="btn small" data-action="move-up" data-index="${i}" ${i===0?'disabled':''}>Move up</button><button type="button" class="btn small" data-action="move-down" data-index="${i}" ${i===ed.questions.length-1?'disabled':''}>Move down</button></div></div>`).join('');
  return `<section class="card" id="editor"><h2>Edit ${e(ed.kind)} checklist</h2><p>Based on version ${ed.base}. Deactivate rather than delete questions to preserve clarity. Publishing creates a new version; historical submissions retain their version.</p><form id="editor-form">${questions}<button class="btn" type="button" data-action="add-question">Add question</button><label class="field"><span>Describe this change</span><textarea name="change" maxlength="2000" required>${e(ed.change)}</textarea></label><div class="toolbar"><button class="btn primary" type="submit">Publish new version</button><button class="btn" type="button" data-action="cancel-editor">Discard draft</button></div></form></section>`;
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
  if(!q || !['text','instructions','recurrence','active','mandatory','temperature','note','photo','min','max'].includes(p))return;
  q[p]=input.type==='checkbox'?input.checked:(['min','max'].includes(p)?(input.value===''?null:Number(input.value)):input.value);
}
async function completionView(area,version){
  if(!version || version.area!==area) throw new Error('Choose a checklist from Today.');
  const qs=version.questions.filter(due); if(!qs.length) return `${heading('Checklist')}<div class="card">No active questions are due today.</div>`;
  const fields=qs.map((q,i)=>`<fieldset class="question-row" data-question="${i}"><legend><b>${i+1}. ${e(q.text)}</b></legend>${q.instructions?`<p>${e(q.instructions)}</p>`:''}<label class="field"><span>Result ${q.mandatory?'(required)':'(optional)'}</span><select data-answer ${q.mandatory?'required':''}><option value="">Choose result</option><option value="Yes">Yes · satisfactory</option><option value="No">No · problem</option></select></label>${q.temperature?`<label class="field"><span>Temperature °C · required ${q.min!==null||q.max!==null?`(acceptable ${q.min===null?'—':e(q.min)} to ${q.max===null?'—':e(q.max)})`:''}</span><input type="number" step="any" data-temperature required></label>`:''}${q.note?'<label class="field"><span>Explanatory note · required</span><textarea data-note maxlength="2000" required></textarea></label>':''}${q.photo?'<label class="field"><span>Photograph · required (PNG, JPEG, GIF or WebP; max 2 MB)</span><input type="file" data-photo accept="image/png,image/jpeg,image/gif,image/webp" required></label>':''}</fieldset>`).join('');
  return `${heading(`${version.kind==='opening'?'Opening':'Closing'} checks`,`Checklist version ${version.version}`)}<form class="card" id="complete-form">${fields}<label class="field"><span>Corrective action · required for a failed check or out-of-range temperature</span><textarea name="corrective_action" maxlength="2000"></textarea></label><div class="toolbar"><button class="btn primary" type="submit">Submit checks</button><button type="button" class="btn" data-action="today">Cancel</button></div></form>`;
}
function fileData(file){return new Promise((resolve,reject)=>{if(!file||file.size>2*1024*1024)return reject(new Error('Photo must be present and no larger than 2 MB.'));if(!['image/png','image/jpeg','image/gif','image/webp'].includes(file.type))return reject(new Error('Choose a PNG, JPEG, GIF or WebP image.'));const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(new Error('Could not read photograph.'));r.readAsDataURL(file);});}
async function submitChecklist(form){
  const v=S.formVersion, area=S.area, qs=v.questions.filter(due), answer={};
  for(let i=0;i<qs.length;i++){
    const q=qs[i], row=form.querySelector(`[data-question="${i}"]`), a={answer:row.querySelector('[data-answer]').value};
    if(q.temperature)a.temperature_c=Number(row.querySelector('[data-temperature]').value);
    if(q.note)a.note=row.querySelector('[data-note]').value;
    if(q.photo)a.photo=await fileData(row.querySelector('[data-photo]').files[0]);
    answer[q.id]=a;
  }
  const saved=await api(`/areas/${encodeURIComponent(area)}/records`,'POST',{activity:v.kind,checklist_version_id:v.id,data:{answers:answer},corrective_action:form.elements.corrective_action.value});
  S.formVersion=null; S.screen='today'; await render();message(`Saved centrally at ${ukTime(saved.submitted_at)}. ${saved.passed?'Passed.':'Problem recorded with corrective action.'}`);
}
async function recordView(area){
  if(!canWrite())throw new Error('This account is read-only.');
  const equipment=(await api(`/areas/${encodeURIComponent(area)}/equipment`)).filter(x=>x.active);
  const options=equipment.map(x=>`<option value="${e(x.id)}">${e(x.name)} · limits ${x.min_c===null?'—':e(x.min_c)} to ${x.max_c===null?'—':e(x.max_c)} °C</option>`).join('');
  return `${heading('New central record','Submitted records are stored on the central development server.')}<section class="card"><h2>Equipment temperature</h2>${equipment.length?`<form id="temperature-form"><label class="field"><span>Equipment</span><select name="equipment" required><option value="">Choose equipment</option>${options}</select></label><label class="field"><span>Temperature °C</span><input name="temperature" type="number" step="any" required></label><label class="field"><span>Corrective action · required if outside the equipment limits</span><textarea name="action" maxlength="2000"></textarea></label><button type="submit" class="btn primary">Save temperature</button></form>`:'<p>No active equipment is configured for this area.</p>'}</section><section class="card"><h2>Other activity · basic development entry</h2><p class="warn">These generic entries do not yet reproduce the existing food-specific forms or their validation. Do not use for real food safety records.</p><form id="activity-form"><label class="field"><span>Activity</span><select name="activity" required><option value="">Choose activity</option>${[['cleaning','Cleaning'],['delivery','Delivery'],['cook','Cooking'],['cool','Cooling'],['reheat','Reheating'],['hothold','Hot holding'],['probe','Probe'],['pest','Pest control'],['training','Training']].map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label><label class="field"><span>Description</span><textarea name="description" maxlength="2000" required></textarea></label><label class="field"><span>Result</span><select name="passed" required><option value="">Choose result</option><option value="yes">Satisfactory</option><option value="no">Problem</option></select></label><label class="field"><span>Corrective action · required if there is a problem</span><textarea name="action" maxlength="2000"></textarea></label><button type="submit" class="btn primary">Save activity</button></form></section>`;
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
  }else{
    for(const [key,value] of Object.entries(data)){
      if(key==='equipment_id')fields.push(['Equipment',equipment.find(x=>x.id===value)?.name||value]);
      else fields.push([key,typeof value==='object'?JSON.stringify(value):String(value)]);
    }
  }
  return fields;
}
function recordHtml(r,versions,equipment){
  const details=detailsOf(r,versions,equipment);
  return `<article class="record-entry"><h3>${e(r.activity)} · ${r.author_status==='unverified_import'?'<span class="bad-t">Unverified import</span>':r.passed?'<span class="pass">Passed</span>':'<span class="bad-t">Problem</span>'}</h3><dl><dt>Submitted</dt><dd>${e(ukTime(r.submitted_at))} UK <small>(${e(r.submitted_at)} UTC)</small></dd><dt>Employee</dt><dd>${e(r.display_name)}${r.author_status==='unverified_import'?' · import operator; original author unverified':''}</dd>${r.original_at?`<dt>Original date</dt><dd>${e(ukTime(r.original_at))} UK · unverified import</dd>`:''}${r.checklist_version!==null?`<dt>Checklist version</dt><dd>${e(r.checklist_version)} · ${e(r.checklist_version_id)}</dd>`:''}${details.map(([k,v,img])=>`<dt>${e(k)}</dt><dd>${img?`<img src="${e(v)}" alt="Attached record photograph">`:e(v)}</dd>`).join('')}<dt>Corrective action</dt><dd>${e(r.corrective_action||'None recorded')}</dd>${(r.corrections||[]).map(c=>`<dt>Linked correction</dt><dd>${e(c.correction)}\nReason: ${e(c.reason)}\n${e(ukTime(c.created_at))} UK · user ${e(c.user_id)}</dd>`).join('')}</dl></article>`;
}
async function recordsView(area,report){
  if(!S.to){S.to=ukToday();S.from=dateMinus(S.to,30);}
  const [records,opening,closing,equipment]=await Promise.all([recordsFor(area,S.from,S.to),api(`/areas/${encodeURIComponent(area)}/checklists/opening`),api(`/areas/${encodeURIComponent(area)}/checklists/closing`),api(`/areas/${encodeURIComponent(area)}/equipment`)]);
  const versions=[...opening,...closing], query=S.query.trim().toLowerCase();
  const selected=query?records.filter(r=>{const values=detailsOf(r,versions,equipment).filter(x=>!x[2]).flat().join(' ');return [r.activity,r.display_name,r.corrective_action,values,...(r.corrections||[]).map(x=>x.correction+' '+x.reason)].join(' ').toLowerCase().includes(query);}):records;
  const filter=`<form id="filter-form" class="card no-print"><div class="filters"><label>From<input type="date" name="from" value="${e(S.from)}" required></label><label>To<input type="date" name="to" value="${e(S.to)}" required></label><label>Search records<input type="search" name="query" value="${e(S.query)}" placeholder="Optional text"></label><button class="btn primary" type="submit">Apply filters</button>${report?'<button class="btn" type="button" data-action="print">Print / save PDF</button>':''}</div></form>`;
  return `${heading(report?'Inspection report':'Central records','Records are filtered by UK calendar dates.')}${filter}<section class="card report-only"><div class="report-heading"><img src="/central-assets/eldwick-logo.webp" alt=""><div><h1>Eldwick Creamery · Food Safety Hub</h1><p>Central development inspection report</p></div></div><p><b>Area:</b> ${e(label(area))} · <b>Period:</b> ${e(S.from)} to ${e(S.to)} (UK)${query?` · <b>Search:</b> ${e(S.query)}`:''}</p><p class="muted">${selected.length} matching record(s). Generated ${e(ukTime(new Date().toISOString()))} UK. Synthetic development data only.</p>${selected.length?selected.map(r=>recordHtml(r,versions,equipment)).join(''):'<p>No records match this selection.</p>'}</section>`;
}
async function selectArea(area){
  if(!S.user?.areas.includes(area))throw new Error('Area not authorised.');
  S.area=area;S.editor=null;S.formVersion=null;S.screen='today';await render();
}
async function action(button){
  const what=button.dataset.action;
  if(what==='logout'){try{await api('/logout','POST');}finally{resetSession();await render();message('Signed out.');}return;}
  if(what==='select-area')return selectArea(button.dataset.area);
  if(what==='refresh')return render();
  if(what==='today'){S.formVersion=null;S.screen='today';return render();}
  if(what==='complete'){
    const area=S.area,kind=button.dataset.kind,versions=await api(`/areas/${encodeURIComponent(area)}/checklists/${kind}`);
    if(area!==S.area)return;
    if(!versions.length)throw new Error('No checklist is published.');
    S.formVersion={...versions[0],area,kind};S.screen='complete';return render();
  }
  if(what==='edit-checklist')return openEditor(button.dataset.kind);
  if(what==='cancel-editor'){S.editor=null;return render();}
  if(what==='add-question'){
    if(S.editor.questions.length>=100)throw new Error('At most 100 questions are allowed.');
    S.editor.questions.push({id:crypto.randomUUID(),text:'',instructions:'',recurrence:'daily',active:true,mandatory:true,temperature:false,note:false,photo:false,min:null,max:null});return render();
  }
  if(what==='move-up'||what==='move-down'){
    const i=Number(button.dataset.index), j=i+(what==='move-up'?-1:1), q=S.editor.questions;
    if(j>=0&&j<q.length)[q[i],q[j]]=[q[j],q[i]];return render();
  }
  if(what==='print'){window.print();return;}
}
document.addEventListener('input',event=>{if(event.target.closest('#editor-form'))updateEditor(event.target);});
document.addEventListener('change',event=>{
  if(event.target.closest('#editor-form'))updateEditor(event.target);
  if(event.target.id==='area-select'){
    if(!event.target.value){S.area='';S.editor=null;S.screen='areas';render();}
    else selectArea(event.target.value).catch(err=>message(err.message,true));
  }
});
document.addEventListener('click',async event=>{
  const nav=event.target.closest('[data-screen]');if(nav){event.preventDefault();S.editor=null;S.formVersion=null;S.screen=nav.dataset.screen;await render();return;}
  const button=event.target.closest('[data-action]');if(!button)return;
  button.disabled=true;try{await action(button);}catch(err){message(err.message,true);}finally{button.disabled=false;}
});
document.addEventListener('submit',async event=>{
  const form=event.target;event.preventDefault(); const button=form.querySelector('[type="submit"]');if(button)button.disabled=true;
  try {
    if(form.id==='login-form'){
      const logged=await api('/login','POST',{email:form.elements.email.value,password:form.elements.password.value});
      form.elements.password.value='';S.token=logged.token;S.user=logged.user;S.area='';S.screen='areas';await render();message('Signed in to the central development server.');
    }else if(form.id==='complete-form')await submitChecklist(form);
    else if(form.id==='temperature-form'||form.id==='activity-form'){
      const temperature=form.id==='temperature-form';
      const payload=temperature?{activity:'temperature',data:{equipment_id:form.elements.equipment.value,temperature_c:form.elements.temperature.valueAsNumber},corrective_action:form.elements.action.value}:{activity:form.elements.activity.value,data:{description:form.elements.description.value,passed:form.elements.passed.value==='yes'},corrective_action:form.elements.action.value};
      const saved=await api(`/areas/${encodeURIComponent(S.area)}/records`,'POST',payload);
      S.screen='today';await render();message(`Saved centrally at ${ukTime(saved.submitted_at)}. ${saved.passed?'Passed.':'Problem recorded with corrective action.'}`);
    }else if(form.id==='editor-form'){
      const ed=S.editor;if(!ed.questions.length)throw new Error('Add at least one question.');
      if(ed.questions.some(q=>q.min!==null&&q.max!==null&&q.min>q.max))throw new Error('Minimum cannot exceed maximum.');
      const out=await api(`/areas/${encodeURIComponent(ed.area)}/checklists/${ed.kind}`,'POST',{base_version:ed.base,questions:ed.questions,change:ed.change});
      S.editor=null;await render();message(`Published checklist version ${out.version}.`);
    }else if(form.id==='filter-form'){
      if(form.elements.from.value>form.elements.to.value)throw new Error('From date must not be after To date.');
      S.from=form.elements.from.value;S.to=form.elements.to.value;S.query=form.elements.query.value;await render();
    }
  }catch(err){message(err.message,true);}finally{if(button)button.disabled=false;}
});
render();
