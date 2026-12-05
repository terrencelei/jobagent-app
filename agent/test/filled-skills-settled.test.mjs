import test from 'node:test';
import assert from 'node:assert/strict';
import {needsWorkdayAnswer} from '../src/workday.mjs';

test('a Skills field holding verified pills is not re-asked because a rule suggests another term', () => {
 const field={kind:'prompt',label:'Type to Add Skills *',required:true,value:'Skill One; Skill Two; Skill Three'};
 assert.equal(needsWorkdayAnswer(field,{candidates:['CAD'],source:'rule'}),false);
 assert.equal(needsWorkdayAnswer({...field,value:''},{candidates:['CAD']}),true);
});
