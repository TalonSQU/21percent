import './practice-progress.test.mjs';
import {brandIcons,iconPath,iconSvg} from '../docs/portal/brand-icons.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,existsSync} from 'node:fs';
import {syncResearchSections,validateResearchPublications,validateResearchPages,renderResearchLibraryCard,validateApprovedResearch,validateEvents,clubFeedEntries} from './build_research_catalog.mjs';
import {syncPracticeIndex,renderPracticeLink,renderPracticeCard} from './build_practice_index.mjs';
import {practiceExercises,renderPracticeExercise,renderExerciseLoad,renderExerciseAttempt,renderExerciseTemplate} from './practice_exercises.mjs';
import {VERSION,resources,projects,selectResources,practiceCalculators,calculatorHref,calculatorCountLabel} from '../docs/portal/content.mjs';
import {realReturn,reserveCalc,compoundSavings,compareDeposit,annuityLoan,financialGoal,compareSavingsScenarios,checkExerciseAnswer} from '../docs/portal/calculations.mjs';
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7);
test('real return normal case',()=>{const r=realReturn(100000,12,8);near(r.rate,3.7037037037037);near(r.nominalValue,112000);near(r.realValue,103703.7037037);});
test('real return loss and zero capital',()=>{near(realReturn(10,-100,0).rate,-100);near(realReturn(0,12,8).realValue,0);near(realReturn(100,0,-20).realValue,125);});
test('real return invalid inputs',()=>{for(const a of [[1,1,-100],[-1,1,1],[1,-101,1],[NaN,1,1],[1,Infinity,1]])assert.throws(()=>realReturn(...a),RangeError);});
test('reserve baseline',()=>{const r=reserveCalc(60000,45000,90000,30000);near(r.before,2);near(r.months,4/3);near(r.recovery,2);near(r.gap,0);});
test('reserve deficit and recovery',()=>{const r=reserveCalc(100,80,10,50);near(r.gap,40);near(r.months,0);near(r.recovery,2.5);assert.equal(reserveCalc(80,80,100,10).recovery,null);assert.equal(reserveCalc(0,80,100,0).recovery,0);});
test('reserve rejects division by zero and invalid input',()=>{assert.throws(()=>reserveCalc(1,0,1,1),RangeError);assert.throws(()=>reserveCalc(1,1,-1,1),RangeError);assert.throws(()=>reserveCalc(1,1,1,NaN),RangeError);});
test('search and filters',()=>{assert.equal(selectResources('','all').length,resources.length);assert.equal(selectResources('инфляции','practice')[0].id,'real');assert.equal(selectResources('ИНФЛЯЦИИ','research').length,0);assert.equal(selectResources('несуществующий материал').length,0);assert.equal(selectResources('  РЕЗЕРВ  ','practice')[0].id,'reserve');});
test('digital ruble is discoverable in library',()=>{assert.equal(selectResources('цифровой рубль','research')[0].id,'ruble');assert.equal(selectResources('пенсия','research')[0].id,'ruble');assert.ok(existsSync(new URL('../docs/'+resources.find(r=>r.id==='ruble').page+'index.html',import.meta.url)));});
test('version and source paths',()=>{assert.equal(VERSION,readFileSync(new URL('../VERSION',import.meta.url),'utf8').trim());for(const item of [...resources,...projects])assert.ok(existsSync(new URL('../'+item.path,import.meta.url)),item.path);assert.equal(new Set(resources.map(x=>x.id)).size,resources.length);});

import {researchPublications,recentResearch} from '../docs/portal/content.mjs';
test('Unified research registry and mandatory search',()=>{assert.ok(recentResearch(3).length<=3);assert.equal(new Set(researchPublications.map(x=>x.id)).size,researchPublications.length);for(const item of researchPublications){if(item.format==='guest'){assert.ok(item.speaker&&item.slideCount>0);assert.ok(resources.find(r=>r.id===item.id));continue;}assert.equal(item.format,'interactive');assert.deepEqual(item.sourceChecks.map(x=>x.source),['cbr','habr','reddit']);assert.ok(item.sourceChecks.every(x=>['reviewed','not-found','limited'].includes(x.status)&&x.date&&x.query));const page=readFileSync(new URL('../docs/'+item.page+'index.html',import.meta.url),'utf8');assert.ok(page.includes('data-research-presentation')&&page.includes('data-presentation-mode="living-canvas"'));assert.ok(resources.find(r=>r.id===item.id));}const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');assert.ok(home.includes('id="research-catalog"')&&home.includes('id="research-feed"')&&!home.includes('class="featured-research"'));assert.ok(!home.match(/<nav class="nav"[^>]*>[^\n]*href="ruble\//));assert.ok(home.indexOf('class="hero"')<home.indexOf('id="feed"'));});

test('Completed research has an independent offline version',()=>{const v=readFileSync(new URL('../research/ruble-version.txt',import.meta.url),'utf8').trim();assert.match(v,/^\d+\.\d+\.\d+$/);const html=readFileSync(new URL('../docs/ruble/offline.html',import.meta.url),'utf8');assert.ok(html.includes('name="offline-version" content="'+v+'"'));});

test('Research catalog and feed share a single source, even without JavaScript',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 assert.equal(syncResearchSections(home),home);
 const fixture=(id,date)=>({id,page:id+'/',date,title:id+' <&>',description:'Учебный пример "без публикации"',category:'Тест',format:'interactive',sourceChecks:['cbr','habr','reddit'].map(source=>({source,status:'not-found',date:'2026-11-30',query:'Тестовая запись',links:[],note:'Синтетический пример, не публикация'}))});
 const items=[fixture('delta','2026-11-01'),fixture('beta','2026-11-29'),fixture('alpha','2026-11-29'),fixture('gamma','2026-11-20')];
 const snapshot=JSON.stringify(items);
 assert.deepEqual(recentResearch(3,items).map(x=>x.id),['alpha','beta','gamma']);
 assert.equal(recentResearch(0,items).length,0);
 assert.throws(()=>recentResearch(-1,items),RangeError);
 assert.equal(JSON.stringify(items),snapshot);
 const result=syncResearchSections(home,items,[]);
 const section=id=>result.split('<!-- '+id+':start -->')[1].split('<!-- '+id+':end -->')[0];
 const links=id=>[...section(id).matchAll(/href="([^"]+)"/g)].map(m=>m[1]);
 assert.deepEqual(links('club-feed'),['alpha/','beta/','gamma/','delta/']);
 assert.deepEqual(links('research-catalog'),['alpha/','beta/','gamma/','delta/']);
 assert.deepEqual(links('research-library'),['delta/','beta/','alpha/','gamma/']);
 assert.ok(section('research-library').includes('alpha &lt;&amp;&gt;'));
 assert.ok(section('research-catalog').includes('alpha &lt;&amp;&gt;')&&section('research-catalog').includes('&quot;без публикации&quot;'));
 assert.ok(!section('research-catalog').includes('<&>'));
 assert.throws(()=>validateResearchPublications([items[0],items[0]]));
 assert.throws(()=>validateResearchPublications([items[0],{...items[1],page:items[0].page}]));
 for(const date of ['2026-02-30','2026-13-01','2026-1-01'])assert.throws(()=>validateResearchPublications([{...items[0],date}]));
 assert.throws(()=>validateResearchPublications([{...items[0],page:'../outside/'}]));
 assert.throws(()=>validateResearchPublications([{...items[0],title:' '}]));
});

test('Savings calculator: zero rate, annual compounding and end-of-month deposits',()=>{
 near(compoundSavings(1000,100,0,12).balance,2200);
 near(compoundSavings(100000,0,12,12).balance,112000);
 const r=compoundSavings(100000,5000,10,12),m=Math.pow(1.1,1/12)-1;
 near(r.balance,100000*1.1+5000*(1.1-1)/m);near(r.contributed,160000);near(r.interest,r.balance-r.contributed);
 near(compoundSavings(0,100,10,1).balance,100);near(compoundSavings(0,0,30,360).balance,0);
 assert.ok(Number.isFinite(compoundSavings(1e8,1e7,30,360).balance));
 for(const args of [[-1,0,10,12],[0,-1,10,12],[0,0,-1,12],[0,0,31,12],[0,0,10,0],[0,0,10,361],[0,0,10,1.5],[NaN,0,10,12]])assert.throws(()=>compoundSavings(...args),RangeError);
 assert.equal(selectResources('накопления','practice')[0].id,'compound');
});

test('Pixel identity uses one geometry on portal and all logo variants',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const marks=[...home.matchAll(/<svg class="pixel-logo"[^>]*>(.*?)<\/svg>/g)];
 assert.equal(marks.length,3);assert.ok(marks.every(m=>m[1]===marks[0][1]));
 const paths=[...marks[0][1].matchAll(/d="([^"]+)"/g)].map(m=>m[1]);
 for(const file of ['logo-light.svg','logo-dark.svg','logo-mono.svg','mark.svg','mark-light.svg','hero.svg','hero-dark.svg']){
  const svg=readFileSync(new URL('../assets/brand/'+file,import.meta.url),'utf8');
  assert.ok(paths.every(p=>svg.includes('d="'+p+'"')),file);
 }
 const favicon=readFileSync(new URL('../docs/portal/club-icon.svg',import.meta.url),'utf8');
 assert.ok(paths.every(p=>favicon.includes('d="'+p+'"')));
 assert.ok(home.includes('href="portal/brand-home.css?v='+readFileSync(new URL('../VERSION',import.meta.url),'utf8').trim()+'"')&&home.includes('href="portal/club-icon.svg"'));
 const ruble=readFileSync(new URL('../docs/ruble/index.html',import.meta.url),'utf8');
 assert.ok(!ruble.includes('brand.css')&&!ruble.includes('club-icon.svg'));
});


test('Pixel icons: unique vector shapes, complete catalog and matching static cards',()=>{
 const keys=Object.keys(brandIcons);assert.equal(keys.length,14);assert.equal(new Set(Object.values(brandIcons).map(x=>x.body)).size,14);
 for(const key of keys){const asset=readFileSync(new URL('../docs/'+iconPath(key),import.meta.url),'utf8');assert.equal(asset,iconSvg(key));assert.match(asset,/viewBox="0 0 16 16"/);assert.ok(!/<(?:script|image|foreignObject)\b/i.test(asset));}
 assert.throws(()=>iconPath('../outside'),RangeError);
 for(const item of [...resources,...projects])assert.ok(Object.hasOwn(brandIcons,item.icon));
 assert.equal(new Set(projects.map(p=>p.id)).size,projects.length);
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const staticCards=cls=>[...home.matchAll(new RegExp('<article class="'+cls+'"[^>]*>.*?</article>','gs'))].map(m=>m[0]);
 for(const [cls,items] of [['resource',resources],['project',projects]]){const cards=staticCards(cls);assert.equal(cards.length,items.length);for(const item of items){const card=cards.find(s=>s.includes('<h3>'+item.title+'</h3>'));assert.ok(card&&card.includes('src="'+iconPath(item.icon)+'"'),item.title);}}
});

test('Theme restores before CSS, persists and tolerates blocked storage',async()=>{
 const {runInNewContext}=await import('node:vm');
 const js=readFileSync(new URL('../docs/portal/theme.js',import.meta.url),'utf8');
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 assert.ok(home.indexOf('src="portal/theme.js"')>=0&&home.indexOf('src="portal/theme.js"')<home.indexOf('href="portal/style.css"'));
 let value=null;
 function load(blocked=false){
  const meta={content:''},document={documentElement:{dataset:{}},querySelector:()=>meta};
  const window={get localStorage(){if(blocked)throw Error('blocked');return {getItem:()=>value,setItem:(key,v)=>{assert.equal(key,'21percent.theme');value=v;}};}};
  runInNewContext(js,{window,document});return {theme:window.clubTheme,document,meta};
 }
 assert.equal(load().document.documentElement.dataset.theme,'dark');
 assert.equal(load().meta.content,'#0B1016');
 assert.match(home,/<html[^>]+data-theme="dark"/);
 assert.ok(home.includes('<meta name="theme-color" content="#0B1016">'));
 const a=load();a.theme.save('dark');assert.equal(value,'dark');assert.equal(load().document.documentElement.dataset.theme,'dark');assert.equal(load().meta.content,'#0B1016');
 a.theme.save('light');assert.equal(load().document.documentElement.dataset.theme,'light');
 for(const bad of ['invalid','',null,'DARK','system']){value=bad;assert.equal(load().document.documentElement.dataset.theme,'dark');assert.equal(load().meta.content,'#0B1016');}
 const b=load(true);assert.equal(b.document.documentElement.dataset.theme,'dark');b.theme.save('light');assert.equal(b.document.documentElement.dataset.theme,'light');assert.equal(b.meta.content,'#F5F7FA');
 assert.equal(load(true).document.documentElement.dataset.theme,'dark');
});

test('Logo motion is isolated, finite and respects reduced motion',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const css=readFileSync(new URL('../docs/portal/brand-motion.css',import.meta.url),'utf8');
 assert.ok(home.includes('href="portal/brand-motion.css"')&&home.includes('id="brand-replay"'));
 assert.ok(css.includes('@media (prefers-reduced-motion:no-preference)'));
 assert.equal((css.match(/animation:brand-[\w-]+ 2\.8s/g)||[]).length,6);
 assert.ok(!css.includes('infinite'));
 assert.ok(!readFileSync(new URL('../docs/ruble/index.html',import.meta.url),'utf8').includes('brand-motion.css'));
});

test('README provides both theme covers and original design references',()=>{
 const readme=readFileSync(new URL('../README.md',import.meta.url),'utf8');
 const picture=readme.match(/<picture>([\s\S]*?)<\/picture>/)?.[1];
 assert.ok(picture,'Missing theme-aware cover');
 assert.ok(picture.includes('media="(prefers-color-scheme: dark)" srcset="assets/brand/hero-dark.svg"'));
 assert.ok(picture.includes('media="(prefers-color-scheme: light)" srcset="assets/brand/hero.svg"'));
 assert.ok(picture.includes('<img src="assets/brand/hero-dark.svg"'));
 for(const path of ['assets/brand/hero-dark.svg','assets/brand/hero.svg','design/references/pixel-signal/light.png','design/references/pixel-signal/dark.png']){
  assert.ok(existsSync(new URL('../'+path,import.meta.url)),path);
  assert.ok(readme.includes(path),path);
 }
});

test('README motion offers both themes and static fallback',()=>{
 const readme=readFileSync(new URL('../README.md',import.meta.url),'utf8');
 const block=readme.match(/<summary>PIXEL SIGNAL \/ Появление знака<\/summary>([\s\S]*?)<\/details>/)?.[1];
 assert.ok(block);
 for(const [theme,path] of [['dark','signal-motion.gif'],['light','signal-motion-light.gif']]){
  assert.ok(block.includes('media="(prefers-reduced-motion: no-preference) and (prefers-color-scheme: '+theme+')" srcset="assets/brand/'+path+'"'));
  assert.ok(existsSync(new URL('../assets/brand/'+path,import.meta.url)));
 }
 assert.ok(block.includes('media="(prefers-color-scheme: light)" srcset="assets/brand/logo-light.svg"'));
 assert.ok(block.includes('<img src="assets/brand/logo-dark.svg"'));
});

test('Six reference achievement emblems are distinct illustrative assets',()=>{
 const page=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const gallery=page.match(/<section id="achievements"[\s\S]*?<\/section>/)?.[0];
 assert.ok(gallery&&gallery.includes('Правила достижений пока не утверждены'));
 const emblems=[["first-investment","Первые инвестиции"],["portfolio-strategist","Стратег портфеля"],["club-member","Участник клуба"],["ai-practitioner","AI-практик"],["hackathon","Хакатон 21%"],["initiative-leader","Лидер инициатив"]];
 const svg=new Set();
 for(const [id,title] of emblems){
  const path='portal/achievements/'+id+'.svg';
  const art=readFileSync(new URL('../docs/'+path,import.meta.url),'utf8');
  assert.ok(art.includes('<title id="title">'+title+'</title>')&&art.includes('viewBox="0 0 96 96"'));
  assert.ok(art.includes('не присвоенная награда')&&gallery.includes('src="'+path+'"')&&gallery.includes('<strong>'+title+'</strong>'));
  svg.add(art.replace(/<title[^>]*>.*?<\/title><desc[^>]*>.*?<\/desc>/s,''));
 }
 assert.equal(svg.size,6);
 assert.equal((gallery.match(/<li>/g)||[]).length,6);
});

test('Mascot and pattern are local static brand assets',()=>{
 const html=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const css=readFileSync(new URL('../docs/portal/brand.css',import.meta.url),'utf8');
 for(const name of ['mascot','pixel-pattern']){
  const svg=readFileSync(new URL('../docs/portal/'+name+'.svg',import.meta.url),'utf8');
  assert.ok(svg.includes('<title id="title">')&&svg.includes('<desc id="desc">'));
  assert.ok(!/<script|<foreignObject|https?:\/\/(?!www\.w3\.org\/2000\/svg)/i.test(svg));
 }
 assert.ok(html.includes('id="mascot"')&&html.includes('src="portal/maximus-poster.webp"')&&!html.includes('src="portal/mascot.svg"')&&html.includes('src="portal/maximus-icon.webp"')&&html.includes('<h2 id="mascot-title">MAXIMUS</h2>')&&html.includes('MAXIMUS — единый персонаж PIXEL SIGNAL')&&html.includes('Не финансовый советник.'));
 assert.ok(css.includes('url("pixel-pattern.svg")'));
});

test('Deposit comparison: nominal rate, simple and monthly capitalization',()=>{
 const r=compareDeposit(100000,12,12);
 near(r.simple,112000);near(r.capitalized,100000*1.01**12);near(r.extra,r.capitalized-r.simple);
 near(compareDeposit(100000,12,1).extra,0);near(compareDeposit(100000,0,120).capitalized,100000);near(compareDeposit(0,30,120).capitalized,0);
 assert.ok(Number.isFinite(compareDeposit(1e8,30,120).capitalized));
 for(const args of [[-1,12,12],[1e8+1,12,12],[100,31,12],[100,-1,12],[100,12,0],[100,12,121],[100,12,1.5],[NaN,12,12]])assert.throws(()=>compareDeposit(...args),RangeError);
 assert.equal(selectResources('вклад','practice')[0].id,'deposit');
});

test('Annuity loan: payment, total, zero rate and repayment balance',()=>{
 const r=annuityLoan(100000,12,12);
 near(r.payment,8884.878867834172);near(r.total,106618.54641401005);near(r.interest,r.total-100000);near(r.firstInterest,1000);near(r.firstPrincipal,r.payment-1000);
 let debt=100000,interest=0;for(let i=0;i<12;i++){const charge=debt*.01;interest+=charge;debt+=charge-r.payment;}
 near(debt,0);near(interest,r.interest);
 const zero=annuityLoan(100000,0,12);near(zero.payment,100000/12);near(zero.total,100000);near(zero.interest,0);
 near(annuityLoan(100000,12,1).payment,101000);
 near(annuityLoan(100000,1e-12,12).payment,100000/12);
 assert.ok(Number.isFinite(annuityLoan(1e8,60,360).total));
 for(const args of [[0,12,12],[1e8+1,12,12],[100,-1,12],[100,61,12],[100,12,0],[100,12,361],[100,12,1.5],[NaN,12,12]])assert.throws(()=>annuityLoan(...args),RangeError);
 assert.equal(selectResources('кредит','practice')[0].id,'loan');
});

test('Financial goal: reference case, zero rate, achieved goal and cent rounding',()=>{
 const r=financialGoal(220000,100000,12,12);
 near(r.monthly,8539.92);near(r.withoutInterest,10000);near(r.balance,220000.0804175035);
 assert.equal(financialGoal(220000,100000,0,12).monthly,10000);
 assert.equal(financialGoal(100,100,12,12).monthly,0);
 assert.equal(financialGoal(100,90,30,12).monthly,0);
 assert.equal(financialGoal(1,0,0,3).monthly,.34);
 for(const args of [[0,0,0,12],[100,-1,0,12],[100,0,-1,12],[100,0,31,12],[100,0,0,0],[100,0,0,361],[100,0,0,1.5],[NaN,0,0,12],[100,Infinity,0,12]])assert.throws(()=>financialGoal(...args),RangeError);
 assert.equal(selectResources('финансовая цель','practice')[0].id,'goal');
});
test('Financial goal: integer kopecks at zero interest',()=>{
 for(let g=1;g<=100;g++)for(let p=0;p<=100;p++)for(const n of [1,3,12]){
  const r=financialGoal(g/100,p/100,0,n),expected=Math.ceil(Math.max(0,g-p)/n)/100;
  assert.equal(r.monthly,expected);assert.equal(r.withoutInterest,expected);assert.ok(r.balance>=g/100-1e-10);
 }
 assert.throws(()=>financialGoal(.071,0,0,1),RangeError);
 assert.throws(()=>financialGoal(1,.001,0,1),RangeError);
});
test('Financial goal: independent monthly iteration and minimum cent contribution',()=>{
 for(const g of [.01,1000,220000,1e8])for(const p of [0,100,100000,1e8])for(const a of [0,1e-12,.01,12,30])for(const n of [1,12,360]){
  const r=financialGoal(g,p,a,n),i=Math.expm1(Math.log1p(a/100)/12);
  const simulate=m=>{let b=p;for(let j=0;j<n;j++)b=b*(1+i)+m;return b};
  const b=simulate(r.monthly),tol=Math.max(1e-7,Math.abs(b)*1e-11);
  assert.ok(Object.values(r).every(Number.isFinite));assert.ok(r.monthly>=0&&r.monthly<=r.withoutInterest+.00001);
  assert.ok(b+tol>=g);assert.ok(Math.abs(b-r.balance)<=tol);
  if(r.monthly>=.01)assert.ok(simulate(r.monthly-.01)<=g+tol);
 }
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const count=(home.match(/class="lab" aria-labelledby=/g)||[]).length;
 assert.ok(home.includes('id="calculator-count">'+calculatorCountLabel(count)));
});

test('Savings scenarios: reference example and equal, zero and invalid inputs',()=>{
 const r=compareSavingsScenarios(100000,12,5000,10,6000,6);
 assert.deepEqual(r,{"a":{"balance":172702.68,"contributed":160000,"interest":12702.68},"b":{"balance":179959.17,"contributed":172000,"interest":7959.17},"delta":{"balance":7256.49,"contributed":12000,"interest":-4743.51}});
 assert.deepEqual(compareSavingsScenarios(100,12,1,5,1,5).delta,{balance:0,contributed:0,interest:0});
 assert.deepEqual(compareSavingsScenarios(0,3,.07,0,.13,0),{a:{balance:.21,contributed:.21,interest:0},b:{balance:.39,contributed:.39,interest:0},delta:{balance:.18,contributed:.18,interest:0}});
 for(const args of [[-1,12,1,1,1,1],[0,0,1,1,1,1],[0,361,1,1,1,1],[0,1.5,1,1,1,1],[0,12,-1,1,1,1],[0,12,1,31,1,1],[0,12,1,1,-1,1],[0,12,1,1,1,-1],[0.001,12,1,1,1,1],[0,12,0.001,1,1,1],[0,12,1,1,0.001,1]])assert.throws(()=>compareSavingsScenarios(...args),RangeError);
 assert.throws(()=>compareSavingsScenarios(NaN,12,1,1,1,1),RangeError);
 assert.throws(()=>compareSavingsScenarios(0,12,1,1,Infinity,1),RangeError);
 assert.equal(selectResources('сравнение сценариев','practice')[0].id,'scenario');
});
test('Savings scenarios: closed-form comparison, symmetry and cent decomposition',()=>{
 for(const p of [0,100000,1e8])for(const n of [1,12,360])for(const ma of [0,.07,5000,1e7])for(const aa of [0,6,30])for(const mb of [0,.13,6000])for(const ab of [0,10,30]){
  const r=compareSavingsScenarios(p,n,ma,aa,mb,ab),swap=compareSavingsScenarios(p,n,mb,ab,ma,aa);
  for(const [x,m,a] of [[r.a,ma,aa],[r.b,mb,ab]]){
   const l=Math.log1p(a/100)/12,k=Math.expm1(l),exp=p*Math.exp(l*n)+m*(k===0?n:Math.expm1(l*n)/k);
   assert.ok(Math.abs(x.balance-exp)<=.011+Math.abs(exp)*1e-12);
   assert.ok(x.interest>=0&&Object.values(x).every(Number.isFinite));
   assert.equal(Math.round(x.balance*100),Math.round(x.contributed*100)+Math.round(x.interest*100));
  }
  for(const k of ['balance','contributed','interest']){
   assert.equal(r.a[k],swap.b[k]);assert.equal(r.b[k],swap.a[k]);
   assert.ok(r.delta[k]===-swap.delta[k]);assert.equal(Math.round(r.delta[k]*100),Math.round(r.b[k]*100)-Math.round(r.a[k]*100));
  }
  assert.equal(Math.round(r.delta.balance*100),Math.round(r.delta.contributed*100)+Math.round(r.delta.interest*100));
 }
});

test('Practice index: generated cards, count, stable anchors and return links',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 assert.equal(syncPracticeIndex(home),home);
 assert.equal(practiceCalculators.length,resources.filter(r=>r.calculatorLabel).length);
 assert.equal(practiceCalculators.length,new Set(practiceCalculators.map(r=>calculatorHref(r))).size);
 for(const item of practiceCalculators){
  assert.ok(home.includes(renderPracticeLink(item)));
  assert.ok(home.includes(renderPracticeCard(item)));
 }
 assert.ok(home.includes('id="calculator-count">'+calculatorCountLabel(practiceCalculators.length)));
 for(const [n,expected] of [[1,'1 калькулятор'],[2,'2 калькулятора'],[5,'5 калькуляторов'],[11,'11 калькуляторов'],[21,'21 калькулятор'],[22,'22 калькулятора']])assert.equal(calculatorCountLabel(n),expected);
});
test('Practice index: rejects incomplete or ambiguous markup and escapes text',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8'),items=practiceCalculators;
 for(const bad of [[...items,items[0]],[{...items[0],id:'../evil'},...items.slice(1)],[{...items[0],calculatorLabel:''},...items.slice(1)],items.slice(1),[items[1],items[0],...items.slice(2)]])assert.throws(()=>syncPracticeIndex(home,bad));
 for(const bad of [home.replace('<!-- practice-links:start -->',''),home.replace('<h3 id="real-title" tabindex="-1">','<h3 id="real-title">'),home.replace('id="loan-form"','id="lost-form"'),home.replace('type="reset" aria-label="Вернуть пример: Реальная доходность"','type="button" aria-label="Вернуть пример: Реальная доходность"'),home.replace('href="#practice-index"','href="#lost"'),home.replace('id="calculator-count"','id="lost-count"')])assert.throws(()=>syncPracticeIndex(bad));
 assert.ok(renderPracticeLink({...items[0],calculatorLabel:'<img src=x>'}).includes('&lt;img src=x&gt;'));
 assert.ok(!renderPracticeCard({...items[0],title:'<script>'}).includes('<script>'));
});

test('Research publication gate: source records reject incomplete or unsafe entries',()=>{
 const first=researchPublications.find(r=>r.id==='ruble');
 const update=(i,change)=>({...first,sourceChecks:first.sourceChecks.map((x,j)=>j===i?{...x,...change}:x)});
 const bad=[{...first,format:'article'},{...first,sourceChecks:[]},{...first,sourceChecks:[...first.sourceChecks].reverse()},update(0,{source:'habr'}),update(0,{date:'2026-02-30'}),update(0,{query:' '}),update(0,{status:'unknown'}),update(0,{links:[]}),update(0,{links:['https://cbr.ru.evil.example/']}),update(1,{links:['http://habr.com/']}),update(2,{links:['https://reddit.com@evil.example/']}),update(2,{links:['https://user@reddit.com/']}),update(0,{links:['https://cbr.ru:1234/']}),update(0,{links:[first.sourceChecks[0].links[0],first.sourceChecks[0].links[0]]}),update(1,{status:'limited',links:[],note:' '}),{...first,questionAnchor:'#bad anchor'}];
 for(const item of bad)assert.throws(()=>validateResearchPublications([item]));
 assert.doesNotThrow(()=>validateResearchPublications([update(1,{status:'limited',links:[],note:'Доступ ограничен'})]));
 assert.doesNotThrow(()=>validateResearchPublications([update(1,{status:'not-found',links:[],note:'Нет релевантных материалов'})]));
});
test('Research publication gate: actual pages and static library cards',()=>{
 const read=path=>readFileSync(new URL('../docs/'+path,import.meta.url),'utf8');
 validateResearchPages(researchPublications,read);
 const home=read('index.html');
 for(const item of researchPublications)assert.ok(home.includes(renderResearchLibraryCard(item)));
 const first=researchPublications.find(r=>r.id==='ruble'),html=read(first.page+'index.html');
 for(const bad of [html.replace('data-presentation-mode="living-canvas"','data-presentation-mode="article"'),html.replace('id="live-core"','id="lost-core"'),html.replace('id="question-index"','id="lost-questions"'),html.replace('id="live-text"','id="live-text" data-other="x" id="live-text"'),html.replace(/\bdata-faq-item\b/g,'data-other-item'),''])assert.throws(()=>validateResearchPages([first],()=>bad));
});

test('Owner-approved research scope',()=>{
 const approved=JSON.parse(readFileSync(new URL('../research/approved.json',import.meta.url),'utf8'));
 assert.doesNotThrow(()=>validateApprovedResearch(researchPublications,approved));
 assert.throws(()=>validateApprovedResearch([{id:'unapproved',page:'unapproved/'}],approved));
 assert.throws(()=>validateApprovedResearch([{id:'ruble',page:'unapproved/'}],approved));
 assert.throws(()=>validateApprovedResearch(researchPublications,[{id:'ruble',page:'ruble/',approved:'2026-02-30'}]));
 assert.throws(()=>validateApprovedResearch(researchPublications,[approved[0],approved[0]]));
});

test('Root scene first, approved lectures and permanent route',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 assert.match(home,/<main id="main" class="shell">\s*<!-- signal-home:start -->\s*<section id="constellation" class="section signal-home"/);
 assert.match(home,/<section id="research" class="section lecture-index"/);
 assert.ok(home.includes('<h2 id="research-title">Лекции</h2>')&&home.includes('<h1 id="signal-home-title">'));
 assert.ok(home.indexOf('<section id="constellation"')<home.indexOf('<section id="research"'));
 assert.equal([...home.matchAll(/<h1\b/g)].length,1);
 assert.equal(syncResearchSections(home),home);
 const ruble=readFileSync(new URL('../docs/ruble/index.html',import.meta.url),'utf8');
 assert.ok(ruble.includes('href="../#research"'));
});

test('Bot registration uses unified identity and unmodified root URL',()=>{
 const doc=readFileSync(new URL('../docs/TELEGRAM.md',import.meta.url),'utf8');
 const design=readFileSync(new URL('../docs/DESIGN.md',import.meta.url),'utf8');
 for(const source of [doc,design]){
  assert.ok(source.includes('MAXIMUS')&&source.includes('@MaximusMD_bot'));
  assert.ok(source.includes('maximus-avatar.png'));
 }
 assert.ok(doc.includes('создание подтверждено владельцем')&&doc.includes('https://talonsqu.github.io/21percent/'));
});

test('MAXIMUS original images, historical assets and export bytes are preserved',async()=>{
 const {createHash}=await import('node:crypto');
 const read=name=>readFileSync(new URL('../docs/portal/'+name,import.meta.url));
 const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
 const avatar=read('maximus-avatar.png');
 assert.equal(sha(readFileSync(new URL('../docs/portal/maximus-poster.webp',import.meta.url))),'ccfecd8e2def213f84af5da26f51966b31159f6f20f17240460d126b6ae446e3');
 assert.equal(sha(readFileSync(new URL('../docs/portal/maximus-icon.webp',import.meta.url))),'e10bbf5fd47cff0082e5f919a1e39c43e315ed8c9d37c1a598cd6fc1c356f262');
 assert.equal(sha(readFileSync(new URL('../design/references/mascots/raccoon.webp',import.meta.url))),'fa4de56bf3fdc80a8d67155afdec883408d119156fdf20910bedfa11140b504c');
 assert.equal(sha(readFileSync(new URL('../design/references/mascots/squirrel.webp',import.meta.url))),'632c0b8d4a3ab3e0301c43323d65dcc611db8f90a0646c64d4d2f22d27d1d61a');
 assert.equal(sha(readFileSync(new URL('../design/references/mascots/legacy-avatar.png',import.meta.url))),'f6c6360c5c912a01602c124b3bc20447f3007ad520a0c760587b7826d2c065c0');
 assert.equal(sha(readFileSync(new URL('../design/references/mascots/legacy-welcome.png',import.meta.url))),'d4531ec8e967aed93cd44e01baa40c328b1272e94da3211b7e3add74b72dce19');
 assert.equal(sha(read('mascot.svg')),'1f1bb587850e06a0f1926bc7475d573c352d550f72f34d6c5e804125629c535a');
 assert.equal(sha(avatar),'beb1d5779a6d12be428dc35be75b19c026c7ba0c9596e5a113c12522c0a137c4');
 assert.equal(avatar.readUInt32BE(16),512);assert.equal(avatar.readUInt32BE(20),512);
 const welcome=read('maximus-welcome.png');assert.equal(sha(welcome),'e8b69912d4759b33ca160d69948034d8218efbd11af23f5ca42a6a2b86d3ca58');
 assert.equal(welcome.readUInt32BE(16),640);assert.equal(welcome.readUInt32BE(20),360);assert.equal(welcome.length,143368);
 const doc=readFileSync(new URL('../docs/TELEGRAM.md',import.meta.url),'utf8');
 for(const marker of ['Menu Button','Main App','Same-Origin Restriction','Commands','Allow Groups','Group Privacy','@MaximusMD_bot','portal/maximus-welcome.png'])assert.ok(doc.includes(marker),marker);
 for(const path of ['AGENTS.md','README.md','docs/DESIGN.md','docs/TELEGRAM.md','docs/index.html','PROJECT_STATE.md']){
  const s=readFileSync(new URL('../'+path,import.meta.url),'utf8');
  assert.ok(s.includes('MAXIMUS'),path);
  assert.doesNotMatch(s,/(?:Пикс(?: \(PIX\)| 21%|, робот|<\/h2>)|Pix21ClubBot|PixelSignal21Bot)/u,path);
 }
});

test('Community entry and MAXIMUS links are static, scoped and honest',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const idea=readFileSync(new URL('../.github/ISSUE_TEMPLATE/idea.md',import.meta.url),'utf8');
 assert.ok(home.includes('id="community-idea"')&&home.includes('https://github.com/TalonSQU/21percent/issues/new?template=idea.md'));
 assert.ok(home.includes('id="maximus-telegram"')&&home.includes('href="https://t.me/MaximusMD_bot"'));
 assert.ok(home.includes('запуск Mini App подтверждается отдельно')&&home.includes('Новые исследования и презентации начинаются только после согласования цели'));
 assert.ok(idea.includes('не означает согласование')&&idea.includes('финансовые реквизиты'));
});

test('Runtime icon paths match approved SVGs without loading source geometry',async()=>{
 const {iconKeys,iconPath:runtimePath}=await import('../docs/portal/icon-paths.mjs');
 assert.deepEqual(iconKeys,Object.keys(brandIcons));
 assert.ok(Object.isFrozen(iconKeys));
 for(const key of iconKeys)assert.equal(runtimePath(key),iconPath(key));
 for(const bad of ['../outside','__proto__','constructor','missing',null,1])assert.throws(()=>runtimePath(bad),RangeError);
 const source=readFileSync(new URL('../docs/portal/icon-paths.mjs',import.meta.url),'utf8');
 const full=readFileSync(new URL('../docs/portal/brand-icons.mjs',import.meta.url),'utf8');
 const app=readFileSync(new URL('../docs/portal/app.mjs',import.meta.url),'utf8');
 assert.ok(Buffer.byteLength(source,'utf8')<Buffer.byteLength(full,'utf8')/10);
 assert.ok(app.includes("import {iconPath} from './icon-paths.mjs';")&&!app.includes("'./brand-icons.mjs'"));
});

test('Ecosystem registry and truthful availability',()=>{
 const r=JSON.parse(readFileSync(new URL('../docs/portal/ecosystem.json',import.meta.url),'utf8'));
 const ids=r.components.map(c=>c.code);assert.equal(new Set(ids).size,ids.length);for(const code of ['MAXIMUS','ARENA','MATRIX','ENDURANCE','ZION','OASIS','/42'])assert.ok(ids.includes(code),code);
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const cards=home.match(/<!-- ecosystem-cards:start -->([\s\S]*?)<!-- ecosystem-cards:end -->/)[1];
 for(const c of r.components){assert.ok(!Object.hasOwn(c,'origin')&&c.philosophy&&c.purpose&&c.visual&&c.availability);if(c.public){assert.ok(cards.includes('data-component="'+c.id+'"')&&cards.includes('<h3>'+c.name+'</h3>'));if(c.status==='planned'){assert.equal(c.href,null);assert.ok(!cards.match(new RegExp('data-component="'+c.id+'"[\\s\\S]*?<\\/article>'))[0].includes('<a '));}}else assert.ok(!cards.includes(c.code));}
 const eggs=JSON.parse(readFileSync(new URL('../docs/portal/easter-eggs.json',import.meta.url),'utf8')).entries;
 assert.equal(new Set(eggs.map(e=>e.id)).size,eggs.length);assert.ok(eggs.every(e=>r.components.some(c=>c.id===e.component)&&e.publicMenu===false));
});

test('Secondary routes return directly to the opening map and preserve lecture and ecosystem links',()=>{
 for(const route of ['universe','oasis']){
  const page=readFileSync(new URL('../docs/'+route+'/index.html',import.meta.url),'utf8');
  assert.ok(page.includes('class="wordmark" href="../#constellation" aria-label="21% — главная"'),route);
  assert.ok(page.includes('href="../#constellation">На главную ↗</a>'),route);
  for(const anchor of ['research','ecosystem','practice'])assert.ok(page.includes('href="../#'+anchor+'"'),route+' '+anchor);
 }
 const missing=readFileSync(new URL('../docs/404.html',import.meta.url),'utf8');
 assert.ok(missing.includes('href="https://talonsqu.github.io/21percent/">На главную ↗</a>'));
 assert.ok(missing.includes('href="https://talonsqu.github.io/21percent/#research">К лекциям ↗</a>'));
});

test('Universe page and 404 are generated, honest and secret-free',()=>{
 const r=JSON.parse(readFileSync(new URL('../docs/portal/ecosystem.json',import.meta.url),'utf8'));
 const u=readFileSync(new URL('../docs/universe/index.html',import.meta.url),'utf8');const missing=readFileSync(new URL('../docs/404.html',import.meta.url),'utf8');
 assert.ok(u.includes('data-theme="dark"')&&u.includes('href="../#research"')&&!u.includes('/42'));
 for(const c of r.components.filter(c=>c.public)){assert.ok(u.includes('id="component-'+c.id+'"')&&u.includes(c.description)&&u.includes(c.purpose)&&u.includes(c.id==='maximus'?'Маскот, облачный Telegram-бот и Mini App доступны; основные сценарии приняты владельцем.':c.availability));}
 assert.equal(new Set(r.connections.map(c=>c.from+'>'+c.to)).size,r.connections.length);
 assert.ok(missing.includes('id="matrix-not-found"')&&missing.includes('name="robots" content="noindex"')&&missing.includes(r.portalUrl));
});

test('MATRIX self-checks cover every calculator and match independent expected answers',()=>{
 const calculators={real:realReturn,reserve:reserveCalc,compound:compoundSavings,deposit:compareDeposit,loan:annuityLoan,goal:financialGoal,scenario:compareSavingsScenarios};
 assert.deepEqual(practiceExercises.map(e=>e.id),practiceCalculators.map(e=>e.id));
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 for(const exercise of practiceExercises){
  const result=calculators[exercise.id](...exercise.args);
  assert.ok(exercise.answers.length>=2&&exercise.question&&exercise.explanation);
  for(const [key,label,value,unit] of exercise.answers){
   const actual=key.split('.').reduce((o,k)=>o[k],result);
   assert.ok(Number.isFinite(actual),key);
   assert.ok(Math.abs(actual-value)<.005000001,exercise.id+': '+key);
   assert.ok(label&&unit);
  }
  assert.ok(home.includes(renderPracticeExercise(exercise)));
 }
 assert.throws(()=>syncPracticeIndex(home.replace('<!-- practice-exercise:real:start -->','')));
 const changed=home.replace('Покупательная способность: <strong>96 428,57 ₽','Покупательная способность: <strong>0 ₽');
 assert.notEqual(changed,home);assert.equal(syncPracticeIndex(changed),home);
 assert.ok(renderPracticeExercise({...practiceExercises[0],question:'<script>'}).includes('&lt;script&gt;'));
});

test('MATRIX preset maps finite inputs to its own form and escapes serialized values',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 for(const e of practiceExercises){
  assert.equal(e.fields.length,e.args.length);assert.equal(new Set(e.fields).size,e.fields.length);
  assert.ok(e.args.every(Number.isFinite));
  const form=home.match(new RegExp('<form id="'+e.id+'-form"[\\s\\S]*?<\\/form>'))[0];
  assert.deepEqual([...form.matchAll(/<input id="([^"]+)" type="number"/g)].map(m=>m[1]),e.fields);
  assert.ok(home.includes(renderExerciseLoad(e)));
 }
 assert.throws(()=>syncPracticeIndex(home.replace('<input id="capital" type="number"','<input id="not-capital" type="number"')));
 assert.ok(renderExerciseLoad({fields:['"><script>'],args:[0]}).includes('&lt;script&gt;'));
});

test('MATRIX answers are compared exactly in hundredths and invalid values are rejected',()=>{
 for(const [a,b] of [[0,0],[-0,0],[-3.57,-3.57],[96428.57,96428.57],[1e9,1e9]])assert.equal(checkExerciseAnswer(a,b),true);
 for(const [a,b] of [[-3.56,-3.57],[0.01,0],[96428.58,96428.57]])assert.equal(checkExerciseAnswer(a,b),false);
 for(const a of [NaN,Infinity,-Infinity,undefined,null,'0',.001,1e9+1])assert.equal(checkExerciseAnswer(a,0),null);
 assert.equal(checkExerciseAnswer(0,NaN),null);
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 for(const e of practiceExercises){
  assert.ok(home.includes(renderExerciseAttempt(e)));
  assert.ok(!home.includes('<form id="attempt-'+e.id+'"'));
  assert.ok(e.answers.every(([,label,value,unit])=>label&&unit&&checkExerciseAnswer(value,value)===true));
 }
 assert.ok(renderExerciseAttempt({id:'x',answers:[['x','<script>',1,'₽']]}).includes('&lt;script&gt;'));
 assert.equal(home.split(renderExerciseTemplate()).length,2);
 assert.equal(home.split('id="matrix-attempt-template"').length,2);
 assert.throws(()=>syncPracticeIndex(home.replace('<!-- matrix-attempt-template:start -->','')));
 assert.equal(syncPracticeIndex(home.replace('id="matrix-attempt-template"','id="wrong-template"')),home);
 assert.ok(renderExerciseAttempt({id:'x',answers:[['x','" <script> &',1,'₽']]}).includes('&quot;'));
});

test('OASIS virtual portfolio uses fictional periods and cent-accurate results',async()=>{
 const {simulatePortfolio,INITIAL_CENTS,MARKET_MOVES}=await import('../docs/portal/oasis-model.mjs');
 assert.equal(INITIAL_CENTS,10000000);assert.deepEqual(MARKET_MOVES,[20,-25,20]);
 const expected=[
  [0,[10000000,10000000,10000000,10000000],0,0],
  [50,[10000000,11000000,9625000,10587500],5.875,12.5],
  [100,[10000000,12000000,9000000,10800000],8,25],
 ];
 for(const [exposure,balances,rate,drawdown] of expected){
  const r=simulatePortfolio(exposure);
  assert.deepEqual(r.rows.map(x=>x.balance),balances);assert.equal(r.balance,balances.at(-1));near(r.returnPercent,rate);near(r.drawdown,drawdown);
 }
 for(let exposure=0;exposure<=100;exposure++){
  const r=simulatePortfolio(exposure);
  assert.equal(r.rows.length,4);assert.ok(r.rows.every(x=>Number.isSafeInteger(x.balance)&&x.balance>0));
  const exact=BigInt(INITIAL_CENTS);let running=exact;
  for(const [i,move] of MARKET_MOVES.entries()){
   running=(running*BigInt(10000+exposure*move)+5000n)/10000n;
   assert.equal(r.rows[i+1].balance,Number(running));
  }
  assert.ok(r.drawdown>=0&&r.drawdown<=25+1e-5);
 }
 for(const v of [-1,101,.5,NaN,Infinity,'50',null,undefined])assert.throws(()=>simulatePortfolio(v),RangeError);
 const page=readFileSync(new URL('../docs/oasis/index.html',import.meta.url),'utf8');
 assert.ok(page.includes('105 875,00 ₽')&&page.includes('12,50%')&&page.includes('id="oasis-form" hidden'));
 const registry=JSON.parse(readFileSync(new URL('../docs/portal/ecosystem.json',import.meta.url),'utf8'));
 const oasis=registry.components.find(c=>c.id==='oasis');assert.equal(oasis.status,'partial');assert.equal(oasis.href,'oasis/');
});

test('Portal navigation uses only Russian labels even without CSS and versions its stylesheet',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const block=home.match(/<!-- ecosystem-nav:start -->([\s\S]*?)<!-- ecosystem-nav:end -->/)[1];
 const links=[...block.matchAll(/<a href="(#[a-z-]+)"><span class="nav-label">([^<]+)<\/span><\/a>/g)];
 assert.deepEqual(links.map(m=>[m[1],m[2]]),[["#constellation","Главная"],["#research","Лекции"],["#feed","Лента"],["#library","Библиотека"],["#practice","Практикум"],["#projects","Проекты"],["#community","Сообщество"],["#mascot","Помощник"]]);
 assert.equal((block.match(/<a\b/g)||[]).length,8);
 assert.ok(!/<small\b|ENDURANCE|MATRIX|MAXIMUS/.test(block));
 const version=readFileSync(new URL('../VERSION',import.meta.url),'utf8').trim();
 assert.ok(home.includes('href="portal/brand-home.css?v='+version+'"'));
 assert.ok(home.includes('src="portal/app.mjs?v='+version+'"'));
 const app=readFileSync(new URL('../docs/portal/app.mjs',import.meta.url),'utf8');
 assert.ok(app.includes("from './content.mjs?v="+version+"';"));
 for(const code of ['ENDURANCE','MATRIX','MAXIMUS'])assert.ok(home.match(/<!-- ecosystem-cards:start -->([\s\S]*?)<!-- ecosystem-cards:end -->/)[1].includes(code));
 for(const m of links)assert.ok(home.includes('id="'+m[1].slice(1)+'"'));
 assert.ok(home.includes('class="top portal-header"')&&home.includes('data-page="portal"'));
});

test('OASIS compares identical starting weights with and without rebalancing',async()=>{
 const {comparePortfolioStrategies,simulatePortfolio,INITIAL_CENTS,MARKET_MOVES}=await import('../docs/portal/oasis-model.mjs');
 const r=comparePortfolioStrategies(50);
 assert.deepEqual(r.hold.rows.map(x=>x.balance),[10000000,11000000,9500000,10400000]);
 assert.equal(r.hold.returnPercent,4);near(r.hold.drawdown,15000/110000*100);assert.equal(r.delta,187500);
 for(let exposure=0;exposure<=100;exposure++){
  const c=comparePortfolioStrategies(exposure);
  assert.deepEqual(c.rebalanced,simulatePortfolio(exposure));
  let risk=BigInt(INITIAL_CENTS)*BigInt(exposure)/100n;const cash=BigInt(INITIAL_CENTS)-risk;
  let peak=INITIAL_CENTS,dd=0;
  for(const [i,move] of MARKET_MOVES.entries()){
   risk=(risk*BigInt(100+move)+50n)/100n;
   const balance=Number(cash+risk);
   assert.equal(c.hold.rows[i+1].balance,balance);
   peak=Math.max(peak,balance);dd=Math.max(dd,100*(peak-balance)/peak);
  }
  near(c.hold.drawdown,dd);
  assert.equal(c.delta,c.rebalanced.balance-c.hold.balance);
  if(exposure===0||exposure===100){assert.deepEqual(c.hold,c.rebalanced);assert.equal(c.delta,0);}
 }
 for(const v of [-1,101,.5,NaN,'50',null])assert.throws(()=>comparePortfolioStrategies(v),RangeError);
 const page=readFileSync(new URL('../docs/oasis/index.html',import.meta.url),'utf8');
 assert.ok(page.includes('id="oasis-hold-final">104 000,00 ₽')&&page.includes('id="oasis-delta">+1 875,00 ₽'));
});

test('OASIS three paths preserve cent accuracy and demonstrate different strategy outcomes',async()=>{
 const {SCENARIOS,comparePortfolioStrategies,INITIAL_CENTS}=await import('../docs/portal/oasis-model.mjs');
 assert.deepEqual(SCENARIOS.map(s=>s.id),['swing','growth','decline']);
 const expected={swing:[10587500,10400000,187500],growth:[11576250,11655000,-78750],decline:[8573750,8645000,-71250]};
 for(const s of SCENARIOS){
  const c=comparePortfolioStrategies(50,s.id);
  assert.deepEqual([c.rebalanced.balance,c.hold.balance,c.delta],expected[s.id]);
  for(let exposure=0;exposure<=100;exposure++){
   const r=comparePortfolioStrategies(exposure,s.id);
   let reb=BigInt(INITIAL_CENTS),risk=reb*BigInt(exposure)/100n;const cash=reb-risk;
   for(const [i,m] of s.moves.entries()){
    reb=(reb*BigInt(10000+exposure*m)+5000n)/10000n;
    risk=(risk*BigInt(100+m)+50n)/100n;
    assert.equal(r.rebalanced.rows[i+1].balance,Number(reb));
    assert.equal(r.hold.rows[i+1].balance,Number(cash+risk));
   }
   if(exposure===0||exposure===100)assert.deepEqual(r.rebalanced,r.hold);
  }
 }
 for(const id of ['','unknown','__proto__',null,42])assert.throws(()=>comparePortfolioStrategies(50,id),RangeError);
 const page=readFileSync(new URL('../docs/oasis/index.html',import.meta.url),'utf8');
 for(const s of SCENARIOS)assert.ok(page.includes('value="'+s.id+'">'+s.label));
});

test('Active mascot is unified across portal, universe and README',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const universe=readFileSync(new URL('../docs/universe/index.html',import.meta.url),'utf8');
 const readme=readFileSync(new URL('../README.md',import.meta.url),'utf8');
 const registry=JSON.parse(readFileSync(new URL('../docs/portal/ecosystem.json',import.meta.url),'utf8'));
 assert.equal(registry.components.find(x=>x.id==='maximus').symbol,'portal/maximus-icon.webp');
 for(const source of [home,universe,readme]){
  assert.ok(source.includes('portal/maximus-icon.webp'));
  assert.doesNotMatch(source,/src="[^"]*mascot\.svg"/);
 }
 assert.ok(home.includes('src="portal/maximus-poster.webp" width="704" height="883" loading="lazy" decoding="async"'));
 assert.ok(!home.includes('raccoon.webp')&&!home.includes('squirrel.webp'));
});


test('Home CSS includes shared scene and excludes secondary route details',()=>{
 const full=readFileSync(new URL('../docs/portal/brand.css',import.meta.url),'utf8');
 const compact=readFileSync(new URL('../docs/portal/brand-home.css',import.meta.url),'utf8');
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const pieces=full.split('/* route-only:start */');assert.equal(pieces.length,4);
 assert.equal(compact,'/* Generated from brand.css by build_ecosystem.mjs; do not edit. */\n'+pieces[0]+pieces.slice(1).map(x=>x.split('/* route-only:end */')[1]).join(''));
 assert.ok(Buffer.byteLength(compact)<Buffer.byteLength(full));
 for(const marker of ['.oasis-page','.universe-detail','@keyframes universe-portal'])assert.ok(full.includes(marker)&&!compact.includes(marker),marker);
 for(const marker of ['.constellation-map','.scene-field','.signal-home','.universe-card','#practice .exercise-attempt','.portal-header .nav','.maximus-state','.nav a small'])assert.ok(compact.includes(marker),marker);
 assert.ok(!home.includes('href="portal/brand.css?v='));
 const version=readFileSync(new URL('../VERSION',import.meta.url),'utf8').trim();
 assert.ok(readFileSync(new URL('../docs/universe/index.html',import.meta.url),'utf8').includes('href="../portal/brand.css?v='+version+'"'));
 assert.ok(readFileSync(new URL('../docs/oasis/index.html',import.meta.url),'utf8').includes('href="../portal/brand.css"'));
});


test('SIGNAL ROOM core and six native nodes follow the registry and row-major order',()=>{
 const u=readFileSync(new URL('../docs/universe/index.html',import.meta.url),'utf8');
 const r=JSON.parse(readFileSync(new URL('../docs/portal/ecosystem.json',import.meta.url),'utf8'));
 const css=readFileSync(new URL('../docs/portal/brand.css',import.meta.url),'utf8');
 const home=readFileSync(new URL('../docs/portal/brand-home.css',import.meta.url),'utf8');
 const map=u.slice(u.indexOf('<div class="constellation-map"'),u.indexOf('<section id="components"'));
 const nodes=[...map.matchAll(/<a class="constellation-node" data-component="([^"]+)" href="#component-([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)];
 assert.deepEqual(nodes.map(n=>n[1]),['maximus','arena','endurance','matrix','zion','oasis']);
 assert.equal(new Set(nodes.map(n=>n[2])).size,6);
 assert.equal(map.match(/class="constellation-core"/g)?.length,1);
 assert.ok(map.indexOf('class="constellation-core"')<map.indexOf('class="constellation-node"'));
 assert.ok(map.includes('<span class="constellation-core-caption">Ядро клуба · Шесть направлений · одна система</span>'));
 assert.ok(!map.includes('<strong>21%</strong><span>Ядро клуба</span>'));
 assert.match(css,/\.constellation-core-caption\{[^}]*clip-path:inset\(50%\)/);
 assert.doesNotMatch(map,/tabindex|role="button"|<script|\/42/);
 for(const [,id,target,body] of nodes){
  const c=r.components.find(x=>x.id===id&&x.public);
  assert.equal(id,target);assert.ok(c&&body.includes(c.name)&&body.includes(c.code));
  assert.ok(body.includes(({planned:'В планах',partial:'Частично доступно',ready:'Доступно'})[c.status]));
  assert.equal(u.split('id="component-'+id+'"').length,2);
 }
 assert.ok(css.includes('grid-template-areas:"maximus core arena" "endurance core matrix" "zion core oasis"'));
 assert.ok(css.includes('.constellation-core')&&home.includes('.constellation-core'));
 assert.ok(!map.includes('signal-room-light.webp')&&!map.includes('signal-room-dark.webp'));
 assert.ok(map.includes('class="constellation-core-art" src="../portal/signal-room/core-concept.webp" alt="" width="320" height="400"'));
 assert.ok(map.includes('class="constellation-core-caption"')&&!map.includes('src="../portal/signal-room/core.svg"'));
 assert.ok(map.includes('class="scene-field" viewBox="0 0 1000 520" preserveAspectRatio="none" aria-hidden="true" focusable="false"'));
 assert.equal([...map.matchAll(/class="scene-wire" d="M[^"<]*C/g)].length,6);
 assert.equal([...map.matchAll(/class="scene-halo"/g)].length,6);
 assert.equal([...map.matchAll(/class="scene-wire-highlight"/g)].length,6);
 assert.ok(css.includes('.scene-field')&&home.includes('.scene-field'));
 assert.ok(css.includes('.constellation-core::before,.constellation-core::after{display:none}'));
 for(const [,id,,body] of nodes){
  const expected=id==='maximus'?'portal/maximus-icon.webp':`portal/signal-room/${id}.svg`;
  if(['endurance','zion','arena','matrix','oasis'].includes(id))assert.ok(body.includes('<span class="constellation-art constellation-art-'+id+'" aria-hidden="true"></span>')&&!body.includes('signal-room/'+id+'.svg'),id);
  else assert.ok(body.includes(`src="../${expected}" alt=""`),id);
  assert.ok(readFileSync(new URL('../docs/'+expected,import.meta.url)).length>0);
 }
 assert.ok(css.includes('--scene-bg:#081521')&&css.includes('--scene-bg:#EAE6D9')&&home.includes('--scene-bg'));
 const main=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const landing=main.match(/<!-- signal-home:start -->([\s\S]*?)<!-- signal-home:end -->/)[1];
 assert.ok(main.indexOf('<section id="constellation"')<main.indexOf('<section id="research"'));
 const direct=[...landing.matchAll(/<a class="constellation-node" data-component="([^"]+)" href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)];
 assert.deepEqual(direct.map(n=>n[1]),nodes.map(n=>n[1]));
 assert.equal((landing.match(/class="scene-wire"/g)||[]).length,6);
 assert.equal((landing.match(/class="scene-wire-highlight"/g)||[]).length,6);
 for(const [,id,target,body] of direct){
  const c=r.components.find(x=>x.id===id);
  assert.equal(target,c.href||'universe/#component-'+id);
  assert.ok(body.includes(c.name)&&body.includes(c.code));
  if(['endurance','zion','arena','matrix','oasis'].includes(id))assert.ok(body.includes('<span class="constellation-art constellation-art-'+id+'" aria-hidden="true"></span>')&&!body.includes('signal-room/'+id+'.svg'));
  else assert.ok(body.includes('src="'+(id==='maximus'?c.symbol:'portal/signal-room/'+id+'.svg')+'"'));
  if(target.startsWith('#'))assert.ok(main.includes('id="'+target.slice(1)+'"'));
 }
 assert.ok(landing.includes('id="signal-home-map"')&&landing.includes('href="#signal-home-map"')&&landing.includes('href="#research"'));
 assert.equal((landing.match(/class="signal-shortcut"/g)||[]).length,4);
 for(const [id,target] of [['lectures','#research'],['practice','#practice'],['research','#library']])assert.ok(landing.includes('<a href="'+target+'" class="signal-shortcut"><span class="signal-shortcut-art signal-shortcut-art-'+id+'" aria-hidden="true"></span>'));
 const mascotShortcut=landing.match(/<div class="signal-shortcut" role="group" aria-label="MAXIMUS — помощник клуба">([\s\S]*?)<\/div>/)?.[1];
 assert.deepEqual([...mascotShortcut.matchAll(/<a href="([^"]+)"/g)].map(m=>m[1]),["#signal-home-map","#mascot"]);
 assert.ok(mascotShortcut?.includes('<svg class="signal-shortcut-mascot" viewBox="130 25 370 645" width="64" height="96" aria-hidden="true" focusable="false">'));
 assert.ok(mascotShortcut.includes('<clipPath id="signal-maximus-silhouette">')&&mascotShortcut.includes('<image href="portal/maximus-poster.webp" width="704" height="883" clip-path="url(#signal-maximus-silhouette)"/>'));
 assert.ok(home.includes('.signal-shortcut>.signal-shortcut-mascot')&&home.includes('.portal-header .theme-toggle::before'));
 assert.ok(direct.find(n=>n[1]==='maximus')[3].includes('src="portal/maximus-icon.webp"'));
 assert.deepEqual([...landing.matchAll(/<a class="signal-discover-link" data-discover="([^"]+)" href="([^"]+)"/g)].map(m=>m.slice(1)),[['achievements','#achievements'],['materials','#feed'],['events','#club-events']]);
 for(const id of ['achievements','feed','club-events','signal-home-discover'])assert.ok(main.includes('id="'+id+'"'));
 assert.ok(landing.includes('class="signal-scroll-cue" href="#signal-home-discover"')&&landing.includes('<a href="universe/">Дальше во вселенной ↗</a>'));
 assert.equal((landing.match(/class="signal-discover-arrow"/g)||[]).length,3);
 assert.doesNotMatch(landing,/signal-room-(?:dark|light)\.webp/);
});


test('Public ecosystem copy contains functions and availability, not naming backstory',()=>{
 const banned=/фильм|франшиз|кинематограф|гладиатор|интерстеллар|первому игроку приготовиться|автостопом по галактике|отсылк|происхождение|матрица \(\d{4}/iu;
 for(const path of ['docs/universe/index.html','docs/index.html','docs/oasis/index.html','docs/portal/ecosystem.json','docs/ECOSYSTEM.md','README.md']){
  assert.doesNotMatch(readFileSync(new URL('../'+path,import.meta.url),'utf8'),banned,path);
 }
 const u=readFileSync(new URL('../docs/universe/index.html',import.meta.url),'utf8');
 assert.doesNotMatch(u,/<dt>(?:Философия|Визуальный язык)<\/dt>/);
 assert.equal((u.match(/<dt>Польза участнику<\/dt>/g)||[]).length,6);
 assert.equal((u.match(/<dt>Фактическое состояние<\/dt>/g)||[]).length,6);
 assert.ok(u.includes('21% — название клуба, а не обещанная доходность.'));
});

test('Concept core is the exact isolated transparent 320×400 asset on both routes',async()=>{
 const {createHash}=await import('node:crypto');
 const bytes=readFileSync(new URL('../docs/portal/signal-room/core-concept.webp',import.meta.url));
 assert.equal(bytes.length,40426);
 assert.equal(createHash('sha256').update(bytes).digest('hex'),'0a2a7bd97bbf7fc88d24419db639a95124481f98bc10980a7f59b3ceb5c343c2');
 assert.equal(bytes.toString('ascii',0,4),'RIFF');
 assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
 assert.equal(bytes[20]&16,16,'alpha channel');
 assert.equal(bytes.readUIntLE(24,3)+1,320);
 assert.equal(bytes.readUIntLE(27,3)+1,400);
 for(const [path,prefix] of [['index.html',''],['universe/index.html','../']]){
  const html=readFileSync(new URL('../docs/'+path,import.meta.url),'utf8');
  assert.ok(html.includes('class="constellation-core-art" src="'+prefix+'portal/signal-room/core-concept.webp" alt="" width="320" height="400"'));
  assert.ok(!html.includes('src="'+prefix+'portal/signal-room/core.svg"'));
 }
});


test('ENDURANCE uses exact transparent theme-specific concept assets',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',9288,'73cfbb35f81efe570fa61f1b31a4e1443a67e3af27f2ed6590d1ba97c7668379'],['light',10170,'19a2d36dc76977833d5195267b2b7fb3f90dbe7c72d44bf1c7903723c2f23209']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/endurance-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,192);assert.equal(bytes.readUIntLE(27,3)+1,144);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/endurance-'+theme+'.webp")'));
 }
});


test('ZION uses exact transparent theme-specific concept assets',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',7238,'62efdfda1c9bacc8056249113f57c5ade4a6997d49d62a0c823300f930b42818'],['light',7932,'61a25e102acac6025e901aadd0ee3be5ed8864f1ab92793b0ddbc1bd34118cd9']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/zion-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,168);assert.equal(bytes.readUIntLE(27,3)+1,160);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/zion-'+theme+'.webp")'));
 }
});


test('ARENA uses exact transparent theme-specific concept assets',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',9168,'392edeb0963035d8e95f6a5cab181a60cfd62077558c6f296c437ac436be65eb'],['light',10512,'bb798ebd1d94b05ce8edfa07dc780e068cdca945d09268258bb24e5a30e61972']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/arena-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,216);assert.equal(bytes.readUIntLE(27,3)+1,140);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/arena-'+theme+'.webp")'));
 }
});


test('MATRIX uses exact transparent theme-specific concept assets',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',9492,'c64d00fdaec5210de72826bfe67d35aa91f2381338b376bba74f79bf564bdec6'],['light',10404,'89feea4a9b3ddf33565f15b3e3dced583d814704a54fcb4b08049bd2bea6ac7b']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/matrix-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,216);assert.equal(bytes.readUIntLE(27,3)+1,132);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/matrix-'+theme+'.webp")'));
 }
});


test('OASIS uses exact transparent theme-specific concept assets',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',9644,'940b3e8ada4e9e46ec066e31541e114a900e6d4b2433bb7455de6e1ea5bfbbbd'],['light',11860,'1a109ab7075f0ecca67e118da0e9caf94c86eec5120d1df5e8fb6b422053db0f']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/oasis-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,260);assert.equal(bytes.readUIntLE(27,3)+1,145);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/oasis-'+theme+'.webp")'));
 }
});


test('SIGNAL ROOM uses exact transparent terrain fragments, not a flattened page',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',14116,'0c5731c51e39972c5e9f2fbbeb974509fa432013df6e7425a27f55a9c86c5329'],['light',15156,'fa114c4518d994ad4a610fc4ca4ff3bf2076f8cbaf85b85705a1e1fc0873f1c0']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/environment-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,566);assert.equal(bytes.readUIntLE(27,3)+1,480);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/environment-'+theme+'.webp")'));
 }
});


test('SIGNAL ROOM uses exact transparent lower panorama assets',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',2154,'25c5777a1323f37dd3cf1ca7e5be6230627de1d35dd394b8e66437e2b1e16b4c'],['light',23646,'c13761c94c7a3395d56f21de9cac39fb229944abb493351feaad8467c56b5534']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/panorama-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,1446);assert.equal(bytes.readUIntLE(27,3)+1,182);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/panorama-'+theme+'.webp")'));
 }
});


test('SIGNAL ROOM uses exact transparent shortcut sprites in both themes',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',13306,'ab037c8d966bae073e22eb9c88fd43d1bea47fdf1475007c2bca224190925a23'],['light',15630,'8baf62f8869e63961b32ef0519cb14fa989f173279ba68f712dcdde7aac38e5c']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/shortcuts-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,432);assert.equal(bytes.readUIntLE(27,3)+1,144);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/shortcuts-'+theme+'.webp")'));
 }
});


test('SIGNAL ROOM uses exact decorative horizon assets and factual value labels',async()=>{
 const {createHash}=await import('node:crypto');
 const specs=[['dark',3172,'0ce69d69e0b9365832c1139c44e13d1190f75b1258bdc24c8b23743b289a3f1d'],['light',5158,'669344869d9eb613eb574aefea02e1f4f3f3c94371fea606bd3fb743b412a6fe']];
 for(const [theme,size,sha] of specs){
  const bytes=readFileSync(new URL('../docs/portal/signal-room/horizon-'+theme+'.webp',import.meta.url));
  assert.equal(bytes.length,size);assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
  assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,16),'WEBPVP8X');
  assert.equal(bytes[20]&16,16);assert.equal(bytes.readUIntLE(24,3)+1,350);assert.equal(bytes.readUIntLE(27,3)+1,80);
  for(const name of ['brand.css','brand-home.css'])assert.ok(readFileSync(new URL('../docs/portal/'+name,import.meta.url),'utf8').includes('url("signal-room/horizon-'+theme+'.webp")'));
 }
 const html=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 assert.deepEqual([...html.matchAll(/class="signal-value" data-value="([^"]+)"/g)].map(m=>m[1]),['learning','practice','community']);
 for(const [title,desc] of [['Обучение','Лекции и материалы'],['Практика','Учебные задачи'],['Сообщество','Встречи клуба']])assert.ok(html.includes('<strong>'+title+'</strong><small>'+desc+'</small>'));
});

test('Chronological club feed combines all publications and validated announcements',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const events=JSON.parse(readFileSync(new URL('../docs/portal/events.json',import.meta.url),'utf8'));
 validateEvents(events);
 const source=JSON.stringify(events);
 const expected=clubFeedEntries(researchPublications,events);
 const cards=html=>[...html.split('<!-- club-feed:start -->')[1].split('<!-- club-feed:end -->')[0].matchAll(/data-feed-id="([^"]+)" data-feed-kind="([^"]+)" data-published="([^"]+)"/g)].map(m=>m.slice(1));
 assert.deepEqual(cards(home),expected.map(x=>[x.id,x.kind,x.published]));
 assert.equal(new Set(expected.map(x=>x.id)).size,expected.length);
 assert.equal(JSON.stringify(events),source);
 assert.ok(expected.some(x=>x.kind==='lecture'&&x.item.id==='ruble'));
 assert.ok(home.includes('<a class="button primary" href="#feed">Открыть ленту ↗</a>')&&home.includes('<strong>Лента клуба</strong><span>Анонсы и лекции</span>'));
 const exemplar=events.find(e=>e.id==='skills-business-2026-12-13');
 assert.equal(exemplar.published,'2026-12-07');
 const event=(id,published,date)=>({id,status:'planned',approved:published,published,date,dateLabel:date,time:exemplar.time,venue:exemplar.venue,title:'<Учебное событие & тест>',intro:exemplar.intro,invitation:exemplar.invitation,topics:exemplar.topics});
 const later=event('later-2026-12-30','2026-12-01','2026-12-30');
 const tie=event('tie-2026-12-20','2026-11-28','2026-12-20');
 const older=event('older-2027-01-01','2026-11-01','2027-01-01');
 const held={...older,status:'held',statusDate:'2027-01-02',statusNote:'Подтверждённый синтетический итог',statusIssue:999991,statusDigest:'a'.repeat(64),statusConfirmedAt:'2027-01-02T12:00:00Z',materials:['ruble']};
 const cancelled={...tie,status:'cancelled',statusDate:'2026-11-29',statusNote:'Синтетическая отмена',statusIssue:999992,statusDigest:'b'.repeat(64),statusConfirmedAt:'2026-11-29T12:00:00Z',materials:[]};
 const fixtures=[held,cancelled,later];
 const input=JSON.stringify(fixtures);
 const lectureFixture=researchPublications.filter(item=>item.id==='ruble');
 const sorted=clubFeedEntries(lectureFixture,fixtures);
 assert.deepEqual(sorted.map(x=>x.id),['event:later-2026-12-30','event:tie-2026-12-20','lecture:ruble','event:older-2027-01-01']);
 assert.equal(JSON.stringify(fixtures),input);
 const generated=syncResearchSections(home,lectureFixture,fixtures);
 assert.deepEqual(cards(generated),sorted.map(x=>[x.id,x.kind,x.published]));
 assert.equal(syncResearchSections(generated,lectureFixture,fixtures),generated);
 assert.ok(generated.includes('&lt;Учебное событие &amp; тест&gt;')&&!generated.includes('<Учебное событие & тест>'));
 assert.ok(generated.includes('Подтверждённый синтетический итог')&&generated.includes('Синтетическая отмена'));
 assert.ok(syncResearchSections(home,[],[]).includes('Пока нет опубликованных записей.'));
 for(const bad of [
  [later,later],[{...later,id:'../bad'}],[{...later,id:'feed'}],
  [{...later,published:'2026-02-30'}],[{...later,approved:'2026-12-02'}],
  [{...later,published:'2027-01-01'}],[{...later,topics:[]}],[{...later,title:' '}],
  [{...later,status:'held'}],[{...held,statusDate:'2026-12-31'}],
  [{...cancelled,statusNote:''}],[{...later,statusNote:'не подтверждено'}]
 ])assert.throws(()=>validateEvents(bad));
});

test('Approved meeting announcement and feed link are present without JavaScript',()=>{
 const events=JSON.parse(readFileSync(new URL('../docs/portal/events.json',import.meta.url),'utf8'));
 const html=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const e=events.find(item=>item.id==='skills-business-2026-12-13');assert.ok(e);assert.equal(e.approved,'2026-12-07');assert.equal(e.published,'2026-12-07');assert.equal(new Date(e.date+'T12:00:00Z').getUTCDay(),0);assert.ok(html.includes('id="'+e.id+'"')&&html.includes('href="#'+e.id+'"'));for(const text of [e.title,e.dateLabel,e.time,e.venue,e.invitation,...e.topics])assert.ok(html.includes(text),text);
});


test('Native fragment screens preserve the complete root route contract',()=>{
 const html=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8'),css=readFileSync(new URL('../docs/portal/brand-home.css',import.meta.url),'utf8');
 const main=html.slice(html.indexOf('<main id="main"'),html.indexOf('</main>'));
 assert.deepEqual([...main.matchAll(/<section id="([^"]+)"/g)].map(m=>m[1]),['constellation','research','ecosystem','feed','library','practice','projects','community','achievements','mascot']);
 const ecosystem=main.slice(main.indexOf('<section id="ecosystem"'),main.indexOf('<section id="feed"'));
 assert.ok(ecosystem.includes('<section class="hero"')&&ecosystem.includes('class="index-strip"')&&ecosystem.endsWith('</section>\n '),'historic map and counters belong to ecosystem screen');
 const ids=new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]));
 for(const m of html.matchAll(/href="#([^"]+)"/g))assert.ok(ids.has(m[1]),'Missing fragment '+m[1]);
 assert.ok(css.includes('@supports selector(:has(*))')&&css.includes(':has(> section.section:target, > section.section :target)')&&!css.includes('section.section:is(:target,:has(:target))')&&css.includes('section.section:not(#constellation){display:none}'));
 assert.ok(html.includes('href="ruble/"')&&html.includes('href="oasis/"')&&html.includes('href="universe/"'));
});

 test('Guest lecture has explicit speaker and no presenter notes',()=>{const item=researchPublications.find(x=>x.id==='axentor');assert.equal(item.speaker,'Олеся Шатова');assert.equal(item.slideCount,23);const page=readFileSync(new URL('../docs/axentor/index.html',import.meta.url),'utf8');assert.equal((page.match(/<section class="slide\b/g)||[]).length,23);assert.ok(page.includes('<b>Олеся Шатова</b>'));assert.ok(!page.includes('<aside class="notes">'));assert.throws(()=>validateResearchPublications([{...item,speaker:''}]));assert.throws(()=>validateResearchPages([item],()=>page.replace('content="axentor"','content="wrong"')));});

 test('MAXIMUS event logic is independent of lecture data',async()=>{const logic=await import('../docs/portal/event-schedule.mjs');const facade=await import('../docs/portal/content.mjs');assert.equal(facade.resolveEventSchedule,logic.resolveEventSchedule);assert.equal(facade.selectUpcomingEvent,logic.selectUpcomingEvent);const bot=readFileSync(new URL('../bot/command-core.mjs',import.meta.url),'utf8');assert.ok(bot.includes("from '../docs/portal/event-schedule.mjs'"));assert.ok(!bot.includes('content.mjs')&&!bot.includes('publications.mjs'));const source=readFileSync(new URL('../docs/portal/event-schedule.mjs',import.meta.url),'utf8');assert.ok(!/\bimport\s/.test(source));const registry=await import('../docs/portal/publications.mjs');assert.deepEqual(facade.researchPublications,registry.researchPublications);assert.equal(registry.researchPublications.find(x=>x.id==='axentor').speaker,'Олеся Шатова');const version=facade.VERSION;assert.ok(readFileSync(new URL('../docs/portal/content.mjs',import.meta.url),'utf8').includes("from './publications.mjs?v="+version+"';"));});

 test('Feed date tiles represent publication not event date',()=>{const html=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');const feed=html.split('<!-- club-feed:start -->')[1].split('<!-- club-feed:end -->')[0];const cards=[...feed.matchAll(/data-published="(\d{4}-\d{2}-\d{2})"[^>]*><time class="research-glyph feed-date" datetime="([^"]+)" aria-label="Дата публикации: ([^"]+)"><span class="feed-date-main"><span class="feed-day">(\d+)<\/span> <span class="feed-month">([^<]+)<\/span><\/span><span class="feed-year">(\d+)<\/span><\/time>/g)];assert.equal(cards.length,clubFeedEntries(researchPublications,JSON.parse(readFileSync(new URL('../docs/portal/events.json',import.meta.url),'utf8'))).length);for(const [,published,date,label,day,month,year] of cards){const [y,m,d]=published.split('-');assert.equal(date,published);assert.equal(label,d+'.'+m+'.'+y);assert.equal(day,d);assert.equal(year,y);assert.equal(month,["янв","фев","мар","апр","май","июн","июл","авг","сен","окт","ноя","дек"][Number(m)-1]);}assert.ok(!feed.includes('class="research-glyph" aria-hidden'));});

test('Financial goal: exact whole-year zero-contribution boundary',()=>{
 for(const a of [13,15,16,17,25])for(const p of [100,10000,100000000]){
  const target=p*(100+a)/100;
  assert.equal(financialGoal(target/100,p/100,a,12).monthly,0);
  assert.equal(financialGoal((target-1)/100,p/100,a,12).monthly,0);
  assert.equal(financialGoal((target+1)/100,p/100,a,12).monthly,.01);
 }
 assert.equal(financialGoal(1.5625*100,100,25,24).monthly,0);
 assert.equal(financialGoal(156.26,100,25,24).monthly,.01);
 assert.equal(financialGoal(1.13,1,13,12).balance,1.13);
});

test('Platform journey connects real public modules without JavaScript',()=>{
 const home=readFileSync(new URL('../docs/index.html',import.meta.url),'utf8');
 const oasis=readFileSync(new URL('../docs/oasis/index.html',import.meta.url),'utf8');
 for(const [html,id,href] of [[home,'journey-research','#practice'],[home,'journey-practice','oasis/'],[oasis,'journey-oasis','../#community']]){
  const block=html.split('id="'+id+'"')[1]?.split('</nav>')[0];assert.ok(block?.includes('href="'+href+'"'));
 }
 assert.ok(home.includes('id="community"'));assert.ok(home.includes('id="practice"'));
});
