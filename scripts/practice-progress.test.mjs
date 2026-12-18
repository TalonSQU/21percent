import test from 'node:test';
import assert from 'node:assert/strict';
import {createPracticeProgress,progressKey} from '../docs/portal/practice-progress.mjs';
test('MATRIX progress persists only allowed IDs, counts once and resets its own key',()=>{
 const map=new Map([['theme','dark']]);const storage={getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};
 const p=createPracticeProgress(['real','reserve'],storage);
 assert.deepEqual(p.snapshot(),{count:0,total:2,next:'real'});
 assert.equal(p.complete('unknown'),false);assert.equal(p.complete('real'),true);assert.equal(p.complete('real'),false);
 assert.equal(map.get(progressKey),'["real"]');
 const q=createPracticeProgress(['real','reserve'],storage);assert.deepEqual(q.snapshot(),{count:1,total:2,next:'reserve'});
 q.complete('reserve');assert.equal(q.snapshot().next,null);q.reset();assert.equal(map.has(progressKey),false);assert.equal(map.get('theme'),'dark');
});
test('MATRIX progress tolerates malformed and unavailable storage',()=>{
 for(const raw of ['{','null','{"real":true}'])assert.equal(createPracticeProgress(['real'],{getItem:()=>raw}).snapshot().count,0);
 assert.equal(createPracticeProgress(['real'],{getItem:()=> '["real","real","unknown",42]'}).snapshot().count,1);
 const p=createPracticeProgress(['real'],{getItem(){throw Error()},setItem(){throw Error()},removeItem(){throw Error()}});
 assert.equal(p.complete('real'),true);assert.equal(p.snapshot().count,1);p.reset();assert.equal(p.snapshot().count,0);
});
