import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {buildOutcomePublication} from './event_outcome_publication.mjs';
import {outcomeLabels,outcomeConsent,prepareOutcomeDraft} from './event_outcome.mjs';
import {syncResearchSections,clubFeedEntries} from './build_research_catalog.mjs';
import {researchPublications} from '../docs/portal/content.mjs';
import {nearestEvent,replyTo,portal} from '../bot/maximus.mjs';

const read=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8');
const sha256=s=>createHash('sha256').update(s,'utf8').digest('hex');
const serialize=rows=>JSON.stringify(rows,null,2)+'\n';
const owner={id:1234,login:'TalonSQU'},repository='TalonSQU/21percent';
const config={repository,baseSha:'a'.repeat(40),owner};
const publications=researchPublications;
const first={id:'fixture-2027-01-17',status:'planned',approved:'2027-01-01',published:'2027-01-02',
 date:'2027-01-17',dateLabel:'17 января',time:'12:30–14:30',timezone:'Europe/Moscow',
 venue:'Учебная площадка',title:'Тестовая встреча',intro:'Учебный текст',invitation:'Анонс',topics:['Тема']};
const second={...first,id:'fixture-2027-01-18',date:'2027-01-18',dateLabel:'18 января'};
const events=[first,second];
const registryText=serialize(events);
const baseIndex=syncResearchSections(read('docs/index.html'),publications,events);
const body=outcomeLabels.map((s,i)=>'### '+s+'\n\n'+[first.id,'Проведена','2027-01-17','Учебный итог <&>','ruble','- [x] '+outcomeConsent][i]).join('\n\n');
const issue={number:999997,state:'open',repository_url:'https://api.github.com/repos/'+repository,author_association:'OWNER',
 user:{...owner},title:'[ИТОГ] Синтетическая проверка',updated_at:'2027-01-17T12:00:00Z',body};
const draft=prepareOutcomeDraft({action:'opened',repository:{full_name:repository,owner},sender:owner,issue},config,events,publications);
const build=(d=draft,i=issue,c=config,r=registryText,h=baseIndex)=>buildOutcomePublication(d,i,c,r,h,publications);

test('Outcome produces deterministic registry and HTML bytes, not permission',()=>{
 const result=build(),rows=JSON.parse(result.registryText);
 assert.deepEqual(build(),result);
 assert.equal(rows[0].status,'held');
 assert.deepEqual(rows[1],second);
 const {status,statusDate,statusNote,statusIssue,statusDigest,statusConfirmedAt,materials,...original}=rows[0];
 assert.deepEqual(original,Object.fromEntries(Object.entries(first).filter(([k])=>k!=='status')));
 assert.equal(result.evidence.baseEventsSha256,sha256(registryText));
 assert.equal(result.evidence.candidateEventsSha256,sha256(result.registryText));
 assert.equal(result.evidence.candidateIndexSha256,sha256(result.index));
 assert.equal(result.evidence.baseIndexSha256,sha256(baseIndex));
 assert.equal(result.evidence.sourceSha256,sha256(body));
 assert.equal(result.evidence.sourceIssue,issue.number);
 assert.equal(result.evidence.baseSha,config.baseSha);
 assert.equal(result.evidence.registryCount,2);
 for(const key of ['ownerProvenanceIndependentlyVerified','publicationAuthorized','deploymentAuthorized'])assert.equal(result.evidence[key],false);
 assert.equal(serialize(events),registryText);
 assert.equal(first.status,'planned');
});

test('Static feed, archive, material and bot selection use the same result',()=>{
 const result=build(),rows=JSON.parse(result.registryText);
 assert.equal(syncResearchSections(result.index,publications,rows),result.index);
 assert.ok(result.index.includes('data-archive-id="'+first.id+'" data-archive-status="held"'));
 assert.ok(result.index.includes('Учебный итог &lt;&amp;&gt;'));
 assert.ok(result.index.includes('https://github.com/'+repository+'/issues/'+issue.number));
 assert.deepEqual(clubFeedEntries(publications,rows).map(x=>[x.id,x.published]),clubFeedEntries(publications,events).map(x=>[x.id,x.published]));
 const now=new Date('2027-01-17T09:00:00Z');
 assert.equal(nearestEvent(events,now.getTime()).event.id,first.id);
 assert.equal(nearestEvent(rows,now.getTime()).event.id,second.id);
 const update={message:{chat:{id:123,type:'private'},from:{is_bot:false},text:'/start',entities:[{type:'bot_command',offset:0,length:6}]}};
 assert.ok(replyTo(update,now,rows).text.includes(portal+'#'+second.id));
 assert.ok(!replyTo(update,now,rows).text.includes(portal+'#'+first.id));
});

test('Stale or modified owner source, draft and base fail closed',()=>{
 assert.throws(()=>build(draft,{...issue,updated_at:'2027-01-17T12:01:00Z'}));
 assert.throws(()=>build(draft,{...issue,body:issue.body+'\n'}));
 assert.throws(()=>build(draft,{...issue,state:'closed'}));
 assert.throws(()=>build(draft,{...issue,author_association:'MEMBER'}));
 assert.throws(()=>build({...draft,update:{...draft.update,statusNote:'Подмена'}}));
 assert.throws(()=>build(draft,issue,{...config,baseSha:'b'.repeat(40)}));
});

test('Reject noncanonical registry and inconsistent or missing generated sections',()=>{
 assert.throws(()=>build(draft,issue,config,JSON.stringify(events)));
 assert.throws(()=>build(draft,issue,config,registryText.replace('"status": "planned"','"status": "held",\n    "status": "planned"')));
 assert.throws(()=>build(draft,issue,config,registryText,baseIndex.replace('Проведение не подтверждено','Подмена')));
 assert.throws(()=>build(draft,issue,config,registryText,baseIndex.replace('<!-- club-feed:start -->','')));
});

test('Actual checked-in registry and generated base remain canonical',()=>{
 const source=read('docs/portal/events.json');
 const index=read('docs/index.html');
 assert.equal(serialize(JSON.parse(source)),source);
 assert.equal(syncResearchSections(index,publications,JSON.parse(source)),index);
});
