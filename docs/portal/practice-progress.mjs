// Store only completed exercise IDs; storage is optional and untrusted.
export const progressKey='21percent.matrix.progress.v1';
export function createPracticeProgress(ids,storage){
 const allowed=new Set(ids);
 let completed=new Set();
 try{
  const raw=JSON.parse(storage?.getItem(progressKey)??'[]');
  if(Array.isArray(raw))completed=new Set(raw.filter(id=>typeof id==='string'&&allowed.has(id)));
 }catch{}
 const save=()=>{try{storage?.setItem(progressKey,JSON.stringify(ids.filter(id=>completed.has(id))));}catch{}};
 return {
  snapshot:()=>({count:completed.size,total:ids.length,next:ids.find(id=>!completed.has(id))??null}),
  complete(id){if(!allowed.has(id)||completed.has(id))return false;completed.add(id);save();return true;},
  reset(){completed.clear();try{storage?.removeItem(progressKey);}catch{}}
 };
}
