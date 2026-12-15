// Revalidate an unchanged owner outcome across exact descendant Git snapshots.
// Historical draft provenance, current owner/API state and current main must
// independently be verified by the trusted caller. No writes or network.
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {applyEventOutcome} from './event_outcome.mjs';
import {buildOutcomePublication} from './event_outcome_publication.mjs';
import {researchPublications} from '../docs/portal/content.mjs';

const oid=/^[a-f0-9]{40}$/;
const version=/^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\n$/;
const eventsPath='docs/portal/events.json';
const contentPath='docs/portal/content.mjs';
const paths=Object.freeze([eventsPath,'docs/portal/publications.mjs','docs/portal/event-schedule.mjs',
 'scripts/event_outcome.mjs','scripts/build_research_catalog.mjs','research/approved.json',
 '.github/workflows/event-draft.yml','.github/ISSUE_TEMPLATE/event-outcome.yml']);
function git(...args){return execFileSync('git',args,{timeout:30000,maxBuffer:4000000});}
function requireOK(ok){if(!ok)throw Error('OUTCOME_REFRESH_SCOPE_REFUSED');}
function entry(commit,path,command){
 const raw=command('ls-tree','-z',commit,'--',path).toString('utf8');
 const match=/^100644 blob ([a-f0-9]{40})\t([^\0]+)\0$/.exec(raw);
 requireOK(match&&match[2]===path);
 return match[1];
}
function blob(commit,path,command){
 const id=entry(commit,path,command),data=command('cat-file','blob',id);
 requireOK(Buffer.isBuffer(data)&&data.length<=2000000);
 requireOK(createHash('sha1').update('blob '+data.length+'\0').update(data).digest('hex')===id);
 const s=data.toString('utf8');
 requireOK(Buffer.from(s,'utf8').equals(data));
 return s;
}
function normalizedContent(commit,command){
 const v=blob(commit,'VERSION',command);
 requireOK(version.test(v));
 const value=v.trim(),s=blob(commit,contentPath,command);
 const declaration="export const VERSION = '"+value+"';\n";
 const dependency="import {researchPublications} from './publications.mjs?v="+value+"';";
 requireOK(s.startsWith(declaration)&&s.split(dependency).length===2);
 return s.slice(declaration.length).replace(dependency,"import {researchPublications} from './publications.mjs';");
}

export function refreshScope(previous,current,command=git){
 requireOK(typeof previous==='string'&&typeof current==='string'&&oid.test(previous)&&oid.test(current)&&previous!==current);
 for(const sha of [previous,current])requireOK(command('cat-file','-t',sha).toString('utf8')==='commit\n');
 requireOK(command('merge-base',previous,current).toString('utf8').trim()===previous);
 for(const path of paths)requireOK(entry(previous,path,command)===entry(current,path,command));
 requireOK(normalizedContent(previous,command)===normalizedContent(current,command));
 return {registryText:blob(current,eventsPath,command),index:blob(current,'docs/index.html',command),
  evidence:{status:'OUTCOME_REFRESH_SCOPE_MATCH',previousBaseSha:previous,currentBaseSha:current,
   unchangedInputs:paths.length,versionProjectionOnly:true}};
}

// Use the original draft and latest API issue, NOT a fabricated issues event.
// Recompute the entire original draft under the historical base first, then
// bind only the base SHA and run the unchanged publication gate again.
// With the default reader the executing parser/catalog must come from the
// reviewed trusted checkout; the supplied publications must be that snapshot.
export function refreshOutcomePublication(draft,latestIssue,config,command=git,publications=researchPublications){
 const previous=draft?.source?.baseSha,current=config?.baseSha;
 const snapshot=refreshScope(previous,current,command);
 const rows=JSON.parse(snapshot.registryText);
 applyEventOutcome(draft,latestIssue,{...config,baseSha:previous},rows,publications);
 const refreshed={...draft,source:{...draft.source,baseSha:current}};
 const result=buildOutcomePublication(refreshed,latestIssue,config,snapshot.registryText,snapshot.index,publications);
 return {draft:refreshed,...result,refreshEvidence:{...snapshot.evidence,
  sourceIssue:result.evidence.sourceIssue,sourceSha256:result.evidence.sourceSha256,
  originalDraftRevalidated:true,ownerProvenanceIndependentlyVerified:false,
  artifactProvenanceIndependentlyVerified:false,publicationAuthorized:false,deploymentAuthorized:false}};
}
