import test from 'node:test';
import assert from 'node:assert/strict';
import {buildReport,assertClosedDay} from './audience_report.mjs';

test('UTC windows distinguish missing data from zero',()=>{
  const report=buildReport([{date:'2026-12-18',metrics:{siteVisits:0,botCommands:3}},
    {date:'2026-12-17',metrics:{botCommands:4}}],'2026-12-18');
  assert.equal(report.periods[0].metrics.siteVisits.value,0);
  assert.equal(report.periods[0].metrics.botCommands.value,3);
  assert.deepEqual(report.periods[1].metrics.botCommands,{value:null,coveredDays:2});
  assert.equal(report.periods[1].from,'2026-12-12');
  assert.equal(report.periods[2].from,'2026-11-19');
});
test('complete windows sum only within their boundaries',()=>{
  const rows=Array.from({length:30},(_,i)=>({date:new Date(Date.UTC(2026,11,18-i)).toISOString().slice(0,10),metrics:{siteViews:2}}));
  const p=buildReport(rows,'2026-12-18').periods;
  assert.deepEqual(p.map(x=>x.metrics.siteViews.value),[2,14,60]);
  assert.equal(p[0].metrics.botResponses.value,null);
});
test('reject invalid dates, fields, counts and duplicate days',()=>{
  const row={date:'2026-12-18',metrics:{botCommands:1}};
  for(const rows of [[row,row],[{...row,chatId:'x'}],[{...row,metrics:{username:'x'}}],
    [{...row,metrics:{botCommands:-1}}],[{...row,metrics:{botCommands:1.5}}],
    [{...row,date:'2026-02-30'}],[{...row,date:'2026-12-19'}]])
    assert.throws(()=>buildReport(rows,'2026-12-18'));
  assert.throws(()=>buildReport([], '2026-02-30'));
  assert.throws(()=>buildReport([{...row,metrics:{botCommands:Number.MAX_SAFE_INTEGER}},
    {date:'2026-12-17',metrics:{botCommands:1}}],'2026-12-18'));
});

test('CLI cutoff excludes current and future UTC days',()=>{
 const now=new Date('2026-12-18T00:00:00Z');
 assert.doesNotThrow(()=>assertClosedDay('2026-12-17',now));
 assert.throws(()=>assertClosedDay('2026-12-18',now),/REPORT_DAY_NOT_CLOSED/);
 assert.throws(()=>assertClosedDay('2026-12-19',now),/REPORT_DAY_NOT_CLOSED/);
 assert.throws(()=>assertClosedDay('2026-12-17',new Date(NaN)),/INVALID_CLOCK/);
});
