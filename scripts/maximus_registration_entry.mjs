// Protected cutover composition. The manual workflow remains blocked without
// pinned trial evidence; a prior dispatch also blocks all writes.
import {execFileSync} from 'node:child_process';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createTelegramCutoverTransport} from './maximus_webhook_transport.mjs';
import {registerWebhookOnce} from './maximus_cutover.mjs';
import {APPROVED_WEBHOOK} from './maximus_telegram_readiness.mjs';

const REPO='TalonSQU/21percent';
const WORKFLOW=REPO+'/.github/workflows/maximus-webhook-registration.yml@refs/heads/main';
export const TARGET='2362c7f6-3841-4282-8596-e157ed51a508';
export const DIGEST='e1b5f0aabbcf45f758187ba05c4617943bc4745b09929cd800ba20b76d89eac8';
export const CONFIRMATION='REGISTER_MAXIMUS_WEBHOOK_ONCE';
const verifierPath=fileURLToPath(new URL('./maximus_registration_worker.py',import.meta.url));
const root=fileURLToPath(new URL('../',import.meta.url));
const expectedEvidence={version:TARGET,module_sha256:DIGEST,enabled:true,bindings_verified:true,
 namespace_verified:true,unauthorized_status:403,authenticated_invalid_status:400};
const validEvidence=value=>value&&typeof value==='object'&&!Array.isArray(value)&&
 Object.keys(value).length===Object.keys(expectedEvidence).length&&
 Object.entries(expectedEvidence).every(([key,v])=>Object.hasOwn(value,key)&&value[key]===v);
const allowEnv=['PATH','HOME','LANG','LC_ALL','GITHUB_ACTIONS','GITHUB_REPOSITORY','GITHUB_REF',
 'GITHUB_EVENT_NAME','GITHUB_SHA','GITHUB_WORKFLOW_REF','GITHUB_WORKFLOW_SHA','GITHUB_RUN_ID',
 'GITHUB_RUN_ATTEMPT','GITHUB_RUN_NUMBER','EXPECTED_SHA','TARGET_VERSION','CUTOVER_CONFIRMATION','GH_TOKEN',
 'CLOUDFLARE_ACCOUNT_ID','CLOUDFLARE_API_TOKEN','TELEGRAM_WEBHOOK_SECRET'];
function contextOK(env){
 const sha=env.EXPECTED_SHA;
 return typeof sha==='string'&&sha.length===40&&/^[0-9a-f]{40}$/.test(sha)&&
 env.GITHUB_ACTIONS==='true'&&env.GITHUB_REPOSITORY===REPO&&env.GITHUB_REF==='refs/heads/main'&&
 env.GITHUB_EVENT_NAME==='workflow_dispatch'&&env.GITHUB_SHA===sha&&env.GITHUB_WORKFLOW_SHA===sha&&
 env.GITHUB_WORKFLOW_REF===WORKFLOW&&env.GITHUB_RUN_ATTEMPT==='1'&&env.GITHUB_RUN_NUMBER==='1'&&
 typeof env.GITHUB_RUN_ID==='string'&&/^[1-9][0-9]{0,19}$/.test(env.GITHUB_RUN_ID)&&
 env.TARGET_VERSION===TARGET&&env.CUTOVER_CONFIRMATION===CONFIRMATION;
}
const refusalCategories=new Set(['CONTEXT','HISTORY','SOURCE','TRIAL','DEPLOYMENT','WORKER','UNKNOWN']);
function childFailure(error){
 // execFileSync captures stderr; accept exactly one fixed line, never raw text.
 const output=typeof error?.stderr==='string'?error.stderr:'';
 const prefix='MAXIMUS_REGISTRATION_WORKER_REFUSED ';
 if(output.length<=96&&output.startsWith(prefix)){
  const category=output.slice(prefix.length).replace(/\r?\n$/,'');
  if(refusalCategories.has(category))return category;
 }
 return 'UNKNOWN';
}
export function createWorkerVerifier(env,{execute=execFileSync,diagnostic=()=>{}}={}){
 if(!contextOK(env))throw Error('TRUSTED_REGISTRATION_WORKFLOW_REQUIRED');
 const childEnv=Object.fromEntries(allowEnv.filter(k=>typeof env[k]==='string').map(k=>[k,env[k]]));
 let ordinal=0;
 return ()=>{
  const attempt=++ordinal;
  try{
   const output=execute('python3',[verifierPath],{cwd:root,env:childEnv,shell:false,
    timeout:150000,maxBuffer:32768,encoding:'utf8',stdio:['ignore','pipe','pipe']});
   const evidence=JSON.parse(output);
   if(!validEvidence(evidence))throw Error('BAD_EVIDENCE');
   return {...expectedEvidence};
  }catch(error){
   // Diagnostics never influence cutover, and never contain raw child output.
   try{diagnostic({event:'MAXIMUS_REGISTRATION_VERIFIER_REFUSED',verification:attempt,category:childFailure(error)});}catch{}
   throw Error('REGISTRATION_WORKER_REFUSED');
  }
 };
}
export async function runProtectedCutover(env,{execute=execFileSync,fetcher=fetch,diagnostic=()=>{}}={}){
 const blocked=reason=>({status:'BLOCKED',reason,write_attempted:false});
 if(!contextOK(env))return blocked('TRUSTED_REGISTRATION_WORKFLOW_REQUIRED');
 try{
  const verifyWorker=createWorkerVerifier(env,{execute,diagnostic});
  const transport=createTelegramCutoverTransport(env.MAXIMUS_BOT_TOKEN,env.TELEGRAM_WEBHOOK_SECRET,{fetcher});
  return await registerWebhookOnce({approvedUrl:APPROVED_WEBHOOK,expectedVersion:TARGET,
   expectedDigest:DIGEST,secret:env.TELEGRAM_WEBHOOK_SECRET,verifyWorker,...transport});
 }catch{return blocked('REGISTRATION_ENTRY_REFUSED');}
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
 const result=await runProtectedCutover(process.env,{diagnostic:row=>console.log(JSON.stringify(row))});
 console.log(JSON.stringify({event:'MAXIMUS_REGISTRATION_RESULT',...result}));
 process.exitCode=result.status==='REGISTERED'?0:2;
}
