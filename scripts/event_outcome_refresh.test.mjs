import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync,spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,dirname} from 'node:path';
import {refreshOutcomePublication,refreshScope} from './event_outcome_refresh.mjs';
import {prepareOutcomeDraft,outcomeLabels,outcomeConsent} from './event_outcome.mjs';
import {syncResearchSections} from './build_research_catalog.mjs';
import {researchPublications} from '../docs/portal/content.mjs';
const repository='TalonSQU/21percent',owner={id:1234,login:'TalonSQU'};
const e={id:'fixture-2027-01-17',status:'planned',approved:'2027-01-01',published:'2027-01-02',
 date:'2027-01-17',dateLabel:'17 января',time:'12:30–14:30',timezone:'Europe/Moscow',
 venue:'Учебная площадка',title:'Тестовая встреча',intro:'Учебный текст',invitation:'Анонс',topics:['Тема']};
const values=[e.id,'Проведена','2027-01-17','Учебный итог','ruble','- [x] '+outcomeConsent];
const body=outcomeLabels.map((s,i)=>'### '+s+'\n\n'+values[i]).join('\n\n');
const issue={number:999997,state:'open',repository_url:'https://api.github.com/repos/'+repository,author_association:'OWNER',
 user:{...owner},title:'[ИТОГ] Синтетическая проверка',updated_at:'2027-01-17T12:00:00Z',body};
const protectedFiles=['docs/portal/publications.mjs','docs/portal/event-schedule.mjs','scripts/event_outcome.mjs',
 'scripts/build_research_catalog.mjs','research/approved.json','.github/workflows/event-draft.yml','.github/ISSUE_TEMPLATE/event-outcome.yml'];
function fixture(t){
 const root=mkdtempSync(join(tmpdir(),'outcome-refresh-'));
 t.after(()=>rmSync(root,{recursive:true,force:true}));
 const git=(...args)=>execFileSync('git',['-C',root,...args],{timeout:30000,maxBuffer:4000000});
 const write=(path,data)=>{const file=join(root,path);mkdirSync(dirname(file),{recursive:true});writeFileSync(file,data);};
 const commit=title=>{git('add','-A');git('commit','-qm',title);return git('rev-parse','HEAD').toString().trim();};
 const project=v=>{
  write('VERSION',v+'\n');
  write('docs/portal/content.mjs',"export const VERSION = '"+v+"';\nimport {researchPublications} from './publications.mjs?v="+v+"';\n// unchanged logic\n");
 };
 git('init','-q');git('config','user.name','Offline fixture');git('config','user.email','fixture@example.invalid');git('config','core.autocrlf','false');
 for(const path of protectedFiles)write(path,'fixture input '+path+'\n');
 write('docs/portal/events.json',JSON.stringify([e],null,2)+'\n');
 const index=syncResearchSections(readFileSync(new URL('../docs/index.html',import.meta.url),'utf8'),researchPublications,[e]);
 write('docs/index.html',index);project('0.2.10');const old=commit('historical');
 const draft=prepareOutcomeDraft({action:'opened',repository:{full_name:repository,owner},sender:owner,issue},{repository,owner,baseSha:old},[e],researchPublications);
 project('0.2.22');write('docs/index.html',index+'\n<!-- new base -->\n');const current=commit('current');
 return {root,git,write,commit,old,current,draft,config:{repository,owner,baseSha:current}};
}
test('Exact descendant with only version projections refreshes unchanged outcome',t=>{
 const f=fixture(t),result=refreshOutcomePublication(f.draft,issue,f.config,f.git);
 assert.equal(result.draft.source.baseSha,f.current);
 assert.equal(f.draft.source.baseSha,f.old);
 assert.equal(result.refreshEvidence.previousBaseSha,f.old);
 assert.equal(result.refreshEvidence.unchangedInputs,8);
 assert.equal(JSON.parse(result.registryText)[0].status,'held');
 assert.ok(result.index.includes('<!-- new base -->'));
 for(const key of ['ownerProvenanceIndependentlyVerified','artifactProvenanceIndependentlyVerified','publicationAuthorized','deploymentAuthorized'])assert.equal(result.refreshEvidence[key],false);
});
test('Reject stale issue, tampered original artifact and wrong owner',t=>{
 const f=fixture(t),run=(d,i,c=f.config)=>refreshOutcomePublication(d,i,c,f.git);
 assert.throws(()=>run(f.draft,{...issue,updated_at:'2027-01-17T12:01:00Z'}));
 assert.throws(()=>run(f.draft,{...issue,body:issue.body+'\n'}));
 assert.throws(()=>run(f.draft,{...issue,state:'closed'}));
 assert.throws(()=>run({...f.draft,update:{...f.draft.update,statusNote:'Подмена'}},issue));
 assert.throws(()=>run(f.draft,issue,{...f.config,owner:{...owner,id:1235}}));
});
test('Reject changed exact inputs including source semantics and registry',t=>{
 const f=fixture(t);
 for(const path of [...protectedFiles,'docs/portal/events.json','docs/portal/content.mjs']){
  f.git('checkout','-q','--detach',f.current);
  f.write(path,'unreviewed change');
  const target=f.commit('changed input');
  assert.throws(()=>refreshScope(f.old,target,f.git),{message:'OUTCOME_REFRESH_SCOPE_REFUSED'});
 }
});
test('Reject non-descendant, symbolic ref and same revision',t=>{
 const f=fixture(t);
 assert.throws(()=>refreshScope(f.current,f.old,f.git));
 assert.throws(()=>refreshScope(f.old,'HEAD',f.git));
 assert.throws(()=>refreshScope(f.old,f.old,f.git));
});

test('Stdin adapter runs the real generator without writing the fixture repository',t=>{
 const f=fixture(t),script=fileURLToPath(new URL('./event_outcome_prepare.mjs',import.meta.url));
 const before=f.git('status','--porcelain').toString();
 const run=spawnSync(process.execPath,[script],{cwd:f.root,input:JSON.stringify({draft:f.draft,issue,config:f.config}),encoding:'utf8',timeout:30000,maxBuffer:5000000});
 assert.equal(run.status,0,run.stderr);
 const result=JSON.parse(run.stdout);
 assert.equal(JSON.parse(result.registryText)[0].status,'held');
 assert.equal(result.refreshEvidence.currentBaseSha,f.current);
 assert.equal(result.evidence.deploymentAuthorized,false);
 assert.equal(f.git('status','--porcelain').toString(),before);
 const bad=spawnSync(process.execPath,[script],{cwd:f.root,input:'{}',encoding:'utf8',timeout:30000});
 assert.notEqual(bad.status,0);
 assert.equal(bad.stdout,'');
});
