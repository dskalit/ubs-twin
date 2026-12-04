// "Where the money goes": the Money view (plan 11 R5). The twin's expected path as a monthly budget for one year,
// grouped, one column per scenario, every line with its main source in one muted line (R4); tap a line for the
// formula, the inputs and all sources. Also: one line of cost sources in the choice card, and the assumptions in
// "About these numbers" (see README).
import { S, hooks, api, runDetailed, baseEvs, N, lab, mOf, ym, fmt, WAIT, openSheet, closeSheet, openView, openChoice, openAbout, getSource, srcLink, wireSrc } from '../app.js';
import './explain.css';

const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const num=n=>fmt(n).replace('CHF ','');
const mon=s=>/^\d{4}-\d{2}$/.test(s||'')?lab(mOf(s)):esc(s);
const here=el=>$('sheet').contains(el);

// the twin's own words for classes, origins and quality
const CLS=[['income','Income'],['context_cost','Living costs'],['habit_cost','Your habits'],['shock','Unexpected costs'],
 ['decision_cost','Your choices'],['balance_flow','Interest and funding gap']];
const WHAT={income:'Money that comes in.',
 context_cost:'A cost that follows from where and how you live.',
 habit_cost:'A cost from your own spending habits, learned from your transactions.',
 shock:'Unexpected costs that come up now and then, shown as a monthly average.',
 decision_cost:'A cost that comes from a choice on your path.',
 balance_flow:'Money that moves because of your balances: interest, or spending the account could not cover.'};
const WHAT_ID={unfunded:'Spending that could not be financed, even with the overdraft (think family support or a study loan). The twin counts it as debt.',
 overdraft_interest:'Interest you pay while your account is below zero.',
 interest:'Interest on your balances.'};
const ORIGIN={profile:'learned from your transactions',user:'your answer or choice',reference:'official statistics',rule:'law or rule',config:'model assumption'};
const QUAL={official:'official',official_derived:'official, derived',estimate:'estimate',placeholder:'placeholder',config:'model setting'};
const RED=['unfunded','overdraft_interest'];   // the lines that need attention
const clsName=c=>(CLS.find(x=>x[0]===c)||[0,String(c).replace(/_/g,' ')])[1];

// an amount or input the way the twin gives it
function show(v,u){if(typeof v!=='number')return esc(v);u=u||'';
 const n=x=>Number(Math.abs(x)>=100?Math.round(x):Math.round(x*100)/100).toLocaleString('de-CH');
 if(u.startsWith('fraction')){const p=v*100;return (Math.abs(p)>=10?Math.round(p):Math.round(p*100)/100).toLocaleString('de-CH')+'%'+(u.includes('/')?' a '+u.split('/')[1]:'')}
 if(u.startsWith('CHF')){const per=u.split('/')[1];return (v<0?'CHF −':'CHF ')+n(v)+(per?`<span class="dl">a ${esc(per)}</span>`:'')}
 if(u===''||u==='ratio')return Number(v.toPrecision(3)).toLocaleString('de-CH');
 return Number(v.toPrecision(4)).toLocaleString('de-CH')+' '+esc(u)}

// the locator of a number in its source: first part, the rest on tap
const noteHTML=t=>{if(!t)return'';const long=t.length>140,short=long?t.slice(0,140).replace(/\s+\S*$/,'')+'…':t;
 return `<span class="ex-sn">Where to find it: <span class="ex-t">${esc(short)}</span>${long?` <button class="ex-lnk ex-more" data-full="${esc(t)}">more</button>`:''}</span>`};
const wireMore=root=>root.querySelectorAll('.ex-more').forEach(b=>b.onclick=()=>{
 const t=b.parentNode.querySelector('.ex-t');if(b.dataset.on){t.textContent=b.dataset.short;b.textContent='more';b.dataset.on=''}
 else{b.dataset.short=t.textContent;t.textContent=b.dataset.full;b.textContent='less';b.dataset.on='1'}});

const srcMap=res=>Object.fromEntries((res.sources||[]).map(s=>[s.source_id,s]));
const srcLine=(id,srcs,note)=>` · ${srcLink(id,'source',note)}`;

// the latest detailed answer, for "About these numbers"
let latest=null;
const track=r=>(latest={pid:S.PID,res:r.res},r);
let health=null;
const getHealth=()=>health||(health=api('/health').catch(()=>null).then(h=>{if(!h)health=null;return h}));

/* ---------- sources: fetched once, shortened to "FSO rents 2022–24" ---------- */
const getSrc=getSource;   // shared cache in app.js

const UNI={zurich:'UZH',geneva:'UNIGE',lausanne:'UNIL',bern:'Uni Bern',basel:'Uni Basel',fribourg:'Uni Fribourg',lucerne:'Uni Luzern','st.gallen':'HSG'};
function provShort(p){p=String(p||'');
 const u=p.match(/^University of (?:the )?([^(,]+)/i);if(u){const k=u[1].trim().toLowerCase();return UNI[k]||'Uni '+u[1].trim()}
 const abbr=[...p.matchAll(/\(([^)]+)\)/g)].map(m=>m[1].split('/')[0].trim()).filter(a=>a&&!/\s/.test(a)&&a.length<=8).pop();
 if(abbr)return abbr;
 const first=p.split(/[ ,;(]/)[0];if(/^[A-Z]{2,6}$/.test(first))return first;
 return p.replace(/\(.*?\)/g,'').replace(/^Swiss /,'').trim().split(/\s+/).slice(0,2).join(' ')}
const TOPIC=[[/graduat/i,'graduate salaries'],[/doctoral|snsf/i,'doctoral salaries'],[/student/i,'student survey'],[/höchstzinssatz|konsumkredit/i,'interest cap'],[/merkblatt|beitr/i,'contributions'],[/umzug|nebenkosten|moving/i,'moving costs'],[/tuition|\bfees?\b|gebühr|taxes univ|contributions|registration|\bkosten\b|\bcoût\b/i,'fees'],
 [/consumer price|\bLIK\b/i,'price index'],[/wage index/i,'wage index'],[/mortgage/i,'mortgage rates'],[/premium|prämie/i,'premiums'],
 [/\brents?\b|mietpreise/i,'rents'],[/salar|wage|earning|lohn|gehalt/i,'wages'],[/shares|equities/i,'returns'],
 [/savings deposit|interest rate|exchange rate|\brates?\b/i,'rates'],[/unemploy|arbeitslos/i,'unemployment'],
 [/household budget/i,'household budget'],[/verkaufspreise|quadratmeter|ppe|prix par m2|price per m2/i,'property prices'],
 [/abo\b|monatsabo|fare|tarif|titres|transport|oev|abbonamento|u-abo/i,'fares'],[/\btax|steuer/i,'taxes'],[/bundesgesetz|verordnung|gesetz/i,'law']];
function topicOf(t){t=String(t||'');const m=TOPIC.find(x=>x[0].test(t));if(m)return m[1];
 return t.replace(/\(.*?\)/g,'').trim().split(/\s+/).slice(0,2).join(' ').toLowerCase()}
function yearOf(d){const rp=String(d.reference_period||''),i=rp.search(/\d{4}/);
 if(i<0){const r=(String(d.retrieved||'').match(/\d{4}/)||[])[0];return r||''}
 const m=rp.slice(i).match(/^(\d{4})\s*[-–]\s*(\d{4})/);
 if(m){const a=+m[1],b=+m[2];return b-a<=5?`${a}–${String(b).slice(2)}`:`to ${b}`}
 return rp.slice(i,i+4)}
const shortOf=d=>d?[provShort(d.provider),topicOf(d.dataset_title),yearOf(d)].filter(Boolean).join(' '):'';

/* ---------- the main source of a line, from its inputs ---------- */
const GROW=/^(long-run|savings deposit rate)/i;   // growth and rate assumptions come second, the line's own figure first
const OR={profile:'from your transactions',user:'your input',reference:'official figures',rule:'law or rule',config:'model setting'};
function mainOf(inputs){
 const prim=inputs.filter(i=>!GROW.test(i.name)),own=prim.find(i=>i.origin==='profile'&&/^CHF/.test(i.unit||''));
 // a line built on the person's own figures (salary, rent, habits) is "from your transactions"; the risks and growth on top are in its sheet
 if(own)return{id:null,note:null,origin:'profile',quality:own.quality};
 const sp=prim.find(i=>i.source_id);
 const pick=sp||['profile','user','rule','reference','config'].map(o=>prim.find(i=>i.origin===o)).find(Boolean)||prim[0]||inputs[0]||{};
 return{id:sp&&sp.source_id,note:sp&&sp.source_note,origin:pick.origin,quality:pick.quality}}
function originWords(m){return m.origin==='reference'&&m.quality==='estimate'?'published estimate':OR[m.origin]||''}
// the one muted line under a line's name
function sourceLine(m,short){const o=originWords(m),ph=m.quality==='placeholder'?' · <span class="ex-q placeholder">placeholder</span>':'';
 if(m.id&&short[m.id])return srcLink(m.id,short[m.id],m.note)+(o?' · '+esc(o):'')+ph;
 return esc(o)+ph}

/* ---------- the budget of one year ---------- */
// event ids differ between branches (b0e0, b1e0): the same event keeps its place in the list
const keyOf=id=>id.replace(/:b\d+e(\d+)$/,':e$1');
const itemsOf=b=>new Map(((b&&b.expected_path&&b.expected_path.line_items)||[]).map(i=>[keyOf(i.item_id),i]));
const avg=(it,months,y)=>{let s=0,n=0;months.forEach((m,i)=>{if(m.slice(0,4)===String(y)){s+=it.values[i];n++}});return n?s/n:null};
const segsIn=(it,y)=>((it&&it.segments)||[]).filter(s=>s.from_month<=y+'-12'&&s.to_month>=y+'-01');
// money in, money out and the funding gap, from pairs [line item, amount]
const flows=ps=>{let i=0,o=0,g=0;ps.forEach(([it,v])=>{v=v||0;if(it.class==='income')i+=v;else if(it.class==='balance_flow'&&it.direction==='in')g+=v;else if(it.direction==='out')o+=v});return{i,o,g}};

function rowsOf(brs,y){const maps=brs.map(itemsOf),keys=[...new Set(maps.flatMap(m=>[...m.keys()]))];
 return keys.map(k=>{const its=maps.map(m=>m.get(k)),vals=its.map((it,i)=>it?avg(it,brs[i].expected_path.months,y):null);
  return{k,its,it:its.find(Boolean),vals}}).filter(r=>r.vals.some(v=>Math.abs(v||0)>=5))}
const inputsIn=(r,y)=>{const it=r.its.find((x,i)=>x&&r.vals[i]!=null&&segsIn(x,y).length)||r.it;return segsIn(it,y).flatMap(s=>s.inputs||[])};

const open=new Set();   // groups left open while switching the year
function groupHTML(R,labels,short,y){
 const cols=labels.length,head=`<tr><th>CHF a month</th>${labels.map(l=>`<th>${esc(l)}</th>`).join('')}</tr>`;
 const classes=[...CLS.map(c=>c[0]),...new Set(R.map(r=>r.it.class).filter(c=>!CLS.some(x=>x[0]===c)))];
 return classes.map(c=>{const g=R.filter(r=>r.it.class===c);if(!g.length)return'';
  const sums=labels.map((_,i)=>g.reduce((s,r)=>s+(r.vals[i]||0),0)),isOpen=open.has(c);
  const tot=c==='balance_flow'?'':' · '+sums.map((s,i)=>i?num(s):fmt(s)).join(' · ');
  const lines=g.map(r=>{const m=mainOf(inputsIn(r,y));
   return `<tr class="ex-row${RED.includes(r.k.split(':')[0])?' ex-red':''}" tabindex="0" role="button" data-k="${esc(r.k)}"><td><b>${esc(r.it.label)}</b><span class="dl ex-s">${sourceLine(m,short)}</span></td>`+
    r.vals.map(v=>`<td>${v==null?'–':num(v)}</td>`).join('')+'</tr>'}).join('');
  return `<button class="opt ex-grp${isOpen?' on':''}" data-g="${esc(c)}" aria-expanded="${isOpen}"><b>${esc(clsName(c))}</b><span>${isOpen?'Hide':'Show'}</span><small>${g.length} ${g.length===1?'line':'lines'}${tot}</small></button>
  <div class="ex-lines" ${isOpen?'':'hidden'}><table class="sb ex-bud${cols>2?' ex-3':''}">${head}${lines}</table></div>`}).join('')}

function budgetHTML(brs,labels,R,short,y){
 if(!R.length)return'<p class="para">The twin shows no money flows for this year.</p>';
 const fs=labels.map((_,i)=>flows(R.map(r=>[r.it,r.vals[i]]))),gap=fs.some(f=>f.g>=10);
 return `<table class="sb ex-bud${labels.length>2?' ex-3':''}"><tr><th>A typical month in ${y}</th>${labels.map(l=>`<th>${esc(l)}</th>`).join('')}</tr>
 <tr><td><b>Money in</b></td>${fs.map(f=>`<td>${num(f.i)}</td>`).join('')}</tr>
 <tr><td><b>Money out</b></td>${fs.map(f=>`<td>${num(f.o)}</td>`).join('')}</tr>
 ${gap?`<tr><td><b>Funding gap</b></td>${fs.map(f=>`<td>${f.g>=10?num(f.g):'–'}</td>`).join('')}</tr>`:''}</table>
 <p class="note">CHF a month, in a typical case to explain the numbers; not the most likely future.</p>
 ${groupHTML(R,labels,short,y)}`}

/* ---------- the Money view ---------- */
const yearFor=new Map();   // scenario → the year last looked at
async function render(el,scn){
 el.innerHTML=`<p class="para">${WAIT}</p>`;
 let r;try{r=track(await runDetailed(scn.lists))}catch(e){if(el.isConnected)el.innerHTML='<p class="para">The twin couldn’t be reached just now.</p>';return}
 if(!el.isConnected)return;
 const brs=r.branches,ok=brs.every(b=>b&&b.expected_path&&b.expected_path.months&&b.expected_path.months.length);
 if(!ok){el.innerHTML='<p class="para">The twin gave no monthly budget for this one.</p>';return}
 const labels=scn.labels,srcs=srcMap(r.res),yrs=[...new Set(brs[0].expected_path.months.map(m=>m.slice(0,4)))];
 const starts=[...(scn.cs||[]),scn.ca,scn.cb].filter(Boolean).map(c=>c.start),first=starts.length?ym(Math.min(N-1,Math.min(...starts)+12)).slice(0,4):'2027';
 let y=S.viewYear&&yrs.includes(S.viewYear)?S.viewYear:yearFor.get(scn.id);S.viewYear=null;if(!yrs.includes(y))y=yrs.includes(first)?first:yrs[0];
 el.innerHTML=`<h4>Pick a year</h4><div class="chips ex-years">${yrs.map(v=>`<button data-y="${v}" class="${v===y?'on':''}">${v}</button>`).join('')}</div>
 <div id="exBody"><p class="para">${WAIT}</p></div><div id="exAssB"></div>`;
 const body=el.querySelector('#exBody');let seq=0;
 const ctx={brs,labels,srcs,res:r.res,title:scn.name};
 const paint=async v=>{y=v;yearFor.set(scn.id,v);const my=++seq,R=rowsOf(brs,v);
  const ids=[...new Set(R.flatMap(x=>{const m=mainOf(inputsIn(x,v));return[m.id]}).filter(Boolean))];
  const ds=await Promise.all(ids.map(getSrc));if(!el.isConnected||my!==seq)return;
  const short=Object.fromEntries(ids.map((id,i)=>[id,shortOf(ds[i])]));
  body.innerHTML=budgetHTML(brs,labels,R,short,v);
  body.querySelectorAll('.ex-grp').forEach(b=>b.onclick=()=>{const c=b.dataset.g,d=b.nextElementSibling,on=d.hidden;d.hidden=!on;b.classList.toggle('on',on);
   b.setAttribute('aria-expanded',on);b.querySelector('span').textContent=on?'Hide':'Show';on?open.add(c):open.delete(c)});
  body.querySelectorAll('.ex-row').forEach(x=>{const go=()=>lineSheet(ctx,y,x.dataset.k);x.onclick=go;x.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();go()}}});
  wireSrc(body)};
 paint(y);
 el.querySelectorAll('[data-y]').forEach(b=>b.onclick=()=>{el.querySelectorAll('[data-y]').forEach(x=>x.classList.toggle('on',x===b));paint(b.dataset.y)});
 // a year picked on the view's chart (plan 11 R13)
 pickYear=v=>{if(!el.isConnected||!yrs.includes(v))return;el.querySelectorAll('[data-y]').forEach(x=>x.classList.toggle('on',x.dataset.y===v));paint(v);el.querySelector('.ex-years').scrollIntoView({block:'start',behavior:'smooth'})};
 assInto(el.querySelector('#exAssB'),r.res,'Assumptions behind these numbers')}
let pickYear=()=>{};
hooks.views.money={title:'Where the money goes',lead:'A typical month in the year you pick, and where each number comes from.',render,year:v=>pickYear(v)};

/* ---------- one line: what it is, the formula, the inputs, the sources ---------- */
function inputsHTML(inp,srcs){return `<table class="sb ex-in"><tr><th>Input</th><th>Value</th></tr>${inp.map(i=>
 `<tr><td><b>${esc(i.name)}</b><span class="dl">${ORIGIN[i.origin]||esc(i.origin||'')}${i.quality?` · <span class="ex-q ${esc(i.quality)}">${QUAL[i.quality]||esc(i.quality)}</span>`:''}${i.fallback_level&&i.fallback_level!=='exact'?` · figure at ${esc(i.fallback_level)} level`:''}${i.source_id?srcLine(i.source_id,srcs,i.source_note):''}</span>${noteHTML(i.source_note)}</td><td>${show(i.value,i.unit)}</td></tr>`).join('')}</table>`}

function srcHTML(id,srcs){const s=srcs[id],c=s?s.citation.split(' — '):[id];
 return `<button class="opt" data-src="${esc(id)}"><b>${esc(c[0])}</b><span>›</span><small>${esc(String(c[1]||'').replace(/,\s*Table.*$/,''))}${s&&s.quality?' · '+esc(QUAL[s.quality]||s.quality):''} · open the document</small></button>`}
function lineSheet(ctx,y,k){const its=ctx.brs.map(b=>itemsOf(b).get(k)),it=its.find(Boolean),srcs=ctx.srcs,L=ctx.labels;
 const vals=its.map((x,i)=>x?avg(x,ctx.brs[i].expected_path.months,y):null);
 const sg=its.map(x=>segsIn(x,y)),ids=[...new Set(sg.flat().flatMap(s=>s.inputs.map(i=>i.source_id)).filter(Boolean))];
 // the formula once when every column works it out the same way, else once per way
 const groups=[];sg.forEach((s,i)=>{if(!s.length)return;const key=JSON.stringify(s.map(x=>[x.formula,x.inputs.map(j=>j.value)])),g=groups.find(x=>x.key===key);g?g.at.push(i):groups.push({key,at:[i],s})});
 const how=groups.map(g=>`${groups.length>1?`<p class="para"><b>${g.at.map(i=>esc(L[i])).join(', ')}</b></p>`:''}${g.s.map(s=>`<p class="para">${g.s.length>1?`<span class="dl">${mon(s.from_month)} to ${mon(s.to_month)}</span>`:''}${esc(s.formula)}.</p>${inputsHTML(s.inputs||[],srcs)}`).join('')}`).join('');
 const amt=its.length===1?`<p class="plain">${vals[0]!=null?`In ${y} this is <b>${fmt(vals[0])}</b> a month on average.`:`Not part of this path in ${y}.`}</p>`
  :`<table class="sb"><tr><th>${y}, CHF a month</th><th>On average</th></tr>${L.map((l,i)=>`<tr><td>${esc(l)}</td><td>${vals[i]==null?'not there':num(vals[i])}</td></tr>`).join('')}</table>`;
 openSheet(`<h2>${esc(it.label)}</h2><p class="lead">${y} · ${it.direction==='in'?'money in':'money out'} · ${esc(clsName(it.class)).toLowerCase()}</p>
 ${amt}
 <h4>What it is</h4><p class="para">${esc(WHAT_ID[k.split(':')[0]]||WHAT[it.class]||'')}</p>
 ${how?`<h4>How the twin works it out</h4>${how}`:'<p class="note">The twin gave no formula for this line.</p>'}
 <h4>Sources</h4>${ids.length?ids.map(id=>srcHTML(id,srcs)).join(''):'<p class="para">No outside source: this comes from your own transactions, your answers or the twin’s own settings.</p>'}
 <div class="btns" style="margin-top:14px"><button class="btn" id="exBack">Back to the budget</button></div>`,()=>{
  wireMore($('sheet'));wireSrc($('sheet'),()=>lineSheet(ctx,y,k));$('exBack').onclick=closeSheet})}

/* ---------- the choice card: one line, where the choice's costs and its pay come from (plan 11 R4) ---------- */
// costs: your choice's own cost first, then the costs that change most (at most two); pay: income lines the choice adds
hooks.choice.push(async(el,c,{without,with:w})=>{
 let r;try{r=track(await runDetailed([without,w]))}catch(e){return}
 if(!here(el))return;
 const [wo,wi]=r.branches;if(!wi||!wi.expected_path)return;
 const B=itemsOf(wo),tot=x=>x?x.values.reduce((s,v)=>s+v,0):0,main=a=>mainOf((a.segments||[]).flatMap(s=>s.inputs||[]));
 const pick=(filter,max)=>{const out=[];[...itemsOf(wi).entries()].filter(([k,a])=>filter(a,k))
  .map(([k,a])=>({a,d:Math.abs(tot(a)-tot(B.get(k)))})).filter(x=>x.d>=500).sort((p,q)=>(q.a.class==='decision_cost')-(p.a.class==='decision_cost')||q.d-p.d)
  .forEach(({a})=>{const m=main(a);if(m.id&&!out.some(x=>x.id===m.id))out.push(m)});return out.slice(0,max)};
 const costs=pick(a=>a.direction==='out',2),pay=pick((a,k)=>a.class==='income'&&!B.has(k),1);
 if(!costs.length&&!pay.length)return;
 const all=[...costs,...pay],ds=await Promise.all(all.map(m=>getSrc(m.id)));if(!here(el))return;
 const lab_=(L,i0)=>{const seen=new Set();return L.map((m,i)=>({m,t:shortOf(ds[i0+i])})).filter(x=>x.t&&!seen.has(x.t)&&seen.add(x.t)).map(x=>srcLink(x.m.id,x.t,x.m.note)).join(' · ')};
 const a=lab_(costs,0),b=lab_(pay,costs.length);
 el.innerHTML=`<p class="note">${a?`Costs from: ${a}`:''}${a&&b?'<br>':''}${b?`Pay from: ${b}`:''}</p>`;wireSrc(el,()=>openChoice(c.id))});

/* ---------- assumptions: in the Money view and in "About these numbers" ---------- */
const GROUPS=[['Your inputs',a=>a.origin==='user'||a.origin==='profile'],['Reference data',a=>a.origin==='reference'||a.origin==='rule'],['Model defaults',()=>true]];
function assRow(a,srcs){const used=(a.used_in||[]),u=used.slice(0,3).map(esc).join(', ')+(used.length>3?' and '+(used.length-3)+' more':'');
 return `<tr><td><b>${esc(a.name)}</b><span class="dl"><span class="ex-q ${esc(a.quality||'')}">${QUAL[a.quality]||esc(a.quality||'')}</span>${u?' · used in '+u:''}${a.source_id?srcLine(a.source_id,srcs,a.source_note):''}</span>${noteHTML(a.source_note)}</td><td>${show(a.value,a.unit)}</td></tr>`}
// the grouped assumptions of one answer, folded under one line
function assInto(box,res,title,back){const srcs=srcMap(res),as=res.assumptions||[],left=new Set(as);
 const gs=GROUPS.map(([n,t])=>{const g=[...left].filter(t);g.forEach(x=>left.delete(x));return[n,g]}).filter(g=>g[1].length);
 if(!as.length){box.innerHTML='<p class="para">The twin lists no assumptions for this answer.</p>';return}
 const html=gs.map(([n,g])=>`<h4>${n} (${g.length})</h4><table class="sb">${g.map(a=>assRow(a,srcs)).join('')}</table>`).join('');
 box.innerHTML=`<button class="opt ex-tog"><b>${esc(title||'All assumptions')} (${as.length})</b><span>Show</span><small>${gs.map(([n,g])=>n+' '+g.length).join(' · ')}</small></button><div class="ex-all" hidden>${html}</div>`;
 const tg=box.querySelector('.ex-tog');tg.onclick=()=>{const a=box.querySelector('.ex-all');a.hidden=!a.hidden;tg.querySelector('span').textContent=a.hidden?'Show':'Hide'};
 wireMore(box);wireSrc(box,back)}

hooks.about.push(el=>{
 el.className='ex-blk';
 el.innerHTML=`<h4>How your money flows today</h4>
 <button class="opt" id="exPath"><b>Where the money goes today</b><span>›</span><small>Your path as it is now: every line, with its formula and source</small></button>
 <div id="exAss"><p class="para">${WAIT}</p></div>
 <h4>This calculation</h4><div id="exCalc"><p class="para">${WAIT}</p></div>`;
 const ready=latest&&latest.pid===S.PID?Promise.resolve({res:latest.res}):runDetailed([baseEvs()]).then(track);
 el.querySelector('#exPath').onclick=()=>{closeSheet();openView('money','now')};
 Promise.all([ready,getHealth()]).then(([r,h])=>{if(!here(el))return;const res=r.res;
  assInto(el.querySelector('#exAss'),res,'All assumptions',openAbout);
  const row=(k,v)=>v==null?'':`<tr><td>${k}</td><td>${esc(v)}</td></tr>`;
  el.querySelector('#exCalc').innerHTML=`<table class="sb">${row('Engine version',res.engine_version)}${row('Contracts version',h&&h.contracts_version)}${row('Result schema',res.schema_version)}${row('Simulated futures per branch',res.n_paths)}${row('Random seed',res.seed)}<tr><td>Reference data (hash)</td><td class="ex-hash">${esc(res.reference_data_hash)}</td></tr></table>
  <p class="note">The same request with the same seed gives the same numbers.</p>`
 }).catch(()=>{if(!here(el))return;el.querySelector('#exAss').innerHTML='<p class="para">The twin couldn’t be reached just now, so the full list isn’t available.</p>';el.querySelector('#exCalc').innerHTML=''})});
