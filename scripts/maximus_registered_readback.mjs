// Independent readback after registration or ambiguous registration response.
// No setWebhook, deleteWebhook, polling, messages or access to the webhook secret.
import {pathToFileURL} from 'node:url';
import {checkConfiguration,checkWebhookReadiness} from '../bot/telegram.mjs';
import {APPROVED_WEBHOOK} from './maximus_telegram_readiness.mjs';
import {createTelegramReadOnlyTransport} from './maximus_webhook_transport.mjs';

const CHECKS=['identity','display_name','main_app','menu_url','menu_label','groups_disabled',
 'group_privacy','inline_disabled','webhook_absent','commands_approved'];
const safeCount=x=>Number.isSafeInteger(x)&&x>=0;
const review=reason=>({status:'REVIEW',reason,real_delivery_verified:false,write_attempted:false});
export async function verifyRegisteredTelegram(readOnly){
 if(typeof readOnly!=='function')return review('MISSING_READ_ONLY_TRANSPORT');
 let deliveryError=false,synchronizationError=false;
 const guarded=async(method,body,signal)=>{
  const result=await readOnly(method,body,signal);
  if(method==='getWebhookInfo'){
   if(result?.url!==APPROVED_WEBHOOK||result.has_custom_certificate!==false||
      result.max_connections!==1||!safeCount(result.pending_update_count)||
      !Array.isArray(result.allowed_updates)||result.allowed_updates.length!==1||
      result.allowed_updates[0]!=='message')throw Error('REGISTERED_WEBHOOK_MISMATCH');
   for(const key of ['last_error_date','last_synchronization_error_date']){
    if(result[key]!==undefined&&(!Number.isSafeInteger(result[key])||result[key]<=0))
     throw Error('INVALID_ERROR_TIMESTAMP');
   }
   deliveryError ||= result.last_error_date!==undefined;
   synchronizationError ||= result.last_synchronization_error_date!==undefined;
  }
  return result;
 };
 try{
  const before=await checkWebhookReadiness(guarded,APPROVED_WEBHOOK);
  const configuration=await checkConfiguration(guarded);
  const after=await checkWebhookReadiness(guarded,APPROVED_WEBHOOK);
  const checks=configuration.checks;
  if(before.route!=='expected'||after.route!=='expected'||configuration.status!=='REVIEW'||
     !checks||Object.keys(checks).length!==CHECKS.length||
     !CHECKS.every(key=>Object.hasOwn(checks,key)&&checks[key]===(key!=='webhook_absent')))
   return review('REGISTERED_CONFIGURATION_MISMATCH');
  const result={route_verified:true,identity_verified:true,configuration_verified:true,
   message_only:true,max_connections:1,pending_update_count:after.pending_update_count,
   delivery_error_reported:deliveryError,synchronization_error_reported:synchronizationError,
   real_delivery_verified:false,write_attempted:false};
  if(deliveryError||synchronizationError)return {...result,status:'REVIEW',reason:'TELEGRAM_ERROR_REPORTED'};
  return {...result,status:'REGISTERED_CONFIGURATION_VERIFIED',reason:'REAL_DELIVERY_NOT_VERIFIED'};
 }catch{return review('REGISTERED_READBACK_REFUSED');}
}
export async function runRegisteredReadback(token,{fetcher=fetch}={}){
 try{return await verifyRegisteredTelegram(createTelegramReadOnlyTransport(token,{fetcher}));}
 catch{return review('REGISTERED_READBACK_REFUSED');}
}
// Only the protected readback workflow may invoke the CLI. The testable
// transport above is deliberately independent of GitHub.
export function readbackContextOK(env){
 const sha=env.EXPECTED_SHA;
 return typeof sha==='string'&&sha.length===40&&/^[0-9a-f]{40}$/.test(sha)&&
 env.GITHUB_ACTIONS==='true'&&env.GITHUB_REPOSITORY==='TalonSQU/21percent'&&
 env.GITHUB_REF==='refs/heads/main'&&env.GITHUB_EVENT_NAME==='workflow_dispatch'&&
 env.GITHUB_SHA===sha&&env.GITHUB_WORKFLOW_SHA===sha&&
 env.GITHUB_WORKFLOW_REF==='TalonSQU/21percent/.github/workflows/maximus-webhook-readback.yml@refs/heads/main';
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
 const result=readbackContextOK(process.env)?
  await runRegisteredReadback(process.env.MAXIMUS_BOT_TOKEN):review('UNTRUSTED_READBACK_CONTEXT');
 console.log(JSON.stringify({event:'MAXIMUS_REGISTERED_READBACK',...result}));
 process.exitCode=result.status==='REGISTERED_CONFIGURATION_VERIFIED'?0:2;
}
