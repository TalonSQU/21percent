import test from 'node:test';
import assert from 'node:assert/strict';
import {TARGET,DIGEST,CONFIRMATION,createWorkerVerifier,runProtectedCutover} from './maximus_registration_entry.mjs';
import {APPROVED_WEBHOOK} from './maximus_telegram_readiness.mjs';
import {portal,username} from '../bot/maximus.mjs';

const sha='a'.repeat(40), token='123456789:synthetic_token_12345678901234567890';
const secret='synthetic_webhook_secret_12345678901234567890';
const env={GITHUB_ACTIONS:'true',GITHUB_REPOSITORY:'TalonSQU/21percent',GITHUB_REF:'refs/heads/main',
 GITHUB_EVENT_NAME:'workflow_dispatch',GITHUB_SHA:sha,GITHUB_WORKFLOW_SHA:sha,GITHUB_RUN_ATTEMPT:'1',GITHUB_RUN_NUMBER:'1',
 GITHUB_WORKFLOW_REF:'TalonSQU/21percent/.github/workflows/maximus-webhook-registration.yml@refs/heads/main',
 GITHUB_RUN_ID:'123',EXPECTED_SHA:sha,TARGET_VERSION:TARGET,CUTOVER_CONFIRMATION:CONFIRMATION,
 MAXIMUS_BOT_TOKEN:token,TELEGRAM_WEBHOOK_SECRET:secret,GH_TOKEN:'synthetic-gh',
 CLOUDFLARE_ACCOUNT_ID:'b'.repeat(32),CLOUDFLARE_API_TOKEN:'synthetic-cf',UNRELATED_SECRET:'never-pass'};
const evidence={version:TARGET,module_sha256:DIGEST,enabled:true,bindings_verified:true,
 namespace_verified:true,unauthorized_status:403,authenticated_invalid_status:400};
function mock(){
 const calls=[];let registered=false;
 const fetcher=async(url,options)=>{
  const method=url.split('/').at(-1);calls.push(method);
  const responses={
   getMe:{is_bot:true,username,first_name:'MAXIMUS',has_main_web_app:true,can_join_groups:false,
    can_read_all_group_messages:false,supports_inline_queries:false},
   getWebhookInfo:registered?{url:APPROVED_WEBHOOK,has_custom_certificate:false,pending_update_count:7,
    max_connections:1,allowed_updates:['message']}:{url:'',has_custom_certificate:false,pending_update_count:7},
   getChatMenuButton:{type:'web_app',text:'Лекции',web_app:{url:portal}},
   getMyCommands:[]};
  if(method==='setWebhook'){
   assert.deepEqual(JSON.parse(options.body),{url:APPROVED_WEBHOOK,secret_token:secret,
    allowed_updates:['message'],drop_pending_updates:false,max_connections:1});
   registered=true;return new Response(JSON.stringify({ok:true,result:true}));
  }
  assert.ok(Object.hasOwn(responses,method));
  return new Response(JSON.stringify({ok:true,result:responses[method]}));
 };
 return {calls,fetcher};
}
test('Verifier uses fixed no-shell process, bounded output and excludes bot token',()=>{
 const verify=createWorkerVerifier(env,{execute:(exe,args,opts)=>{
  assert.equal(exe,'python3');assert.equal(args.length,1);assert.ok(args[0].endsWith('maximus_registration_worker.py'));
  assert.equal(opts.shell,false);assert.equal(opts.maxBuffer,32768);assert.equal(opts.timeout,150000);
  assert.equal(opts.env.TELEGRAM_WEBHOOK_SECRET,secret);
  assert.equal(opts.env.GITHUB_RUN_NUMBER,'1');
  assert.ok(!Object.hasOwn(opts.env,'MAXIMUS_BOT_TOKEN')&&!Object.hasOwn(opts.env,'UNRELATED_SECRET'));
  return JSON.stringify(evidence);
 }});
 assert.deepEqual(verify(),evidence);
});
test('Untrusted context refuses before any external call',async()=>{
 for(const patch of [{GITHUB_RUN_ATTEMPT:'2'},{GITHUB_RUN_NUMBER:'2'},{GITHUB_RUN_NUMBER:undefined},{GITHUB_REF:'refs/heads/feature'},
  {GITHUB_WORKFLOW_REF:'other'},{CUTOVER_CONFIRMATION:'no'},{TARGET_VERSION:'other'},
  {GITHUB_WORKFLOW_SHA:'b'.repeat(40)}]){
  let calls=0;
  const fail=()=>{calls++;throw Error('unexpected');};
  const r=await runProtectedCutover({...env,...patch},{execute:fail,fetcher:fail});
  assert.equal(r.status,'BLOCKED');assert.equal(r.write_attempted,false);assert.equal(calls,0);
 }
});
test('Missing or malformed Worker evidence fails closed without Telegram HTTP',async()=>{
 for(const bad of ['not json',JSON.stringify({...evidence,enabled:1}),JSON.stringify({...evidence,extra:true})]){
  const m=mock();
  const r=await runProtectedCutover(env,{execute:()=>bad,fetcher:m.fetcher});
  assert.equal(r.status,'BLOCKED');assert.equal(r.write_attempted,false);assert.deepEqual(m.calls,[]);
 }
 const m=mock();
 const r=await runProtectedCutover(env,{execute:()=>{throw Error(token+secret);},fetcher:m.fetcher});
 assert.equal(r.status,'BLOCKED');assert.ok(!JSON.stringify(r).includes(secret));assert.deepEqual(m.calls,[]);
});
test('Protected composition checks real adapter and Worker before and after the single write',async()=>{
 const m=mock();let checks=0;
 const r=await runProtectedCutover(env,{execute:()=>{checks++;return JSON.stringify(evidence);},fetcher:m.fetcher});
 assert.equal(r.status,'REGISTERED');assert.equal(r.pending_update_count,7);assert.equal(checks,3);
 assert.equal(m.calls.filter(x=>x==='setWebhook').length,1);assert.ok(!JSON.stringify(r).includes(secret));
});
test('Second Worker refusal prevents write; post-write refusal remains REVIEW',async()=>{
 for(const failAt of [2,3]){
  const m=mock();let checks=0;
  const r=await runProtectedCutover(env,{execute:()=>{
   if(++checks===failAt)throw Error('refused');return JSON.stringify(evidence);
  },fetcher:m.fetcher});
  assert.equal(r.status,failAt===2?'BLOCKED':'REVIEW');
  assert.equal(m.calls.filter(x=>x==='setWebhook').length,failAt===2?0:1);
 }
});

test('Verifier diagnostics use only fixed categories and never echo stderr',async()=>{
 for(const [stderr,category] of [
  ['MAXIMUS_REGISTRATION_WORKER_REFUSED TRIAL\n','TRIAL'],
  ['MAXIMUS_REGISTRATION_WORKER_REFUSED DEPLOYMENT\r\n','DEPLOYMENT'],
  ['MAXIMUS_REGISTRATION_WORKER_REFUSED SOURCE '+secret+'\n','UNKNOWN'],
  [token+'\nMAXIMUS_REGISTRATION_WORKER_REFUSED TRIAL\n','UNKNOWN'],
  ['MAXIMUS_REGISTRATION_WORKER_REFUSED OTHER\n','UNKNOWN']]){
  const m=mock(),diagnostics=[];
  const r=await runProtectedCutover(env,{execute:()=>{
   throw Object.assign(Error(secret),{stderr});
  },fetcher:m.fetcher,diagnostic:row=>diagnostics.push(row)});
  assert.equal(r.status,'BLOCKED');assert.equal(r.write_attempted,false);
  assert.deepEqual(m.calls,[]);
  assert.deepEqual(diagnostics,[{event:'MAXIMUS_REGISTRATION_VERIFIER_REFUSED',verification:1,category}]);
  assert.ok(!JSON.stringify(diagnostics).includes(secret));
 }
});
test('Post-write verifier refusal emits a safe diagnostic and never retries',async()=>{
 const m=mock(),diagnostics=[];let checks=0;
 const r=await runProtectedCutover(env,{execute:()=>{
  if(++checks===3)throw Object.assign(Error(secret),{stderr:'MAXIMUS_REGISTRATION_WORKER_REFUSED DEPLOYMENT\n'});
  return JSON.stringify(evidence);
 },fetcher:m.fetcher,diagnostic:row=>diagnostics.push(row)});
 assert.equal(r.status,'REVIEW');assert.equal(r.write_attempted,true);
 assert.equal(m.calls.filter(x=>x==='setWebhook').length,1);
 assert.deepEqual(diagnostics,[{event:'MAXIMUS_REGISTRATION_VERIFIER_REFUSED',verification:3,category:'DEPLOYMENT'}]);
});
