import test from 'node:test';import assert from 'node:assert/strict';
import {createServer} from 'node:http';import {mkdtemp,mkdir,writeFile,readFile,rm} from 'node:fs/promises';import {tmpdir} from 'node:os';import {join} from 'node:path';
import {runWorker} from '../src/dashboard-worker.mjs';

test('newer same-job visible approval prevents restoring obsolete internal-name answer',async()=>{
 const dir=await mkdtemp(join(tmpdir(),'decision-bank-'));let posts=0,calls=0;
 const label='What is your earliest start date?',name='applicant[earliest_start_date]';
 const server=createServer((req,res)=>{if(req.method==='POST')posts++;res.setHeader('Content-Type','text/html');res.end(`<form><label for="date">${label}</label><input id="date" name="${name}" required><button type="submit">Submit application</button></form>`);});await new Promise(r=>server.listen(0,'127.0.0.1',r));
 try{
  const run=join(dir,'run');await mkdir(run);await mkdir(join(dir,'companies'));const bank={company:'Fixture',answers:{[name]:{question:name,answer:'June 30, 2027',approvedFor:'42',approvedAt:'2026-01-01T00:00:00Z'},[label.toLowerCase()]:{question:label,answer:'2027-06-16',approvedFor:'42',approvedAt:'2026-02-01T00:00:00Z'}}};
  const bankPath=join(dir,'companies/fixture.json');await writeFile(bankPath,JSON.stringify(bank));await writeFile(join(dir,'profile.json'),JSON.stringify({answers:{earliestStartDate:'2027-06-16'}}));await writeFile(join(dir,'resume.pdf'),'fixture');
  await writeFile(join(run,'request.json'),JSON.stringify({job:{id:42,company:'Fixture',title:'Engineer',role_type:'FULL_TIME',url:`http://127.0.0.1:${server.address().port}`},profilePath:join(dir,'profile.json'),resumePath:join(dir,'resume.pdf'),engine:'claude',parkQuestions:true,maxSteps:6,approvedAnswers:[{question:label,answer:'2027-06-16'}]}));
  await runWorker(run,{allowLocalFixture:true,stateRoot:join(dir,'state'),execImpl:async(_c,_a,prompt)=>{
   calls++;const input=JSON.parse(prompt),controls=input.page.frames.flatMap(f=>f.controls),date=controls.find(c=>c.name===name),button=controls.find(c=>c.type==='submit');
   const stale=input.approvedQuestionAnswers[name];
   const action=stale?(calls>=4?{action:'human',control:date.id,fact:'',message:'Cannot restore old bank date'}:{action:'fill',control:date.id,fact:`bank:${name}`,message:''}):date.value==='2027-06-16'?{action:'review',control:button.id,fact:'',message:''}:{action:'fill',control:date.id,fact:'earliestStartDate',message:''};
   return{code:0,stderr:'',stdout:JSON.stringify({structured_output:action,usage:{}})};
  }});
  const state=JSON.parse(await readFile(join(run,'state.json'),'utf8'));assert.equal(state.status,'ready_to_submit',state.message);assert.equal(calls,2);assert.equal(posts,0);const after=JSON.parse(await readFile(bankPath,'utf8'));assert.deepEqual(after.answers[name],bank.answers[name]);assert.equal(after.answers[label.toLowerCase()].answer,'2027-06-16');
 }finally{await new Promise(r=>server.close(r));await rm(dir,{recursive:true,force:true});}
});

test('alias suppression requires an exact DOM mapping and current job approval evidence',async()=>{
 const {decisionAnswerBank}=await import('../src/decision-answer-bank.mjs');
 const alias='applicant[start]',label='earliest start?',snap={frames:[{controls:[{name:alias,label}]}]};
 const bank={[alias]:{answer:'old',approvedFor:'42',approvedAt:'2026-01-01'},[label]:{answer:'new',approvedFor:'42',approvedAt:'2026-02-01'}};
 const result=decisionAnswerBank(bank,snap,{id:42});assert.equal(result.answers[alias],undefined);assert.deepEqual(result.supersededAnswerAliases,{[alias]:label});assert.ok(bank[alias]);
 for(const input of [
  {...bank,[alias]:{...bank[alias],approvedFor:'43'}},
  {...bank,[label]:{...bank[label],approvedFor:'43'}},
  {...bank,[alias]:{...bank[alias],shared:true}},
  {...bank,[label]:{...bank[label],shared:true}},
  {...bank,[label]:{...bank[label],approvedAt:bank[alias].approvedAt}},
  {...bank,[label]:{...bank[label],approvedAt:'invalid'}},
 ])assert.ok(decisionAnswerBank(input,snap,{id:42}).answers[alias]);
 assert.ok(decisionAnswerBank(bank,{frames:[{controls:[{name:alias,label:'unrelated'}]}]},{id:42}).answers[alias]);
 assert.ok(decisionAnswerBank(bank,{frames:[{controls:[{name:alias,label},{name:alias,label:'another question'}]}]},{id:42}).answers[alias]);
 assert.ok(decisionAnswerBank(bank,snap,{}).answers[alias]);
 const inMemory={...bank,[label]:{answer:'new'}};
 assert.ok(decisionAnswerBank(inMemory,snap,{id:42}).answers[alias]);
 assert.equal(decisionAnswerBank(inMemory,snap,{id:42},[{question:label,answer:'new'}]).answers[alias],undefined);
 assert.ok(decisionAnswerBank(inMemory,snap,{id:42},[{question:label,answer:'different'}]).answers[alias]);
});

test('a step carries only the answers this page could use',async()=>{
 const {relevantAnswers}=await import('../src/decision-answer-bank.mjs');
 const {intentOf}=await import('../src/companies.mjs');
 const answers={
  'are you authorized to work in the united states?':{question:'Are you authorized to work in the United States?',answer:'Yes'},
  'how did you hear about us?':{question:'How did you hear about us?',answer:'Company website'},
  'what is your gender?':{question:'What is your gender?',answer:'Male'},
  'do you have an active security clearance?':{question:'Do you have an active security clearance?',answer:'No'},
  'why spacex?':{question:'Why SpaceX?',answer:'prose',approvedFor:'7'},
  'favorite color':{question:'Favorite color',answer:'blue'},
 };
 const snap={frames:[{controls:[
  {id:'a',type:'select',label:'Are you legally authorized to work in the U.S.?'},
  {id:'b',type:'text',label:'How did you learn about this job?'},
  {id:'c',type:'submit',label:'Favorite color'},
 ]}]};
 const kept=relevantAnswers(answers,snap,{job:{id:7},approvedAnswers:[{question:'Do you have an active security clearance?',answer:'No'}],intentOf});
 assert.ok(kept['are you authorized to work in the united states?']);
 assert.ok(kept['how did you hear about us?']);
 assert.ok(kept['why spacex?'],'approved for this job');
 assert.ok(kept['do you have an active security clearance?'],'approved in this request');
 assert.equal(kept['what is your gender?'],undefined);
 assert.equal(kept['favorite color'],undefined,'buttons are not questions');
 assert.equal(Object.keys(relevantAnswers(answers,{frames:[]},{})).length,0);
});

test('decide sends the page-relevant bank, not the whole bank',async()=>{
 const {decide}=await import('../src/dashboard-worker.mjs');
 const bank={};for(let i=0;i<200;i++)bank[`unrelated question number ${i} about widgets`]={question:`Unrelated question number ${i} about widgets`,answer:'x'};
 bank['what is your expected graduation date?']={question:'What is your expected graduation date?',answer:'June 2027'};
 let sent;
 await decide({engine:'claude',command:'/bin/claude',snap:{frames:[{controls:[{id:'g',type:'text',label:'What is your expected graduation date?'}]}]},profile:{answers:{}},bank,job:{id:1,company:'X',title:'Y'},history:[],
  execImpl:async(_c,_a,prompt)=>{sent=JSON.parse(prompt);return{code:0,stderr:'',stdout:JSON.stringify({structured_output:{action:'human',control:'',fact:'',message:''},usage:{}})};}});
 assert.deepEqual(Object.keys(sent.approvedQuestionAnswers),['what is your expected graduation date?']);
});

test('a run that exceeds its token budget stops on Needs help without submitting',async()=>{
 const dir=await mkdtemp(join(tmpdir(),'token-budget-'));let posts=0,calls=0;
 const server=createServer((req,res)=>{if(req.method==='POST')posts++;res.setHeader('Content-Type','text/html');res.end('<form><button type="button" id="more">Show more details</button><button type="submit">Submit application</button></form>');});await new Promise(r=>server.listen(0,'127.0.0.1',r));
 try{
  const run=join(dir,'run');await mkdir(run);await mkdir(join(dir,'companies'));
  await writeFile(join(dir,'profile.json'),JSON.stringify({answers:{}}));await writeFile(join(dir,'resume.pdf'),'fixture');
  await writeFile(join(run,'request.json'),JSON.stringify({job:{id:43,company:'Fixture',title:'Engineer',role_type:'FULL_TIME',url:`http://127.0.0.1:${server.address().port}`},profilePath:join(dir,'profile.json'),resumePath:join(dir,'resume.pdf'),engine:'claude',parkQuestions:true,maxSteps:20,tokenBudget:250000}));
  await runWorker(run,{allowLocalFixture:true,stateRoot:join(dir,'state'),execImpl:async(_c,_a,prompt)=>{
   calls++;const controls=JSON.parse(prompt).page.frames.flatMap(f=>f.controls),q=controls.find(c=>c.label==='Show more details');
   return{code:0,stderr:'',stdout:JSON.stringify({structured_output:{action:'click',control:q.id,fact:'',message:'more '+calls},usage:{input_tokens:100000,output_tokens:10}})};
  }});
  const state=JSON.parse(await readFile(join(run,'state.json'),'utf8'));
  assert.equal(state.status,'needs_human',state.message);assert.ok(state.token_budget_exceeded);assert.equal(posts,0);assert.ok(calls<=3,`${calls} calls`);
 }finally{await new Promise(r=>server.close(r));await rm(dir,{recursive:true,force:true});}
});
