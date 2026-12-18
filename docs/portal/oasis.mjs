import {comparePortfolioStrategies,SCENARIOS} from './oasis-model.mjs';
import {setupThemeToggle} from './theme-controls.mjs';
const $=id=>document.getElementById(id);
const money=new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',minimumFractionDigits:2,maximumFractionDigits:2});
const percent=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2,minimumFractionDigits:2});
const form=$('oasis-form'),field=$('oasis-exposure'),scenario=$('oasis-scenario'),error=$('oasis-error'),result=$('oasis-result');
function update(){
 try{
  if(!field.validity.valid)throw new RangeError('Введите целую долю от 0 до 100%.');
  const path=SCENARIOS.find(s=>s.id===scenario.value);
  if(!path)throw new RangeError('Выберите учебный сценарий.');
  const {rebalanced:r,hold,delta}=comparePortfolioStrategies(field.valueAsNumber,path.id);
  $('oasis-path-label').textContent=path.label;
  for(const row of r.rows.slice(1))$('oasis-move-'+row.period).textContent=(row.marketMove>0?'+':row.marketMove<0?'−':'')+Math.abs(row.marketMove)+'%';
  for(const row of r.rows)$('oasis-balance-'+row.period).textContent=money.format(row.balance/100);
  $('oasis-final').textContent=money.format(r.balance/100);
  $('oasis-return').textContent=percent.format(r.returnPercent)+'%';
  $('oasis-drawdown').textContent=percent.format(r.drawdown)+'%';
  $('oasis-selected').textContent=String(field.valueAsNumber)+'%';
  for(const row of hold.rows)$('oasis-hold-'+row.period).textContent=money.format(row.balance/100);
  $('oasis-hold-final').textContent=money.format(hold.balance/100);
  $('oasis-hold-return').textContent=percent.format(hold.returnPercent)+'%';
  $('oasis-hold-drawdown').textContent=percent.format(hold.drawdown)+'%';
  $('oasis-delta').textContent=(delta>0?'+':'')+money.format(delta/100);
  result.hidden=false;error.hidden=true;field.removeAttribute('aria-invalid');field.removeAttribute('aria-describedby');
  result.dataset.exposure=field.value;result.dataset.scenario=path.id;
 }catch(e){
  result.hidden=true;error.textContent=e instanceof RangeError?e.message:'Не удалось выполнить расчёт.';
  error.hidden=false;field.setAttribute('aria-invalid','true');field.setAttribute('aria-describedby',error.id);
 }
}
form.noValidate=true;
form.addEventListener('submit',e=>{e.preventDefault();update();if(!error.hidden)field.focus();});
field.addEventListener('input',update);
scenario.addEventListener('change',update);
form.addEventListener('reset',e=>requestAnimationFrame(()=>{if(!e.defaultPrevented)update();}));
setupThemeToggle($('theme-toggle'));
update();form.hidden=false;document.body.dataset.oasisReady='true';

const quiz=$('oasis-check'),quizStatus=$('oasis-check-status');
if(quiz&&quizStatus){
 quiz.addEventListener('submit',event=>{event.preventDefault();const answer=new FormData(quiz).get('answer');quizStatus.textContent=answer==='depends'?'Верно. При 50% риска на траектории роста удержание даёт больший итог, а при колебаниях — ребалансировка. Это условные примеры, не гарантия.':answer==='always'?'Не всегда. Сравните итог на траекториях роста и колебаний при одинаковой доле.':'Выберите ответ.';});
 quiz.addEventListener('reset',()=>{quizStatus.textContent='';});quiz.hidden=false;
}
