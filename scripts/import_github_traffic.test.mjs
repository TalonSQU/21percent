import test from 'node:test';
import assert from 'node:assert/strict';
import {parseTraffic,readTraffic} from './import_github_traffic.mjs';

test('imports only daily view counts, omitting unique visitors and other fields',()=>{
  const data={count:9,uniques:4,views:[
    {timestamp:'2026-12-18T00:00:00Z',count:5,uniques:2},
    {timestamp:'2026-12-17T00:00:00Z',count:4,uniques:2}]};
  assert.deepEqual(parseTraffic(data),[
    {date:'2026-12-17',metrics:{repositoryViews:4}},
    {date:'2026-12-18',metrics:{repositoryViews:5}}]);
});
test('rejects invalid or duplicate records and preserves missing days',()=>{
  const valid={timestamp:'2026-12-18T00:00:00Z',count:1};
  for(const views of [[valid,valid],[{...valid,count:-1}],[{...valid,count:1.2}],
    [{...valid,timestamp:'2026-02-30T00:00:00Z'}],[{...valid,timestamp:'2026-12-18T12:00:00Z'}]])
    assert.throws(()=>parseTraffic({views}));
  assert.deepEqual(parseTraffic({views:[]}),[]);
});
test('uses a fixed GET and hides CLI errors',()=>{
  let args;
  const rows=readTraffic((...a)=>{args=a;return '{"views":[]}';});
  assert.deepEqual(rows,[]);
  assert.equal(args[0],'gh');
  assert.deepEqual(args[1],['api','--method','GET','repos/TalonSQU/21percent/traffic/views?per=day']);
  assert.throws(()=>readTraffic(()=>{throw Error('secret');}),e=>e.message.startsWith('GITHUB_TRAFFIC_UNAVAILABLE')&&!e.message.includes('secret'));
  assert.throws(()=>readTraffic(()=>'{bad'));
});

test('optional closed UTC cutoff filters later rows and rejects current day before GET',()=>{
 const now=new Date('2026-12-18T00:00:00Z');
 const run=()=>JSON.stringify({views:[{timestamp:'2026-12-17T00:00:00Z',count:4},{timestamp:'2026-12-18T00:00:00Z',count:5}]});
 assert.deepEqual(readTraffic(run,'2026-12-17',now),[{date:'2026-12-17',metrics:{repositoryViews:4}}]);
 assert.throws(()=>readTraffic(()=>assert.fail('GET'),'2026-12-18',now),/REPORT_DAY_NOT_CLOSED/);
});
