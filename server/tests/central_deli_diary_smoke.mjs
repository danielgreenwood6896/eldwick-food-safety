// Browser Use handover for the Deli daily diary; this module does not launch a browser.
import assert from 'node:assert/strict';

export async function runDeliDiarySmoke({page,passwords,url}) {
  let clicks=0, fields=0;
  const started=Date.now();
  async function wait(fn) {
    await page.waitFor(fn,null,{timeoutMs:10000});
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  }
  async function click(role,name) {
    const matches=(await page.snapshot()).nodes.filter(node=>node.role===role&&node.name===name&&!node.disabled);
    assert.equal(matches.length,1,`Expected one enabled ${role}: ${name}`);
    const id=matches[0].id;
    await page.cdp('DOM.scrollIntoViewIfNeeded',{backendNodeId:id});
    const bounds=(await page.cdp('DOM.getBoxModel',{backendNodeId:id})).model.content;
    await page.clickAt((bounds[0]+bounds[2]+bounds[4]+bounds[6])/4,(bounds[1]+bounds[3]+bounds[5]+bounds[7])/4);
    clicks++;
  }
  async function fill(label,value) {
    const result=await page.evaluate(({label,value})=>{
      const inputs=[...document.querySelectorAll('input,textarea')].filter(field=>[...(field.labels||[])].some(item=>item.textContent.trim()===label));
      if(inputs.length!==1||inputs[0].disabled||!inputs[0].getClientRects().length)throw new Error(`Expected one visible enabled field: ${label}`);
      inputs[0].focus({preventScroll:true});inputs[0].value=value;
      inputs[0].dispatchEvent(new Event('input',{bubbles:true}));inputs[0].dispatchEvent(new Event('change',{bubbles:true}));
      return true;
    },{label,value});
    assert.equal(result,true);fields++;
  }
  async function select(label,value) {
    await page.evaluate(({label,value})=>{
      const matches=[...document.querySelectorAll('select')].filter(field=>[...(field.labels||[])].some(item=>item.textContent.trim()===label));
      if(matches.length!==1||matches[0].disabled||!matches[0].getClientRects().length)throw new Error(`Expected one visible enabled selection: ${label}`);
      matches[0].value=value;matches[0].dispatchEvent(new Event('change',{bubbles:true}));
    },{label,value});
    fields++;
  }
  async function markChecklist(kind) {
    await page.evaluate(kind=>{
      const form=document.querySelector(`.checklist-entry-form[data-kind="${kind}"]`);
      const required=form?.querySelector('[data-mandatory=true]');
      if(!required)throw new Error(`Expected a required ${kind} check`);
      required.checked=true;required.dispatchEvent(new Event('change',{bubbles:true}));
    },kind);
    fields++;
  }
  async function measureChecklist(kind,value) {
    await page.evaluate(({kind,value})=>{
      const field=document.querySelector(`.checklist-entry-form[data-kind="${kind}"] [data-temperature]`);
      if(!field)throw new Error(`Expected a required ${kind} measurement`);
      field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));
    },{kind,value});
    fields++;
  }
  async function setTemperature(value) {
    let remaining=Math.round(Number(value)*10);
    if(!Number.isInteger(remaining))throw new Error('Temperature smoke values must use tenths of a degree.');
    const current=await page.evaluate(()=>{
      const input=document.querySelector('.temperature-form')?.elements.temperature;
      return input?.value===''||!input?0:Math.round(input.valueAsNumber*10);
    });
    remaining-=current;
    const degrees=Math.trunc(remaining/10),tenths=remaining-degrees*10;
    const repeat=async(name,count)=>{for(let i=0;i<Math.abs(count);i++)await click('button',name);};
    await repeat(degrees<0?'Decrease temperature by 1 degree':'Increase temperature by 1 degree',degrees);
    await repeat(tenths<0?'Decrease temperature by 0.1 degrees':'Increase temperature by 0.1 degrees',tenths);
    const selected=await page.evaluate(()=>({
      value:document.querySelector('.temperature-form')?.elements.temperature.valueAsNumber,
      display:document.querySelector('[data-wheel-current]')?.textContent,
      accessible:document.querySelector('[data-temperature-wheel]')?.getAttribute('aria-valuetext')
    }));
    assert.equal(selected.value,Number(value));
    assert.equal(selected.display,`${Number(value).toFixed(1)} °C`);
    assert.equal(selected.accessible,`${Number(value).toFixed(1)} degrees Celsius`);
    fields++;
  }
  async function confirmTemperature() {
    const enabled=await page.evaluate(()=>{
      const form=document.querySelector('.temperature-form');
      const checkbox=form?.elements.confirm_current_reading;
      if(!checkbox)throw new Error('Expected an explicit current-reading confirmation.');
      checkbox.checked=true;checkbox.dispatchEvent(new Event('change',{bubbles:true}));
      return !form.querySelector('.temperature-save').disabled;
    });
    assert.equal(enabled,true,'A selected value becomes saveable only after explicit confirmation.');
    fields++;
  }
  async function completeChecklist(kind) {
    const bounds=await page.evaluate(kind=>{
      const button=document.querySelector(`.checklist-entry-form[data-kind="${kind}"] [type=submit]`);
      const rect=button?.getBoundingClientRect();
      if(!rect||!button.getClientRects().length)throw new Error(`Expected a visible ${kind} Complete Checks button`);
      return {x:rect.left+rect.width/2,y:rect.top+rect.height/2};
    },kind);
    await page.clickAt(bounds.x,bounds.y);clicks++;
    await wait(()=>!document.querySelector(`.checklist-entry-form[data-kind="${kind}"]`));
  }
  async function signIn(role) {
    await wait(()=>!!document.querySelector('#login-form'));
    await fill('Email',`${role}@example.test`);await fill('Password',passwords[role]);
    await click('button','Sign in');
    await wait(()=>!!document.querySelector('#area-select')||!!document.querySelector('[data-action=select-area]'));
  }
  async function selectDeliIfNeeded() {
    if(await page.evaluate(()=>document.querySelector('#area-select')?.value!=='deli')
      &&await page.evaluate(()=>!!document.querySelector('[data-action=select-area]'))){
      await click('button','The Deli Open area →');
    }
    await wait(()=>document.querySelector('#view h1')?.textContent.trim()==="Today's Diary");
  }
  async function checkLayout(width,height) {
    await page.cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<=600});
    const result=await page.evaluate(()=>{
      const title=document.querySelector('#view h1')?.getBoundingClientRect();
      const button=[...document.querySelectorAll('.diary-grid button')].find(item=>item.getClientRects().length)?.getBoundingClientRect();
      const wheel=document.querySelector('[data-temperature-wheel]')?.getBoundingClientRect();
      const picker=document.querySelector('.temperature-picker');
      const controls=[...(picker?.querySelectorAll('[data-temperature-step]')||[])].map(item=>item.getBoundingClientRect().height);
      return {
        viewport:innerWidth,documentWidth:document.documentElement.scrollWidth,
        titleVisible:!!title&&title.top>=0&&title.bottom<=innerHeight,
        buttonVisible:!!button&&button.left>=0&&button.right<=innerWidth,
        wheelVisible:!!wheel&&wheel.width>0&&wheel.left>=0&&wheel.right<=innerWidth,
        wheelRole:picker?.querySelector('[data-temperature-wheel]')?.getAttribute('role'),
        controlHeights:controls,
        fallbackStep:picker?.querySelector('[data-temperature-input]')?.step,
        initialValue:picker?.querySelector('[data-temperature-input]')?.value,
        confirmationRequired:document.querySelector('.temperature-form [name=confirm_current_reading]')?.required,
        saveInitiallyDisabled:document.querySelector('.temperature-save')?.disabled
      };
    });
    assert.ok(result.documentWidth<=result.viewport+1,`No horizontal overflow at ${width}px`);
    assert.equal(result.titleVisible,true,`Diary heading must be visible at ${width}px`);
    assert.equal(result.buttonVisible,true,`Opening check action must be visible at ${width}px`);
    assert.equal(result.wheelVisible,true,`Temperature wheel must be visible at ${width}px`);
    assert.equal(result.wheelRole,'spinbutton',`Temperature wheel must be exposed as an accessible spinbutton at ${width}px`);
    assert.equal(result.controlHeights.length,4);
    assert.ok(result.controlHeights.every(height=>height>=44),`Temperature controls must be touch-sized at ${width}px`);
    assert.equal(result.fallbackStep,'0.1');
    assert.equal(result.initialValue,'','No previous reading should leave the selector unselected.');
    assert.equal(result.confirmationRequired,true);
    assert.equal(result.saveInitiallyDisabled,true);
    return result;
  }
  async function checkCompletedLayout(width,height) {
    await page.cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<=600});
    const result=await page.evaluate(()=>{
      const details=document.querySelector('.diary-entry-details');
      if(!details)throw new Error('Expected completed checks in the diary.');
      details.open=true;
      const row=details.querySelector('.completed-check-row');
      const description=row?.querySelector('.completed-check-description');
      return {
        viewport:innerWidth,documentWidth:document.documentElement.scrollWidth,
        summary:details.querySelector('summary')?.textContent.trim(),
        text:details.innerText,
        rowWidth:row?.getBoundingClientRect().width,
        descriptionWidth:description?.getBoundingClientRect().width,
        auditVisible:[...details.querySelectorAll('summary')].some(item=>item.textContent.trim()==='Audit details')
      };
    });
    assert.ok(result.documentWidth<=result.viewport+1,`Completed checks must not overflow at ${width}px`);
    assert.equal(result.summary,'View completed checks');
    assert.ok(result.rowWidth>0&&result.descriptionWidth>0);
    assert.match(result.text,/✓ Done/);
    assert.match(result.text,/Recorded by Synthetic staff/);
    assert.doesNotMatch(result.text,/Submitted|Checklist version|Passed|\bYes\b|UTC|[0-9a-f]{8}-[0-9a-f-]{27}/i);
    assert.equal(result.auditVisible,false,'Staff must not receive audit details.');
    return result;
  }

  await page.goto(url);await signIn('staff');await selectDeliIfNeeded();
  assert.equal(await page.evaluate(()=>document.querySelector('#area-select')?.value),'deli');
  assert.ok((await page.evaluate(()=>document.querySelector('#view').innerText)).includes('Synthetic staff'));
  const layouts=[];
  for(const [width,height] of [[390,844],[768,900],[1280,900]])layouts.push(await checkLayout(width,height));
  await page.cdp('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});

  const diaryStarted=Date.now(),startClicks=clicks,startFields=fields;
  assert.equal(await page.evaluate(()=>document.querySelectorAll('.checklist-entry-form .diary-exception-fields[hidden]').length),2);
  await markChecklist('opening');await measureChecklist('opening','4');await completeChecklist('opening');
  layouts.push(await checkCompletedLayout(390,844));
  await setTemperature(-0.1);await setTemperature(0);
  await page.cdp('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
  await wait(()=>document.body.innerText.includes('Opening checks')&&document.querySelector('.temperature-form'));
  await setTemperature(8);
  assert.equal(await page.evaluate(()=>document.querySelector('.temperature-limit-warning')?.hidden),false,'Out-of-range readings must show the existing safety warning.');
  await page.evaluate(()=>{const input=document.querySelector('.temperature-form [name=report_problem]');input.checked=true;input.dispatchEvent(new Event('change',{bubbles:true}));});
  await fill('Immediate corrective action *','Synthetic corrective action: isolated the fictional fridge contents.');
  await fill('What went wrong? *','Fictional temperature above the approved limit.');
  await fill('Affected food or equipment (enter “None known” if none) *','Synthetic Deli fridge and contents.');
  await fill('Follow-up / next step *','Manager to verify disposition and recheck.');
  await confirmTemperature();
  await click('button','Save reading');
  await wait(()=>[...document.querySelectorAll('.temperature-card p.fail')].some(item=>item.textContent.includes('8 °C')));
  const remembered=await page.evaluate(()=>({
    value:document.querySelector('.temperature-form')?.elements.temperature.valueAsNumber,
    confirmed:document.querySelector('.temperature-form')?.elements.confirm_current_reading.checked,
    saveDisabled:document.querySelector('.temperature-save')?.disabled,
    recordedCount:document.querySelectorAll('.temperature-card > p.pass,.temperature-card > p.fail').length
  }));
  assert.equal(remembered.value,8,'The next reading starts from the same equipment’s latest recorded value.');
  assert.equal(remembered.confirmed,false,'A previous value is never pre-confirmed.');
  assert.equal(remembered.saveDisabled,true,'A previous value cannot be saved as a new reading without confirmation.');
  assert.equal(remembered.recordedCount,1,'Prefilling the previous reading must not create another record.');
  await setTemperature(4);
  await confirmTemperature();
  await click('button','Save reading');
  await wait(()=>!document.querySelector('.temperature-form'));
  await markChecklist('closing');await measureChecklist('closing','4');await completeChecklist('closing');
  await wait(()=>document.body.innerText.includes('Manager review'));
  assert.equal(await page.evaluate(()=>!!document.querySelector('#diary-signoff-form')),false,'Staff must not receive the manager sign-off form.');
  const routine={clicks:clicks-startClicks,fields:fields-startFields,elapsedMilliseconds:Date.now()-diaryStarted};

  await click('button','Log out');await wait(()=>!!document.querySelector('#login-form'));
  await signIn('manager');
  if(await page.evaluate(()=>document.querySelector('#area-select')?.value!=='deli'))await selectDeliIfNeeded();
  await wait(()=>!!document.querySelector('#diary-signoff-form'));
  const auditDetails=await page.evaluate(()=>{
    const details=[...document.querySelectorAll('.audit-details')].find(item=>item.querySelector('summary')?.textContent.trim()==='Audit details');
    return {available:Boolean(details),text:details?.innerText||''};
  });
  assert.equal(auditDetails.available,true,'Authorised managers must be able to open audit details.');
  assert.match(auditDetails.text,/Checklist version ID/);
  await select('Review outcome','satisfactory');
  await click('button','Sign off today’s diary');
  await wait(()=>document.body.innerText.includes('Reviewed — satisfactory'));
  assert.ok(await page.evaluate(()=>document.body.innerText.includes('Synthetic manager')));

  const printState=await page.evaluate(()=>({
    printLabel:[...document.querySelectorAll('[data-action=print-diary]')].some(button=>button.textContent.includes('SFBB-aligned diary')),
    printClass:document.body.classList.contains('deli-diary'),
    printable:document.querySelector('.diary-print')?.innerText||''
  }));
  assert.equal(printState.printLabel,true);
  assert.equal(printState.printClass,true);
  for(const text of ['The Deli','Daily food safety diary','Synthetic staff','Synthetic manager','4 °C','8 °C','Fictional temperature above the approved limit','Corrective action','Not an official FSA-issued document'])assert.ok(printState.printable.includes(text),`Printable diary should contain ${text}`);
  const pdf=await page.cdp('Page.printToPDF',{printBackground:true});
  assert.ok(pdf.data.length>1000,'Expected a non-empty printable daily diary PDF.');
  return {routine,layouts,staffDeniedSignoff:true,managerSignedOff:true,printBytes:pdf.data.length,totalElapsedMilliseconds:Date.now()-started};
}
