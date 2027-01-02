// Synthetic browser smoke test. Pass a provisioned Browser Use page and credentials
// produced by central_ui_fixture.py; this file does not launch a browser.
import assert from 'node:assert/strict';

export async function assertPublishedChecklistHistory(page) {
  const versions=await page.evaluate(()=>{
    const cards=[...document.querySelectorAll('#view section.card')];
    const summaries=title=>{
      const card=cards.find(item=>item.querySelector('h2')?.textContent.trim()===title);
      return card?[...card.querySelectorAll('details > summary')].map(item=>item.textContent.trim()):null;
    };
    return {opening:summaries('Opening checklist'),closing:summaries('Closing checklist')};
  });
  assert.ok(versions.opening?.length>=2&&versions.opening.every(text=>/^Version \d+\b/.test(text)),'Expected published opening versions and their history');
  assert.ok(versions.closing?.length>=1&&versions.closing.every(text=>/^Version \d+\b/.test(text)),'Expected a published closing checklist version');
}

export async function runCentralUiSmoke({page, passwords, url}) {
  async function node(role,name) {
    const matches=(await page.snapshot()).nodes.filter(n=>n.role===role && n.name===name && !n.disabled);
    assert.equal(matches.length,1,`Expected one ${role}: ${name}`); return matches[0].id;
  }
  async function click(role,name) {
    const id=await node(role,name);await page.cdp('DOM.scrollIntoViewIfNeeded',{backendNodeId:id});
    const q=(await page.cdp('DOM.getBoxModel',{backendNodeId:id})).model.content;
    await page.clickAt((q[0]+q[2]+q[4]+q[6])/4,(q[1]+q[3]+q[5]+q[7])/4);
  }
  async function fill(role,name,value) {
    await node(role,name);
    await page.evaluate(({name,value})=>{
      const matches=[...document.querySelectorAll('input,textarea')].filter(field=>[...(field.labels||[])].some(label=>label.textContent.trim()===name));
      if(matches.length!==1)throw new Error(`Expected one labeled field: ${name}`);
      const field=matches[0];
      if(field.disabled||!field.getClientRects().length)throw new Error(`Field is not available: ${name}`);
      field.focus({preventScroll:true});field.value=value;
      field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
    },{name,value});
  }
  async function wait(fn){
    await page.waitFor(fn,null,{timeoutMs:10000});
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  }
  async function setTaskDeadline(value){
    const saved=await page.evaluate(v=>{
      const field=document.querySelector('#task-form [name=deadline]');
      if(!field||field.disabled||!field.getClientRects().length)throw new Error('Task deadline field is not ready.');
      field.value=v;field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));return field.value;
    },value);
    assert.equal(saved,value,'Task deadline must be set explicitly before submission.');
  }
  async function setQuestionField(index,property,value){
    await page.evaluate(({index,property,value})=>{
      const field=document.querySelector(`#editor-form [data-q="${index}"][data-prop="${property}"]`);
      if(!field||field.disabled||!field.getClientRects().length)throw new Error(`Checklist question ${index} field ${property} is not ready.`);
      if(field.type==='checkbox')field.checked=Boolean(value);else field.value=String(value);
      field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
    },{index,property,value});
  }
  async function clickRecordAction(text,action){
    await page.evaluate(({text,action})=>{
      const card=[...document.querySelectorAll('.record-entry')].find(item=>item.innerText.includes(text));
      const button=card?.querySelector(`[data-action="${action}"]`);
      if(!button||button.disabled||!button.getClientRects().length)throw new Error(`No available ${action} action for ${text}`);
      button.click();
    },{text,action});
  }
  async function removeQuestion(index){
    const before=await page.evaluate(()=>document.querySelectorAll('#editor-form [data-action=remove-question]').length);
    const confirmation=await page.evaluate(i=>{
      window.confirm=text=>{window.__lastQuestionRemovalConfirmation=text;return true;};
      const button=document.querySelector(`#editor-form [data-action=remove-question][data-index="${i}"]`);
      if(!button||button.disabled||!button.getClientRects().length)throw new Error(`Question ${i} cannot be removed.`);
      button.click();return window.__lastQuestionRemovalConfirmation;
    },index);
    assert.match(confirmation,/not deactivation.*historical.*independent approval/i);
    await wait(()=>!!document.querySelector('#editor-form')&&document.querySelectorAll('#editor-form [data-action=remove-question]').length===before-1);
  }
  async function openChecklistEditor(){
    await wait(()=>document.querySelector('#view h1')?.textContent.trim()==='Checklists'
      &&document.querySelectorAll('#view section.card').length>=2
      &&[...document.querySelectorAll('#view button[data-action=edit-checklist]')]
        .filter(button=>!button.disabled&&button.getClientRects().length).length>=2);
    const items=(await page.snapshot()).nodes.filter(n=>n.role==='button'&&n.name==='Edit and publish new version'&&!n.disabled);
    assert.equal(items.length,2,'Expected exactly two enabled checklist editor buttons after Checklists finished loading');
    await page.cdp('DOM.scrollIntoViewIfNeeded',{backendNodeId:items[0].id});
    const bounds=(await page.cdp('DOM.getBoxModel',{backendNodeId:items[0].id})).model.content;
    await page.clickAt((bounds[0]+bounds[2]+bounds[4]+bounds[6])/4,(bounds[1]+bounds[3]+bounds[5]+bounds[7])/4);
    await wait(()=>!!document.querySelector('#editor-form'));
  }
  async function resolveAsAdmin(proposalId,decision,note){
    return page.evaluate(async({proposalId,decision,note,password})=>{
      const login=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:'admin@example.test',password})});
      if(!login.ok)throw new Error(`Independent reviewer login failed (${login.status}).`);
      const token=(await login.json()).token,headers={Authorization:'Bearer '+token};
      const before=await fetch('/api/areas/deli/checklist-proposals',{headers});
      const beforeStatus=(await before.json()).find(item=>item.id===proposalId)?.status;
      const response=await fetch(`/api/areas/deli/checklist-proposals/${encodeURIComponent(proposalId)}/decision`,{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify({decision,note})});
      const latest=await fetch('/api/areas/deli/checklist-proposals',{headers});
      const item=(await latest.json()).find(entry=>entry.id===proposalId);
      return {beforeStatus,status:response.status,decisionCount:item?.decision===decision?1:0,latestStatus:item?.status};
    },{proposalId,decision,note,password:passwords.admin});
  }
  async function checkInvalidFieldAtViewport(width,height){
    await page.cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<=600});
    const result=await page.evaluate(async()=>{
      const field=document.querySelector('#task-form [name=deadline]'),form=document.querySelector('#task-form'),nav=document.querySelector('#nav');
      const title=form.elements.title;
      title.value='Synthetic task deadline validation';title.dispatchEvent(new Event('input',{bubbles:true}));
      field.value='';field.dispatchEvent(new Event('input',{bubbles:true}));
      field.setCustomValidity('Synthetic layout check');form.requestSubmit();
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      const bounds=field.closest('label').getBoundingClientRect(),navBounds=nav.getBoundingClientRect();
      const obstruction=getComputedStyle(nav).position==='sticky'&&navBounds.bottom>0?navBounds.bottom:0;
      const result={top:bounds.top,bottom:bounds.bottom,obstruction,height:innerHeight,focused:document.activeElement===field,invalid:field.matches(':invalid')};
      field.setCustomValidity('');
      return result;
    });
    assert.equal(result.invalid,true,`Deadline must be the invalid field at ${width}px`);
    assert.equal(result.focused,true,`Invalid deadline must receive focus at ${width}px`);
    assert.ok(result.top>=result.obstruction&&result.bottom<=result.height,`Invalid deadline field must remain visible at ${width}px`);
  }
  async function checkDeadlineClearOfSignInNotification(width,height){
    await page.cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<=600});
    const result=await page.evaluate(async()=>{
      window.scrollTo(0,0);
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      const message=document.querySelector('#message'),field=document.querySelector('#task-form [name=deadline]');
      const label=field?.closest('label'),messageBounds=message?.getBoundingClientRect();
      const fieldBounds=field?.getBoundingClientRect(),labelBounds=label?.getBoundingClientRect();
      const overlaps=(a,b)=>a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;
      return {
        announced:message?.getAttribute('role')==='status'&&message.textContent.includes('Signed in to the central development server.'),
        messageVisible:!!message?.getClientRects().length&&getComputedStyle(message).visibility==='visible',
        overlap:!!(messageBounds&&fieldBounds&&labelBounds&&(overlaps(messageBounds,fieldBounds)||overlaps(messageBounds,labelBounds))),
        fieldVisible:!!fieldBounds&&fieldBounds.top>=0&&fieldBounds.bottom<=innerHeight,
        labelVisible:!!labelBounds&&labelBounds.top>=0&&labelBounds.bottom<=innerHeight
      };
    });
    assert.equal(result.announced,true,'Sign-in notification must retain its accessible status announcement');
    assert.equal(result.messageVisible,true,`Sign-in notification must be visible at ${width}px`);
    assert.equal(result.overlap,false,`Sign-in notification must not cover the deadline field or label at ${width}px`);
    assert.equal(result.fieldVisible&&result.labelVisible,true,`Deadline field and label must remain visible at ${width}px`);
  }
  async function signIn(role){
    await wait(()=>!!document.querySelector('#login-form'));
    await fill('textbox','Email',role+'@example.test');await fill('textbox','Password',passwords[role]);
    await click('button','Sign in');await wait(()=>!!document.querySelector('#area-select')||!!document.querySelector('[data-action=select-area]'));
  }
  async function signOut(){await click('button','Log out');await wait(()=>!!document.querySelector('#login-form'));}
  async function deli(){
    if(await page.evaluate(()=>document.querySelector('#area-select')?.value!=='deli')
      &&await page.evaluate(()=>!!document.querySelector('[data-action=select-area]')))await click('button','The Deli Open area →');
    await wait(()=>document.querySelector('#view h1')?.textContent.trim()==="Today's Diary");
  }
  async function nav(name){
    if(['Report','Records & Reports'].includes(name)){await click('link','Records & Reports');return;}
    const titles={'Checklists':'Safe methods & checklists','Approvals':'Safety approvals'};
    await click('link','Administration');
    await wait(()=>document.querySelector('#view h1')?.textContent.trim()==='Administration');
    const target=titles[name]||name;
    await click('link',target);
  }
  async function markChecklist(kind,checked){
    await page.evaluate(({kind,checked})=>{
      const form=document.querySelector(`.checklist-entry-form[data-kind="${kind}"]`);
      const field=form?.querySelector('[data-answer]');
      if(!field)throw new Error(`Missing ${kind} checklist`);
      field.checked=checked;field.dispatchEvent(new Event('change',{bubbles:true}));
    },{kind,checked});
  }
  async function reportChecklistProblem(kind){
    await page.evaluate(kind=>{
      const input=document.querySelector(`.checklist-entry-form[data-kind="${kind}"] [name=report_problem]`);
      if(!input)throw new Error(`Missing ${kind} problem option`);
      input.checked=true;input.dispatchEvent(new Event('change',{bubbles:true}));
    },kind);
  }
  async function measureChecklist(kind,value){
    await page.evaluate(({kind,value})=>{
      const field=document.querySelector(`.checklist-entry-form[data-kind="${kind}"] [data-temperature]`);
      if(!field)throw new Error(`Missing required ${kind} measurement`);
      field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));
    },{kind,value});
  }
  async function submitDone(kind){
    const bounds=await page.evaluate(kind=>{
      const button=document.querySelector(`.checklist-entry-form[data-kind="${kind}"] [type=submit]`);
      const rect=button?.getBoundingClientRect();
      if(!rect||!button.getClientRects().length)throw new Error(`Missing visible ${kind} Complete Checks button`);
      return {x:rect.left+rect.width/2,y:rect.top+rect.height/2};
    },kind);
    await page.clickAt(bounds.x,bounds.y);
    await wait(()=>!document.querySelector(`.checklist-entry-form[data-kind="${kind}"]`));
  }

  await page.goto(url);await wait(()=>!!document.querySelector('#login-form'));await signIn('staff');
  await deli();assert.equal(await page.evaluate(()=>document.querySelector('#area-select')?.value),'deli');
  assert.equal(await page.evaluate(()=>document.querySelector('.checklist-entry-form .diary-exception-fields').hidden),true);
  await markChecklist('opening',false);await measureChecklist('opening','4');await reportChecklistProblem('opening');
  await fill('textbox','Immediate corrective action *','Synthetic action one');
  await fill('textbox','What went wrong? *','Fictional opening check failed.');
  await fill('textbox','Affected food or equipment (enter “None known” if none) *','Synthetic Deli work area.');
  await fill('textbox','Follow-up / next step *','Manager recheck completed.');
  await submitDone('opening');
  await markChecklist('closing',true);await measureChecklist('closing','4');await submitDone('closing');
  await signOut();await signIn('manager');await deli();await nav('Tasks');await wait(()=>!!document.querySelector('#task-form'));
  assert.equal(await page.evaluate(()=>document.querySelector('#task-form [name=deadline]').required),false);
  for(const [width,height] of [[1280,900],[768,900],[390,844]])await checkDeadlineClearOfSignInNotification(width,height);
  for(const [width,height] of [[1280,900],[768,900],[390,844]])await checkInvalidFieldAtViewport(width,height);
  await page.cdp('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
  await fill('textbox','Task title','Synthetic undated task');await setTaskDeadline('');await click('button','Create task');
  await wait(()=>document.body.innerText.includes('Synthetic undated task')&&document.body.innerText.includes('not set'));
  await click('button','Edit');await wait(()=>!!document.querySelector('#task-form'));
  await wait(()=>document.querySelector('#task-form [name=deadline]')?.value==='');
  await fill('textbox','Task title','Synthetic renamed undated task');await setTaskDeadline('');await click('button','Save task');
  await wait(()=>document.body.innerText.includes('Synthetic renamed undated task')&&document.body.innerText.includes('not set'));
  await fill('textbox','Task title','Synthetic dated task');await setTaskDeadline('09:15');await click('button','Create task');
  await wait(()=>document.body.innerText.includes('Synthetic dated task')&&document.body.innerText.includes('due 09:15 UK'));
  await clickRecordAction('Synthetic dated task','task-edit');await wait(()=>!!document.querySelector('#task-form'));
  await wait(()=>document.querySelector('#task-form [name=deadline]')?.value==='09:15');
  await fill('textbox','Task title','Synthetic renamed dated task');await click('button','Save task');
  await wait(()=>document.body.innerText.includes('Synthetic renamed dated task')&&document.body.innerText.includes('due 09:15 UK'));
  await nav('Records & Reports');
  await wait(()=>document.body.innerText.includes('Synthetic action one'));
  assert.ok((await page.evaluate(()=>document.body.innerText)).includes('Synthetic staff'));
  await nav('Checklists');await wait(()=>!!document.querySelector('[data-action=edit-checklist]'));
  await openChecklistEditor();
  await setQuestionField(0,'text','Synthetic revised temperature check');await setQuestionField(0,'temperature',true);
  await setQuestionField(0,'min','0');await setQuestionField(0,'max','5');
  await setQuestionField(1,'mandatory',false);await setQuestionField(1,'text','Fictional optional replacement question');
  await fill('textbox','Describe this change','Synthetic version two');await click('button','Publish new version');
  await wait(()=>!document.querySelector('#editor-form')&&document.body.innerText.includes('Draft saved'));
  await nav('Approvals');await wait(()=>document.body.innerText.includes('DRAFT'));
  await click('button','Submit for approval');await wait(()=>document.body.innerText.includes('PENDING'));
  await signOut();await signIn('reviewer');await deli();await nav('Approvals');
  await wait(()=>document.querySelectorAll('[data-action=proposal-decision][data-decision=approved]').length===1);
  await page.evaluate(()=>{window.prompt=()=> 'Synthetic independent approval';});
  const proposalId=await page.evaluate(()=>document.querySelector('[data-action=proposal-decision][data-decision=approved]').dataset.id);
  const firstDecision=await resolveAsAdmin(proposalId,'approved','Synthetic independent approval');
  assert.deepEqual(firstDecision,{beforeStatus:'pending',status:201,decisionCount:1,latestStatus:'approved'});
  await click('button','Approve');
  await wait(()=>document.body.innerText.includes('APPROVED')&&document.querySelectorAll('[data-action=proposal-decision]').length===0);
  assert.match(await page.evaluate(()=>document.querySelector('#message').textContent),/proposal changed.*latest status.*no decision was resubmitted/i);
  await signOut();await signIn('staff');await deli();
  await fill('spinbutton','Measured temperature (°C) *','8');
  await page.evaluate(()=>{const input=document.querySelector('.temperature-form [name=report_problem]');input.checked=true;input.dispatchEvent(new Event('change',{bubbles:true}));});
  await fill('textbox','Immediate corrective action *','Synthetic action two');
  await fill('textbox','What went wrong? *','Fictional checklist temperature outside limit.');
  await fill('textbox','Affected food or equipment (enter “None known” if none) *','Synthetic Deli fridge.');
  await fill('textbox','Follow-up / next step *','Manager recheck completed.');
  await click('button','Save reading');
  await wait(()=>[...document.querySelectorAll('.temperature-card p.fail')].some(item=>item.textContent.includes('8 °C')));
  assert.equal(await page.evaluate(()=>document.querySelector('[data-screen=admin]')),null);
  assert.equal(await page.evaluate(()=>document.querySelectorAll('[data-action=remove-question]').length),0);
  await signOut();await signIn('manager');await deli();await nav('Checklists');await openChecklistEditor();
  await removeQuestion(0);
  await fill('textbox','Describe this change','Synthetic mandatory question removal');
  await click('button','Publish new version');await wait(()=>!document.querySelector('#editor-form')&&document.body.innerText.includes('Draft saved'));
  await nav('Approvals');await wait(()=>document.body.innerText.includes('DRAFT'));
  await click('button','Submit for approval');await wait(()=>document.body.innerText.includes('PENDING'));
  await signOut();await signIn('reviewer');await deli();await nav('Approvals');
  await wait(()=>document.querySelectorAll('[data-action=proposal-decision][data-decision=rejected]').length===1);
  const removalProposalId=await page.evaluate(()=>document.querySelector('[data-action=proposal-decision][data-decision=rejected]').dataset.id);
  assert.deepEqual(await resolveAsAdmin(removalProposalId,'rejected','Synthetic independent rejection'),{beforeStatus:'pending',status:201,decisionCount:1,latestStatus:'rejected'});
  await click('button','Reject');await wait(()=>document.body.innerText.includes('REJECTED'));
  await wait(()=>document.querySelectorAll('[data-action=proposal-decision]').length===0);
  assert.match(await page.evaluate(()=>document.querySelector('#message').textContent),/proposal changed.*latest status.*no decision was resubmitted/i);
  await signOut();await signIn('manager');await deli();await nav('Checklists');await openChecklistEditor();
  await removeQuestion(0);
  await fill('textbox','Describe this change','Synthetic mandatory question removal resubmission');
  await click('button','Publish new version');await wait(()=>!document.querySelector('#editor-form')&&document.body.innerText.includes('Draft saved'));
  await nav('Approvals');await wait(()=>document.body.innerText.includes('DRAFT'));
  await click('button','Submit for approval');await wait(()=>document.body.innerText.includes('PENDING'));
  await signOut();await signIn('reviewer');await deli();await nav('Approvals');
  await wait(()=>document.querySelectorAll('[data-action=proposal-decision][data-decision=approved]').length===1);
  await click('button','Approve');await wait(()=>document.querySelectorAll('[data-action=proposal-decision]').length===0&&document.body.innerText.includes('APPROVED'));
  await signOut();await signIn('eho');await deli();
  assert.equal(await page.evaluate(()=>document.querySelectorAll('.checklist-entry-form').length),0);
  await nav('Records & Reports');await wait(()=>document.body.innerText.includes('Synthetic action two'));
  const text=await page.evaluate(()=>document.body.innerText);
  for(const wanted of ['Synthetic action one','Synthetic action two','Fictional readiness check','Synthetic staff','Checklist version']) assert.ok(text.includes(wanted),wanted);
  const pdf=await page.cdp('Page.printToPDF',{printBackground:true});assert.ok(pdf.data.length>1000);
  await signOut();
  return {staff:'undated and dated task edits, checklist completion',manager:'checklist removal proposal, rejection and approval',reviewer:'stale 409 refreshed without resubmission',eho:'read-only UI and printable cross-user report',pdfBytes:Buffer.from(pdf.data,'base64').length};
}
