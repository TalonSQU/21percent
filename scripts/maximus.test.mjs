import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readdir,rm} from 'node:fs/promises';
import {readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {replyTo,publicCommands,username,portal,nearestEvent} from '../bot/maximus.mjs';
import {resolveEventSchedule,selectUpcomingEvent} from '../docs/portal/content.mjs';
import {processBatch,runTelegram,runGuardedTelegram,makeApi,checkConfiguration,checkWebhookReadiness} from '../bot/telegram.mjs';
function update(id,text,opts={}){
 return {update_id:id,message:{chat:{id:123,type:'private'},from:{is_bot:false},text,entities:[{type:'bot_command',offset:0,length:text.split(/\s/)[0].length}],...opts}};
}
test('Public commands use the registered identity and common portal',()=>{
 assert.equal(username,'MaximusMD_bot');assert.deepEqual(publicCommands.map(c=>c.command),['start','help']);
 for(const text of ['/start','/start payload','/help@MaximusMD_bot']){
  const r=replyTo(update(1,text));assert.ok(r.text);assert.equal(r.reply_markup.inline_keyboard[0][0].web_app.url,portal);assert.deepEqual(r.reply_markup.inline_keyboard[1],[{text:'Лента клуба',web_app:{url:portal+'?view=feed'}}]);
 }
});
test('Start welcomes, help explains navigation without repeating full announcement',()=>{
 const now=new Date('2026-12-12T12:00:00Z');
 const e={id:'distinct-event',date:'2026-12-13',dateLabel:'13 декабря',time:'12:00–13:00',timezone:'UTC',venue:'Площадка',title:'Уникальное название встречи',invitation:'Уникальный полный анонс',published:'2026-12-07',status:'planned'};
 const start=replyTo(update(1,'/start'),now,[e]),help=replyTo(update(2,'/help'),now,[e]);
 assert.notEqual(start.text,help.text);
 assert.ok(start.text.includes(e.invitation));assert.ok(!help.text.includes(e.invitation));
 assert.ok(help.text.includes('Как пользоваться:')&&help.text.includes('/start —')&&help.text.includes('/help —'));
 assert.ok(help.text.includes(portal+'#'+e.id));
 assert.deepEqual(start.reply_markup,help.reply_markup);
 assert.deepEqual(start.reply_markup.inline_keyboard[1],[{text:'Лента клуба',web_app:{url:portal+'?view=feed'}}]);
 assert.ok(!help.text.includes('/42'));
});
test('MAXIMUS and portal share the same selection and show only published scheduled events',()=>{
 const rows=JSON.parse(readFileSync(new URL('../docs/portal/events.json',import.meta.url),'utf8'));
 const now=new Date('2026-12-07T12:00:00Z');
 const portalRows=rows.map(e=>({...e,...(resolveEventSchedule(e)||{start:null,end:null})}));
 const expected=selectUpcomingEvent(portalRows,now.getTime());
 assert.equal(nearestEvent(rows,now.getTime())?.event.id??null,expected?.id??null);
 for(const command of ['/start','/help']){
  const r=replyTo(update(1,command),now);
  assert.ok(r.text.length<=4096);
  for(const e of rows)assert.equal(r.text.includes(portal+'#'+e.id),e.id===expected?.id);
  if(expected&&command==='/start'){
   const e=rows.find(x=>x.id===expected.id);
   for(const text of [e.title,e.dateLabel,e.time,e.venue])assert.ok(r.text.includes(text),text);
  }
  const later=replyTo(update(1,command),new Date('9999-12-31T12:00:00Z'));
  for(const e of rows.filter(e=>e.date<'9999-12-31'))assert.ok(!later.text.includes(portal+'#'+e.id));
 }
 for(const e of rows)assert.ok(!replyTo(update(1,'/42'),now).text.includes(portal+'#'+e.id));
});
test('MAXIMUS prioritizes actual schedule across timezones, excludes terminal and unpublished records',()=>{
 const e=(id,date,time,timezone,status='planned',published='2026-12-01')=>({id,date,time,timezone,status,published,approved:'2026-12-01',title:'Тест '+id,dateLabel:date,venue:'Тестовая площадка',invitation:'Синтетический текст'});
 const rows=[
  e('second','2026-12-13','20:00–21:00','UTC'),
  e('cancelled','2026-12-13','15:00–16:00','UTC','cancelled'),
  e('held','2026-12-13','15:00–16:00','UTC','held'),
  e('unpublished','2026-12-13','15:00–16:00','UTC','planned','2026-12-14'),
  e('first','2026-12-14','01:00–02:00','Asia/Tokyo'),
  e('expired','2026-12-13','10:00–11:00','UTC')
 ];
 const before=JSON.stringify(rows);
 for(const [at,id,label] of [['2026-12-13T12:00:00Z','first','Ближайшая встреча'],['2026-12-13T16:30:00Z','first','По расписанию сейчас'],['2026-12-13T17:00:00Z','second','Ближайшая встреча'],['2026-12-13T21:00:00Z',null,null]]){
  const now=new Date(at),r=replyTo(update(1,'/help'),now,rows);
  for(const row of rows)assert.equal(r.text.includes(portal+'#'+row.id),row.id===id);
  if(id)assert.ok(r.text.includes('Ближайшее запланированное мероприятие:'));else assert.ok(!r.text.includes('Ближайшее запланированное мероприятие:'));
  const greeting=replyTo(update(1,'/start'),now,rows);
  if(label)assert.ok(greeting.text.includes(label));else assert.ok(!greeting.text.includes('Ближайшая встреча'));
  assert.ok(r.text.length<=4096);assert.deepEqual(r.reply_markup.inline_keyboard[1],[{text:'Лента клуба',web_app:{url:portal+'?view=feed'}}]);
 }
 assert.equal(JSON.stringify(rows),before);
 const legacy=e('legacy','2026-12-13','12:30–14:30',undefined);
 const legacyNow=new Date('2026-12-13T23:59:59Z');
 assert.ok(replyTo(update(1,'/start'),legacyNow,[legacy]).text.includes('Ближайшая по дате (часовой пояс не указан)'));
 assert.ok(!replyTo(update(1,'/start'),new Date('2026-12-14T00:00:00Z'),[legacy]).text.includes(portal+'#legacy'));
 const long={...rows[0],invitation:'x'.repeat(5000)};
 const compact=replyTo(update(1,'/start'),new Date('2026-12-13T12:00:00Z'),[long]);
 assert.ok(compact.text.length<=4096&&compact.text.includes(portal+'#second'));
 assert.equal(replyTo(update(1,'/42'),legacyNow,[legacy]).reply_markup,undefined);
 assert.ok(!replyTo(update(1,'/42'),legacyNow,[legacy]).text.includes(portal+'#legacy'));
});
test('Hidden command is separate, symbolic and never advertised',()=>{
 const r=replyTo(update(2,'/42'));assert.ok(r.text.includes('42')&&r.text.includes('Искатель вопроса')&&r.text.includes('постоянный учёт пока не реализован'));assert.equal(r.reply_markup,undefined);
 assert.ok(!JSON.stringify(publicCommands).includes('42'));assert.ok(!replyTo(update(3,'/start')).text.includes('/42'));
 for(const text of ['/42 extra','/42@AnotherBot','/420','42','/help extra'])assert.equal(replyTo(update(3,text)),null);
});
test('Ignores non-private, bot, non-command and malformed input',()=>{
 for(const opts of [{chat:{id:1,type:'group'}},{from:{is_bot:true}},{entities:[]},{entities:{}},{entities:[null]},{entities:[{type:'bot_command',offset:1,length:3}]},{chat:{id:-1,type:'private'}},{text:null}])assert.equal(replyTo(update(1,'/42',opts)),null);
 assert.equal(replyTo({edited_message:update(1,'/42').message}),null);
});
test('Batch is bounded, sequential and deduplicated within the process',async()=>{
 const sent=[];const s=await processBatch([update(3,'/42'),update(1,'/start'),update(1,'/start'),update(2,'/unknown')],undefined,async r=>sent.push(r));
 assert.deepEqual(s,{offset:4,replied:2,ignored:2});assert.equal(sent.length,2);
 await assert.rejects(processBatch(Array(21).fill(update(1,'/start')),undefined,async()=>{}),/Invalid update batch/);
 await assert.rejects(processBatch([update(1,'/start')],undefined,async()=>{throw Error('send failed')}),/send failed/);
});
test('Wrong identity and existing webhook stop before receiving messages',async()=>{
 await assert.rejects(runTelegram(async()=>({is_bot:true,username:'OtherBot'})),/Unexpected bot identity/);
 await assert.rejects(runTelegram(async m=>m==='getMe'?{is_bot:true,username}:{url:'https://example.test/'}),/Webhook already configured/);
});
test('Fake Telegram round trip and sanitized logs',async()=>{
 const calls=[],logs=[],controller=new AbortController();
 const api=async(method,body)=>{
  calls.push({method,body});if(method==='getMe')return {is_bot:true,username};
  if(method==='getWebhookInfo')return {url:''};
  if(method==='getUpdates'){if(calls.filter(c=>c.method==='getUpdates').length===1)return [update(5,'/42')];controller.abort();return [];}
  if(method==='sendMessage')return {message_id:7};
 };
 await runTelegram(api,controller.signal,x=>logs.push(x));
 assert.equal(calls.find(c=>c.method==='sendMessage').body.chat_id,123);
 assert.equal(calls.filter(c=>c.method==='getUpdates')[1].body.offset,6);
 assert.ok(!JSON.stringify(logs).includes('chat_id')&&!JSON.stringify(logs).includes('Искатель'));
});
test('API adapter refuses malformed credentials and hides network errors',async()=>{
 assert.throws(()=>makeApi('bad'),/Invalid|invalid/);
 const token='123456:abcdefghijklmnopqrstuvwx';
 const api=makeApi(token,async()=>{throw Error('URL contains '+token)});
 await assert.rejects(api('getMe'),e=>e.message==='Telegram request failed: getMe'&&!e.message.includes(token));
 await assert.rejects(api('deleteWebhook'),/Unsupported/);
});

function fakeConfiguration(overrides={}){
 const calls=[];
 const replies={getMe:{is_bot:true,username,first_name:'MAXIMUS',has_main_web_app:true,can_join_groups:false,can_read_all_group_messages:false,supports_inline_queries:false},getWebhookInfo:{url:''},getChatMenuButton:{type:'web_app',text:'Лекции',web_app:{url:portal}},getMyCommands:[],...overrides};
 return {calls,api:async(method,body)=>{calls.push({method,body});return replies[method];}};
}
test('Configuration preflight reads only, detects registered identity, menu and Main App',async()=>{
 const {calls,api}=fakeConfiguration();const r=await checkConfiguration(api);
 assert.equal(r.status,'PASS');assert.ok(Object.values(r.checks).every(Boolean));
 assert.deepEqual(calls.map(x=>x.method),['getMe','getWebhookInfo','getChatMenuButton',...Array(4).fill('getMyCommands')]);
 assert.ok(r.limitations.includes('main_app_url_not_available')&&r.limitations.includes('client_not_checked'));
 assert.deepEqual(calls.slice(3).map(x=>x.body),[{scope:{type:'default'}},{scope:{type:'all_private_chats'}},{scope:{type:'default'},language_code:'ru'},{scope:{type:'all_private_chats'},language_code:'ru'}]);
});
test('Preflight reports mismatches without printing URLs or command names',async()=>{
 const {api}=fakeConfiguration({getMe:{is_bot:true,username,first_name:'Other',has_main_web_app:false,can_join_groups:true,can_read_all_group_messages:true,supports_inline_queries:true},getWebhookInfo:{url:'https://private.example/secret'},getChatMenuButton:{type:'web_app',text:'Wrong',web_app:{url:'https://other.example/secret'}},getMyCommands:[{command:'42'},{command:'unexpected'}]});
 const r=await checkConfiguration(api);assert.equal(r.status,'REVIEW');assert.equal(r.checks.menu_url,false);assert.equal(r.checks.main_app,false);assert.equal(r.checks.commands_approved,false);assert.equal(r.checks.webhook_absent,false);
 assert.ok(r.commands.every(c=>!c.approved_only&&!c.hidden_absent));
 assert.ok(!JSON.stringify(r).includes('secret')&&!JSON.stringify(r).includes('unexpected'));
});
test('Preflight stops on wrong identity or malformed API data',async()=>{
 const wrong=fakeConfiguration({getMe:{is_bot:true,username:'OtherBot'}});
 await assert.rejects(checkConfiguration(wrong.api),/Unexpected bot identity/);assert.equal(wrong.calls.length,1);
 for(const [method,value,expected] of [['getWebhookInfo',{},/Invalid webhook/],['getChatMenuButton',{type:'other'},/Invalid menu/],['getMyCommands',[null],/Invalid commands/]]){
  await assert.rejects(checkConfiguration(fakeConfiguration({[method]:value}).api),expected);
 }
});
test('Read-only command preflight permits approved commands but rejects duplicates',async()=>{
 const approved=await checkConfiguration(fakeConfiguration({getMyCommands:publicCommands}).api);assert.equal(approved.status,'PASS');
 const duplicate=await checkConfiguration(fakeConfiguration({getMyCommands:[publicCommands[0],publicCommands[0]]}).api);assert.equal(duplicate.status,'REVIEW');
});


const expectedWebhook='https://maximus-21percent.test-subdomain.workers.dev/telegram';
const webhookInfo=(changes={})=>({url:'',has_custom_certificate:false,pending_update_count:0,...changes});
test('Cutover check reads identity and queue only; empty URL still waits for owner',async()=>{
 const {api,calls}=fakeConfiguration({getWebhookInfo:webhookInfo({pending_update_count:17})});
 const r=await checkWebhookReadiness(api,expectedWebhook);
 assert.equal(r.status,'WAITING');assert.equal(r.route,'absent');assert.equal(r.pending_update_count,17);
 assert.deepEqual(calls.map(x=>x.method),['getMe','getWebhookInfo']);
 assert.ok(r.limitations.includes('polling_consumers_not_verified')&&r.limitations.includes('owner_approval_required'));
});
test('Existing expected webhook is review, never automatic approval',async()=>{
 const {api}=fakeConfiguration({getWebhookInfo:webhookInfo({url:expectedWebhook,allowed_updates:['message']})});
 const r=await checkWebhookReadiness(api,expectedWebhook);
 assert.equal(r.status,'REVIEW');assert.equal(r.route,'expected');assert.equal(r.message_only,true);
});
test('Foreign webhook and unexpected certificate block; no confidential API fields in report',async()=>{
 const {api}=fakeConfiguration({getWebhookInfo:webhookInfo({url:'https://private.invalid/private-route',ip_address:'192.0.2.1',last_error_message:'private error text',last_error_date:100,last_synchronization_error_date:101})});
 const r=await checkWebhookReadiness(api,expectedWebhook);
 assert.equal(r.status,'BLOCKED');assert.equal(r.route,'foreign');assert.equal(r.delivery_error_reported,true);assert.equal(r.synchronization_error_reported,true);
 assert.ok(!JSON.stringify(r).includes('private')&&!JSON.stringify(r).includes('192.0.2.1'));
 const certificate=await checkWebhookReadiness(fakeConfiguration({getWebhookInfo:webhookInfo({url:expectedWebhook,has_custom_certificate:true})}).api,expectedWebhook);
 assert.equal(certificate.status,'BLOCKED');
});
test('Webhook check rejects wrong destination before API and wrong identity before webhook',async()=>{
 for(const url of ['http://maximus-21percent.test-subdomain.workers.dev/telegram',expectedWebhook+'?secret=x',expectedWebhook+'/',expectedWebhook+'\n',expectedWebhook.replace('.workers.dev','.workers.dev.invalid'),expectedWebhook.replace('test-subdomain','-bad')]){
  const {api,calls}=fakeConfiguration();
  await assert.rejects(checkWebhookReadiness(api,url),/Invalid expected webhook endpoint/);assert.equal(calls.length,0);
 }
 const wrong=fakeConfiguration({getMe:{is_bot:true,username:'OtherBot'}});
 await assert.rejects(checkWebhookReadiness(wrong.api,expectedWebhook),/Unexpected bot identity/);
 assert.equal(wrong.calls.length,1);
});
test('Malformed webhook metadata is refused, not silently normalized',async()=>{
 for(const change of [{pending_update_count:undefined},{pending_update_count:-1},{pending_update_count:1.5},{url:null},{has_custom_certificate:undefined},{allowed_updates:['message','message']},{allowed_updates:'message'},{last_error_date:-1},{last_synchronization_error_date:NaN}]){
  await assert.rejects(checkWebhookReadiness(fakeConfiguration({getWebhookInfo:webhookInfo(change)}).api,expectedWebhook),/Invalid webhook/);
 }
});
test('Cutover report distinguishes exact message-only subscription from missing or broad subscription',async()=>{
 for(const allowed_updates of [undefined,[],['message','callback_query']]){
  const r=await checkWebhookReadiness(fakeConfiguration({getWebhookInfo:webhookInfo({url:expectedWebhook,allowed_updates})}).api,expectedWebhook);
  assert.equal(r.message_only,false);assert.equal(r.status,'REVIEW');
 }
});

test('Malformed batch or offset fails closed before any reply',async()=>{
 const sent=[];const send=async r=>sent.push(r);
 for(const id of [null,undefined,-1,1.5,'7',NaN,Infinity,Number.MAX_SAFE_INTEGER]){
  for(const rows of [[update(1,'/start'),update(id,'/42')],[update(id,'/42'),update(1,'/start')]]){
   await assert.rejects(processBatch(rows,undefined,send),/Invalid update ID/);
   assert.equal(sent.length,0);
  }
 }
 for(const offset of [null,-1,1.5,'7',NaN,Infinity,Number.MAX_SAFE_INTEGER+1]){
  await assert.rejects(processBatch([update(1,'/start')],offset,send),/Invalid update offset/);
  assert.equal(sent.length,0);
 }
 const malformed=Array(2);malformed[0]=update(1,'/start');
 await assert.rejects(processBatch(malformed,undefined,send),/Invalid update ID/);
 assert.equal(sent.length,0);
});
test('Valid boundary IDs and cancellation preserve bounded sequential processing',async()=>{
 const sent=[];const send=async r=>sent.push(r);
 const high=Number.MAX_SAFE_INTEGER-1;
 assert.deepEqual(await processBatch([update(high,'/start')],high,send),{offset:Number.MAX_SAFE_INTEGER,replied:1,ignored:0});
 assert.deepEqual(await processBatch([update(high,'/start')],Number.MAX_SAFE_INTEGER,send),{offset:Number.MAX_SAFE_INTEGER,replied:0,ignored:1});
 const controller=new AbortController();controller.abort();
 assert.deepEqual(await processBatch([update(1,'/start')],0,send,controller.signal),{offset:0,replied:0,ignored:0});
 assert.equal(sent.length,1);
});

async function withGuard(fn){
 const dir=await mkdtemp(join(tmpdir(),'maximus-guard-'));
 try{await fn(join(dir,'session.lock'),dir);}
 finally{await rm(dir,{recursive:true,force:true});}
}
function runtimeApi(handler){
 return async(method,body,signal)=>{
  if(method==='getMe')return {is_bot:true,username};
  if(method==='getWebhookInfo')return {url:''};
  return handler(method,body,signal);
 };
}
test('Guard blocks a second consumer before API access and releases after confirmed stop',async()=>{
 await withGuard(async(guard,dir)=>{
  const controller=new AbortController(),logs=[],calls=[];
  let entered,release;const ready=new Promise(r=>entered=r),wait=new Promise(r=>release=r);
  const api=runtimeApi(async(method,body)=>{
   calls.push({method,body});
   if(method==='getUpdates'){entered();await wait;return [];}
  });
  const first=runGuardedTelegram(api,controller.signal,r=>logs.push(r),guard);
  await ready;
  await assert.rejects(runGuardedTelegram(async()=>{assert.fail('Second consumer contacted API');},undefined,()=>{},guard),/already active or recovery required/);
  controller.abort();release();await first;
  assert.deepEqual(await readdir(dir),[]);
  assert.equal(logs.at(-1).status,'released');
 });
});
test('Orderly stop after sending acknowledges only completed IDs, not returned rows',async()=>{
 await withGuard(async(guard,dir)=>{
  const controller=new AbortController(),calls=[],logs=[];
  const api=runtimeApi(async(method,body)=>{
   calls.push({method,body});
   if(method==='getUpdates')return body.timeout===0?[update(7,'/42')]:[update(5,'/start'),update(6,'/42')];
   if(method==='sendMessage'){controller.abort();return {message_id:7};}
  });
  await runGuardedTelegram(api,controller.signal,r=>logs.push(r),guard);
  assert.deepEqual(calls.map(c=>c.method),['getUpdates','sendMessage','getUpdates']);
  assert.equal(calls.at(-1).body.offset,6);assert.equal(calls.at(-1).body.timeout,0);
  assert.ok(logs.some(r=>r.event==='maximus_acknowledged_on_stop'));
  assert.deepEqual(await readdir(dir),[]);
 });
});
test('Uncertain send or final acknowledgement retains guard; restart makes no API calls',async()=>{
 for(const failure of ['sendMessage','ack']){
  await withGuard(async(guard,dir)=>{
   const controller=new AbortController(),logs=[];
   const api=runtimeApi(async(method,body)=>{
    if(method==='getUpdates'){
     if(body.timeout===0)throw Error('ack timeout');
     return [update(5,'/start')];
    }
    if(failure==='sendMessage')throw Error('send timeout');
    controller.abort();return {message_id:1};
   });
   await assert.rejects(runGuardedTelegram(api,controller.signal,r=>logs.push(r),guard),/timeout/);
   assert.deepEqual(await readdir(guard),[]);
   assert.equal(logs.at(-1).status,'recovery_required');
   assert.ok(!JSON.stringify(logs).includes('chat_id'));
   await assert.rejects(runGuardedTelegram(async()=>assert.fail('Replay attempted'),undefined,()=>{},guard),/recovery required/);
   assert.deepEqual(await readdir(dir),['session.lock']);
  });
 }
});
test('No persisted offset after empty acknowledged queue; error before first send releases guard',async()=>{
 await withGuard(async(guard,dir)=>{
  const offsets=[],controller=new AbortController();let polls=0;
  const api=runtimeApi(async(method,body)=>{
   if(method==='sendMessage')return {message_id:1};
   offsets.push(body.offset);polls++;
   if(polls===1)return [update(100,'/start')];
   if(polls===2)return [];
   controller.abort();return [];
  });
  await runGuardedTelegram(api,controller.signal,()=>{},guard);
  assert.deepEqual(offsets,[undefined,101,undefined]);
  await assert.rejects(runGuardedTelegram(async()=>{throw Error('network failure');},undefined,()=>{},guard),/network failure/);
  assert.deepEqual(await readdir(dir),[]);
 });
});
test('Abrupt child process exit leaves guard and prevents automatic replay',async()=>{
 await withGuard(async(guard,dir)=>{
  const moduleUrl=new URL('../bot/telegram.mjs',import.meta.url).href;
  const code=`import {runGuardedTelegram} from ${JSON.stringify(moduleUrl)};
   const api=async method=>{
    if(method==='getMe')return {is_bot:true,username:'MaximusMD_bot'};
    if(method==='getWebhookInfo')return {url:''};
    if(method==='getUpdates')return [{update_id:5,message:{chat:{id:123,type:'private'},text:'/start',entities:[{type:'bot_command',offset:0,length:6}]}}];
    if(method==='sendMessage')process.exit(17);
   };
   await runGuardedTelegram(api,undefined,()=>{},process.argv[1]);`;
  const child=spawnSync(process.execPath,['--input-type=module','-e',code,guard],{timeout:10000,encoding:'utf8',windowsHide:true});
  assert.equal(child.status,17);assert.equal(child.error,undefined);
  assert.deepEqual(await readdir(guard),[]);
  await assert.rejects(runGuardedTelegram(async()=>assert.fail('Restart contacted API'),undefined,()=>{},guard),/recovery required/);
  assert.deepEqual(await readdir(dir),['session.lock']);
 });
});
