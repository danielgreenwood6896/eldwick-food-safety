import { DEFAULT_SETUP } from './config.js';
export const SITES = [
  {id:'bistro-foh',name:'Bistro - Front of House',short:'Bistro FOH',open:'Front-of-house counters and service areas are clean',close:'Front-of-house service areas are clean and clear'},
  {id:'bistro-boh',name:'Bistro - Back of House',short:'Bistro BOH',open:'Kitchen preparation areas are clean and ready',close:'Kitchen equipment is cleaned and safely shut down'},
  {id:'deli',name:'The Deli',short:'The Deli',open:'Deli display and service surfaces are clean',close:'Deli display food is protected and labelled'},
  {id:'creamery',name:'Eldwick Creamery',short:'Creamery',open:'Creamery production areas are clean and ready',close:'Creamery production equipment is cleaned and safely shut down'}
];
export const siteById = id => SITES.find(s => s.id === id);
export const makeId = () => globalThis.crypto?.randomUUID?.() || `demo-${Date.now()}-${Math.random().toString(36).slice(2)}`;
const asQuestion = text => ({id:makeId(),text,instructions:'',active:true,mandatory:true,recurrence:'daily',temperature:false,photo:false,note:false,min:'',max:''});
const initial = questions => ({version:1,at:new Date().toISOString(),actor:'Demonstration identity (not authenticated)',change:'Initial example checklist; review before use',questions});
export function makeSiteSetup(site) {
  const s=structuredClone(DEFAULT_SETUP);
  s.business='Eldwick Creamery'; s.area=site.name;
  s.staff=[{id:'demo-recorder',name:'Demo recorder (not authenticated)',role:'Demonstration'}];
  s.checklists={opening:[initial([site.open,...s.opening.slice(1)].map(asQuestion))],closing:[initial([site.close,...s.closing.slice(1)].map(asQuestion))]};
  return s;
}
export const latest = (setup,kind) => setup.checklists[kind][setup.checklists[kind].length-1];
export function versionChange(setup,kind,change,mutate) {
  const prior=latest(setup,kind), questions=structuredClone(prior.questions);
  mutate(questions);
  const version={version:prior.version+1,at:new Date().toISOString(),actor:'Demonstration identity (not authenticated)',change,questions};
  setup.checklists[kind].push(version);
  return version;
}
export function dueQuestions(version,date=new Date()) {
  return version.questions.filter(q=>q.active && (q.recurrence==='daily' || (q.recurrence==='weekly'&&date.getDay()===1) || (q.recurrence==='monthly'&&date.getDate()===1)));
}
