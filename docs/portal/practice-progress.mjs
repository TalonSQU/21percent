// Store only completed exercise IDs; storage is optional and untrusted.
export const progressKey='21percent.matrix.progress.v1';
export function createPracticeProgress(ids,storage){
 const allowed=new Set(ids);
 let completed=new Set(),persistent=Boolean(storage);
 const refresh=()=>{
  if(!persistent||!storage)return;
  try{
   const raw=storage.getItem(progressKey);
   let parsed;
   try{parsed=JSON.parse(raw??'[]');}catch{parsed=[];}
   completed=new Set(Array.isArray(parsed)?parsed.filter(id=>typeof id==='string'&&allowed.has(id)):[]);
  }catch{persistent=false;}
 };
 refresh();
 const save=()=>{if(!persistent)return;try{storage?.setItem(progressKey,JSON.stringify(ids.filter(id=>completed.has(id))));}catch{persistent=false;}};
 return {
  refresh,
  snapshot:()=>({count:completed.size,total:ids.length,next:ids.find(id=>!completed.has(id))??null,persistent}),
  complete(id){if(!allowed.has(id))return false;refresh();if(completed.has(id))return false;completed.add(id);save();return true;},
  reset(){completed.clear();if(!persistent)return;try{storage?.removeItem(progressKey);}catch{persistent=false;}}
 };
}
