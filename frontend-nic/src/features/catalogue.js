// Catalogue: every choice type of the twin as friendly presets (see presets.js).
// This file adds what the presets need around them: icons, the lists that come from the twin, the words in the
// choice boxes, plain-language versions of the twin's warnings, and a tidier "this doesn't work out" message.
import { IC, OPTS, S, api, hooks, optLabel, fmt, lab, mOf, runMany, SAY } from '../app.js';
import { JOBCITY, AFTERCITY, WHL, uniCity, reduced } from '../presets.js';
import './catalogue.css';

/* ---------- icons, same 40x40 line style as Daria's ---------- */
IC.gift=`<rect x="7" y="17" width="26" height="16" fill="#fff"/><rect x="5" y="12" width="30" height="5" fill="#e6e6e6"/><path d="M20 12v21" stroke="#E60000" stroke-width="2"/><path d="M20 12c-2-6-9-6-8-2 1 3 6 2 8 2zM20 12c2-6 9-6 8-2-1 3-6 2-8 2z" fill="#fff"/>`;
IC.clock=`<circle cx="20" cy="20" r="13" fill="#fff"/><path d="M20 20V7a13 13 0 0 1 12.4 9z" fill="#E60000" stroke="#E60000"/><path d="M20 12v8l-5 4"/>`;
IC.tag=`<path d="M6 8h15l13 13-13 13L6 21z" fill="#fff"/><circle cx="12.5" cy="14.5" r="2.4" fill="#e6e6e6"/><path d="M16 22h8" stroke="#E60000" stroke-width="2"/>`;

/* ---------- lists from the twin ---------- */
// the cities for a job's location, and the spending categories of this person's profile
const WHL_ALL=[...WHL];
hooks.profile.push(async()=>{
 JOBCITY.splice(1,JOBCITY.length,...(OPTS.cities||[]));
 AFTERCITY.splice(1,AFTERCITY.length,...(OPTS.cities||[]));
 // "Reduce my job" only for a twin that has a job
 WHL.splice(0,WHL.length,...WHL_ALL.filter(o=>o.value!=='reduce'||reduced({redp:100})));
 try{const l=await api('/catalog/options/profile_categories?profile_id='+encodeURIComponent(S.PID));
  OPTS.profile_categories=l.filter(o=>['habit_cost','context_cost'].includes(o.group))}
 catch(e){console.warn('twin: spending categories',e)}});

/* ---------- words in the choice boxes and sheets ---------- */
const ROOMS={'room_in_shared_flat':'room in a shared flat','1':'1 room','2':'2 rooms','3':'3 rooms','4':'4 rooms','5_plus':'5+ rooms'};
const STYLE={low:'Safe',medium:'Balanced',high:'Growth'};
// income while studying and the job after (bachelor, master): "side job CHF 800 · then a graduate job in Geneva"
const WHILE={none:'no income while studying',reduce:f=>'job at '+f.redp+'% while studying (about '+fmt(reduced(f))+' a month)',keep:'full income while studying',side:f=>'side job '+fmt(f.sidea)};
const studyWords=f=>{const w=WHILE[f.whl||'keep'],c=f.acity||uniCity(f);
 return[typeof w==='function'?w(f):w,f.aft==='grad'?'then a graduate job'+(c?' in '+optLabel('cities',c):''):'no job planned after']};
hooks.summ.push(c=>{const f=c.f;
 switch(c.tpl){
  case'msc':return[f.sem&&f.sem+' semesters',f.origin==='foreign'&&'foreign fees',...studyWords(f)];
  case'epfl':return[f.sem&&f.sem+' semesters',...studyWords(f)];
  case'phd':return[f.semd&&f.semd+' semesters'];
  case'move':return[f.home&&ROOMS[f.home]];
  case'buy':return[fmt(f.price),f.rooms&&(f.rooms==='5_plus'?'5+':f.rooms)+' rooms',f.ptype==='house'&&'house',optLabel('cities',f.bcity)];
  case'job':return[f.jcity&&'in '+optLabel('cities',f.jcity),f.jcity&&f.reloc==='yes'&&'moving there'];
  case'brk':return[f.brk+' months'];
  case'etf':return[STYLE[f.style]];
  case'gift':return['+'+fmt(f.inc)+' once'];
  case'less':return[optLabel('profile_categories',f.pcat),'−'+f.cut+'%'];
  default:return[]}});

/* ---------- the twin's warnings, in plain words (the twin's own text stays under "About these numbers") ---------- */
Object.assign(SAY,{
 NO_JOB_AFTER_STUDIES:'No job is planned after your studies end, so only your current income continues.',
 REFERENCE_MISSING:'The twin has no reference figure for part of this choice (for example a fee), so it leaves that part out.',
 NO_ACTIVE_JOB:'You have no job in that month, so this changes nothing.',
 HOME_PRICE_FAR_FROM_REFERENCE:'The price is far from typical home prices in that city. Check it.',
 DOWN_PAYMENT_CASH_SHORT:'In part of the simulated futures you don’t have the down payment in cash that month. The missing amount is financed by the overdraft and the funding gap.'});

// a purchase that doesn't work out: app.js plain() leads with the twin's reasons (one per line)
