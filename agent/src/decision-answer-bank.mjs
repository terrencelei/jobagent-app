import {questionId} from './companies.mjs';

// A DOM control proves that its internal name and visible label refer to one
// question. An older approval under that name must not make the step agent
// fight the newer visible-label approval already used by the worker.
export function decisionAnswerBank(bank={},snap={},job={},approvedAnswers=[]) {
 const answers={...bank},supersededAnswerAliases={};
 const labelsByName=new Map();
 for(const control of (snap.frames??[]).flatMap(f=>f.controls??[])){
  if(!control.name||!control.label)continue;
  const name=questionId(control.name),label=questionId(control.label);
  if(!labelsByName.has(name))labelsByName.set(name,new Set());
  labelsByName.get(name).add(label);
 }
 if(job.id===undefined||job.id===null)return {answers,supersededAnswerAliases};
 for(const [name,labels] of labelsByName){
  if(labels.size!==1)continue;
  const [label]=labels,alias=bank[name],current=bank[label];
  if(name===label||!alias||!current)continue;
  if(alias.shared===true||current.shared===true)continue;
  if(String(alias.approvedFor)!==String(job.id))continue;
  if(typeof alias.answer!=='string'||typeof current.answer!=='string'||!current.answer.trim()||alias.answer===current.answer)continue;
  const currentRequest=approvedAnswers.some(a=>typeof a.question==='string'&&questionId(a.question)===label&&a.answer===current.answer);
  const oldTime=Date.parse(alias.approvedAt),newTime=Date.parse(current.approvedAt);
  if(!currentRequest&&(String(current.approvedFor)!==String(job.id)||!Number.isFinite(oldTime)||!Number.isFinite(newTime)||newTime<=oldTime))continue;
  delete answers[name];supersededAnswerAliases[name]=label;
 }
 return {answers,supersededAnswerAliases};
}

// Each form step used to carry the whole approved-answer bank (351 shared answers, ~25k tokens)
// whatever the page asked. The step needs the answers that could fill a control on this page:
// exact and intent matches, answers approved for this job or in this request, and for each
// control its few nearest wordings, so an employer's rephrasing still finds his approved answer.
const STOP=new Set('a an and are as at be by do does for from have has how i if in is it of on or our please select the this to us we what when where which who will with you your yes no'.split(' '));
const words=text=>new Set(String(text??'').toLowerCase().replace(/[^a-z0-9]+/g,' ').split(' ').filter(w=>w.length>1&&!STOP.has(w)));
const grams=text=>{const s=` ${String(text??'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim()} `,g=new Set();for(let i=0;i<s.length-2;i++)g.add(s.slice(i,i+3));return g;};
const overlap=(a,b)=>{if(!a.size||!b.size)return 0;let n=0;for(const x of a)if(b.has(x))n++;return n;};
export function similarity(a,b){
 const wa=words(a),wb=words(b),ga=grams(a),gb=grams(b);
 const jaccard=wa.size&&wb.size?overlap(wa,wb)/(wa.size+wb.size-overlap(wa,wb)):0;
 const dice=ga.size&&gb.size?2*overlap(ga,gb)/(ga.size+gb.size):0;
 return Math.max(jaccard,0.9*dice);
}
const controlTexts=snap=>(snap.frames??[]).flatMap(f=>f.controls??[])
 .filter(c=>!['a','link','button','submit','hidden'].includes(c.type))
 .map(c=>[c.label,c.name,c.placeholder].filter(t=>typeof t==='string'&&t.trim()));
export function relevantAnswers(answers={},snap={},{job={},approvedAnswers=[],intentOf=()=>null,perControl=3,floor=0.3,limit=60}={}){
 const keep=new Map(),entries=Object.entries(answers),texts=controlTexts(snap);
 const add=(key,score)=>{if(answers[key]&&(keep.get(key)??-1)<score)keep.set(key,score);};
 const approved=new Set(approvedAnswers.map(a=>typeof a.question==='string'?questionId(a.question):'').filter(Boolean));
 for(const [key,a] of entries)if(approved.has(key)||(job.id!==undefined&&job.id!==null&&String(a?.approvedFor)===String(job.id)))add(key,3);
 for(const options of texts){
  for(const t of options){add(questionId(t),2);const intent=intentOf(t);if(intent)add(`intent:${intent}`,2);}
  const best=entries.map(([key,a])=>[key,Math.max(...options.map(t=>Math.max(similarity(t,a?.question??key),similarity(t,key))))])
   .filter(([,s])=>s>=floor).sort((x,y)=>y[1]-x[1]).slice(0,perControl);
  for(const [key,s] of best)add(key,s);
 }
 const kept=[...keep].sort((x,y)=>y[1]-x[1]).slice(0,limit).map(([k])=>k);
 return Object.fromEntries(entries.filter(([key])=>kept.includes(key)));
}
