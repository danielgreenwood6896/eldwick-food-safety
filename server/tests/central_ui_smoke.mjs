// Synthetic browser smoke test. Pass a provisioned Browser Use page and credentials
// produced by central_ui_fixture.py; this file does not launch a browser.
import assert from 'node:assert/strict';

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
    const id=await node(role,name);await page.cdp('DOM.focus',{backendNodeId:id});
    await page.cdp('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'a',code:'KeyA',commands:['selectAll']});
    await page.typeText(value);await page.cdp('Input.dispatchKeyEvent',{type:'keyUp',key:'a',code:'KeyA'});
  }
  async function wait(fn){await page.waitFor(fn,null,{timeoutMs:10000});}
  async function signIn(role){
    await wait(()=>!!document.querySelector('#login-form'));
    await fill('textbox','Email',role+'@example.test');await fill('textbox','Password',passwords[role]);
    await click('button','Sign in');await wait(()=>!!document.querySelector('[data-action=select-area]'));
  }
  async function signOut(){await click('button','Log out');await wait(()=>!!document.querySelector('#login-form'));}
  async function deli(){await click('button','The Deli Open area →');await wait(()=>document.body.innerText.includes('Assigned task list'));}
  async function nav(name){await click('link',name);}
  async function chooseResult(value){await page.evaluate(v=>{const s=document.querySelector('[data-answer]');s.value=v;s.dispatchEvent(new Event('change',{bubbles:true}));},value);}
  async function submitDone(){await click('button','Submit checks');await wait(()=>!document.querySelector('#complete-form')&&document.body.innerText.includes('Assigned task list'));}

  await page.goto(url);await signIn('staff');
  assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('[data-action=select-area]')].map(x=>x.dataset.area)),['deli']);
  await deli();await click('button','Complete opening checks');await wait(()=>!!document.querySelector('#complete-form'));
  await chooseResult('No');await click('button','Submit checks');
  await wait(()=>document.querySelector('#message')?.textContent.includes('Corrective action is required'));
  await fill('textbox','Corrective action · required for a failed check or out-of-range temperature','Synthetic action one');await submitDone();
  await click('button','Complete closing checks');await wait(()=>!!document.querySelector('#complete-form'));await chooseResult('Yes');await submitDone();
  await signOut();await signIn('manager');await deli();await nav('Report');
  await wait(()=>document.body.innerText.includes('Synthetic action one'));
  assert.ok((await page.evaluate(()=>document.body.innerText)).includes('Synthetic staff'));
  await nav('Checklists');await wait(()=>!!document.querySelector('[data-action=edit-checklist]'));
  const editIds=(await page.snapshot()).nodes.filter(n=>n.role==='button'&&n.name==='Edit and publish new version');
  assert.equal(editIds.length,2);await page.cdp('DOM.scrollIntoViewIfNeeded',{backendNodeId:editIds[0].id});
  let q=(await page.cdp('DOM.getBoxModel',{backendNodeId:editIds[0].id})).model.content;
  await page.clickAt((q[0]+q[2]+q[4]+q[6])/4,(q[1]+q[3]+q[5]+q[7])/4);await wait(()=>!!document.querySelector('#editor-form'));
  await fill('textbox','Question','Synthetic revised temperature check');await click('checkbox','Require temperature');
  await fill('spinbutton','Minimum °C (optional)','0');await fill('spinbutton','Maximum °C (optional)','5');
  await fill('textbox','Describe this change','Synthetic version two');await click('button','Publish new version');
  await wait(()=>!document.querySelector('#editor-form')&&document.body.innerText.includes('Draft saved'));
  await nav('Approvals');await wait(()=>document.body.innerText.includes('DRAFT'));
  await click('button','Submit for approval');await wait(()=>document.body.innerText.includes('PENDING'));
  await signOut();await signIn('reviewer');await deli();await nav('Approvals');
  await wait(()=>document.querySelectorAll('[data-action=proposal-decision][data-decision=approved]').length===1);
  await page.evaluate(()=>{window.prompt=()=> 'Synthetic independent approval';});
  await click('button','Approve');await wait(()=>document.body.innerText.includes('APPROVED'));
  await signOut();await signIn('staff');await deli();await click('button','Complete opening checks');
  await wait(()=>!!document.querySelector('#complete-form'));await chooseResult('Yes');
  await fill('spinbutton','Temperature °C · required (acceptable 0 to 5)','8');
  await fill('textbox','Corrective action · required for a failed check or out-of-range temperature','Synthetic action two');await submitDone();
  await signOut();await signIn('eho');
  assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('[data-action=select-area]')].map(x=>x.dataset.area)),['deli']);
  await deli();assert.equal(await page.evaluate(()=>document.querySelectorAll('[data-action=complete]').length),0);
  await nav('Checklists');await wait(()=>document.body.innerText.includes('Published versions'));
  assert.equal(await page.evaluate(()=>document.querySelectorAll('[data-action=edit-checklist]').length),0);
  await nav('Report');await wait(()=>document.body.innerText.includes('Synthetic action two'));
  const text=await page.evaluate(()=>document.body.innerText);
  for(const wanted of ['Synthetic action one','Synthetic action two','Fictional readiness check','Synthetic revised temperature check','Synthetic staff','Checklist version']) assert.ok(text.includes(wanted),wanted);
  const pdf=await page.cdp('Page.printToPDF',{printBackground:true});assert.ok(pdf.data.length>1000);
  await signOut();
  return {staff:'opening, closing and corrective action',manager:'cross-user report and version edit',eho:'read-only UI and printable cross-user report',pdfBytes:Buffer.from(pdf.data,'base64').length};
}
