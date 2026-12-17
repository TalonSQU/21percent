import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {validateProjects,renderProjects,syncProjects,verifyPublicProjects} from './build_author_projects.mjs';

const read=path=>readFileSync(new URL('../'+path,import.meta.url),'utf8');
const rows=JSON.parse(read('docs/portal/author-projects.json'));
const html=read('docs/index.html');
const mock=r=>({full_name:'TalonSQU/'+r.repo,html_url:'https://github.com/TalonSQU/'+r.repo,visibility:'public',private:false,archived:false,fork:false,disabled:false});

test('static author portfolio is generated inside projects and does not change club cards',()=>{
 assert.equal(syncProjects(html,rows),html);
 const block=renderProjects(rows);
 assert.equal((block.match(/<li>/g)||[]).length,rows.length);
 assert.ok(!block.includes('class="project"')&&!block.includes('<script'));
 assert.ok(html.includes('href="#author-projects"'));
 assert.ok(read('docs/portal/app.mjs').includes("$('project-grid').replaceChildren("));
 assert.ok(!read('docs/portal/app.mjs').includes('author-projects.json'));
});
test('invalid, duplicate, excluded and noncanonical repository identifiers are refused',()=>{
 for(const bad of [{...rows[0],repo:'https://github.com/TalonSQU/YAPLIX'},{...rows[0],repo:'21percent'},{...rows[0],repo:'TalonSQU'},{...rows[0],repo:'../other'},{...rows[0],url:'https://evil.invalid'},{...rows[0],description:''}]){
  assert.throws(()=>validateProjects([bad]));
 }
 assert.throws(()=>validateProjects([rows[0],{...rows[0],repo:rows[0].repo.toLowerCase()}]));
 assert.throws(()=>validateProjects([]));
});
test('text is escaped and marker drift fails closed',()=>{
 const fragment=renderProjects([{...rows[0],title:'<script>&"'}]);
 assert.ok(fragment.includes('&lt;script&gt;&amp;&quot;'));
 assert.ok(!fragment.includes('<script>'));
 assert.throws(()=>syncProjects(html.replace('<!-- author-projects:end -->',''),rows));
 assert.throws(()=>syncProjects(html+'<!-- author-projects:start -->',rows));
});
test('public metadata must match exact canonical nonarchived repository',async()=>{
 const requested=[];
 await verifyPublicProjects(rows,async url=>{requested.push(url);return mock(rows.find(r=>url.endsWith('/'+r.repo)));});
 assert.deepEqual(requested,rows.map(r=>'https://api.github.com/repos/TalonSQU/'+r.repo));
 for(const patch of [{private:true},{archived:true},{fork:true},{disabled:true},{visibility:'private'},{full_name:'Other/YAPLIX'},{html_url:'https://evil.invalid'}]){
  await assert.rejects(verifyPublicProjects([rows[0]],async()=>({...mock(rows[0]),...patch})));
 }
});
