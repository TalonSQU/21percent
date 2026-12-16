// Generate one outcome publication from a fresh, independently verified draft.
// No GitHub/provider access, mutations or publication authorization.
import {createHash} from 'node:crypto';
import {applyEventOutcome} from './event_outcome.mjs';
import {validateEvents,syncResearchSections} from './build_research_catalog.mjs';

const sha256=text=>createHash('sha256').update(text,'utf8').digest('hex');
const serialize=rows=>JSON.stringify(rows,null,2)+'\n';

// The trusted caller must verify the latest owner/issue, Actions artifact
// provenance, and exact current Git base. The input HTML is the same base
// BEFORE any version projection or event change. This function never
// refreshes a stale draft or manufactures owner approval.
export function buildOutcomePublication(draft,latestIssue,config,registryText,index,publications){
 if(typeof registryText!=='string'||Buffer.byteLength(registryText,'utf8')>2000000
    ||typeof index!=='string'||typeof config?.baseSha!=='string'
    ||! /^[a-f0-9]{40}$/.test(config.baseSha))throw Error('Некорректный снимок публикации');
 const events=JSON.parse(registryText);
 // Require the checked-in canonical representation. Also rejects duplicate
 // object keys, ambiguous numbers, BOM, and alternate JSON spellings.
 if(serialize(events)!==registryText)throw Error('Неканонический реестр');
 validateEvents(events,publications);
 if(syncResearchSections(index,publications,events)!==index)throw Error('Исходный каталог не соответствует реестру');
 const next=applyEventOutcome(draft,latestIssue,config,events,publications);
 validateEvents(next,publications);
 const candidate=serialize(next),html=syncResearchSections(index,publications,next);
 if(candidate===registryText||html===index)throw Error('Нет изменения публикации');
 return {registryText:candidate,index:html,evidence:{
  schema:1,status:'OUTCOME_PUBLICATION_PREPARED',baseSha:config.baseSha,
  eventId:draft.eventId,sourceIssue:draft.source.issue,sourceSha256:draft.source.sha256,
  sourceUpdatedAt:draft.source.updatedAt,baseEventsSha256:sha256(registryText),
  candidateEventsSha256:sha256(candidate),baseIndexSha256:sha256(index),
  candidateIndexSha256:sha256(html),registryCount:next.length,
  ownerProvenanceIndependentlyVerified:false,publicationAuthorized:false,deploymentAuthorized:false
 }};
}
