import {createPracticeProgress,progressKey} from './practice-progress.mjs?v=0.2.44';
import {setupThemeToggle} from './theme-controls.mjs';
import {VERSION,BASE,resources,projects,categoryNames,selectResources,researchPublications,recentResearch,practiceCalculators,calculatorHref,calculatorCountLabel,selectUpcomingEvent} from './content.mjs?v=0.2.44';
import {realReturn,reserveCalc,compoundSavings,compareDeposit,annuityLoan,financialGoal,compareSavingsScenarios,checkExerciseAnswer} from './calculations.mjs?v=0.2.44';
import {iconPath} from './icon-paths.mjs';
// A Telegram WebView may supply its own fragment on launch. Use a single
// allowlisted query entrypoint, then consume it with a real same-origin
// navigation so CSS :target and native back/forward keep their semantics.
// The portal does not use or retain Telegram initialization data.
const entryUrl=new URL(location.href);
const requestedViews=entryUrl.searchParams.getAll('view');
if(requestedViews.length===1&&requestedViews[0]==='feed'){
 entryUrl.search='';entryUrl.hash='feed';
 location.replace(entryUrl.href);
}
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
const number=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2,minimumFractionDigits:0});
const money=new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:2});
const fmt=n=>number.format(Math.abs(n)<1e-9?0:n);
const rub=n=>money.format(Math.abs(n)<.005?0:n);
const val=id=>$(id).valueAsNumber;
function glyph(key){const node=document.createElement('img');node.className='card-glyph';node.src=iconPath(key);node.alt='';node.width=64;node.height=64;node.setAttribute('aria-hidden','true');return node;}
function highlight(node,value,query){
 const words=query.trim().split(/\s+/).filter(Boolean).sort((a,b)=>b.length-a.length);if(!words.length){node.textContent=value;return;}
 const lower=value.toLocaleLowerCase('ru-RU');let i=0;
 while(i<value.length){let hit=-1,word='';for(const term of words){const pos=lower.indexOf(term.toLocaleLowerCase('ru-RU'),i);if(pos>=0&&(hit<0||pos<hit)){hit=pos;word=term;}}if(hit<0){node.append(document.createTextNode(value.slice(i)));break;}node.append(document.createTextNode(value.slice(i,hit)),el('mark',value.slice(hit,hit+word.length)));i=hit+word.length;}
}
const reader=$('reader');let readerTrigger=null,readerEpoch=0,previewLoad=null;
function loadPreviews(){
 if(!previewLoad)previewLoad=import('./previews.mjs').then(module=>module.previews).catch(error=>{previewLoad=null;throw error;});
 return previewLoad;
}
function openReader(item,trigger){
 const epoch=++readerEpoch;
 readerTrigger=trigger;trigger.focus({preventScroll:true});$('reader-category').textContent=categoryNames[item.category];$('reader-title').textContent=item.title;$('reader-source').href=BASE+item.path;
 const body=$('reader-body');
 const message=text=>{const p=el('p',text);p.setAttribute('role','status');return p;};
 body.dataset.previewState='loading';body.setAttribute('aria-busy','true');body.replaceChildren(message('Загрузка материала…'));
 reader.showModal();$('reader-close').focus();
 const active=()=>reader.open&&epoch===readerEpoch;
 loadPreviews().then(previews=>{
  if(!active())return;
  if(!previews||!Object.hasOwn(previews,item.path)||typeof previews[item.path]!=='string')throw Error('Missing local preview');
  // Treat all source text as text, never inject Markdown or HTML into the DOM.
  body.replaceChildren();let list=null;
 for(const raw of previews[item.path].split('\n')){const line=raw.trim();if(!line){list=null;continue;}const clean=s=>s.replace(/\*\*([^*]+)\*\*/g,'$1').replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/\x60([^\x60]+)\x60/g,'$1');if(/^#\s/.test(line))continue;const heading=line.match(/^#{2,6}\s+(.+)/);if(heading){body.append(el('h3',clean(heading[1])));list=null;continue;}const bullet=line.match(/^[-*]\s+(.+)/);const numbered=line.match(/^\d+\.\s+(.+)/);if(bullet||numbered){const tag=bullet?'ul':'ol';if(!list||list.tagName.toLowerCase()!==tag){list=el(tag);body.append(list);}list.append(el('li',clean((bullet||numbered)[1])));continue;}list=null;body.append(el('p',clean(line)));}
  body.dataset.previewState='ready';body.removeAttribute('aria-busy');
 }).catch(()=>{
  if(!active())return;
  body.replaceChildren(message('Не удалось загрузить материал. Откройте полный оригинал по ссылке ниже.'));
  body.dataset.previewState='error';body.removeAttribute('aria-busy');
 });
}
function restoreReaderFocus(){
 if(reader.open)return;
 readerEpoch++;const body=$('reader-body');body.dataset.previewState='idle';body.removeAttribute('aria-busy');body.replaceChildren();
 const trigger=readerTrigger;readerTrigger=null;if(trigger?.isConnected)trigger.focus({preventScroll:true});
}
$('reader-close').addEventListener('click',()=>{reader.close();restoreReaderFocus()});reader.addEventListener('close',restoreReaderFocus);
function itemCard(item,isProject=false){
 const card=el('article',undefined,isProject?'project':'resource');const key=isProject?item.id:item.category;
 card.dataset.kind=key;const head=el('div',undefined,'card-top');head.append(glyph(item.icon),el('span',isProject?item.status:categoryNames[item.category],'micro'));card.append(head);
 const title=el('h3'),description=el('p');highlight(title,item.title,isProject?'':$('search').value);highlight(description,item.description,isProject?'':$('search').value);card.append(title,description);
 if(item.page&&!isProject){const actions=el('div',undefined,'card-actions');const a=el('a','Открыть презентацию ↗','direct-research');a.href=item.page;actions.append(a);if(item.questions){const q=el('a','Найти вопрос ↗');q.href=item.questions;actions.append(q);}card.append(actions);return card;}
 const link=el('a',isProject?'Подробнее ↗':'Оригинал ↗');link.href=BASE+item.path;link.setAttribute('aria-label',item.title+' — открыть материал на GitHub');
 const actions=el('div',undefined,'card-actions');if(!isProject&&calculatorHref(item)){const calc=el('a','Рассчитать ↗');calc.href=calculatorHref(item);calc.setAttribute('aria-label','Рассчитать: '+item.title);actions.append(calc);}if(!isProject&&typeof reader.showModal==='function'){const button=el('button','Читать','reader-open');button.type='button';button.setAttribute('aria-label','Читать: '+item.title);button.addEventListener('click',()=>openReader(item,button));actions.append(button);}actions.append(link);card.append(actions);return card;
}
let filter='all';
function renderLibrary(){
 const found=selectResources($('search').value,filter);
 $('resource-grid').replaceChildren(...found.map(item=>itemCard(item)));
 if(!found.length)$('resource-grid').append(el('p','Ничего не найдено. Измените запрос или категорию.','empty'));
 $('search-status').textContent='Материалов найдено: '+found.length+' из '+resources.length;
 $('clear-search').hidden=!$('search').value&&filter==='all';
}
$('library-controls').hidden=false;
$('search').addEventListener('input',renderLibrary);
$('clear-search').addEventListener('click',()=>{filter='all';$('search').value='';document.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter==='all')));renderLibrary();$('search').focus();});
document.querySelectorAll('[data-filter]').forEach(button=>button.addEventListener('click',()=>{
 filter=button.dataset.filter;
 document.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
 renderLibrary();
}));
$('resource-count').textContent=resources.length+' материалов';
$('project-count').textContent=projects.length+' инициатив';
$('version').textContent=VERSION;
$('calculator-count').textContent=calculatorCountLabel(practiceCalculators.length);
$('project-grid').replaceChildren(...projects.map(item=>itemCard(item,true)));
renderLibrary();
function publicationCard(item,index,heading="h3"){const article=el('article',undefined,'research-entry');const glyph=el('span',String(index+1).padStart(2,'0'),'research-glyph');glyph.setAttribute('aria-hidden','true');article.append(glyph);const copy=el('div');const date=item.date.split('-').reverse().join('.');const meta=el('p',item.category.toUpperCase()+' · ','micro');const time=el('time',date);time.dateTime=item.date;meta.append(time);copy.append(meta,el(heading,item.title),el('p',item.description));const link=el('a','Открыть презентацию ↗','button primary');link.href=item.page;article.append(copy,link);return article;}
$('research-catalog').replaceChildren(...recentResearch(researchPublications.length).map((item,index)=>publicationCard(item,index,'h2')));
// Derive the nearest scheduled event from the already published feed.
const nextEventBox=$('feed-next'),nextEventLink=$('feed-next-link');
const eventCards=[...$('research-feed').querySelectorAll('[data-feed-kind=event]')];
const eventEntries=eventCards.map(card=>({id:card.dataset.feedId,date:card.dataset.eventDate,published:card.dataset.published,status:card.dataset.eventStatus,start:card.hasAttribute('data-event-start')?Number(card.dataset.eventStart):null,end:card.hasAttribute('data-event-end')?Number(card.dataset.eventEnd):null}));
function updateUpcomingEvent(){
 const next=selectUpcomingEvent(eventEntries);
 const card=next&&eventCards.find(e=>e.dataset.feedId===next.id);
 if(!card){nextEventBox.hidden=true;delete nextEventBox.dataset.mode;nextEventLink.removeAttribute('href');nextEventLink.textContent='';return;}
 const date=next.date.split('-').reverse().join('.');
 const label=next.mode==='scheduled-now'?'По расписанию сейчас':next.mode==='date-only'?'Ближайшая по дате (часовой пояс не указан)':'Ближайшая встреча';
 nextEventLink.textContent=label+' · '+date+' ↗';
 nextEventLink.href=card.querySelector('a').getAttribute('href');
 nextEventBox.dataset.mode=next.mode;
 nextEventBox.hidden=false;
}
let feedRefresh;
function refreshUpcomingOnFeed(){
 clearTimeout(feedRefresh);
 if(location.hash!=='#feed'&&!document.getElementById(location.hash.slice(1))?.closest('#feed'))return;
 updateUpcomingEvent();
 // All published time boundaries are minute-aligned. Refresh only while
 // the feed is visible; no polling/network activity elsewhere.
 if(!document.hidden)feedRefresh=setTimeout(refreshUpcomingOnFeed,60000-Date.now()%60000);
}
window.addEventListener('hashchange',refreshUpcomingOnFeed);
window.addEventListener('pageshow',refreshUpcomingOnFeed);
window.addEventListener('pagehide',()=>clearTimeout(feedRefresh));
document.addEventListener('visibilitychange',refreshUpcomingOnFeed);
refreshUpcomingOnFeed();
function paintChart(id,items,format,note,outcome){
 const max=Math.max(1e-12,...items.map(item=>item[1]));
 for(const [key,value] of items){$(id+'-'+key+'-value').textContent=format(value);$(id+'-'+key+'-bar').style.width=(100*Math.max(0,value)/max)+'%';}
 const chart=$(id);chart.dataset.outcome=outcome;$(id+'-note').textContent=note;
}
// Use native number constraints; expose the reason and the affected field in Russian.
function fieldIssue(field){
 const v=field.validity;
 if(v.valid)return '';
 if(v.badInput)return 'Введите число.';
 if(v.valueMissing)return 'Заполните поле.';
 if(v.rangeUnderflow)return 'Минимум '+field.min+'.';
 if(v.rangeOverflow)return 'Максимум '+field.max+'.';
 if(v.stepMismatch)return field.step==='1'?'Введите целое число.':field.step==='0.01'?'Укажите не более двух знаков после запятой.':'Допустимый шаг: '+field.step+'.';
 return 'Проверьте значение.';
}
function markField(field,invalid,errorId){
 // Preserve unrelated descriptions, including any subsequently added hints.
 const ids=(field.getAttribute('aria-describedby')||'').split(/\s+/).filter(id=>id&&id!==errorId);
 if(invalid){field.setAttribute('aria-invalid','true');ids.push(errorId);}
 else field.removeAttribute('aria-invalid');
 if(ids.length)field.setAttribute('aria-describedby',ids.join(' '));
 else field.removeAttribute('aria-describedby');
}
function bindCalc(formId,errorId,resultId,calculate){
 const form=$(formId),err=$(errorId),result=$(resultId),chart=$(resultId.replace('-result','-chart'));
 const fields=[...form.querySelectorAll('input')];
 const labels=fields.map(field=>field.labels?.[0]?.textContent.trim()||'Поле');
 function update(event){
  if(event)event.preventDefault();
  const invalid=[],messages=[];
  for(const [i,field] of fields.entries()){
   const issue=fieldIssue(field),bad=Boolean(issue);
   if(bad!==field.hasAttribute('aria-invalid'))markField(field,bad,errorId);
   if(bad){invalid.push(field);messages.push(labels[i]+': '+issue);}
  }
  try{
   if(messages.length)throw new RangeError(messages.join(' '));
   calculate();err.hidden=true;result.hidden=false;chart.hidden=false;
  }
  catch(e){
   result.hidden=true;chart.hidden=true;
   const message=e instanceof RangeError?e.message:'Не удалось выполнить расчёт.';
   if(err.textContent!==message)err.textContent=message;
   err.hidden=false;
   // Do not steal focus while typing; only focus a field on explicit submission.
   if(event?.type==='submit'&&invalid.length)invalid[0].focus();
  }
 }
 form.noValidate=true;
 form.addEventListener('submit',update);
 form.addEventListener('input',update);
 // The native reset event precedes restoration of the input values.
 // Recalculate after its default action, without cancelling the reset.
 form.addEventListener('reset',event=>requestAnimationFrame(()=>{if(!event.defaultPrevented)update();}));
 update();
 const loader=form.closest('.lab')?.querySelector('.exercise-load'),load=loader?.querySelector('button[data-exercise-values]');
 if(load){
  // Validate the generated preset before touching any live field.
  let preset;
  try{
   const values=JSON.parse(load.dataset.exerciseValues);
   if(Array.isArray(values)&&values.length===fields.length&&values.every((pair,i)=>{
    if(!Array.isArray(pair)||pair.length!==2||pair[0]!==fields[i].id||!Number.isFinite(pair[1]))return false;
    const probe=fields[i].cloneNode();probe.value=String(pair[1]);
    return probe.value!==''&&probe.validity.valid;
   }))preset=values;
  }catch{/* Leave the control hidden if static markup is invalid. */}
  if(preset){
   result.tabIndex=-1;
   load.addEventListener('click',()=>{
    for(const [i,pair] of preset.entries())fields[i].value=String(pair[1]);
    update();
    if(!result.hidden)result.focus();
   });
   loader.hidden=false;
  }
 }
}
bindCalc('real-form','real-error','real-result',()=>{
 const r=realReturn(val('capital'),val('nominal'),val('inflation'));
 $('real-rate').textContent=fmt(r.rate)+'%';$('real-nominal').textContent=rub(r.nominalValue);$('real-value').textContent=rub(r.realValue);$('real-delta').textContent=rub(r.delta);
 const outcome=r.rate>1e-9?'positive':r.rate<-1e-9?'negative':'neutral';
 paintChart('real-chart',[['start',val('capital')],['nominal',r.nominalValue],['real',r.realValue]],rub,'Общая шкала сумм. '+(outcome==='positive'?'Покупательная способность выросла.':outcome==='negative'?'Покупательная способность снизилась.':'Покупательная способность не изменилась.'),outcome);
});
bindCalc('reserve-form','reserve-error','reserve-result',()=>{
 const r=reserveCalc(val('income'),val('expenses'),val('reserve'),val('shock'));
 $('reserve-months').textContent=fmt(r.months)+' мес.';$('reserve-before').textContent=fmt(r.before)+' мес.';$('reserve-gap').textContent=rub(r.gap);$('reserve-recovery').textContent=r.recovery===null?'Нет свободного остатка':fmt(r.recovery)+' мес.';
 paintChart('reserve-chart',[['before',r.before],['after',r.months]],value=>fmt(value)+' мес.','Общая шкала месяцев. '+(r.gap>0?'Резерва недостаточно: дефицит '+rub(r.gap)+'.':r.remaining===0?'Резерв исчерпан.':'После расхода осталось '+rub(r.remaining)+'.'),r.gap>0||r.remaining===0?'negative':'neutral');
});
bindCalc('compound-form','compound-error','compound-result',()=>{
 const r=compoundSavings(val('compound-initial'),val('compound-monthly'),val('compound-annual'),val('compound-months'));
 $('compound-total').textContent=rub(r.balance);$('compound-contributed').textContent=rub(r.contributed);$('compound-interest').textContent=rub(r.interest);
 paintChart('compound-chart',[['contributed',r.contributed],['total',r.balance]],rub,'Общая шкала сумм. Начисленные проценты: '+rub(r.interest)+'.',r.interest>.005?'positive':'neutral');
});
bindCalc('deposit-form','deposit-error','deposit-result',()=>{
 const r=compareDeposit(val('deposit-principal'),val('deposit-annual'),val('deposit-months'));
 $('deposit-total').textContent=rub(r.capitalized);$('deposit-simple').textContent=rub(r.simple);$('deposit-interest').textContent=rub(r.capitalizedInterest);$('deposit-extra').textContent=rub(r.extra);
 paintChart('deposit-chart',[['simple',r.simple],['capitalized',r.capitalized]],rub,'Общая шкала сумм. Разница: '+rub(r.extra)+'.',r.extra>.005?'positive':'neutral');
});
bindCalc('loan-form','loan-error','loan-result',()=>{
 const r=annuityLoan(val('loan-principal'),val('loan-annual'),val('loan-months'));
 $('loan-payment').textContent=rub(r.payment);$('loan-total').textContent=rub(r.total);$('loan-interest').textContent=rub(r.interest);$('loan-first-interest').textContent=rub(r.firstInterest);$('loan-first-principal').textContent=rub(r.firstPrincipal);
 paintChart('loan-chart',[['principal',val('loan-principal')],['total',r.total]],rub,'Общая шкала сумм. Переплата: '+rub(r.interest)+'.',r.interest>.005?'negative':'neutral');
});
bindCalc('goal-form','goal-error','goal-result',()=>{
 const r=financialGoal(val('goal-target'),val('goal-initial'),val('goal-annual'),val('goal-months'));
 $('goal-monthly').textContent=rub(r.monthly);$('goal-without').textContent=rub(r.withoutInterest);$('goal-balance').textContent=rub(r.balance);$('goal-contributed').textContent=rub(r.contributed);$('goal-interest').textContent=rub(r.interest);
 const note=r.monthly===0?'При заданных условиях дополнительные взносы не нужны.':'Взнос округлён вверх до копейки. Итог зависит от выбранной ставки.';
 paintChart('goal-chart',[['without',r.withoutInterest],['monthly',r.monthly]],rub,note,r.monthly<r.withoutInterest?'positive':'neutral');
});
bindCalc('scenario-form','scenario-error','scenario-result',()=>{
 const r=compareSavingsScenarios(val('scenario-initial'),val('scenario-months'),val('scenario-monthly-a'),val('scenario-annual-a'),val('scenario-monthly-b'),val('scenario-annual-b'));
 for(const key of ['a','b','delta'])for(const [metric,value] of Object.entries(r[key]))$('scenario-'+key+'-'+metric).textContent=(key==='delta'&&value>0?'+':'')+rub(value);
 const note=r.delta.balance===0?'Итоги равны. Сравните собственные средства и проценты.':(r.delta.balance>0?'Итог Б выше. ':'Итог А выше. ')+'Это не оценка выгодности: взносы и проценты различаются.';
 paintChart('scenario-chart',[['a',r.a.balance],['b',r.b.balance]],rub,note,'neutral');
});
// The answer form is independent of the financial calculator; only completed exercise IDs are stored locally.
// Clone one trusted static template; never interpret exercise data as HTML.
function instantiateAnswerForm(attempt){
 let rows;
 try{rows=JSON.parse(attempt.dataset.answers);}catch{return null;}
 const id=attempt.closest('[data-exercise]')?.dataset.exercise;
 if(!id||!practiceCalculators.some(item=>item.id===id)||$('attempt-'+id)||
    !Array.isArray(rows)||rows.length<2||rows.length>3||rows.some(row=>
      !Array.isArray(row)||row.length!==2||typeof row[0]!=='string'||!row[0].trim()||
      typeof row[1]!=='number'||checkExerciseAnswer(row[1],row[1])!==true))return null;
 const template=$('matrix-attempt-template');
 const form=template?.content?.firstElementChild?.cloneNode(true);
 const container=form?.querySelector('.fields'),prototype=container?.querySelector('label'),status=form?.querySelector('[role="status"]');
 if(!form||form.tagName!=='FORM'||!prototype?.querySelector('input')||!status)return null;
 form.id='attempt-'+id;
 status.id=form.id+'-status';
 const labels=rows.map(([label,value],i)=>{
  const node=prototype.cloneNode(true),field=node.querySelector('input');
  node.prepend(document.createTextNode(label));
  field.id=form.id+'-'+i;field.dataset.expected=String(value);
  return node;
 });
 container.replaceChildren(...labels);
 return form;
}
let progressStorage;try{progressStorage=window.localStorage;}catch{}
const practiceProgress=createPracticeProgress(practiceCalculators.map(item=>item.id),progressStorage);
const progressPanel=el('div',undefined,'scenario-group');
progressPanel.setAttribute('role','group');progressPanel.setAttribute('aria-label','Учебный прогресс');
const progressLabel=el('p');progressLabel.setAttribute('role','status');progressLabel.setAttribute('aria-atomic','true');
const progressNext=el('a','Следующее упражнение','button secondary');
const progressReset=el('button','Сбросить прогресс','button secondary');progressReset.type='button';
function showPracticeProgress(){
 const state=practiceProgress.snapshot();
 progressLabel.textContent='Выполнено: '+state.count+' из '+state.total+(state.persistent===false?'. Изменения только на этой странице: ранее сохранённый прогресс может вернуться после перезагрузки.':'');
 progressNext.hidden=!state.next;
 if(state.next)progressNext.href='#'+state.next+'-title';else progressNext.removeAttribute('href');
}
progressReset.addEventListener('click',()=>{practiceProgress.reset();showPracticeProgress();});
window.addEventListener('storage',event=>{if(event.storageArea===progressStorage&&(event.key===progressKey||event.key===null)){practiceProgress.refresh();showPracticeProgress();}});
progressPanel.append(progressLabel,progressNext,progressReset);
$('practice-index').after(progressPanel);showPracticeProgress();
for(const attempt of document.querySelectorAll('#practice .exercise-attempt')){
 // Cached older HTML already contains the full form.
 const form=attempt.querySelector('form')||instantiateAnswerForm(attempt);
 if(!form)continue;
 const fields=[...form.querySelectorAll('input[data-expected]')],status=form.querySelector('[role="status"]');
 const expected=fields.map(field=>Number(field.dataset.expected));
 if(fields.length<2||fields.length>3||!status||fields.some((field,i)=>!field.dataset.expected||checkExerciseAnswer(expected[i],expected[i])!==true))continue;
 const report=(state,message='')=>{status.dataset.state=state;status.textContent=message;};
 const clear=()=>{for(const field of fields)markField(field,false,status.id);report('ready');};
 form.noValidate=true;
 form.addEventListener('input',clear);
 form.addEventListener('reset',clear);
 form.addEventListener('submit',event=>{
  event.preventDefault();
  const invalid=[],wrong=[];
  for(const [i,field] of fields.entries()){
   const match=field.validity.valid?checkExerciseAnswer(field.valueAsNumber,expected[i]):null;
   markField(field,match===null,status.id);
   if(match===null)invalid.push(field);
   else if(!match)wrong.push(field.labels[0].textContent.trim());
  }
  if(invalid.length){report('invalid','Заполните все поля допустимыми числами с точностью до двух знаков после запятой.');invalid[0].focus();return;}
  if(wrong.length)report('retry','Верно: '+(fields.length-wrong.length)+' из '+fields.length+'. Проверьте: '+wrong.join('; ')+'.');
  else {report('correct','Верно: '+fields.length+' из '+fields.length+'. Все ответы совпали.');practiceProgress.complete(attempt.closest('[data-exercise]')?.dataset.exercise);showPracticeProgress();}
 });
 if(!form.isConnected)attempt.append(form);
 attempt.hidden=false;
}
setupThemeToggle($('theme-toggle'));
const motion=$('motion-toggle'),preference=window.matchMedia('(prefers-reduced-motion: reduce)');
const brandMark=document.querySelector('.hero-mark'),brandReplay=$('brand-replay');
function stopLogo(){delete brandMark.dataset.brandMotion;}
function playLogo(){
 if(preference.matches||document.documentElement.dataset.motion!=='running')return;
 stopLogo();
 // Restart CSS animations even if the previous pass is still running.
 void brandMark.offsetWidth;
 brandMark.dataset.brandMotion='playing';
}
brandMark.addEventListener('animationend',event=>{if(event.animationName==='brand-cursor'&&event.target.classList.contains('pixel-cursor'))stopLogo();});
brandReplay.addEventListener('click',playLogo);
function motionState(paused){
 document.documentElement.dataset.motion=paused?'paused':'running';
 motion.setAttribute('aria-pressed',String(paused));
 motion.textContent=preference.matches?'Движение отключено системой':paused?'Возобновить движение':'Приостановить движение';
 motion.disabled=preference.matches;
 brandReplay.hidden=preference.matches;brandReplay.disabled=paused;
 if(paused)stopLogo();
}
motion.hidden=false;motionState(preference.matches);
motion.addEventListener('click',()=>motionState(document.documentElement.dataset.motion==='running'));
preference.addEventListener('change',event=>motionState(event.matches));
playLogo();

// Enhance the four native links only after JavaScript initializes.
function coreFromRegistry(id,component){
 const card=document.querySelector('.universe-card[data-component="'+component+'"]');
 return {id,name:card.dataset.navLabel,label:card.dataset.code,desc:card.querySelector('.universe-description').textContent,cta:card.querySelector('a').textContent.replace(/\s*↗$/,'')};
}
const coreModules=[coreFromRegistry('research','endurance'),coreFromRegistry('practice','matrix'),{"id":"projects","name":"Эксперименты","label":"EXPERIMENTS / 03","desc":"Игровые форматы и совместные технологические проекты.","cta":"Посмотреть инициативы"},{"id":"community","name":"Сообщество","label":"COMMUNITY / 04","desc":"Открытые обсуждения и совместная работа участников.","cta":"Присоединиться"}];
const coreButtons=[];
function selectCore(id){
 const module=coreModules.find(item=>item.id===id);if(!module)return;
 $('signal-map').dataset.module=id;
 for(const button of coreButtons)button.setAttribute('aria-pressed',String(button.dataset.module===id));
 $('core-label').textContent=module.label;$('core-title').textContent=module.name;$('core-desc').textContent=module.desc;
 const enter=$('core-enter');enter.href='#'+id;enter.textContent=module.cta+' ↗';
}
document.querySelectorAll('[data-module-select]').forEach(link=>{
 const button=document.createElement('button');button.type='button';button.className=link.className;button.dataset.module=link.dataset.moduleSelect;
 button.append(...Array.from(link.childNodes).map(node=>node.cloneNode(true)));
 button.setAttribute('aria-controls','core-preview');button.addEventListener('click',()=>selectCore(button.dataset.module));
 link.replaceWith(button);coreButtons.push(button);
});
$('core-preview').hidden=false;selectCore('research');
const sectionLinks=Array.from(document.querySelectorAll('.nav a[href^="#"]'));
const nativeScreens=CSS.supports('selector(:has(*))');
function fragmentTarget(hash=location.hash){try{return $(decodeURIComponent(hash.replace(/^#/,'')));}catch{return null;}}
function owningScreen(target){const section=target?.closest('#main > section.section');return section?.id||'constellation';}
function highlightSection(id){const activeId=nativeScreens?owningScreen($(id)):($(id)?.closest('section.section')?.id||id);for(const link of sectionLinks){if(link.hash==='#'+activeId)link.setAttribute('aria-current','location');else link.removeAttribute('aria-current');}}
let activeScreen=owningScreen(fragmentTarget());
function syncScreen(moveFocus=false){
 const target=fragmentTarget(),next=owningScreen(target),changed=next!==activeScreen;
 highlightSection(next);activeScreen=next;
 if(moveFocus&&changed){
  const destination=target&&owningScreen(target)===next?target:$(next);
  if(destination&&destination!==document.activeElement){
   if(!destination.hasAttribute('tabindex')&&destination.tabIndex<0)destination.tabIndex=-1;
   destination.focus({preventScroll:true});
  }
 }
}
function activeSection(){
 const header=document.querySelector('.portal-header');
 const sticky=header&&getComputedStyle(header).position==='sticky';
 const threshold=Math.max(sticky?header.getBoundingClientRect().bottom+16:0,Math.min(220,window.innerHeight*.35));let current='';
 for(const link of sectionLinks){const section=document.getElementById(link.hash.slice(1));if(section&&section.getBoundingClientRect().top<=threshold)current=section.id;}
 const last=$(sectionLinks.at(-1)?.hash.slice(1));
 if(last&&window.scrollY+window.innerHeight>=document.documentElement.scrollHeight-2&&last.getBoundingClientRect().top<window.innerHeight)current=last.id;
 highlightSection(current);
}
for(const link of sectionLinks)link.addEventListener('click',()=>highlightSection(link.hash.slice(1)));
if(nativeScreens){
 window.addEventListener('hashchange',()=>syncScreen(true));syncScreen();
}else{
 let scrollPending=false;window.addEventListener('scroll',()=>{if(scrollPending)return;scrollPending=true;requestAnimationFrame(()=>{activeSection();scrollPending=false;});},{passive:true});
 window.addEventListener('hashchange',()=>highlightSection(location.hash.slice(1)));if(location.hash)highlightSection(location.hash.slice(1));else activeSection();
}

const realScenarios={base:[12,8],inflation:[12,20],loss:[-10,8]};
$('real-scenarios').hidden=false;
for(const button of document.querySelectorAll('[data-real-scenario]'))button.addEventListener('click',()=>{const pair=realScenarios[button.dataset.realScenario];$('nominal').value=pair[0];$('inflation').value=pair[1];$('nominal').dispatchEvent(new Event('input',{bubbles:true}));});
