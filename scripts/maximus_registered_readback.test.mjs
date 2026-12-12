import test from 'node:test';
import assert from 'node:assert/strict';
import {runRegisteredReadback,readbackContextOK} from './maximus_registered_readback.mjs';
import {createTelegramReadOnlyTransport} from './maximus_webhook_transport.mjs';
import {APPROVED_WEBHOOK} from './maximus_telegram_readiness.mjs';
import {portal,username} from '../bot/maximus.mjs';
const token='123456789:synthetic_token_12345678901234567890';
const registered={url:APPROVED_WEBHOOK,has_custom_certificate:false,pending_update_count:7,
 max_connections:1,allowed_updates:['message']};
const me={is_bot:true,username,first_name:'MAXIMUS',has_main_web_app:true,can_join_groups:false,
 can_read_all_group_messages:false,supports_inline_queries:false};
function fixture({webhooks=[registered],identity=me,menu={type:'web_app',text:'Лекции',web_app:{url:portal}},
 commands=[]}={}){
 const calls=[];let reads=0;
 const fetcher=async(url,options)=>{
  const method=url.split('/').at(-1);calls.push(method);
  assert.equal(options.method,'POST');assert.equal(options.redirect,'error');
  const values={getMe:identity,getChatMenuButton:menu,getMyCommands:commands};
  if(method==='getWebhookInfo')return new Response(JSON.stringify({ok:true,
   result:webhooks[Math.min(reads++,webhooks.length-1)]}));
  assert.ok(Object.hasOwn(values,method));
  return new Response(JSON.stringify({ok:true,result:values[method]}));
 };
 return {calls,fetcher};
}
test('Independent readback verifies route and configuration, not actual delivery',async()=>{
 const m=fixture();const r=await runRegisteredReadback(token,{fetcher:m.fetcher});
 assert.equal(r.status,'REGISTERED_CONFIGURATION_VERIFIED');
 assert.equal(r.pending_update_count,7);assert.equal(r.real_delivery_verified,false);
 assert.equal(r.write_attempted,false);
 assert.equal(m.calls.filter(x=>x==='getWebhookInfo').length,3);
 assert.ok(m.calls.every(x=>['getMe','getWebhookInfo','getChatMenuButton','getMyCommands'].includes(x)));
 assert.ok(!JSON.stringify(r).includes(token));
});
test('Read-only adapter refuses mutations and polling before any HTTP',async()=>{
 let calls=0;const api=createTelegramReadOnlyTransport(token,{fetcher:async()=>{calls++;throw Error('unexpected');}});
 for(const method of ['setWebhook','deleteWebhook','sendMessage','getUpdates'])
  await assert.rejects(api(method,{}),/READ_ONLY_METHOD_REQUIRED/);
 assert.equal(calls,0);
});
test('Absent, foreign, changed or malformed route is never verified',async()=>{
 for(const patch of [{url:''},{url:'https://private.invalid/secret'},{max_connections:2},
  {has_custom_certificate:true},{allowed_updates:['message','callback_query']},{pending_update_count:-1},
  {last_error_date:'bad'}]){
  for(const webhooks of [[{...registered,...patch}],[registered,{...registered,...patch},registered],
   [registered,registered,{...registered,...patch}]]){
   const m=fixture({webhooks});const r=await runRegisteredReadback(token,{fetcher:m.fetcher});
   assert.equal(r.status,'REVIEW');assert.equal(r.write_attempted,false);
   assert.ok(!JSON.stringify(r).includes('private.invalid'));
  }
 }
});
test('Any observed delivery or synchronization error requires review without leaking error text',async()=>{
 for(const key of ['last_error_date','last_synchronization_error_date']){
  const m=fixture({webhooks:[registered,{...registered,[key]:123,last_error_message:token},registered]});
  const r=await runRegisteredReadback(token,{fetcher:m.fetcher});
  assert.equal(r.status,'REVIEW');assert.equal(r.reason,'TELEGRAM_ERROR_REPORTED');
  assert.equal(r.real_delivery_verified,false);assert.ok(!JSON.stringify(r).includes(token));
 }
});
test('Identity, menu and command mismatches cannot pass',async()=>{
 for(const patch of [{identity:{...me,username:'other'}},{menu:{type:'default'}},
  {commands:[{command:'42'}]}]){
  const m=fixture(patch);const r=await runRegisteredReadback(token,{fetcher:m.fetcher});
  assert.equal(r.status,'REVIEW');assert.equal(r.write_attempted,false);
 }
});
test('Malformed token and network failure remain sanitized review',async()=>{
 let calls=0;const fetcher=async()=>{calls++;throw Error(token);};
 assert.equal((await runRegisteredReadback('short',{fetcher})).status,'REVIEW');assert.equal(calls,0);
 const r=await runRegisteredReadback(token,{fetcher});
 assert.equal(r.status,'REVIEW');assert.equal(calls,1);assert.ok(!JSON.stringify(r).includes(token));
});

test('Readback CLI admits only exact manual main workflow context',()=>{
 const sha='a'.repeat(40);
 const env={EXPECTED_SHA:sha,GITHUB_ACTIONS:'true',GITHUB_REPOSITORY:'TalonSQU/21percent',
  GITHUB_REF:'refs/heads/main',GITHUB_EVENT_NAME:'workflow_dispatch',GITHUB_SHA:sha,GITHUB_WORKFLOW_SHA:sha,
  GITHUB_WORKFLOW_REF:'TalonSQU/21percent/.github/workflows/maximus-webhook-readback.yml@refs/heads/main'};
 assert.equal(readbackContextOK(env),true);
 for(const patch of [{EXPECTED_SHA:sha+'\n'},{GITHUB_ACTIONS:'false'},{GITHUB_REPOSITORY:'other/repo'},
  {GITHUB_REF:'refs/heads/feature'},{GITHUB_EVENT_NAME:'push'},{GITHUB_SHA:'b'.repeat(40)},
  {GITHUB_WORKFLOW_SHA:'b'.repeat(40)},{GITHUB_WORKFLOW_REF:'other'}])
  assert.equal(readbackContextOK({...env,...patch}),false);
});
