// Static, reviewable author portfolio; no browser-side network requests.
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

function projectUrl(repo){return 'https://github.com/TalonSQU/'+repo;}

function escapeHTML(value){return value.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

function validateProjects(rows){
 if(!Array.isArray(rows)||!rows.length||rows.length>12)throw Error('AUTHOR_PROJECTS_REQUIRED');
 const seen=new Set();
 for(const row of rows){
  if(!row||Object.keys(row).sort().join(',')!=='description,repo,title'||typeof row.repo!=='string'||!/^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(row.repo))throw Error('AUTHOR_PROJECT_FIELDS');
  const key=row.repo.toLowerCase();
  if(['21percent','talonsqu'].includes(key)||seen.has(key))throw Error('AUTHOR_PROJECT_SCOPE');
  seen.add(key);
  for(const [field,max] of [['title',80],['description',240]])if(typeof row[field]!=='string'||!row[field].trim()||row[field].trim()!==row[field]||row[field].length>max||/[\x00-\x1f\x7f]/.test(row[field]))throw Error('AUTHOR_PROJECT_TEXT');
 }
 return rows;
}

function renderProjects(rows){
 return '\n  <aside class="community-note author-projects" id="author-projects" aria-labelledby="author-projects-title"><h3 id="author-projects-title">Авторские разработки</h3><p>Личные проекты автора, отдельно от инициатив клуба.</p><ul>'+validateProjects(rows).map(r=>'<li><a class="text-link" href="'+projectUrl(r.repo)+'">'+escapeHTML(r.title)+'</a> — '+escapeHTML(r.description)+'</li>').join('')+'</ul><a class="text-link" href="https://github.com/TalonSQU">Все проекты автора ↗</a></aside>\n  ';
}

function syncProjects(html,rows){
 const start='<!-- author-projects:start -->',end='<!-- author-projects:end -->',section='<section id="projects"';
 const p=html.indexOf(section),q=html.indexOf('</section>',p),a=html.indexOf(start),b=html.indexOf(end);
 if(p<0||q<0||html.split(section).length!==2||html.split(start).length!==2||html.split(end).length!==2||a<=p||b<=a||b>=q||html.indexOf('id="project-grid"',p)<0||html.indexOf('id="project-grid"',p)>=a)throw Error('AUTHOR_PROJECT_MARKERS');
 return html.slice(0,a+start.length)+renderProjects(rows)+html.slice(b);
}

async function verifyPublicProjects(rows,request){
 for(const r of validateProjects(rows)){
  const meta=await request('https://api.github.com/repos/TalonSQU/'+r.repo);
  if(!meta||meta.full_name!=='TalonSQU/'+r.repo||meta.html_url!==projectUrl(r.repo)||meta.visibility!=='public'||meta.private!==false||meta.archived!==false||meta.fork!==false||meta.disabled!==false)throw Error('AUTHOR_PROJECT_NOT_PUBLIC_ACTIVE: '+r.repo);
 }
}

export {validateProjects,renderProjects,syncProjects,verifyPublicProjects};

if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const args=process.argv.slice(2);
 if(args.some(a=>!['--check','--verify-public'].includes(a))||new Set(args).size!==args.length)throw Error('AUTHOR_PROJECT_ARGUMENTS');
 const rows=JSON.parse(readFileSync(new URL('../docs/portal/author-projects.json',import.meta.url),'utf8'));
 const path=new URL('../docs/index.html',import.meta.url),html=readFileSync(path,'utf8'),output=syncProjects(html,rows);
 if(args.includes('--verify-public')){
  const headers={Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'};
  if(process.env.GH_TOKEN)headers.Authorization='Bearer '+process.env.GH_TOKEN;
  await verifyPublicProjects(rows,async url=>{
   const response=await fetch(url,{headers,redirect:'error',signal:AbortSignal.timeout(10000)});
   if(!response.ok)throw Error('AUTHOR_PROJECT_API_HTTP_'+response.status);
   return response.json();
  });
 }
 if(args.includes('--check')||args.includes('--verify-public')){
  if(html!==output)throw Error('AUTHOR_PROJECT_REBUILD_REQUIRED');
  console.log('PASS: author portfolio'+(args.includes('--verify-public')?', public repository metadata':''));
 }else writeFileSync(path,output,'utf8');
}
