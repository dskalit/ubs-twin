// Person: whose twin this is. The picker (at the start and "Switch person"), your own data, the past on the road,
// and the "Your twin" sheet with the questionnaire. Daria's classes first; the little that is new is in person.css.
import './person.css';
import {S,P,hooks,openSheet,closeSheet,toast,busy,update,restart,activeGoals,ym,V,N,optLabel,lab,pc,kf,fmt} from '../app.js';

const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const up=()=>S.PID.startsWith('U-');
const ASOF='2026-12-31';   // "today" of the path (Dec 2026); a file that ends earlier is not cut

/* ================= the twin's API: errors come as {error:{code,message}} ================= */
const BASE=import.meta.env.VITE_API_BASE||'http://localhost:8000';
async function call(path,o){let r;try{r=await fetch(BASE+path,o)}catch(e){throw new Error('Your twin can’t be reached. Is the API running?')}
 let d=null;try{d=await r.json()}catch(e){}
 if(!r.ok)throw new Error((d&&d.error&&d.error.message)||(d&&d.detail&&JSON.stringify(d.detail))||'The twin answered with an error ('+r.status+').');
 return d}
const post=(path,b)=>call(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});

/* ================= the questionnaire and the lists behind it, loaded once ================= */
let Q=null,QI={},CAT={},DS=null,loading=null;
const KINDS=['cantons','cities','occupations','fields_of_study'];
function loadRef(){return loading||(loading=(async()=>{try{
 const[q,...o]=await Promise.all([call('/questionnaire'),...KINDS.map(k=>call('/catalog/options/'+k))]);
 Q=q;QI={};q.sections.forEach(s=>s.questions.forEach(x=>QI[x.id]=x));KINDS.forEach((k,i)=>CAT[k]=o[i])}catch(e){console.warn('person:',e);loading=null}})())}
const optsOf=q=>q.options||(q.options_source&&CAT[q.options_source.split(':')[1]])||[];
const labelOf=(id,v)=>{const q=QI[id],o=q&&optsOf(q).find(o=>String(o.value)===String(v));return o?o.label:String(v).replace(/_/g,' ')};
const stat=v=>labelOf('about.employment_status',v);
const canton=v=>((CAT.cantons||[]).find(c=>c.value===v)||{label:v}).label;

/* ================= the person's answers: what the profile says, and what you changed ================= */
let cur=null,prefill=null,changed={};    // latest profile; the answers of the data alone; every answer changed so far
hooks.answers=()=>({...changed});
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
// the questionnaire answers a profile stands for (guide 03, "Pre-filling from a profile")
function answersOf(p){const c=p.context||{},e=c.education||{},m=c.employment||{},h=c.household||{},s=p.state||{},f=p.preferences||{},a={};
 const set=(k,v)=>{if(v!=null&&v!=='')a[k]=v};
 set('about.age',c.age);set('about.canton',c.canton);set('about.city',c.city_id);set('about.housing_rooms',c.housing_rooms);
 set('about.household_adults',h.adults);set('about.household_children',h.children);
 set('about.employment_status',m.status);set('about.workload_pct',m.workload_pct);set('about.occupation_id',m.occupation_id);
 if(e.highest_completed&&e.highest_completed!=='unknown')set('about.education_completed',e.highest_completed);
 set('about.education_in_progress',e.in_progress||'none');set('about.education_field',e.field_id);
 set('money.cash_today_chf',s.cash_chf==null?null:Math.round(s.cash_chf));set('money.investments_chf',s.investments_chf==null?null:Math.round(s.investments_chf));
 set('money.debts',(s.debts||[]).map(d=>({type:d.type,principal_chf:d.principal_chf,annual_interest_rate:Math.round(d.annual_interest_rate*10000)/100,monthly_payment_chf:d.monthly_payment_chf})));
 set('money.income_ends_month',f.income_ends_month);set('habits.lifestyle_when_income_rises',f.lifestyle_choice);
 ['spending_flexibility_pct','emergency_buffer_chf','monthly_saving_chf','risk_tolerance'].forEach(k=>set('habits.'+k,f[k]));
 set('habits.planned_changes',f.planned_changes||[]);
 return a}
const ans=id=>id in changed?changed[id]:(cur?answersOf(cur)[id]:undefined);

/* ================= the past on the road, from the profile ================= */
function pastOf(p){const c=p.context||{},e=c.education||{},m=c.employment||{},out=[],w=['employed','part_time','self_employed'].includes(m.status);
 if(e.highest_completed&&!['unknown','none'].includes(e.highest_completed))out.push({name:labelOf('about.education_completed',e.highest_completed),y:2024.3,ic:'study',det:'Done'});
 if(e.in_progress&&e.in_progress!=='none'){const fd=e.field_id&&optLabel('fields_of_study',e.field_id);
  out.push({name:labelOf('about.education_in_progress',e.in_progress),y:2024.8,ic:'study',det:'In progress'+(fd?' · '+fd:'')})}
 else if(m.status==='student')out.push({name:'Studying',y:2024.8,ic:'study',det:'Now'});
 if(m.status&&m.status!=='student'){const wl=w&&m.workload_pct>0&&m.workload_pct<100?' · '+Math.round(m.workload_pct)+'%':'';
  out.push({name:m.occupation_id?optLabel('occupations',m.occupation_id):stat(m.status),y:2025.4,ic:m.status==='retired'?'pause':'job',det:'Now'+wl})}
 return out}
// the same numbers Daria's applyProfile derives; used again when answers rebuild the profile
function refresh(p){cur=p;const c=p.context||{},s=p.state||{},cats=p.categories||[],mean=x=>(x.stream&&x.stream.mean_chf)||0;
 P.age=c.age||P.age;P.city=c.city_id?optLabel('cities',c.city_id):canton(c.canton);
 const debt=(s.debts||[]).reduce((t,d)=>t+(d.balance_chf||d.amount_chf||d.principal_chf||0),0);
 P.inv0=s.investments_chf||0;P.liq0=(s.cash_chf||0)+P.inv0;P.nw0=P.liq0-debt;
 P.income=cats.filter(x=>x.class==='income'&&x.model==='stream').reduce((t,x)=>t+mean(x),0);
 P.rent=mean(cats.find(x=>x.category==='rent')||{});
 P.spend=cats.filter(x=>x.direction==='out'&&x.model==='stream').reduce((t,x)=>t+mean(x),0);
 P.past=pastOf(p)}
hooks.profile.push(p=>{if(!prefill&&!Object.keys(changed).length)prefill=answersOf(p);refresh(p);
 if(up()){const nm=localStorage.getItem('pe-name-'+p.profile_id);P.name=nm||'You';
  activeGoals().forEach((g,i)=>g.gid=(p.goals[i]||{}).goal_id)}});   // an upload carries the goals it was sent with, in that order
/* ================= the picker: at the start, and as "Switch person" in a sheet ================= */
const SUG=[['P00911','The person in the demo'],['P00001','Master vs. job now vs. PhD'],['P00114','Move to Zurich, invest monthly'],['P00195','Move into own flat, career break'],['P00012','Reduce workload, buy a home']];
const CHIP={student:'Studying',employed:'Full-time',part_time:'Part-time',self_employed:'Self-employed',unemployed:'Looking for work',retired:'Retired'};
const head=x=>`<h2>${x.sheet?'Switch <em>person</em>':'Whose twin is this?'}</h2>`,em=(x,w)=>x.sheet?`<em>${w}</em>`:w;
async function picker(root,x){
 if(x.own)return own(root,x);
 root.innerHTML=head(x)+`<p class="lead wait">Loading the people…</p>`;
 try{DS=DS||await call('/profiles/dataset')}
 catch(e){root.innerHTML=head(x)+`<div class="plain">${esc(e.message)}</div><div class="grow"></div><div class="btns">${x.back?'<button class="btn" id="peBk">Back</button>':''}<button class="btn pri" id="peRe">Try again</button></div>`;
  $('peRe').onclick=()=>picker(root,x);if($('peBk'))$('peBk').onclick=x.back;return}
 let st='',txt='';
 const row=(p,h)=>`<button class="opt" data-id="${p.profile_id}"><b>${esc(p.display_name)}</b><span>${p.age} · ${esc(p.city)}</span><small>${esc(stat(p.employment_status))}${h?' · '+esc(h):''}</small></button>`;
 root.innerHTML=`${head(x)}<p class="lead">Pick someone from the challenge data, or bring your own.</p>
  <div class="f">Find someone<input id="peQ" type="search" placeholder="Name or city" autocomplete="off"></div>
  <div class="chips pe-wrap" id="peSt">${[['','All'],...Object.keys(CHIP).filter(k=>DS.some(p=>p.employment_status===k)).map(k=>[k,CHIP[k]])].map(([k,l])=>`<button data-s="${k}" class="${k?'':'on'}">${l}</button>`).join('')}</div>
  <div id="peRes"></div><p class="note">Ages are from the start of the data. The twin uses today’s age.</p>
  <div class="grow"></div><div class="btns">${x.back?'<button class="btn" id="peBk">Back</button>':''}<button class="btn" id="peOwn">Use my own data</button></div>`;
 const res=$('peRes'),lock=(on,b)=>{root.querySelectorAll('.opt,.chips button,#peOwn,#peBk').forEach(e=>e.disabled=on);if(b){const s=b.querySelector('span');s.textContent=on?'Opening…':s.dataset.t}};
 const paint=()=>{const t=txt.trim().toLowerCase(),hit=DS.filter(p=>(!st||p.employment_status===st)&&(!t||(p.display_name+' '+p.city).toLowerCase().includes(t)));
  res.innerHTML=t||st?`<h4>${hit.length} ${hit.length===1?'person':'people'}</h4>${hit.slice(0,8).map(p=>row(p)).join('')}${hit.length>8?'<p class="note">Showing 8. Type a name or city to narrow it down.</p>':''}`
   :`<h4>Suggested</h4>${SUG.map(([id,h])=>{const p=DS.find(q=>q.profile_id===id);return p?row(p,h):''}).join('')}`;
  res.querySelectorAll('[data-id]').forEach(b=>{b.querySelector('span').dataset.t=b.querySelector('span').textContent;
   b.onclick=async()=>{lock(true,b);try{await x.pick(b.dataset.id)}finally{lock(false,b)}}})};
 $('peQ').oninput=e=>{txt=e.target.value;paint()};
 root.querySelectorAll('[data-s]').forEach(b=>b.onclick=()=>{st=b.dataset.s;root.querySelectorAll('[data-s]').forEach(c=>c.classList.toggle('on',c===b));paint()});
 $('peOwn').onclick=()=>own(root,x);if($('peBk'))$('peBk').onclick=x.back;
 paint()}

// your own data: a file of transactions (or none) and the four answers the twin needs
const goalAnswers=()=>activeGoals().map(g=>({name:g.name,type:g.type||'other',target_chf:Math.max(1,Math.round(g.target)),target_month:ym(g.due),priority:g.bank?'high':'medium'}));
const F={file:true,age:'',canton:'',emp:'',cash:'',name:''};
function own(root,x){
 const cs=CAT.cantons||[],es=(QI['about.employment_status']||{options:[]}).options;
 root.innerHTML=`<h2>Your own ${em(x,'data')}</h2><p class="lead">The twin needs four answers. A file of your transactions is optional.</p>
  <div class="f">Your transactions<div class="chips"><button data-m="1" class="${F.file?'on':''}">I have a file<small>CSV or JSON</small></button><button data-m="0" class="${F.file?'':'on'}">I have no file<small>start from my answers</small></button></div></div>
  ${F.file?`<div class="f">File<input id="peF" type="file" accept=".csv,.json,text/csv,application/json"></div>
  <p class="note">One row per transaction: date (YYYY-MM-DD), amount_chf (negative = money out) and category, for example salary_or_support, housing_rent or groceries. 12 to 24 months work best.</p>`
  :`<p class="note">Without a file the twin doesn’t know your spending yet. It uses typical values of people like you, and says so.</p>`}
  <div class="two"><div class="f">Age<input id="peA" type="number" min="15" max="110" value="${esc(F.age)}"></div>
  <div class="f">Canton<select id="peC"><option value="">Choose…</option>${cs.map(c=>`<option value="${c.value}" ${F.canton===c.value?'selected':''}>${esc(c.label)}</option>`).join('')}</select></div></div>
  <div class="f">What do you mainly do today?<select id="peE"><option value="">Choose…</option>${es.map(o=>`<option value="${o.value}" ${F.emp===o.value?'selected':''}>${esc(o.label)}</option>`).join('')}</select></div>
  <div class="two"><div class="f">Cash today, CHF<input id="peM" type="number" step="100" value="${esc(F.cash)}"></div>
  <div class="f">Your name<input id="peN" value="${esc(F.name)}" maxlength="30"></div></div>
  <div id="peEr" role="alert"></div>
  <div class="grow"></div><div class="btns"><button class="btn" id="peBk">Back</button><button class="btn pri" id="peGo">Build my twin</button></div>`;
 const keep=()=>{F.age=$('peA').value;F.canton=$('peC').value;F.emp=$('peE').value;F.cash=$('peM').value;F.name=$('peN').value};
 const err=s=>$('peEr').innerHTML=s?`<div class="plain pe-err">${esc(s)}</div>`:'';
 root.querySelectorAll('[data-m]').forEach(b=>b.onclick=()=>{keep();F.file=b.dataset.m==='1';own(root,x)});
 $('peBk').onclick=()=>{keep();picker(root,{...x,own:false})};
 $('peGo').onclick=async()=>{keep();err('');const fl=F.file&&$('peF').files[0];
  const miss=[!F.age&&'age',!F.canton&&'canton',!F.emp&&'what you do today',F.cash===''&&'cash today',!F.name.trim()&&'your name'].filter(Boolean);
  if(F.file&&!fl)return err('Choose a file, or switch to “I have no file”.');
  if(miss.length)return err('Please fill in: '+miss.join(', ')+'.');
  const fd=new FormData();fd.append('transactions',fl||new Blob(['date,amount_chf,category\n'],{type:'text/csv'}),fl?fl.name:'empty.csv');
  fd.append('answers',JSON.stringify({schema_version:'1.0.0',answers:{'about.age':+F.age,'about.canton':F.canton,'about.employment_status':F.emp,'money.cash_today_chf':+F.cash,'goals.list':goalAnswers()}}));
  fd.append('as_of_date',ASOF);
  $('peGo').disabled=true;$('peGo').textContent='Building…';
  try{const p=await call('/profiles/upload',{method:'POST',body:fd});if(F.name.trim())localStorage.setItem('pe-name-'+p.profile_id,F.name.trim());ready(root,x,p,!!fl)}
  catch(e){err(e.message);$('peGo').disabled=false;$('peGo').textContent='Build my twin'}}}
// what the upload gave: check the profile before the twin opens (guide 03)
function ready(root,x,p,file){const h=p.history||{},n=h.months_used||0,ws=(p.warnings||[]).filter(w=>w.code!=='ASSUMPTION'),d=(p.warnings||[]).length-ws.length,seen=new Set();
 root.innerHTML=`<h2>Your twin is ${em(x,'ready')}</h2>
  <div class="plain">${n?`Built from <b>${h.transactions_used} transactions</b> over <b>${n} months</b>. Confidence ${pc(p.confidence.overall)}.`
   :file?'The twin could not use this file: it has no complete month. It uses typical values of people like you instead.':'The twin doesn’t know your spending yet. It uses typical values of people like you.'}</div>
  ${ws.filter(w=>!seen.has(w.message)&&seen.add(w.message)).map((w,i)=>`<p class="para wn2" ${i>2?'data-more hidden':''}>${esc(w.message)}</p>`).join('')}
  ${seen.size>3?`<button class="opt" id="peNotes"><b>${seen.size-3} more notes</b><span>show</span></button>`:''}
  ${d?`<p class="note">${d} answer${d>1?'s':''} you didn’t give ${d>1?'were':'was'} set to a default. See “About these numbers”.</p>`:''}
  <p class="note">Goals are the ones on your path now. For an uploaded twin they can’t be changed later.</p>
  <div class="grow"></div><div class="btns"><button class="btn" id="peBk">Back</button><button class="btn pri" id="peOpen">Open my twin</button></div>`;
 $('peBk').onclick=()=>own(root,x);
 if($('peNotes'))$('peNotes').onclick=()=>{root.querySelectorAll('[data-more]').forEach(e=>e.hidden=false);$('peNotes').remove()};
 $('peOpen').onclick=async()=>{$('peOpen').disabled=true;try{await x.pick(p.profile_id)}finally{$('peOpen').disabled=false}}}

/* ================= start: ?pid=… skips the picker ================= */
hooks.beforeStart=async()=>{await loadRef();const q=new URLSearchParams(location.search).get('pid');if(q){S.PID=q;return}
 const s=$('survey');s.style.display='flex';
 await new Promise(done=>picker(s,{pick:id=>{S.PID=id;done()}}))};

/* ================= "Your twin": who, how well the twin knows you, the questionnaire ================= */
const CORE=['about.age','about.canton','about.city','about.housing_rooms','about.household_adults','about.household_children','about.employment_status','about.workload_pct','about.occupation_id','about.education_completed','about.education_in_progress','money.cash_today_chf','habits.risk_tolerance'];
const NAMES={'about.age':'Age','about.canton':'Canton','about.city':'City','about.housing_rooms':'Home','about.household_adults':'Adults at home','about.household_children':'Children at home','about.employment_status':'Status','about.workload_pct':'Workload','about.occupation_id':'Occupation','about.education_completed':'Education','about.education_in_progress':'Studying','about.education_field':'Field of study','money.cash_today_chf':'Cash today','money.investments_chf':'Investments','money.debts':'Debts','money.income_ends_month':'Income ends','habits.risk_tolerance':'Investing','habits.lifestyle_when_income_rises':'Spending when income rises','habits.spending_flexibility_pct':'Spending you could cut','habits.emergency_buffer_chf':'Cash buffer','habits.planned_changes':'Planned changes','habits.monthly_saving_chf':'Saving each month'};
let moreOpen=false,catOpen=false;
const kindOf=q=>q.type==='single_choice'||(q.options_source&&q.type!=='list');
function whoHTML(){const c=cur.context||{},e=c.education||{},m=c.employment||{},h=c.household||{},w=['employed','part_time','self_employed'].includes(m.status),
 done=e.highest_completed&&!['unknown','none'].includes(e.highest_completed)?labelOf('about.education_completed',e.highest_completed):'',prog=e.in_progress&&e.in_progress!=='none'?labelOf('about.education_in_progress',e.in_progress):'';
 const rows=[['Lives in',c.city_id?optLabel('cities',c.city_id)+', '+c.canton:canton(c.canton)],
  ['Household',`${h.adults} adult${h.adults>1?'s':''}, ${h.children?h.children+' child'+(h.children>1?'ren':''):'no children'}`],['Home',labelOf('about.housing_rooms',c.housing_rooms)],
  ['Status',stat(m.status)+(m.occupation_id?', '+optLabel('occupations',m.occupation_id):'')],...(w?[['Workload',Math.round(m.workload_pct)+'%']]:[]),
  ['Education',(done||'Not known')+(prog?'; studying: '+prog:'')]];
 return `<table class="sb">${rows.map(r=>`<tr><td><b>${r[0]}</b></td><td>${esc(r[1])}</td></tr>`).join('')}</table>`}
function knowHTML(){const cf=cur.confidence,h=cur.history||{},pg=cur.peer_group,n=h.months_used||0,lb=Object.fromEntries((cur.categories||[]).map(c=>[c.category,c.label]));
 const peer=!pg?'':pg.fallback_level==='cell'?`${pg.size} people with the same status (${stat(pg.employment_status).toLowerCase()}) and age (${pg.age_band})`
  :pg.fallback_level==='status'?`${pg.size} people with the same status (${stat(pg.employment_status).toLowerCase()}), of any age`:`${pg.size} people from the whole data set`;
 return `<h4>How well your twin knows you</h4>${n?'':'<p class="plain">The twin doesn’t know your spending yet. It uses typical values of people like you.</p>'}
  <p class="para"><b>${pc(cf.overall)}</b> confidence${n?`, from <b>${h.transactions_used}</b> transactions over <b>${n}</b> months`:''}.${cf.projected_overall_after_6_more_months!=null?` After 6 more months of data: <b>${pc(cf.projected_overall_after_6_more_months)}</b>.`:''}</p>
  <button class="opt" id="peCat"><b>By category</b><span>${catOpen?'hide':'show'}</span></button>
  <div id="peCatB" ${catOpen?'':'hidden'}><table class="sb">${Object.entries(cf.by_category).sort((a,b)=>b[1]-a[1]).map(([k,v])=>`<tr><td><b>${esc(lb[k]||k.replace(/_/g,' '))}</b></td><td>${pc(v)}</td></tr>`).join('')}</table></div>
  ${peer?`<p class="para">Compared with <b>${peer}</b>.</p>`:''}
  <p class="note">Confidence shows how much of the picture comes from your own data. It is not the chance that a result is right.</p>`}

// the questionnaire, rendered from the twin's JSON, pre-filled from the profile
function field(q){const v=ans(q.id),dis=up()?'disabled':'',unit=q.type==='currency'?'CHF':q.unit,lbl=`${esc(q.label)}${unit&&q.type!=='single_choice'?` <em>${esc(unit)}</em>`:''}`;
 if(q.type==='list')return listField(q,v,lbl,dis);
 if(kindOf(q)){let o=optsOf(q);if(q.depends_on)o=o.filter(x=>x.extra&&x.extra[q.depends_on.filter_key]===ans(q.depends_on.question));
  const has=o.some(x=>String(x.value)===String(v));
  return `<div class="f">${lbl}<select data-q="${q.id}" ${dis}>${has?'':'<option value="">Not set</option>'}${o.map(x=>`<option value="${esc(x.value)}" ${String(x.value)===String(v)?'selected':''}>${esc(x.label)}</option>`).join('')}</select></div>`}
 return `<div class="f">${lbl}<input type="${q.type==='month'?'month':'number'}" data-q="${q.id}" ${q.min!=null?`min="${q.min}"`:''} ${q.max!=null?`max="${q.max}"`:''} step="${q.type==='currency'?100:1}" value="${v==null?'':esc(v)}" ${dis}></div>`}
function sub(q,f,it,i,dis){const v=it[f.id],o=f.options||(f.options_source&&CAT[f.options_source.split(':')[1]])||[],lbl=`${esc(f.label)}${f.type==='currency'?' <em>CHF</em>':f.unit?` <em>${esc(f.unit)}</em>`:''}`,at=`data-l="${q.id}" data-i="${i}" data-f="${f.id}" ${dis}`;
 return o.length?`<div class="f">${lbl}<select ${at}>${o.map(x=>`<option value="${esc(x.value)}" ${String(x.value)===String(v)?'selected':''}>${esc(x.label)}</option>`).join('')}</select></div>`
  :`<div class="f">${lbl}<input type="${f.type==='month'?'month':f.type==='text'?'text':'number'}" ${at} ${f.min!=null?`min="${f.min}"`:''} ${f.max!=null?`max="${f.max}"`:''} value="${v==null?'':esc(v)}"></div>`}
function listField(q,v,lbl,dis){const items=Array.isArray(v)?v:[];
 return `<div class="f">${lbl}${items.map((it,i)=>`<div class="gbox pe-item"><div class="two">${q.item_fields.map(f=>sub(q,f,it,i,dis)).join('')}</div>${dis?'':`<button class="btn" data-rm="${q.id}" data-i="${i}">Remove</button>`}</div>`).join('')}
 ${dis?'':`<button class="btn pe-add" data-add="${q.id}">Add</button>`}</div>`}
const visible=q=>!q.show_if||(!q.show_if.question.startsWith('_system')&&(q.show_if.in||[]).includes(ans(q.show_if.question)));
function qHTML(){if(!Q)return '<p class="note">The questionnaire couldn’t be loaded.</p>';
 const sec=pick=>Q.sections.map(s=>{const qs=s.questions.filter(q=>pick(q)&&visible(q));return qs.length?`<h4>${esc(s.title)}</h4>${qs.map(field).join('')}`:''}).join('');
 return `${sec(q=>CORE.includes(q.id))}<p class="note">Your goals are the badges at the top of the path: tap one to change it.</p>
  <button class="opt" id="peMore"><b>More details</b><span>${moreOpen?'hide':'optional'}</span></button>
  <div id="peMoreB" ${moreOpen?'':'hidden'}>${sec(q=>!CORE.includes(q.id)&&q.id!=='goals.list')}</div>`}

// show an answer in words for the toast
function show(q,v){if(v==null||v==='')return 'not set';if(q.type==='list')return v.length?v.length+(v.length>1?' items':' item'):'none';
 if(kindOf(q))return labelOf(q.id,v);if(q.type==='currency')return fmt(v);if(q.type==='month'){const[y,m]=String(v).split('-');return lab((y-2027)*12+m-1)}return v+(q.unit?' '+q.unit:'')}
const snap=()=>({e:V.base?V.base.nw.q50[N-1]:null,g:Object.fromEntries(activeGoals().map(g=>[g.id,V.g&&V.g[g.id]&&V.g[g.id].p]))});
function delta(b){const a=snap(),ch=activeGoals().map(g=>{const x=b.g[g.id],y=a.g[g.id];return x!=null&&y!=null&&Math.round((y-x)*100)?`${g.name} ${pc(x)} → ${pc(y)}`:null}).filter(Boolean);
 if(b.e!=null&&a.e!=null&&Math.abs(a.e-b.e)>=100)ch.unshift(`Net worth ${lab(N-1)}: ${kf(b.e)} → ${kf(a.e)}`);return ch.length?' '+ch.join(' · ')+'.':' Your other numbers stay the same.'}

// one answer changed: rebuild the profile with all changed answers, then the twin runs again and every number refreshes
let chain=Promise.resolve();
const change=(id,v)=>chain=chain.then(()=>apply(id,v)).catch(e=>console.warn('person:',e));
async function apply(id,v){const q=QI[id],old=ans(id),next={...changed};
 if(v===undefined||same(v,prefill&&prefill[id]))delete next[id];else next[id]=v;
 if(id==='about.canton'){const cs=(CAT.cities||[]).filter(c=>c.extra&&c.extra.canton===v);   // a city belongs to one canton
  if(cs.length&&!cs.some(c=>c.value===ans('about.city')))next['about.city']=cs[0].value;else if(!cs.length)delete next['about.city']}
 if(same(next,changed)){repaint(false);return}
 const b=snap();busy(true,'Rebuilding your twin…');
 try{const p=await post('/profiles/dataset/'+S.PID,{schema_version:'1.0.0',answers:{...next,'goals.list':goalAnswers()}});
  changed=next;refresh(p);busy(false);await update();
  toast(`<b>${NAMES[id]||q.label}</b>: ${show(q,old)} → ${show(q,ans(id))}.${delta(b)}`)}
 catch(e){busy(false);toast(esc(e.message));return repaint(true)}
 repaint(q.type==='list'||['about.employment_status','about.canton'].includes(id))}
function repaint(all){if(!$('peWho'))return;$('peWho').innerHTML=whoHTML();$('peKnow').innerHTML=knowHTML();bindKnow();
 if(all){$('peQ').innerHTML=qHTML()}}
function bindKnow(){$('peCat').onclick=()=>{catOpen=!catOpen;$('peCatB').hidden=!catOpen;$('peCat').querySelector('span').textContent=catOpen?'hide':'show'}}
function bindQ(){const box=$('peQ');
 box.onchange=e=>{const t=e.target,id=t.dataset.q,l=t.dataset.l;
  if(id){const q=QI[id];let v;
   if(kindOf(q)){const o=optsOf(q).find(o=>String(o.value)===t.value);v=o?o.value:undefined}
   else if(q.type==='month')v=t.value||undefined;else{v=t.value===''?undefined:parseFloat(t.value);if(isNaN(v))v=undefined}
   change(id,v)}
  else if(l){const q=QI[l],f=q.item_fields.find(f=>f.id===t.dataset.f),list=(ans(l)||[]).map(x=>({...x})),i=+t.dataset.i;
   const o=f.options||(f.options_source&&CAT[f.options_source.split(':')[1]])||[],x=o.find(o=>String(o.value)===t.value);
   list[i][f.id]=o.length?(x?x.value:list[i][f.id]):f.type==='text'?t.value:parseFloat(t.value);
   if(list[i][f.id]===''||Number.isNaN(list[i][f.id]))return repaint(true);change(l,list)}};
 box.onclick=e=>{const t=e.target.closest('button');if(!t)return;
  if(t.id==='peMore'){moreOpen=!moreOpen;$('peMoreB').hidden=!moreOpen;t.querySelector('span').textContent=moreOpen?'hide':'optional'}
  if(t.dataset.add){const q=QI[t.dataset.add],it={};q.item_fields.forEach(f=>{const o=f.options||(f.options_source&&CAT[f.options_source.split(':')[1]])||[];
    it[f.id]=o.length?(f.default||(o.find(x=>x.group!=='income')||o[0]).value):f.type==='month'?'2027-01':f.type==='text'?'':0});change(q.id,[...(ans(q.id)||[]),it])}
  if(t.dataset.rm){const l=(ans(t.dataset.rm)||[]).filter((_,i)=>i!==+t.dataset.i);change(t.dataset.rm,l)}}}

async function openTwin(){await loadRef();if(!cur)return toast('Your twin can’t be reached yet, so there is nothing to show.');
 if(CAT.pcFor!==S.PID){CAT.pcFor=S.PID;try{CAT.profile_categories=await call('/catalog/options/profile_categories?profile_id='+S.PID)}catch(e){CAT.profile_categories=[]}}
 const u=up();
 openSheet(`<h2>Your <em>twin</em></h2><p class="lead">${esc(P.name)}, ${P.age}. ${u?'From your upload':'From the challenge data set'} · ${S.PID}</p>
  <div id="peWho">${whoHTML()}</div><div id="peKnow">${knowHTML()}</div>
  <h4>Your answers</h4>
  ${u?`<p class="plain">This twin comes from your upload, so its answers can’t be changed here. To change them, upload again.</p>`
   :`<p class="para">Change an answer and the twin is rebuilt. Every number on your path refreshes.</p>`}
  <div id="peQ">${qHTML()}</div>
  <div class="btns" style="margin-top:14px">${u?'<button class="btn" id="peUp">Upload again</button>':''}<button class="btn" id="peSw">Switch person</button></div>`,()=>{
  bindKnow();bindQ();
  $('peSw').onclick=()=>switcher();
  if($('peUp'))$('peUp').onclick=()=>switcher(true)})}
// "Switch person": the picker inside a sheet, then the twin starts again for the new person
function switcher(own){openSheet('<div id="pePk"></div>',()=>picker($('pePk'),{sheet:true,own,back:openTwin,pick:async id=>{
 changed={};prefill=null;cur=null;moreOpen=false;catOpen=false;closeSheet();
 await restart(id);toast(`This is <b>${P.name}</b>’s twin now.`)}}))}

// the name and age block of the top bar opens the sheet
{const who=document.querySelector('.top>div:first-child');who.setAttribute('role','button');who.tabIndex=0;who.setAttribute('aria-label','Your twin: who it is, what it knows, your answers');
 who.onclick=openTwin;who.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openTwin()}}}
