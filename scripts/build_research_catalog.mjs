// Статические каталог, единая лента и события из реестров публикаций.
import {readFileSync,writeFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {researchPublications,recentResearch,resolveEventSchedule} from '../docs/portal/content.mjs';
import {validateOutcomeSources,archiveEntries} from './event_outcome.mjs';

const escapeHTML=value=>String(value).replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const slug=/^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const clubEvents=JSON.parse(readFileSync(new URL('../docs/portal/events.json',import.meta.url),'utf8'));
const sourceDomains={"cbr":"cbr.ru","habr":"habr.com","reddit":"reddit.com"};
function isCalendarDate(value){
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
 const date=new Date(value);
 return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===value;
}
function isSourceLink(link,domain){
 // Only ordinary HTTPS DNS hosts, without userinfo, explicit ports or backslashes.
 if(typeof link!=='string'||/[\x00-\x20\x7f\\]/.test(link))return false;
 const match=link.match(/^https:\/\/([a-z0-9.-]+)(?:[/?#].*)?$/i);
 if(!match)return false;
 const host=match[1].toLowerCase();
 return host.split('.').every(label=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))&&(host===domain||host.endsWith('.'+domain));
}
export function validateEvents(items,publications=researchPublications){
 if(!Array.isArray(items))throw Error('Реестр событий должен быть массивом');
 const ids=new Set(),sourceIssues=new Set();
 for(const e of items){
  if(!e||typeof e.id!=='string'||!slug.test(e.id)||!/-\d{4}-\d{2}-\d{2}$/.test(e.id)||ids.has(e.id))throw Error('Некорректный или повторный ID события');
  for(const key of ['approved','published','date'])if(!isCalendarDate(e[key]))throw Error('Некорректная дата '+key+': '+e.id);
  if(e.approved>e.published||e.published>e.date)throw Error('Нарушена хронология согласования и анонса: '+e.id);
  for(const key of ['dateLabel','time','venue','title','intro','invitation'])if(typeof e[key]!=='string'||!e[key].trim())throw Error('Не заполнено поле '+key+': '+e.id);
  for(const key of ['details','emphasis','audience','closing'])if(e[key]!==undefined&&(typeof e[key]!=='string'||!e[key].trim()))throw Error('Некорректное поле '+key+': '+e.id);
  if(e.timezone!==undefined){
   if(typeof e.timezone!=='string'||! /^(?:UTC|[A-Za-z_]+(?:\/[A-Za-z0-9_+\-]+)+)$/.test(e.timezone))throw Error('Некорректный часовой пояс');
   try{resolveEventSchedule(e);}catch{throw Error('Некорректный часовой пояс или местное время: '+e.id);}
  }
  if(e.sourceIssue!==undefined||e.sourceDigest!==undefined){
   if(!Number.isSafeInteger(e.sourceIssue)||e.sourceIssue<1||sourceIssues.has(e.sourceIssue)||! /^[a-f0-9]{64}$/.test(e.sourceDigest)||e.id!=='event-'+e.sourceIssue+'-'+e.date||!e.timezone)throw Error('Некорректный источник события');
   const hours=e.time.match(/^([01]\d|2[0-3]):([0-5]\d)–([01]\d|2[0-3]):([0-5]\d)$/);
   if(!hours||e.time.slice(0,5)>=e.time.slice(6))throw Error('Некорректный интервал встречи');
   sourceIssues.add(e.sourceIssue);
  }
  if(!Array.isArray(e.topics)||!e.topics.length||e.topics.some(t=>typeof t!=='string'||!t.trim()))throw Error('Нет тем встречи: '+e.id);
  if(!['planned','held','cancelled'].includes(e.status))throw Error('Некорректный статус: '+e.id);
  ids.add(e.id);
 }
 validateOutcomeSources(items,publications);
}
export function clubFeedEntries(publications,events){
 validateEvents(events,publications);
 return [
  ...publications.map(item=>({kind:'lecture',id:'lecture:'+item.id,published:item.date,item})),
  ...events.map(item=>({kind:'event',id:'event:'+item.id,published:item.published,item}))
 ].sort((a,b)=>b.published.localeCompare(a.published)||a.id.localeCompare(b.id,'en'));
}
function dateText(date){return date.split('-').reverse().join('.');}
function dateMarkup(date,label=dateText(date)){return '<time datetime="'+escapeHTML(date)+'">'+escapeHTML(label)+'</time>';}
function eventStatus(e){return ({planned:'Проведение не подтверждено',held:'Проведено',cancelled:'Отменено'})[e.status];}
function eventWhen(e){return dateMarkup(e.date)+' · '+escapeHTML(e.time)+(e.timezone?' ('+escapeHTML(e.timezone)+')':'')+' · '+escapeHTML(e.venue);}
function feedDate(date){
 const [year,month,day]=date.split('-');
 const months=["янв","фев","мар","апр","май","июн","июл","авг","сен","окт","ноя","дек"];
 return '<time class="research-glyph feed-date" datetime="'+escapeHTML(date)+'" aria-label="Дата публикации: '+escapeHTML(dateText(date))+'"><span class="feed-date-main"><span class="feed-day">'+day+'</span> <span class="feed-month">'+months[Number(month)-1]+'</span></span><span class="feed-year">'+year+'</span></time>';
}
function renderFeedCard(entry){
 const {kind,id,published,item}=entry;
 const event=kind==='event';
 const meta=event?'АНОНС ВСТРЕЧИ':'ЛЕКЦИЯ · '+escapeHTML(item.category.toUpperCase());
 const note=event?'<p class="micro">Дата встречи: '+eventWhen(item)+' · '+eventStatus(item)+'</p>':'';
 const href=event?'#'+item.id:item.page;
 const schedule=event?resolveEventSchedule(item):null;
 const eventData=event?' data-event-date="'+escapeHTML(item.date)+'" data-event-status="'+escapeHTML(item.status)+'"'+(schedule?' data-event-start="'+schedule.start+'" data-event-end="'+schedule.end+'"':''):'';
 return '<article class="research-entry" data-feed-id="'+escapeHTML(id)+'" data-feed-kind="'+kind+'" data-published="'+escapeHTML(published)+'"'+eventData+'>'+feedDate(published)+'<div><p class="micro">'+meta+'</p><h3>'+escapeHTML(item.title)+'</h3>'+note+'<p>'+escapeHTML(event?item.invitation:item.description)+'</p></div><a class="button primary" href="'+escapeHTML(href)+'">'+(event?'Подробнее ↗':'Открыть презентацию ↗')+'</a></article>';
}
function paragraphs(value,strong=false){return value?value.split(/\n+/).map(p=>'<p>'+(strong?'<strong>':'')+escapeHTML(p)+(strong?'</strong>':'')+'</p>').join(''):'';}
function renderEventDetail(e,publications){
 const when=dateMarkup(e.date,e.dateLabel)+' · '+escapeHTML(e.time)+(e.timezone?' ('+escapeHTML(e.timezone)+')':'')+' · '+escapeHTML(e.venue);
 const update=e.status==='planned'?'':'<p><strong>'+eventStatus(e)+' · '+dateMarkup(e.statusDate)+'</strong></p>'+paragraphs(e.statusNote)+'<p><a class="text-link" href="https://github.com/TalonSQU/21percent/issues/'+e.statusIssue+'">Подтверждение организатора ↗</a></p>';
 const materials=e.status==='held'&&e.materials.length?'<p><strong>Материалы встречи:</strong></p><ul>'+e.materials.map(id=>{const p=publications.find(x=>x.id===id);return '<li><a href="'+escapeHTML(p.page)+'">'+escapeHTML(p.title)+' ↗</a></li>';}).join('')+'</ul>':'';
 return '<article id="'+escapeHTML(e.id)+'" aria-labelledby="'+escapeHTML(e.id)+'-title"><p class="micro">АНОНС · '+dateMarkup(e.published)+' · '+eventStatus(e)+'</p><h3 id="'+escapeHTML(e.id)+'-title">'+escapeHTML(e.title)+'</h3><p><strong>📅 '+when+'</strong></p>'+update+materials+(e.status==='planned'?'':'<p><strong>Исходный анонс</strong></p>')+paragraphs(e.intro)+paragraphs(e.invitation)+'<p><strong>О чём поговорим:</strong></p><ul>'+e.topics.map(t=>'<li>'+escapeHTML(t)+'</li>').join('')+'</ul>'+paragraphs(e.details)+paragraphs(e.emphasis,true)+paragraphs(e.audience)+paragraphs(e.closing,true)+'</article>';
}
export function validateResearchPublications(items){
 if(!Array.isArray(items))throw Error('Реестр исследований должен быть массивом');
 const ids=new Set(),pages=new Set();
 for(const item of items){
  if(!item||typeof item.id!=='string'||!slug.test(item.id)||ids.has(item.id))throw Error('Некорректный или повторный ID исследования');
  if(typeof item.page!=='string'||!item.page.endsWith('/')||!slug.test(item.page.slice(0,-1))||pages.has(item.page))throw Error('Некорректный или повторный адрес исследования: '+item.id);
  if(!isCalendarDate(item.date))throw Error('Некорректная дата исследования: '+item.id);
  for(const key of ['title','description','category'])if(typeof item[key]!=='string'||!item[key].trim())throw Error('Не заполнено поле '+key+' исследования '+item.id);
  if(item.format==='guest'){
   if(typeof item.speaker!=='string'||!item.speaker.trim()||!Number.isSafeInteger(item.slideCount)||item.slideCount<1||item.slideCount>100||item.sourceChecks!==undefined||item.questionAnchor!==undefined)throw Error('Некорректная гостевая лекция: '+item.id);
   ids.add(item.id);pages.add(item.page);continue;
  }
  if(item.format!=='interactive')throw Error('Требуется интерактивный формат: '+item.id);
  if(item.questionAnchor!==undefined&&!/^#[a-zA-Z][a-zA-Z0-9_-]*$/.test(item.questionAnchor))throw Error('Некорректный якорь вопросов: '+item.id);
  const checks=item.sourceChecks;
  if(!Array.isArray(checks)||checks.length!==3||checks.some((check,i)=>check?.source!==Object.keys(sourceDomains)[i]))throw Error('Укажите ЦБ, Хабр и Reddit по порядку: '+item.id);
  for(const check of checks){
   if(!['reviewed','not-found','limited'].includes(check.status)||!isCalendarDate(check.date)||typeof check.query!=='string'||!check.query.trim())throw Error('Некорректная запись поиска: '+item.id+' / '+check.source);
   if(!Array.isArray(check.links)||new Set(check.links).size!==check.links.length||!check.links.every(link=>isSourceLink(link,sourceDomains[check.source])))throw Error('Некорректные ссылки: '+item.id+' / '+check.source);
   if(check.status==='reviewed'&&!check.links.length)throw Error('Нет проверенных ссылок: '+item.id+' / '+check.source);
   if(check.status!=='reviewed'&&(typeof check.note!=='string'||!check.note.trim()))throw Error('Не указано ограничение поиска: '+item.id+' / '+check.source);
  }
  ids.add(item.id);pages.add(item.page);
 }
}
// The generic schema validator remains usable by tests. Only the actual
// publication pipeline enforces the owner's approved topic/path pairs.
export function validateApprovedResearch(items,approved){
 if(!Array.isArray(approved)||!approved.length)throw Error('Нет реестра согласованных целей');
 const ids=new Set(),pages=new Set();
 for(const a of approved){
  if(!a||typeof a.id!=='string'||!slug.test(a.id)||typeof a.page!=='string'||!a.page.endsWith('/')||!slug.test(a.page.slice(0,-1))||!isCalendarDate(a.approved)||ids.has(a.id)||pages.has(a.page))throw Error('Некорректное согласование');
  ids.add(a.id);pages.add(a.page);
 }
 for(const item of items)if(!approved.some(a=>a.id===item.id&&a.page===item.page))throw Error('Исследование не согласовано: '+item.id);
}
export function validateResearchPages(items,readPage){
 validateResearchPublications(items);
 for(const item of items){
  const html=readPage(item.page+'index.html');
  if(typeof html!=='string')throw Error('Нет страницы исследования: '+item.id);
  if(item.format==='guest'){
   if(!html.includes('name="club-guest-lecture" content="'+item.id+'"')||!html.includes(escapeHTML(item.speaker))||!html.includes('href="../#research"')||[...html.matchAll(/<section class="slide\b/g)].length!==item.slideCount||/<aside class="notes">|<script[^>]+src=|<link[^>]+https?:/i.test(html))throw Error('Некорректная страница гостевой лекции: '+item.id);
   continue;
  }
  const main=[...html.matchAll(/<main\b[^>]*>/gi)].map(m=>m[0]);
  if(main.length!==1||!/\bdata-research-presentation(?:\s|=|>)/.test(main[0])||!main[0].includes('data-presentation-mode="living-canvas"'))throw Error('Нет общего полотна: '+item.id);
  const ids=[...html.matchAll(/\sid="([^"]+)"/g)].map(m=>m[1]);
  const required=new Set(['live-stage','live-core','live-world','live-text','show-all','r-next','r-prev','final',...(item.questionAnchor?[item.questionAnchor.slice(1)]:[])]);
  for(const id of required)if(ids.filter(x=>x===id).length!==1)throw Error('Нет или повторяется элемент '+id+': '+item.id);
  if(!/\bdata-chapter="\d+"/.test(html)||!/\bdata-faq-item(?:\s|=|>)/.test(html))throw Error('Нет веток или встроенных вопросов: '+item.id);
 }
}
export function renderResearchCard(item,index,heading='h3'){
 const date=item.date.split('-').reverse().join('.');
 if(!['h2','h3'].includes(heading))throw Error('Некорректный заголовок');
 return '<article class="research-entry"><span class="research-glyph" aria-hidden="true">'+String(index+1).padStart(2,'0')+'</span><div><p class="micro">'+escapeHTML(item.category.toUpperCase())+' · <time datetime="'+escapeHTML(item.date)+'">'+date+'</time></p><'+heading+'>'+escapeHTML(item.title)+'</'+heading+'><p>'+escapeHTML(item.description)+'</p></div><a class="button primary" href="'+escapeHTML(item.page)+'">Открыть презентацию ↗</a></article>';
}
export function renderResearchLibraryCard(item){
 const question=item.questionAnchor?'<a href="'+escapeHTML(item.page+item.questionAnchor)+'">Найти вопрос ↗</a>':'';
 return '<article class="resource" data-kind="research"><div class="card-top"><img class="card-glyph" src="portal/icons/research.svg" alt="" width="64" height="64" aria-hidden="true"><span class="micro">ИССЛЕДОВАНИЯ</span></div><h3>'+escapeHTML(item.title)+'</h3><p>'+escapeHTML(item.description)+'</p><div class="card-actions"><a href="'+escapeHTML(item.page)+'">Открыть презентацию ↗</a>'+question+'</div></article>';
}
function renderEventArchive(events,publications){
 const entries=archiveEntries(events,publications);
 return entries.length?'<ul>'+entries.map(e=>'<li data-archive-id="'+escapeHTML(e.id)+'" data-archive-status="'+e.status+'"><a href="#'+escapeHTML(e.id)+'">'+escapeHTML(e.title)+'</a> · '+dateMarkup(e.date)+' · '+eventStatus(e)+'</li>').join('')+'</ul>':'<p>Подтверждённых итогов пока нет.</p>';
}
export function syncResearchSections(html,items=researchPublications,events=clubEvents){
 validateResearchPublications(items);
 const feed=clubFeedEntries(items,events);
 const details=[...events].sort((a,b)=>b.published.localeCompare(a.published)||a.id.localeCompare(b.id,'en')).map(e=>renderEventDetail(e,items)).join('\n');
 for(const [id,body] of [
  ['club-feed',feed.map(renderFeedCard).join('\n')||'<p class="empty">Пока нет опубликованных записей.</p>'],
  ['research-catalog',recentResearch(items.length,items).map((item,index)=>renderResearchCard(item,index,'h2')).join('')],
  ['research-library',items.map(renderResearchLibraryCard).join('\n   ')],
  ['club-event-detail','\n'+(details||'<p>Пока нет согласованных встреч.</p>')+'\n'],
  ['club-event-archive',renderEventArchive(events,items)]
 ]){
  const start='<!-- '+id+':start -->',end='<!-- '+id+':end -->';
  if(html.split(start).length!==2||html.split(end).length!==2||html.indexOf(end)<html.indexOf(start))throw Error('Некорректные границы: '+id);
  const i=html.indexOf(start)+start.length,j=html.indexOf(end);
  html=html.slice(0,i)+body+html.slice(j);
 }
 return html;
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const approved=JSON.parse(readFileSync(new URL('../research/approved.json',import.meta.url),'utf8'));
 validateApprovedResearch(researchPublications,approved);
 const root=fileURLToPath(new URL('../',import.meta.url));
 const files=execFileSync('git',['ls-files','-z'],{cwd:root,encoding:'utf8'}).split('\0').filter(Boolean);
 const generic=new Set(['research/README.md','research/METHOD.md','research/TEMPLATE.md','research/approved.json']);
 for(const path of files){
  if(path.startsWith('research/')&&!generic.has(path)&&!approved.some(a=>path==='research/'+a.id+'-version.txt'||path.startsWith('research/'+a.id+'/')))throw Error('Несогласованный материал: '+path);
  if(path.endsWith('.html')&&!approved.some(a=>path.startsWith('docs/'+a.page))){
   const html=readFileSync(resolve(root,path),'utf8');
   if(/<main\b[^>]*\bdata-research-presentation(?:\s|=|>)/i.test(html))throw Error('Несогласованная презентация: '+path);
  }
 }
 validateResearchPages(researchPublications,path=>readFileSync(new URL('../docs/'+path,import.meta.url),'utf8'));
 const path=new URL('../docs/index.html',import.meta.url),html=readFileSync(path,'utf8'),output=syncResearchSections(html);
 if(process.argv.includes('--check')){
  if(html!==output)throw Error('Обновите каталог: node scripts/build_research_catalog.mjs');
  console.log('PASS: research pages, mandatory search records, catalog, chronological club feed, events and library');
 }else writeFileSync(path,output,'utf8');
}
