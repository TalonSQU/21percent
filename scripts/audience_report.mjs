// Read owner-supplied daily aggregates. No collection or network access.
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

export const METRICS = ['siteVisits','siteViews','repositoryViews','portfolioClicks',
  'botCommands','botResponses','botUncertain','botFailures'];
const DAY = 86400000;
function dateValue(value) {
  if(typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) throw Error('INVALID_DATE');
  const ms = Date.parse(value + 'T00:00:00Z');
  if(!Number.isFinite(ms) || new Date(ms).toISOString().slice(0,10) !== value) throw Error('INVALID_DATE');
  return ms;
}
function exactKeys(object, allowed) {
  return object !== null && typeof object === 'object' && !Array.isArray(object) &&
    Object.keys(object).every(k => allowed.includes(k));
}
// A closed UTC day is necessary, but does not guarantee source completeness.
export function assertClosedDay(end, now = new Date()) {
  const endMs = dateValue(end);
  if(!(now instanceof Date) || !Number.isFinite(now.getTime())) throw Error('INVALID_CLOCK');
  if(endMs >= Math.floor(now.getTime()/DAY)*DAY) throw Error('REPORT_DAY_NOT_CLOSED');
}
export function buildReport(rows, end) {
  const endMs = dateValue(end), days = new Map();
  if(!Array.isArray(rows) || rows.length > 10000) throw Error('INVALID_ROWS');
  for(const row of rows) {
    if(!exactKeys(row,['date','metrics']) || !exactKeys(row.metrics,METRICS)) throw Error('INVALID_FIELDS');
    const day = dateValue(row.date);
    if(day > endMs || days.has(day)) throw Error('DUPLICATE_OR_FUTURE_DATE');
    for(const n of Object.values(row.metrics))
      if(n !== null && (!Number.isSafeInteger(n) || n < 0)) throw Error('INVALID_COUNT');
    days.set(day,row.metrics);
  }
  return {schema:1, through:end, timezone:'UTC', periods:[1,7,30].map(length=>{
    const metrics = Object.fromEntries(METRICS.map(key=>{
      let sum=0, coveredDays=0;
      for(let i=0;i<length;i++){
        const n=days.get(endMs-i*DAY)?.[key];
        if(n === undefined || n === null) continue;
        sum+=n; coveredDays++;
        if(!Number.isSafeInteger(sum)) throw Error('COUNT_OVERFLOW');
      }
      return [key,{value:coveredDays===length?sum:null,coveredDays}];
    }));
    return {days:length,from:new Date(endMs-(length-1)*DAY).toISOString().slice(0,10),metrics};
  })};
}
if(process.argv[1] && resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  try {
    const [file,end,...extra]=process.argv.slice(2);
    if(!file || !end || extra.length) throw Error('USAGE: node scripts/audience_report.mjs <private-aggregates.json> <YYYY-MM-DD>');
    assertClosedDay(end);
    console.log(JSON.stringify(buildReport(JSON.parse(readFileSync(file,'utf8')),end),null,2));
  } catch(error) {
    console.error(error instanceof SyntaxError ? 'INVALID_JSON' : error.message);
    process.exitCode=1;
  }
}
