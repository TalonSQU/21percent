// Portable MAXIMUS command logic. No platform I/O.
import {resolveEventSchedule,selectUpcomingEvent} from '../docs/portal/event-schedule.mjs';
// The same selector and UTC conversion used by the portal. The registry is
// the checked-in release snapshot; updating a running bot is a separate step.
export function nearestEvent(events,now){
 const candidates=events.map(e=>({...e,...(resolveEventSchedule(e)||{start:null,end:null})}));
 const next=selectUpcomingEvent(candidates,now);
 return next?{event:events.find(e=>e.id===next.id),mode:next.mode}:null;
}
export function createMaximusHandler({registry,voice,eggs,events}){
const component=registry.components.find(c=>c.id===voice.component);
const username=component.bot.slice(1);
const publicCommands=Object.freeze(voice.commands.map(c=>Object.freeze({...c})));
const portal=registry.portalUrl;
const welcome=eggs.entries.find(e=>e.id==='welcome'&&e.component==='maximus');
const secret=eggs.entries.find(e=>e.id==='answer-42'&&e.component==='42');
function commandOf(message){
 if(message?.chat?.type!=='private'||!Number.isSafeInteger(message.chat.id)||message.chat.id<=0||message.from?.is_bot||typeof message.text!=='string'||message.text.length>4096)return null;
 if(!Array.isArray(message.entities))return null;
 const entity=message.entities.find(e=>e?.type==='bot_command'&&e.offset===0);
 if(!entity||!Number.isSafeInteger(entity.length)||entity.length<2||entity.length>80||entity.length>message.text.length)return null;
 const token=message.text.slice(0,entity.length),rest=message.text.slice(entity.length);
 if(rest&&!/^\s/.test(rest))return null;
 const m=token.match(/^\/([a-z0-9_]+)(?:@([A-Za-z0-9_]+))?$/);
 if(!m||(m[2]&&m[2].toLowerCase()!==username.toLowerCase()))return null;
 if(m[1]!=='start'&&rest.trim())return null;
 return m[1];
}
function eventMessage(selected){
 const {event:e,mode}=selected;
 const label=mode==='scheduled-now'?'По расписанию сейчас':mode==='date-only'?'Ближайшая по дате (часовой пояс не указан)':'Ближайшая встреча';
 return [label,e.title,e.dateLabel+' · '+e.time+(e.timezone?' ('+e.timezone+')':'')+' · '+e.venue,e.invitation,portal+'#'+e.id].join('\n\n');
}
function replyTo(update,now=new Date(),eventRegistry=events){
 const m=update?.message,command=commandOf(m);
 if(!command)return null;
 let text;
 if(command==='start')text=voice.states.find(s=>s.id===welcome.voiceState).text;
 else if(command==='help')text=voice.help+'\n\nКак пользоваться:\n/start — приветствие и ближайшая встреча.\n/help — эта справка.\n«Лекции и практикум» — главная карта клуба.\n«Лента клуба» — свежие анонсы и материалы.';
 else if(command==='42'&&secret?.status==='implemented-offline'&&secret.publicMenu===false){
  text=secret.response+'\n\nСкрытое достижение: «'+secret.achievement.title+'». Символическое, без денежной ценности; постоянный учёт пока не реализован.';
 }else return null;
 if(command==='start'||command==='help'){
  const selected=nearestEvent(eventRegistry,now.getTime());
  if(selected){
   const full='\n\n'+eventMessage(selected);
   const compact='\n\nБлижайшее запланированное мероприятие: '+portal+'#'+selected.event.id;
   if(command==='start'&&text.length+full.length<=4096)text+=full;
   else if(text.length+compact.length<=4096)text+=compact;
  }
 }
 const reply={chat_id:m.chat.id,text,link_preview_options:{is_disabled:true}};
 if(command!=='42')reply.reply_markup={inline_keyboard:[[{text:'Лекции и практикум',web_app:{url:portal}}],[{text:'Лента клуба',web_app:{url:portal+'?view=feed'}}]]};
 return reply;
}
 return {username,publicCommands,portal,replyTo};
}
