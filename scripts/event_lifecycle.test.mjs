// Entire publication lifecycle in memory; no GitHub writes, real events or Telegram API.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {labels,consent,prepareEventDraft,buildEventPublication} from './prepare_event_draft.mjs';
import {outcomeLabels,outcomeConsent,prepareOutcomeDraft,applyEventOutcome,archiveEntries} from './event_outcome.mjs';
import {syncResearchSections,clubFeedEntries} from './build_research_catalog.mjs';
import {resolveEventSchedule,selectUpcomingEvent,researchPublications} from '../docs/portal/content.mjs';
import {replyTo,nearestEvent,portal} from '../bot/maximus.mjs';
const read=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8');
const owner={id:1234,login:'TalonSQU'},repository='TalonSQU/21percent',config={repository,baseSha:'a'.repeat(40),owner};
const form=(fields,values)=>fields.map((s,i)=>'### '+s+'\n\n'+values[i]).join('\n\n')+'\n';
function issue(number,title,updated_at,body){return {action:'opened',repository:{full_name:repository,owner:{...owner}},sender:{...owner},issue:{number,state:'open',repository_url:'https://api.github.com/repos/'+repository,author_association:'OWNER',user:{...owner},title,updated_at,body}};}
function announcement(number,date){
 return issue(number,'[АНОНС] Синтетическая проверка','2027-01-01T10:00:00Z',form(labels,['Синтетический анонс '+number,date,'12:30–14:30','Europe/Moscow','Учебная площадка','Учебный анонс','Тестовый текст <&>','Тема 1\nТема 2','- [X] '+consent]));
}
const message={message:{chat:{id:123,type:'private'},from:{is_bot:false},text:'/start',entities:[{type:'bot_command',offset:0,length:6}]}};
const block=(html,name)=>html.split('<!-- '+name+':start -->')[1].split('<!-- '+name+':end -->')[0];
const records=rows=>rows.map(e=>({id:e.id,date:e.date,status:e.status,published:e.published,...(resolveEventSchedule(e)||{start:null,end:null})}));
const lecture=researchPublications.filter(p=>p.id==='ruble');
test('Owner approved form to feed, same bot selection, confirmed outcome and archive',()=>{
 const original=read('docs/portal/events.json'),home=read('docs/index.html');
 const a=announcement(999981,'2027-01-17'),draft=prepareEventDraft(a,config);
 assert.ok(!Object.hasOwn(draft.event,'published'));
 const first=buildEventPublication(draft,a.issue,config,[],home,lecture,'2027-01-02');
 const b=announcement(999982,'2027-01-18'),bDraft=prepareEventDraft(b,config);
 const second=buildEventPublication(bDraft,b.issue,config,first.events,first.index,lecture,'2027-01-03');
 const ids=second.events.map(e=>e.id),firstId=ids[0],nextId=ids[1],before=JSON.stringify(second.events);
 const feed=block(second.index,'club-feed');
 assert.ok(feed.indexOf('event:'+nextId)<feed.indexOf('event:'+firstId));
 assert.ok(feed.includes('lecture:ruble'));
 assert.ok(block(second.index,'club-event-archive').includes('Подтверждённых итогов пока нет.'));
 assert.equal(syncResearchSections(second.index,lecture,second.events),second.index);
 const at=new Date('2027-01-17T09:00:00Z'),expected=selectUpcomingEvent(records(second.events),at.getTime());
 assert.equal(expected.id,firstId);assert.equal(nearestEvent(second.events,at.getTime()).event.id,firstId);
 assert.ok(replyTo(message,at,second.events).text.includes(portal+'#'+firstId));
 assert.equal(replyTo(message,at,second.events).reply_markup.inline_keyboard[1][0].web_app.url,portal+'?view=feed');
 const done=issue(999983,'[ИТОГ] Синтетическая проверка','2027-01-17T12:00:00Z',form(outcomeLabels,[firstId,'Проведена','2027-01-17','Подтверждённый учебный итог <&>','ruble','- [X] '+outcomeConsent]));
 const result=prepareOutcomeDraft(done,config,second.events,lecture);
 const completed=applyEventOutcome(result,done.issue,config,second.events,lecture);
 const html=syncResearchSections(second.index,lecture,completed);
 assert.equal(JSON.stringify(second.events),before);
 assert.deepEqual(clubFeedEntries(lecture,completed).map(x=>[x.id,x.published]),clubFeedEntries(lecture,second.events).map(x=>[x.id,x.published]));
 assert.deepEqual(archiveEntries(completed,lecture).map(e=>[e.id,e.status]),[[firstId,'held']]);
 assert.ok(block(html,'club-event-archive').includes('data-archive-id="'+firstId+'" data-archive-status="held"'));
 assert.ok(block(html,'club-event-detail').includes('https://github.com/TalonSQU/21percent/issues/999983'));
 assert.ok(block(html,'club-event-detail').includes('href="ruble/"'));
 assert.ok(block(html,'club-event-detail').includes('Подтверждённый учебный итог &lt;&amp;&gt;'));
 assert.ok(!replyTo(message,at,completed).text.includes(portal+'#'+firstId));
 assert.equal(selectUpcomingEvent(records(completed),at.getTime()).id,nextId);
 assert.ok(replyTo(message,at,completed).text.includes(portal+'#'+nextId));
 const cancelled=issue(999984,'[ИТОГ] Синтетическая отмена','2027-01-17T13:00:00Z',form(outcomeLabels,[nextId,'Отменена','2027-01-17','Подтверждённая учебная отмена','Нет','- [X] '+outcomeConsent]));
 const closed=applyEventOutcome(prepareOutcomeDraft(cancelled,config,completed,lecture),cancelled.issue,config,completed,lecture);
 assert.equal(selectUpcomingEvent(records(closed),at.getTime()),null);
 assert.ok(!replyTo(message,at,closed).text.includes(portal+'#'+nextId));
 assert.deepEqual(archiveEntries(closed,lecture).map(e=>[e.id,e.status]),[[nextId,'cancelled'],[firstId,'held']]);
 assert.equal(read('docs/portal/events.json'),original);
 assert.equal(read('docs/index.html'),home);
});
