import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, readdir, readFile, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import miniflare from 'miniflare';
const {Miniflare,convertV4MiniflareOptions}=miniflare;

const config=JSON.parse(await readFile(new URL('../wrangler.jsonc',import.meta.url),'utf8'));
const bundleDir=process.env.MAXIMUS_BUNDLE_DIR;
assert.ok(bundleDir,'MAXIMUS_BUNDLE_DIR must point to Wrangler dry-run output');
const files=(await readdir(bundleDir)).filter(n=>/\.(?:m?js)$/.test(n));
assert.equal(files.length,1,'expected one bundled entry');
const scriptPath=resolve(bundleDir,files[0]);
const token='000000:TEST_ONLY_NOT_A_REAL_TELEGRAM_TOKEN_000000';
const secret='test_only_webhook_secret_never_production_12345';
const update=(id=1,type='private')=>({update_id:id,message:{chat:{id:123,type},from:{is_bot:false},text:'/start',entities:[{type:'bot_command',offset:0,length:6}]}});
const endpoint='http://localhost/telegram';

test('Bundled Worker and SQLite Durable Object on workerd, offline Telegram mock, restart and retries',async()=>{
 const data=await mkdtemp(join(tmpdir(),'maximus-worker-test-'));
 let sends=0,unexpected=0,mf,redirectNext=false,failNext=false,malformedNext=false;
 const replies=[];
 // Every outbound fetch is intercepted by workerd's configured service. Never forward to the network.
 const outboundService=async request=>{
  if(request.url!=='https://api.telegram.org/bot'+token+'/sendMessage'||request.method!=='POST'){unexpected++;return new Response('Blocked',{status:502});}
  const body=await request.json();
  if(body.chat_id!==123||typeof body.text!=='string'){unexpected++;return new Response('Invalid',{status:400});}
  sends++;replies.push(body);
  if(redirectNext){redirectNext=false;return new Response(null,{status:302,headers:{Location:'https://blocked.invalid/'}});}
  if(failNext){failNext=false;return new Response('Unavailable',{status:502});}
  if(malformedNext){malformedNext=false;return Response.json({ok:true,result:{}});}
  return Response.json({ok:true,result:{message_id:7}});
 };
 const start=enabled=>new Miniflare(convertV4MiniflareOptions({
  name:config.name,modules:true,scriptPath,modulesRoot:resolve(bundleDir),compatibilityDate:config.compatibility_date,
  cf:false,outboundService,resourcePersistencePath:data,
  durableObjects:{DELIVERY:{className:config.durable_objects.bindings[0].class_name,useSQLite:true}},
  bindings:{MAXIMUS_ENABLED:enabled,MAXIMUS_BOT_TOKEN:token,TELEGRAM_WEBHOOK_SECRET:secret}
 }));
 const post=(body,header=secret,url=endpoint)=>mf.dispatchFetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Telegram-Bot-Api-Secret-Token':header},body:typeof body==='string'?body:JSON.stringify(body)});
 try {
  assert.equal(config.vars.MAXIMUS_ENABLED,'0');
  assert.equal(config.migrations[0].new_sqlite_classes[0],'MaximusDelivery');
  mf=start('0');
  assert.equal((await post(update())).status,503);
  assert.equal(sends,0);
  await mf.dispose();mf=start('1');
  assert.equal((await mf.dispatchFetch(endpoint)).status,405);
  assert.equal((await post(update(),secret,'http://localhost/other')).status,404);
  assert.equal((await post(update(),'wrong')).status,403);
  assert.equal((await post('{')).status,400);
  assert.equal((await post('x'.repeat(65537))).status,413);
  assert.equal((await post(update(2,'group'))).status,200);
  assert.equal(sends,0);
  const responses=await Promise.all([post(update()),post(update()),post(update())]);
  assert.deepEqual(responses.map(r=>r.status),[200,200,200]);
  assert.equal(sends,1);
  await mf.dispose();mf=start('1');
  assert.equal((await post(update())).status,200);
  assert.equal(sends,1,'durable claim must survive runtime restart');
  assert.equal((await post(update(3))).status,200);
  assert.equal(sends,2,'distinct update must be delivered');
  redirectNext=true;
  assert.equal((await post(update(4))).status,200);
  assert.equal((await post(update(4))).status,200);
  assert.equal(sends,3,'redirected request must be attempted only once');
  // A pre-registration queued update may be of an old, unwanted type.
  const legacy={update_id:5,callback_query:{id:'test-only',data:'ignored'}};
  assert.equal((await post(legacy)).status,200);
  assert.equal(sends,3,'unsupported queued update must not cause a send');
  // Simulate an ambiguous outbound outcome after the service received the request.
  failNext=true;
  const ambiguous=await Promise.all([post(update(6)),post(update(6)),post(update(6))]);
  assert.deepEqual(ambiguous.map(r=>r.status),[200,200,200]);
  assert.equal(sends,4,'ambiguous external result must never trigger another send attempt');
  await mf.dispose();mf=start('1');
  assert.equal((await post(update(6))).status,200);
  assert.equal(sends,4,'ambiguous claim must survive runtime restart');
  // A successful HTTP status alone does not establish a Telegram message receipt.
  malformedNext=true;
  assert.equal((await post(update(7))).status,200);
  assert.equal((await post(update(7))).status,200);
  assert.equal(sends,5,'malformed acknowledgement must not trigger retry');
  // A different user update still gets its own attempt; no global deadlock.
  assert.equal((await post(update(8))).status,200);
  assert.equal(sends,6,'new update must be processed after ambiguous outcomes');
  const help=update(9);help.message.text='/help';help.message.entities[0].length=5;
  assert.equal((await post(help)).status,200);
  assert.equal(sends,7);
  const startReply=replies[0],helpReply=replies.at(-1);
  assert.ok(helpReply.text.includes('Как пользоваться:'));
  assert.notEqual(startReply.text,helpReply.text);
  for(const reply of [startReply,helpReply]){
   assert.deepEqual(reply.reply_markup.inline_keyboard[0][0],{text:'Лекции и практикум',web_app:{url:'https://talonsqu.github.io/21percent/'}});
   assert.deepEqual(reply.reply_markup.inline_keyboard[1][0],{text:'Лента клуба',web_app:{url:'https://talonsqu.github.io/21percent/?view=feed'}});
  }
  assert.equal(unexpected,0,'no redirect or other outbound request may escape the mock');
 } finally {
  try{if(mf)await mf.dispose();}finally{await rm(data,{recursive:true,force:true});}
 }
});
