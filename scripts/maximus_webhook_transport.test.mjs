import test from 'node:test';
import assert from 'node:assert/strict';
import {createTelegramCutoverTransport} from './maximus_webhook_transport.mjs';
import {registerWebhookOnce} from './maximus_cutover.mjs';
import {APPROVED_WEBHOOK} from './maximus_telegram_readiness.mjs';
import {portal,username} from '../bot/maximus.mjs';
const token='123456789:synthetic_token_12345678901234567890';
const secret='synthetic_webhook_secret_12345678901234567890';
const target='12345678-1234-1234-1234-123456789abc',digest='a'.repeat(64);
const body={url:APPROVED_WEBHOOK,secret_token:secret,allowed_updates:['message'],
 drop_pending_updates:false,max_connections:1};
const absent={url:'',has_custom_certificate:false,pending_update_count:7};
const registered={url:APPROVED_WEBHOOK,has_custom_certificate:false,pending_update_count:7,
 max_connections:1,allowed_updates:['message']};
const ok=result=>new Response(JSON.stringify({ok:true,result}));
const evidence={version:target,module_sha256:digest,enabled:true,bindings_verified:true,
 namespace_verified:true,unauthorized_status:403,authenticated_invalid_status:400};

test('Real readiness adapter and exact setWebhook transport compose without queue drop',async()=>{
 const calls=[];let written=false;
 const fetcher=async(url,options)=>{
  const method=url.split('/').at(-1);calls.push(method);
  assert.equal(options.method,'POST');assert.equal(options.redirect,'error');
  assert.equal(url,'https://api.telegram.org/bot'+token+'/'+method);
  switch(method){
   case 'getMe': return ok({is_bot:true,username,first_name:'MAXIMUS',has_main_web_app:true,
     can_join_groups:false,can_read_all_group_messages:false,supports_inline_queries:false});
   case 'getWebhookInfo': return ok(written?registered:absent);
   case 'getChatMenuButton': return ok({type:'web_app',text:'Лекции',web_app:{url:portal}});
   case 'getMyCommands': return ok([]);
   case 'setWebhook':
    assert.deepEqual(JSON.parse(options.body),body);written=true;return ok(true);
   default: assert.fail('Unexpected Telegram method');
  }
 };
 const adapter=createTelegramCutoverTransport(token,secret,{fetcher});
 const result=await registerWebhookOnce({approvedUrl:APPROVED_WEBHOOK,expectedVersion:target,
  expectedDigest:digest,secret,verifyWorker:async()=>evidence,...adapter});
 assert.equal(result.status,'REGISTERED');assert.equal(result.pending_update_count,7);
 assert.equal(calls.filter(x=>x==='setWebhook').length,1);
 assert.ok(!JSON.stringify(result).includes(secret));
 await assert.rejects(adapter.writeWebhook(body),/WEBHOOK_WRITE_ALREADY_ATTEMPTED/);
});

test('Transport refuses unsafe destination, fields, credentials and queue reset without HTTP',async()=>{
 let calls=0;const fetcher=async()=>{calls++;return ok(true);};
 for(const [t,s] of [[token+'\n',secret],[token,secret+'\n'],['short',secret],[token,'short']])
  assert.throws(()=>createTelegramCutoverTransport(t,s,{fetcher}),/INVALID_CUTOVER_CREDENTIALS/);
 const adapter=createTelegramCutoverTransport(token,secret,{fetcher});
 for(const patch of [{url:'https://other.invalid/telegram'},{secret_token:'other'},{drop_pending_updates:true},
   {max_connections:40},{allowed_updates:['message','callback_query']},{extra:true}]){
  await assert.rejects(adapter.writeWebhook({...body,...patch}),/UNAPPROVED_WEBHOOK_WRITE/);
 }
 assert.equal(calls,0);
});

test('Ambiguous write cannot be retried by the same adapter or leak secret',async()=>{
 let calls=0;const adapter=createTelegramCutoverTransport(token,secret,{fetcher:async()=>{
  calls++;throw Error(token+secret);
 }});
 await assert.rejects(adapter.writeWebhook(body),error=>error.message==='TELEGRAM_CUTOVER_REQUEST_FAILED');
 await assert.rejects(adapter.writeWebhook(body),/WEBHOOK_WRITE_ALREADY_ATTEMPTED/);
 assert.equal(calls,1);
});

test('Non-boolean acknowledgement is never success',async()=>{
 for(const value of [false,'true',{ok:true}]){
  const adapter=createTelegramCutoverTransport(token,secret,{fetcher:async()=>ok(value)});
  assert.equal(await adapter.writeWebhook(body),false);
 }
});

test('Bounded malformed or non-success read responses are refused safely',async()=>{
 for(const response of [new Response('x'.repeat(262145)),new Response('not json'),
  new Response(JSON.stringify({ok:false,description:token}),{status:400}),new Response('{}')]){
  const adapter=createTelegramCutoverTransport(token,secret,{fetcher:async()=>response});
  await assert.rejects(adapter.readWebhook(),error=>error.message==='TELEGRAM_CUTOVER_REQUEST_FAILED');
 }
});
