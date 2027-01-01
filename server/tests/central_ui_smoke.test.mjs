import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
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
  assert.match(styles,/#view :is\(input,select,textarea\)\{scroll-margin-block-start:5rem\}/);
  assert.match(smoke,/\[\[1280,900\],\[768,900\],\[390,844\]\]/);
  assert.match(smoke,/result\.top>=result\.obstruction&&result\.bottom<=result\.height/);
});
