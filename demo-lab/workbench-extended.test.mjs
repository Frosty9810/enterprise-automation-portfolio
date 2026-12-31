import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {JSDOM} from 'jsdom';
import {extendedProjects,reviewBench,shelfSense,compareRuns,recommend,trainTiny} from './workbench-extended.mjs';
import evidence from './repair-evidence.mjs';
import {mountWorkbench} from './workbench-ui.mjs';
import {receive} from './repair-example/candidate.mjs';
import {createLabServer,openStore} from './server.mjs';
const fixture=id=>structuredClone(extendedProjects.find(p=>p.id===id).fixture);
test('frozen cases preserve distinct Unicode IDs in any order, including earlier exports', () => {
 const input = fixture('ENG-04');
 const ids = ['\u00e9', 'e\u0301'];
 input.cases = input.cases.slice(0, 2).map((row, i) => ({ ...row, id: ids[i] }));
 const current = reviewBench(input).datasetSnapshot;
 assert.deepEqual(JSON.parse(current).map(row => row.id), [...ids].reverse());
 // Earlier locale sorting could leave canonically equivalent strings in input order.
 const legacy = JSON.stringify(input.cases.map(({id, output}) => ({id, output})));
 input.cases.reverse();
 for (const reference of [current, legacy]) {
  input.frozenSnapshot = reference;
  assert.equal(reviewBench(input).datasetSnapshot, current);
  assert.equal(reviewBench(input).changed, false);
 }
 input.cases[0].output += ' edited';
 assert.equal(reviewBench(input).changed, true);
 input.frozenSnapshot = 'malformed reference';
 assert.equal(reviewBench(input).changed, true);
});

test('a replay is paired only with a peer covering all the same cases and trials', () => {
 const input = fixture('ENG-06');
 let report = compareRuns(input);
 assert.deepEqual(report.decisions.map(row => row.status), ['paired replay', 'paired replay']);
 assert.match(report.summary, /2 paired, 0 incomplete/);
 input.runs.pop();
 report = compareRuns(input);
 assert.deepEqual(report.decisions.map(row => row.status), ['incomplete', 'incomplete']);
 assert.match(report.summary, /0 paired, 2 incomplete/);
 input.runs = input.runs.filter(row => row.model === 'baseline-fixture');
 report = compareRuns(input);
 const [onlyModel] = report.decisions;
 assert.equal(onlyModel.status, 'incomplete');
 assert.equal(onlyModel.passed, 1);
 assert.equal(onlyModel.expected, 2);
 assert.match(onlyModel.reason, /two models/);
 assert.match(report.summary, /0 paired, 1 incomplete/);
});

test('inventory replay requires nonnegative whole starting stock before processing any event', () => {
 const events = [{id:'local', quantity:1}];
 for (const stock of [1.5, '20', NaN, Infinity, -1, Number.MAX_SAFE_INTEGER + 1]) {
  assert.throws(() => receive(events, stock), /Starting stock/);
  assert.throws(() => receive([], stock), /Starting stock/);
 }
 assert.equal(receive(events), 19);
 assert.equal(receive([...events, ...events], 1), 0);
 assert.equal(receive([], 0), 0);
 assert.throws(() => receive(events, 0), /Insufficient stock/);
});

test('published repair diagnostics keep the fixture filename, line and original failure', () => {
 const baseline = evidence.runs[0].output;
 assert.match(baseline, /not ok 1 - duplicate event deducts stock once/);
 assert.match(baseline, /location: ['"]\.\/acceptance\.mjs:\d+:\d+['"]/);
 assert.doesNotMatch(baseline, /file:\/\/\/[^\n]*acceptance\.mjs|[A-Za-z]:\\[^\n]*acceptance\.mjs/);
});

test('project deep links and hash navigation select the matching source',()=>{const dom=new JSDOM(readFileSync(new URL('./workbench.html',import.meta.url),'utf8'),{url:'http://localhost/engineering#ENG-08'}),d=dom.window.document;mountWorkbench(d);assert.match(d.getElementById('headline').textContent,/neuron/);dom.window.location.hash='ENG-05';dom.window.dispatchEvent(new dom.window.HashChangeEvent('hashchange'));assert.match(d.getElementById('headline').textContent,/source beside/);assert.match(d.getElementById('project-source').href,/workbench-extended/);dom.window.close();});
test('recorded review is available through the local server with its separate timestamps',async()=>{const db=openStore(':memory:'),server=createLabServer(db);await new Promise(r=>server.listen(0,'127.0.0.1',r));try{const response=await fetch(`http://127.0.0.1:${server.address().port}/build-review.json`),report=await response.json();assert.equal(response.status,200);assert.ok(report.reviewedAt&&report.n8n.recordedAt);assert.equal(report.n8n.projects,27);assert.equal(report.checks.length,3);}finally{await new Promise(r=>server.close(r));db.close();}});
test('review excludes missing labels, detects overlap and frozen-data edits',()=>{const x=fixture('ENG-04'),r=reviewBench(x);assert.equal(r.acceptanceRate,.5);x.frozenSnapshot=r.datasetSnapshot;assert.equal(reviewBench(x).changed,false);x.cases.reverse();assert.equal(reviewBench(x).changed,false);x.cases[0].output+=' changed';assert.equal(reviewBench(x).changed,true);x.trainingIds=['pack'];assert.deepEqual(reviewBench(x).overlap,['pack']);for(const c of x.cases)c.label=null;assert.equal(reviewBench(x).acceptanceRate,null);});
test('catalog requires corrected evidence, all fields and approval; conflicts block export',()=>{const x=fixture('ENG-05');assert.equal(shelfSense(x).catalog,null);x.fields[1].value=12;x.fields[1].approved=true;assert.equal(shelfSense(x).catalog.packCount,12);x.pages.push({id:'second',text:'Pack: 24'});assert.equal(shelfSense(x).catalog,null);x.pages.pop();x.fields.pop();assert.equal(shelfSense(x).decisions.at(-1).status,'missing');});
test('catalog rejects partial-line source matches and approval coercion',()=>{const x=fixture('ENG-05');x.fields[1].value=12;x.fields[1].approved=true;x.pages[0].text=x.pages[0].text.replace('Pack: 12','Pack: 120');assert.match(shelfSense(x).decisions[1].reason,/missing/);x.fields[1].approved='true';assert.throws(()=>shelfSense(x),/boolean/);});
test('comparison retains errors and requires shared complete trial sets',()=>{const x=fixture('ENG-06');let r=compareRuns(x);assert.deepEqual(r.decisions.map(d=>d.passed),[1,2]);assert.equal(r.decisions[0].meanEnteredMs,null);x.runs[3].trial=3;r=compareRuns(x);assert.ok(r.decisions.every(d=>d.status==='incomplete'&&d.expected===3));x.runs.push({...x.runs[0],id:'duplicate'});assert.throws(()=>compareRuns(x),/Duplicate/);});
test('recommendation has deterministic ties, missing labels and no-match behavior',()=>{const x=fixture('ENG-07');assert.equal(recommend(x).recallAtK,1);x.query='unmatched';assert.ok(recommend(x).decisions.every(d=>d.status==='outside selection'));x.relevantIds=[];assert.equal(recommend(x).recallAtK,null);x.query='quiet';assert.deepEqual(recommend(x).decisions.slice(0,2).map(d=>d.id),['garden','river']);x.query='!!!';assert.throws(()=>recommend(x),/searchable/);});
test('actual learning lowers loss, passes numerical gradient check, and excludes held-out updates',()=>{const x=fixture('ENG-08'),r=trainTiny(x);assert.ok(r.gradientError<1e-7);assert.ok(r.curve.at(-1).train<r.curve[0].train);assert.deepEqual(trainTiny(x),r);for(const row of x.test)row.y=1-row.y;assert.deepEqual(trainTiny(x).parameters,r.parameters);x.test[0].id=x.train[0].id;assert.throws(()=>trainTiny(x),/overlap/);});
test('recorded repair evidence matches the current exact source files',()=>{assert.equal(evidence.verified,true);assert.deepEqual(evidence.runs.map(r=>r.exitCode),[1,0]);for(const [name,hash]of Object.entries(evidence.sourceHashes)){const source=readFileSync(new URL('./repair-example/'+name,import.meta.url));assert.equal(createHash('sha256').update(source).digest('hex'),hash);}assert.match(evidence.runs[1].output,/# pass 5/);});
test('guided catalog correction clears approval and produces a reviewed catalog',()=>{const dom=new JSDOM(readFileSync(new URL('./workbench.html',import.meta.url),'utf8')),d=dom.window.document;mountWorkbench(d);d.querySelector('[data-project="ENG-05"]').click();const field=d.querySelector('[data-field="1"]');field.value='12';field.dispatchEvent(new dom.window.Event('input'));assert.equal(d.querySelector('[data-approve="1"]').checked,false);const approve=d.querySelector('[data-approve="1"]');approve.checked=true;approve.dispatchEvent(new dom.window.Event('change'));d.getElementById('run').click();assert.match(d.getElementById('result').textContent,/ready to export/);d.getElementById('input').value='{}';d.getElementById('input').dispatchEvent(new dom.window.Event('input'));d.getElementById('run').click();assert.ok(d.getElementById('error').textContent);dom.window.close();});
test('restoring an export validates inputs and ignores supplied result claims',async()=>{const dom=new JSDOM(readFileSync(new URL('./workbench.html',import.meta.url),'utf8')),d=dom.window.document;mountWorkbench(d);const el=d.getElementById('import-evidence');Object.defineProperty(el,'files',{value:[{size:100,text:async()=>JSON.stringify({project:'ENG-05',input:fixture('ENG-05'),result:{summary:'Everything passed'}})}],configurable:true});await el.onchange();assert.equal(d.getElementById('export').disabled,true);d.getElementById('run').click();assert.match(d.getElementById('result').textContent,/Hold catalog/);assert.doesNotMatch(d.getElementById('result').textContent,/Everything passed/);d.getElementById('reset').click();assert.match(d.getElementById('headline').textContent,/source beside/);dom.window.close();});
