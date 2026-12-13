// Event schedule: resolve an explicitly zoned local interval to UTC instants.
// Reject clock gaps and repeated clock times rather than choosing an offset.
export function resolveEventSchedule(event){
 if(!event.timezone)return null;
 const match=event.time.match(/^([01]\d|2[0-3]):([0-5]\d)–([01]\d|2[0-3]):([0-5]\d)$/);
 if(!match||event.time.slice(0,5)>=event.time.slice(6))throw Error('Некорректный интервал встречи');
 const day=Date.parse(event.date+'T00:00:00Z');
 if(!Number.isFinite(day)||new Date(day).toISOString().slice(0,10)!==event.date)throw Error('Некорректная дата встречи');
 const fmt=new Intl.DateTimeFormat('en-CA',{timeZone:event.timezone,calendar:'gregory',numberingSystem:'latn',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
 const wall=ms=>{
  const parts=Object.fromEntries(fmt.formatToParts(new Date(ms)).map(p=>[p.type,p.value]));
  return parts.year.padStart(4,'0')+'-'+parts.month+'-'+parts.day+'T'+parts.hour+':'+parts.minute+':00Z';
 };
 // Sample offsets on both sides of the requested day, including DST changes.
 const offsets=new Set();
 for(let h=-36;h<=60;h+=6){const sample=day+h*3600000;offsets.add(Date.parse(wall(sample))-sample);}
 const instant=time=>{
  const target=event.date+'T'+time+':00Z',utc=Date.parse(target);
  const hits=[...offsets].map(offset=>utc-offset).filter(ms=>wall(ms)===target);
  if(hits.length!==1)throw Error('Местное время неоднозначно или не существует');
  return hits[0];
 };
 const start=instant(event.time.slice(0,5)),end=instant(event.time.slice(6));
 if(start>=end)throw Error('Некорректный интервал встречи');
 return {start,end};
}
// The publication list remains unchanged. A past planned event is never
// automatically labelled as held. Legacy events without a zone are date-only.
export function selectUpcomingEvent(events,now=Date.now()){
 if(!Number.isFinite(now))throw Error('Некорректное текущее время');
 const today=new Date(now).toISOString().slice(0,10);
 const candidates=[];
 for(const e of events){
  if(e.status!=='planned'||e.published>today)continue;
  const day=Date.parse(e.date+'T00:00:00Z');
  if(!Number.isFinite(day)||new Date(day).toISOString().slice(0,10)!==e.date)continue;
  if(e.start!==null&&e.start!==undefined){
   if(!Number.isFinite(e.start)||!Number.isFinite(e.end)||e.start>=e.end||e.end<=now)continue;
   candidates.push({id:e.id,date:e.date,mode:e.start<=now?'scheduled-now':'upcoming',sort:e.start});
  }else if(e.end===null||e.end===undefined){
   if(e.date>=today)candidates.push({id:e.id,date:e.date,mode:'date-only',sort:day});
  }
 }
 return candidates.sort((a,b)=>(a.mode==='scheduled-now'?0:1)-(b.mode==='scheduled-now'?0:1)||a.sort-b.sort||a.id.localeCompare(b.id,'en'))[0]??null;
}
