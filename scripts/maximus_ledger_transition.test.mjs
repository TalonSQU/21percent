// Offline acceptance evidence only: shared synthetic SQLite across exact builds.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp, readdir, readFile, realpath, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import miniflare from 'miniflare';
const {Miniflare,convertV4MiniflareOptions}=miniflare;
const config=JSON.parse(await readFile(new URL('../wrangler.jsonc',import.meta.url),'utf8'));
const token='000000:TEST_ONLY_NOT_A_REAL_TELEGRAM_TOKEN_000000';
const secret='test_only_webhook_secret_never_production_12345';
const endpoint='http://localhost/telegram';
// A profile is a fixed reviewed pair, never arbitrary caller-supplied digests.
// The historical migration test retains the same default and exact pins.
const profiles=new Map([
 ['migration',{old:'b1dc907289a86e99d3b366801426d327a9fe8e5c144131e8cf5e6cd697f49d06',oldSize:61947,new:'33d87ab13087e8eee0e4c18ecdc2289f7290f166aa4971036edd6086788f3366',newSize:48371}],
 ['event-236',{old:'33d87ab13087e8eee0e4c18ecdc2289f7290f166aa4971036edd6086788f3366',oldSize:48371,new:'55ee656040c497be5da80f24b94ddd766f51ccb66412cf909f6a91a6613c4352',newSize:49137}]
]);
const profileName=process.env.MAXIMUS_TRANSITION_PROFILE??'migration';
assert.ok(profiles.has(profileName),'unknown reviewed transition profile');
const {old:expectedOld,oldSize,new:expectedNew,newSize}=profiles.get(profileName);

async function exactBundle(directory,digest,size){
 assert.ok(directory,'explicit offline bundle directory required');
 const root=await realpath(directory);
 const files=(await readdir(root,{withFileTypes:true})).filter(e=>/\.(?:m?js)$/.test(e.name));
 assert.equal(files.length,1);
 assert.ok(files[0].isFile()&&!files[0].isSymbolicLink());
 const scriptPath=resolve(root,files[0].name);
 const bytes=await readFile(scriptPath);
 assert.equal(bytes.length,size);
 assert.equal(createHash('sha256').update(bytes).digest('hex'),digest);
 return {root,scriptPath};
}
const update=id=>({update_id:id,message:{chat:{id:123,type:'private'},from:{is_bot:false},text:'/start',entities:[{type:'bot_command',offset:0,length:6}]}});

test('Reviewed old Worker → candidate → old Worker preserves delivery claims on one SQLite store',async()=>{
 const old=await exactBundle(process.env.MAXIMUS_OLD_BUNDLE_DIR,expectedOld,oldSize);
 const next=await exactBundle(process.env.MAXIMUS_NEW_BUNDLE_DIR,expectedNew,newSize);
 assert.notEqual(old.root,next.root);
 assert.equal(config.durable_objects.bindings.length,1);
 assert.equal(config.durable_objects.bindings[0].name,'DELIVERY');
 assert.equal(config.durable_objects.bindings[0].class_name,'MaximusDelivery');
 const data=await mkdtemp(join(tmpdir(),'maximus-transition-'));
 let mf=null,sends=0,unexpected=0,failNext=false;
 const replies=[];
 const counts=[];
 const outboundService=async request=>{
  if(request.url!=='https://api.telegram.org/bot'+token+'/sendMessage'||request.method!=='POST'){
   unexpected++;return new Response('Blocked',{status:502});
  }
  const body=await request.json();
  if(body.chat_id!==123||typeof body.text!=='string'){
   unexpected++;return new Response('Invalid',{status:400});
  }
  sends++;replies.push(body);
  if(failNext){failNext=false;return new Response('Unavailable',{status:502});}
  return Response.json({ok:true,result:{message_id:sends}});
 };
 const start=bundle=>new Miniflare(convertV4MiniflareOptions({
  name:config.name,modules:true,scriptPath:bundle.scriptPath,modulesRoot:bundle.root,
  compatibilityDate:config.compatibility_date,cf:false,outboundService,resourcePersistencePath:data,
  durableObjects:{DELIVERY:{className:'MaximusDelivery',useSQLite:true}},
  bindings:{MAXIMUS_ENABLED:'1',MAXIMUS_BOT_TOKEN:token,TELEGRAM_WEBHOOK_SECRET:secret}
 }));
 const post=(id,header=secret,url=endpoint)=>mf.dispatchFetch(url,{method:'POST',
  headers:{'Content-Type':'application/json','X-Telegram-Bot-Api-Secret-Token':header},
  body:JSON.stringify(update(id))});
 const attempt=async(id,expected)=>{
  assert.deepEqual((await Promise.all([post(id),post(id),post(id)])).map(r=>r.status),[200,200,200]);
  assert.equal(sends,expected,'unexpected delivery attempt for update '+id);
 };
 const switchTo=async bundle=>{
  if(mf){await mf.dispose();mf=null;}
  mf=start(bundle);
  assert.equal((await post(900,'wrong')).status,403);
  assert.equal((await post(901,secret,'http://localhost/other')).status,404);
 };
 try{
  await switchTo(old);
  await attempt(101,1);
  failNext=true;await attempt(102,2);assert.equal(failNext,false);
  counts.push(sends);
  await switchTo(next);
  await attempt(101,2);await attempt(102,2);
  await attempt(103,3);
  failNext=true;await attempt(104,4);assert.equal(failNext,false);
  counts.push(sends);
  await switchTo(old);
  for(const id of [101,102,103,104])await attempt(id,4);
  await attempt(105,5);
  counts.push(sends);
  assert.equal(unexpected,0);
  assert.deepEqual(counts,[2,4,5]);
  // The actual public navigation contract survives both transitions.
  for(const reply of replies){
   assert.deepEqual(reply.reply_markup.inline_keyboard[0][0],{text:'Лекции и практикум',web_app:{url:'https://talonsqu.github.io/21percent/'}});
   assert.deepEqual(reply.reply_markup.inline_keyboard[1][0],{text:'Лента клуба',web_app:{url:'https://talonsqu.github.io/21percent/?view=feed'}});
  }
  console.log('MAXIMUS_LEDGER_TRANSITION '+JSON.stringify({
   status:'OFFLINE_TRANSITION_VERIFIED',profile:profileName,accepted_sha256:expectedOld,candidate_sha256:expectedNew,
   attempted_sends_by_phase:counts,duplicate_attempts:0,unexpected_outbound:unexpected,
   shared_test_store:true,production_verified:false,deployment_authorized:false}));
 }finally{
  try{if(mf)await mf.dispose();}finally{await rm(data,{recursive:true,force:true});}
 }
});
