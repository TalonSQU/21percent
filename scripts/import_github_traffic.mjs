// Read-only, opt-in import using the owner's existing GitHub CLI session.
import {execFileSync} from 'node:child_process';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {assertClosedDay} from './audience_report.mjs';

export function parseTraffic(data) {
  if(!data || !Array.isArray(data.views) || data.views.length>14) throw Error('INVALID_TRAFFIC');
  const seen=new Set();
  return data.views.map(row=>{
    if(!row || typeof row.timestamp!=='string' || !/^\d{4}-\d{2}-\d{2}T00:00:00Z$/.test(row.timestamp) ||
      !Number.isSafeInteger(row.count) || row.count<0) throw Error('INVALID_TRAFFIC');
    const ms=Date.parse(row.timestamp), date=row.timestamp.slice(0,10);
    if(!Number.isFinite(ms) || new Date(ms).toISOString().slice(0,10)!==date || seen.has(date)) throw Error('INVALID_TRAFFIC');
    seen.add(date);
    return {date,metrics:{repositoryViews:row.count}};
  }).sort((a,b)=>a.date.localeCompare(b.date));
}
export function readTraffic(run=execFileSync, end, now=new Date()) {
  if(end!==undefined) assertClosedDay(end,now);
  let response;
  try {
    response=run('gh',['api','--method','GET','repos/TalonSQU/21percent/traffic/views?per=day'],
      {encoding:'utf8',timeout:30000,maxBuffer:1048576,stdio:['ignore','pipe','pipe']});
  } catch {
    throw Error('GITHUB_TRAFFIC_UNAVAILABLE: check existing gh login and repository Administration read access');
  }
  let data;
  try { data=JSON.parse(response); } catch { throw Error('INVALID_TRAFFIC'); }
  return parseTraffic(data).filter(row=>end===undefined || row.date<=end);
}
if(process.argv[1] && resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  try {
    if(process.argv.length>3) throw Error('USAGE: node scripts/import_github_traffic.mjs [YYYY-MM-DD]');
    console.log(JSON.stringify(readTraffic(execFileSync,process.argv[2]),null,2));
  } catch(error) {
    console.error(error.message);
    process.exitCode=1;
  }
}
