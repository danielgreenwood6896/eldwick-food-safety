import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {runInNewContext} from 'node:vm';
import {assertPublishedChecklistHistory} from './central_ui_smoke.mjs';

const pageFor = (opening,closing) => {
  const cards=[opening,closing].map(([title,versions])=>({
    querySelector(selector){return selector==='h2'?{textContent:title}:null;},
    querySelectorAll(selector){return selector==='details > summary'?versions.map(text=>({textContent:text})):[];}
  }));
  globalThis.document={querySelectorAll:selector=>selector==='#view section.card'?cards:[]};
  return {evaluate:callback=>Promise.resolve(callback())};
};

test('checklist smoke assertion requires published versions and opening history',async()=>{
  const prior=globalThis.document;
  try {
    await assertPublishedChecklistHistory(pageFor(
      ['Opening checklist',['Version 2 · Today · Revised','Version 1 · Yesterday · Original']],
      ['Closing checklist',['Version 1 · Today · Initial']]
    ));
    await assert.rejects(()=>assertPublishedChecklistHistory(pageFor(
      ['Opening checklist',[]],['Closing checklist',['Version 1 · Today · Initial']]
    )));
    await assert.rejects(()=>assertPublishedChecklistHistory(pageFor(
      ['Opening checklist',['Version 1 · Today · Initial']],
      ['Closing checklist',['Version 1 · Today · Initial']]
    )));
    await assert.rejects(()=>assertPublishedChecklistHistory(pageFor(
      ['Opening checklist',['Version 2 · Today · Revised','Version 1 · Yesterday · Original']],
      ['Closing checklist',[]]
    )));
  } finally {
    if(prior===undefined)delete globalThis.document;
    else globalThis.document=prior;
  }
});

test('task form keeps deadlines optional and scrolls focused controls clear of navigation',async()=>{
  const [script,styles,smoke]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8'),
    readFile(new URL('./central_ui_smoke.mjs',import.meta.url),'utf8')
  ]);
  assert.match(script,/ffield\('deadline','Deadline \(UK local time, optional\)',x\.deadline,'time'\)/);
  assert.match(script,/deadline:form\.elements\.deadline\.value\|\|null/);
  assert.match(script,/<summary>Version \$\{v\.version\}/);
  assert.match(styles,/#view :is\(input,select,textarea\)\{scroll-margin-block-start:5rem;scroll-margin-block-end:1rem\}/);
  assert.match(styles,/#message:not\(:empty\)\{width:fit-content;max-width:calc\(100% - 24px\);margin:12px auto 0/);
  assert.doesNotMatch(styles,/#message:not\(:empty\)\{position:fixed/);
  assert.match(smoke,/\[\[1280,900\],\[768,900\],\[390,844\]\]/);
  assert.match(smoke,/await wait\(\(\)=>document\.querySelector\('#view h1'\)\?\.textContent\.trim\(\)==='Checklists'/);
  assert.match(smoke,/const items=\(await page\.snapshot\(\)\)\.nodes\.filter/);
  assert.match(smoke,/assert\.equal\(items\.length,2,'Expected exactly two enabled checklist editor buttons/);
  assert.match(smoke,/checkDeadlineClearOfSignInNotification\(width,height\)/);
  assert.match(smoke,/message\.textContent\.includes\('Signed in to the central development server\.'\)/);
  assert.match(smoke,/overlaps\(messageBounds,fieldBounds\)\|\|overlaps\(messageBounds,labelBounds\)/);
  assert.match(smoke,/result\.top>=result\.obstruction&&result\.bottom<=result\.height/);
  assert.match(smoke,/title\.value='Synthetic task deadline validation';title\.dispatchEvent/);
  assert.match(smoke,/field\.value='';field\.dispatchEvent/);
  assert.match(smoke,/result\.focused,true/);
  assert.match(smoke,/setTaskDeadline\(''\)/);
  assert.match(smoke,/setTaskDeadline\('09:15'\)/);
  assert.doesNotMatch(smoke,/page\.cdp\('DOM\.focus'/,'Smoke form interactions must avoid the failing CDP focus command.');
});

test('practice login uses compact masked PIN with automatic submission and duplicate protection',async()=>{
  const [script,styles]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8')
  ]);
  assert.match(script,/id="practice-search" type="search"/);
  assert.match(script,/type="password" inputmode="numeric" pattern="\[0-9\]\{4\}" maxlength="4"/);
  assert.match(script,/if\(digits\.length===4\)submitPracticeLogin\(\)/);
  assert.match(script,/form\.dataset\.submitting==='true'/);
  assert.match(script,/S\.practicePin='';pin\.value='';pin\.disabled=false;pin\.focus\(\)/);
  assert.match(styles,/\.practice-accounts\{[^}]*max-height:132px[^}]*overflow-y:auto/);
  assert.doesNotMatch(script,/data-pin-key/);
  assert.doesNotMatch(script,/console\.(log|info|debug).*practicePin/i);
});

test('demo login selects separate identities and submits the entered password',async()=>{
  const script=await readFile(new URL('../../js/central.js',import.meta.url),'utf8');
  for(const name of ['Marlon','Louisa']){
    const listeners={};
    const classes=()=>({toggle(){},contains(){return false;}});
    const nodes={
      '#view':{innerHTML:''},'#account':{innerHTML:''},'#nav':{innerHTML:'',hidden:true},
      '#message':{textContent:'',className:''},'.brand small':{textContent:''},'.prototype':{hidden:false},
      '#selected-demo-name':{textContent:''},'#demo-password-fields':{hidden:true},
    };
    const password={value:'',focus(){this.focused=true;}};
    const submit={disabled:false};
    const form={id:'demo-login-form',dataset:{},elements:{password},classList:classes(),
      querySelector:()=>submit};
    nodes['#demo-login-form']=form;
    const buttons=['Marlon','Louisa'].map(value=>({
      dataset:{demoName:value},classList:classes(),setAttribute(key,state){this[key]=state;},
      closest(selector){return selector==='[data-demo-name]'?this:null;}
    }));
    const calls=[];
    let releaseLogin;
    const document={
      body:{dataset:{demoReadOnly:'true'},classList:classes()},
      querySelector:selector=>nodes[selector],
      querySelectorAll:selector=>selector==='[data-demo-name]'?buttons:[],
      addEventListener:(type,handler)=>{listeners[type]=handler;}
    };
    const fetch=async(url,options)=>{
      calls.push({url,options});
      if(JSON.parse(options.body).password==='wrong password'){
        return {ok:false,status:401,json:async()=>({error:'Invalid credentials'})};
      }
      await new Promise(resolve=>{releaseLogin=resolve;});
      return {ok:true,status:200,json:async()=>({token:'test-token',user:{display_name:name,role:'eho',areas:[],demo_read_only:true}})};
    };
    runInNewContext(script,{document,fetch,URLSearchParams,Intl,Date,console,
      setTimeout:()=>0,clearTimeout(){}});
    assert.match(nodes['#view'].innerHTML,/data-demo-name="Marlon"/);
    assert.match(nodes['#view'].innerHTML,/data-demo-name="Louisa"/);
    assert.match(nodes['#view'].innerHTML,/id="demo-password-fields" hidden/);
    assert.match(nodes['#view'].innerHTML,/name="password" type="password"/);
    assert.doesNotMatch(nodes['#view'].innerHTML,/CENTRAL DEVELOPMENT|practice-pin-form|reset-password-form/);
    assert.equal(nodes['.prototype'].hidden,true);
    assert.equal(calls.length,0);
    const chosen=buttons.find(button=>button.dataset.demoName===name);
    const other=buttons.find(button=>button!==chosen);
    await listeners.click({target:other});
    password.value='discard on account change';
    await listeners.click({target:chosen});
    assert.equal(nodes['#demo-password-fields'].hidden,false);
    assert.equal(nodes['#selected-demo-name'].textContent,`${name}'s password`);
    assert.equal(chosen['aria-pressed'],'true');
    assert.equal(password.focused,true);
    assert.equal(password.value,'');
    password.value='wrong password';
    await listeners.submit({target:form,preventDefault(){}});
    assert.equal(nodes['#message'].textContent,'Invalid credentials');
    assert.equal(password.value,'');
    password.value='fictional password';
    const pending=listeners.submit({target:form,preventDefault(){}});
    await listeners.submit({target:form,preventDefault(){}});
    await listeners.click({target:other});
    assert.equal(form.dataset.email,`${name.toLowerCase()}-demo@example.test`);
    assert.equal(calls.length,2);
    assert.equal(calls[1].url,'/api/login');
    assert.deepEqual(JSON.parse(calls[1].options.body),{email:`${name.toLowerCase()}-demo@example.test`,password:'fictional password'});
    releaseLogin();
    await pending;
    assert.equal(password.value,'');
    assert.match(nodes['#view'].innerHTML,/Choose your area/);
  }
});

test('opening and closing checklists are separate collapsible workflow sections',async()=>{
  const [script,styles]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8')
  ]);
  assert.match(script,/diary-check-section/);
  assert.match(script,/data-check-kind="\$\{e\(kind\)\}"/);
  assert.match(script,/const open=kind==='opening'/);
  assert.match(script,/Not started/);
  assert.match(script,/In progress/);
  assert.match(script,/updateChecklistProgress/);
  assert.match(styles,/\.diary-check-heading\{display:flex/);
});

test('daily checklists use one inline completion form with opt-in exception details',async()=>{
  const [script,smoke]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('./central_deli_diary_smoke.mjs',import.meta.url),'utf8')
  ]);
  assert.match(script,/data-action="checklist-toggle-complete"/);
  assert.match(script,/data-action="checklist-mark-all"/);
  assert.match(script,/class="diary-exception-fields" hidden/);
  assert.match(script,/name="report_problem">Report a Problem/);
  assert.match(script,/>Complete Checks<\/button>/);
  assert.match(script,/Measured temperature \(°C\) · required/);
  assert.match(script,/review or edit it before submitting/);
  assert.match(script,/setExceptionVisibility\(event\.target\.form,event\.target\.checked\)/);
  assert.match(smoke,/completeChecklist\('opening'\)/);
  assert.match(smoke,/completeChecklist\('closing'\)/);
});

test('mobile shell has a compact sticky header and non-clipped navigation',async()=>{
  const [appStyles,centralStyles]=await Promise.all([
    readFile(new URL('../../css/app.css',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8')
  ]);
  assert.match(appStyles,/header\{position:sticky;top:0;z-index:10;min-height:64px/);
  assert.match(appStyles,/nav\{top:64px\}/);
  assert.match(appStyles,/padding:10px 10px 44px/);
  assert.match(appStyles,/nav a\{[^}]*overflow:hidden;text-overflow:ellipsis;white-space:nowrap/);
  assert.match(appStyles,/--brand:#25a9b2/);
  assert.match(centralStyles,/\.practice-login\{[^}]*height:calc\(100dvh - 112px\)/);
});

test('licensing tools are Bistro-scoped with gated incident fields and archived register exports',async()=>{
  const [script,styles]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8')
  ]);
  assert.match(script,/S\.area==='bistro-foh'\?\[\['licensing','Licensing & Incidents'\]\]/);
  assert.match(script,/S\.screen==='licensing'&&area==='bistro-foh'/);
  assert.match(script,/id="licensing-incident-fields" hidden/);
  assert.match(script,/event\.target\.value==='failed'\|\|event\.target\.value==='unable_to_verify'/);
  assert.match(script,/sale\.value='refused'/);
  assert.match(script,/data-licensing-category/);
  assert.match(script,/id="licensing-filter-form"/);
  assert.match(script,/licensing_age_register/);
  assert.match(script,/Home Office section 182 statutory guidance/);
  assert.match(script,/digital identity methods require an explicit approved policy/i);
  assert.match(script,/S\.licensingFilters=/);
  assert.match(styles,/\.licensing-categories\{display:flex;flex-wrap:wrap/);
});

test('Creamery makesheets are area-scoped, recipe-specific, traceable and archivable',async()=>{
  const [script,styles]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8')
  ]);
  assert.match(script,/S\.area==='creamery'\?\[\['makesheets','Makesheets & Batches'\]\]/);
  assert.match(script,/S\.screen==='makesheets'&&area==='creamery'/);
  assert.match(script,/api\('\/areas\/creamery\/makesheet-templates'\)/);
  assert.match(script,/id="creamery-template-form"/);
  assert.match(script,/id="batch-recipe-template"/);
  assert.match(script,/name="milk_lot"/);
  assert.match(script,/data-actual-lot/);
  assert.match(script,/actual-temperature/);
  assert.match(script,/name="number_of_cheeses"/);
  assert.match(script,/data-document-type="creamery_makesheet"/);
  assert.match(script,/creamery-batch-review-form/);
  assert.match(script,/details class="batch-stage"/);
  assert.match(script,/details class="batch-ingredient"/);
  assert.match(script,/function hydrateBatchCorrectionForms/);
  assert.match(script,/name="correction_reason"/);
  assert.match(script,/if\(S\.screen==='makesheets'\)hydrateBatchCorrectionForms\(\)/);
  assert.match(styles,/\.creamery-makesheets/);
});

test('completed checklist answers are readable to staff with technical details restricted to managers',async()=>{
  const [script,styles,smoke]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8'),
    readFile(new URL('./central_deli_diary_smoke.mjs',import.meta.url),'utf8')
  ]);
  const completed=script.slice(script.indexOf('function completedChecklistHtml'),script.indexOf('function operationalRecordText'));
  assert.match(script,/<summary>View completed checks<\/summary>/);
  assert.match(completed,/Recorded by \$\{e\(record\.display_name\)\} · \$\{e\(ukTime\(record\.submitted_at\)\)\}/);
  assert.match(completed,/✓ Done/);
  assert.match(completed,/Needs attention/);
  assert.match(completed,/Corrective action/);
  assert.match(completed,/auditDetailsHtml\(record\)/);
  assert.match(script,/function auditDetailsHtml\(record\)\{\s*if\(!isManager\(\)\)return ''/);
  assert.doesNotMatch(completed,/Submitted|Checklist version|UTC|record\.checklist_version\b/);
  assert.match(styles,/\.completed-check-description\{display:block;max-width:100%;overflow-wrap:anywhere/);
  assert.match(smoke,/checkCompletedLayout\(390,844\)/);
  assert.match(smoke,/Staff must not receive audit details/);
  assert.match(smoke,/Authorised managers must be able to open audit details/);
});

test('Deli fridge readings use an accessible tenth-degree wheel with direct-entry fallback',async()=>{
  const [script,operations,styles,smoke]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('../../server/operations.py',import.meta.url),'utf8'),
    readFile(new URL('../../css/central.css',import.meta.url),'utf8'),
    readFile(new URL('./central_deli_diary_smoke.mjs',import.meta.url),'utf8')
  ]);
  const picker=script.slice(script.indexOf('function temperaturePicker'),script.indexOf('function addDictationControls'));
  assert.match(picker,/role="spinbutton"/);
  assert.match(picker,/accessibleValue=initial===null\?'No temperature selected'/);
  assert.match(picker,/aria-valuetext="\$\{accessibleValue\}"/);
  assert.match(picker,/data-temperature-step="-10"/);
  assert.match(picker,/data-temperature-step="10"/);
  assert.match(picker,/step="0\.1" inputmode="decimal" name="temperature"/);
  assert.match(script,/function stepTemperature\(form,steps\)/);
  assert.match(script,/Math\.abs\(temperature\*10-Math\.round\(temperature\*10\)\)>1e-8/);
  assert.match(script,/temperaturePicker\(lastTemperature\)/);
  assert.match(script,/name="confirm_current_reading" required/);
  assert.match(script,/I have just taken this reading from the thermometer/);
  assert.match(script,/if\(!form\.elements\.confirm_current_reading\.checked\)throw new Error/);
  assert.match(script,/form\.elements\.confirm_current_reading\.checked=false/);
  assert.match(operations,/@operations\.get\('\/areas\/<area>\/equipment\/<ident>\/latest-temperature'\)/);
  assert.match(operations,/area_id=\? AND activity='temperature' AND equipment_id=\? ORDER BY submitted_at DESC,id DESC/);
  assert.match(operations,/if number\(value\): return jsonify\(\{'temperature_c':value\}\)/);
  assert.match(styles,/\.temperature-wheel\{[^}]*touch-action:none/);
  assert.match(smoke,/setTemperature\(-0\.1\)/);
  assert.match(smoke,/Out-of-range readings must show the existing safety warning/);
  assert.match(smoke,/A previous value cannot be saved as a new reading without confirmation/);
  assert.match(smoke,/Prefilling the previous reading must not create another record/);
});

test('smoke covers safe question removal and stale proposal refresh',async()=>{
  const [script,smoke]=await Promise.all([
    readFile(new URL('../../js/central.js',import.meta.url),'utf8'),
    readFile(new URL('./central_ui_smoke.mjs',import.meta.url),'utf8')
  ]);
  assert.match(script,/data-action="remove-question"/);
  assert.match(script,/historical versions and completed records remain unchanged/i);
  assert.match(script,/if\(err\.status!==409\)throw err;await render\(\);message\('This proposal changed while you were reviewing it/);
  assert.match(script,/error\.status=response\.status/);
  assert.match(script,/if\(!isManager\(\)\)throw new Error\('Only authorised managers can remove checklist questions\.'/);
  assert.match(smoke,/resolveAsAdmin\(proposalId,'approved'/);
  assert.match(smoke,/decisionCount:item\?\.decision===decision\?1:0/);
  assert.match(smoke,/resolveAsAdmin\(removalProposalId,'rejected'/);
  assert.match(smoke,/await removeQuestion\(0\)/);
  assert.match(smoke,/document\.querySelectorAll\('\[data-action=remove-question\]'\)\.length\),0\)/);
});
