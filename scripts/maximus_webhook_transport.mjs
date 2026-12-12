// Narrow Telegram cutover adapter. No polling, messages, webhook deletion,
// redirects, retries, or executable entrypoint. Protected caller only.
import {secretOK,tokenOK} from '../bot/webhook-core.mjs';
import {APPROVED_WEBHOOK,inspectTelegram} from './maximus_telegram_readiness.mjs';

const READS=new Set(['getMe','getWebhookInfo','getChatMenuButton','getMyCommands']);
const MAX_RESPONSE=262144;
const validSecret=s=>secretOK(s)&&!/[\s]/.test(s);
const validToken=s=>tokenOK(s)&&!/[\s]/.test(s);

async function jsonBounded(response){
 if(!response?.ok||response.redirected||!response.body)throw Error('TELEGRAM_RESPONSE_REFUSED');
 const reader=response.body.getReader();
 const chunks=[];let total=0;
 try{
  for(;;){
   const {done,value}=await reader.read();
   if(done)break;
   total+=value.byteLength;
   if(total>MAX_RESPONSE){await reader.cancel();throw Error('TELEGRAM_RESPONSE_TOO_LARGE');}
   chunks.push(value);
  }
  const bytes=new Uint8Array(total);let offset=0;
  for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
  const data=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
  if(!data||data.ok!==true||!Object.hasOwn(data,'result'))throw Error('TELEGRAM_RESPONSE_REFUSED');
  return data.result;
 }finally{reader.releaseLock();}
}

function createTelegramCaller(token,fetcher){
 if(!validToken(token)||typeof fetcher!=='function')throw Error('INVALID_CUTOVER_CREDENTIALS');
 return async(method,body)=>{
  try{
   const response=await fetcher('https://api.telegram.org/bot'+token+'/'+method,{
    method:'POST',redirect:'error',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body),signal:AbortSignal.timeout(10000)});
   return await jsonBounded(response);
  }catch{throw Error('TELEGRAM_CUTOVER_REQUEST_FAILED');}
 };
}
function restrictReads(call){
 return async(method,body={})=>{
  if(!READS.has(method))throw Error('READ_ONLY_METHOD_REQUIRED');
  return call(method,body);
 };
}
// Readback callers have no write capability and require no webhook secret.
export function createTelegramReadOnlyTransport(token,{fetcher=fetch}={}){
 return restrictReads(createTelegramCaller(token,fetcher));
}
export function createTelegramCutoverTransport(token,secret,{fetcher=fetch}={}){
 if(!validSecret(secret))throw Error('INVALID_CUTOVER_CREDENTIALS');
 const call=createTelegramCaller(token,fetcher);
 const readOnly=restrictReads(call);
 let writeAttempted=false;
 return {
  readiness:()=>inspectTelegram(readOnly),
  readWebhook:()=>readOnly('getWebhookInfo'),
  writeWebhook:async body=>{
   // Explicit allowlist and fixed payload; no unreviewed fields or destination.
   if(!body||typeof body!=='object'||Array.isArray(body)||
      Object.keys(body).sort().join(',')!=='allowed_updates,drop_pending_updates,max_connections,secret_token,url'||
      body.url!==APPROVED_WEBHOOK||body.secret_token!==secret||
      body.drop_pending_updates!==false||body.max_connections!==1||
      !Array.isArray(body.allowed_updates)||body.allowed_updates.length!==1||body.allowed_updates[0]!=='message')
    throw Error('UNAPPROVED_WEBHOOK_WRITE');
   if(writeAttempted)throw Error('WEBHOOK_WRITE_ALREADY_ATTEMPTED');
   writeAttempted=true;
   // Construct a fresh exact body rather than passing caller-owned fields.
   return (await call('setWebhook',{url:APPROVED_WEBHOOK,secret_token:secret,
    allowed_updates:['message'],drop_pending_updates:false,max_connections:1}))===true;
  }
 };
}
