// "Where the money goes": the twin's expected path as a monthly budget, line by line, down to the official
// source of each number. Plugs into the choice sheet and "About these numbers" (see README).
import { S, hooks, api, runDetailed, baseEvs, N, lab, mOf, ym, fmt, WAIT, openSheet, openChoice, openAbout } from '../app.js';
import './explain.css';

const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const num=n=>fmt(n).replace('CHF ','');
const mon=s=>/^\d{4}-\d{2}$/.test(s||'')?lab(mOf(s)):esc(s);
const safe=u=>/^https?:\/\//.test(u||'')?u:null;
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

// an amount or input the way the twin gives it
function show(v,u){if(typeof v!=='number')return esc(v);u=u||'';
 const n=x=>Number(Math.abs(x)>=100?Math.round(x):Math.round(x*100)/100).toLocaleString('de-CH');
 if(u.startsWith('fraction')){const p=v*100;return (Math.abs(p)>=10?Math.round(p):Math.round(p*100)/100).toLocaleString('de-CH')+'%'+(u.includes('/')?' a '+u.split('/')[1]:'')}
 if(u.startsWith('CHF')){const per=u.split('/')[1];return (v<0?'CHF\u00a0−':'CHF\u00a0')+n(v)+(per?`<span class="dl">a ${esc(per)}</span>`:'')}
 if(u===''||u==='ratio')return Number(v.toPrecision(3)).toLocaleString('de-CH');
 return Number(v.toPrecision(4)).toLocaleString('de-CH')+' '+esc(u)}

// the locator of a number in its source: first part, the rest on tap
const noteHTML=t=>{if(!t)return'';const long=t.length>140,short=long?t.slice(0,140).replace(/\s+\S*$/,'')+'…':t;
 return `<span class="ex-sn">Where to find it: <span class="ex-t">${esc(short)}</span>${long?` <button class="ex-lnk ex-more" data-full="${esc(t)}">more</button>`:''}</span>`};
const wireMore=root=>root.querySelectorAll('.ex-more').forEach(b=>b.onclick=()=>{
 const t=b.parentNode.querySelector('.ex-t');if(b.dataset.on){t.textContent=b.dataset.short;b.textContent='more';b.dataset.on=''}
 else{b.dataset.short=t.textContent;t.textContent=b.dataset.full;b.textContent='less';b.dataset.on='1'}});

const srcMap=res=>Object.fromEntries((res.sources||[]).map(s=>[s.source_id,s]));
const srcLine=(id,srcs)=>{const s=srcs[id],u=s&&safe(s.url);return u?` · <a href="${esc(u)}" target="_blank" rel="noopener">source</a>`:''};

// the latest detailed answer, for "About these numbers"
let latest=null;
const track=r=>(latest={pid:S.PID,res:r.res},r);
let health=null;
const getHealth=()=>health||(health=api('/health').catch(()=>null).then(h=>{if(!h)health=null;return h}));

/* ---------- the budget of one year ---------- */
// event ids differ between branches (b0e0, b1e0): the same event keeps its place in the list
const keyOf=id=>id.replace(/:b\d+e(\d+)$/,':e$1');
const itemsOf=b=>new Map(((b&&b.expected_path&&b.expected_path.line_items)||[]).map(i=>[keyOf(i.item_id),i]));
const avg=(it,months,y)=>{let s=0,n=0;months.forEach((m,i)=>{if(m.slice(0,4)===String(y)){s+=it.values[i];n++}});return n?s/n:null};
// money in, money out and the funding gap, from pairs [line item, amount]
const flows=ps=>{let i=0,o=0,g=0;ps.forEach(([it,v])=>{v=v||0;if(it.class==='income')i+=v;else if(it.class==='balance_flow'&&it.direction==='in')g+=v;else if(it.direction==='out')o+=v});return{i,o,g}};

function rowsOf(ctx,y){const A=itemsOf(ctx.withB),B=itemsOf(ctx.woB);
 return [...new Set([...A.keys(),...B.keys()])].map(k=>{const a=A.get(k),b=B.get(k);
  return{k,it:a||b,w:a?avg(a,ctx.withB.expected_path.months,y):null,o:b?avg(b,ctx.woB.expected_path.months,y):null}})
 .filter(r=>Math.abs(r.w||0)>=5||Math.abs(r.o||0)>=5)}

function budgetHTML(ctx,y){const R=rowsOf(ctx,y),cmp=!!ctx.woB;
 if(!R.length)return'<p class="para">The twin shows no money flows for this year.</p>';
 const mx=Math.max(1,...R.map(r=>Math.max(Math.abs(r.w||0),Math.abs(r.o||0))));
 const f=flows(R.map(r=>[r.it,r.w])),f0=flows(R.map(r=>[r.it,r.o]));
 const classes=[...CLS.map(c=>c[0]),...new Set(R.map(r=>r.it.class).filter(c=>!CLS.some(x=>x[0]===c)))];
 const name=c=>(CLS.find(x=>x[0]===c)||[0,c.replace(/_/g,' ')])[1];
 const sum=(g,k)=>g.reduce((s,r)=>s+(r[k]||0),0);
 const body=classes.map(c=>{const g=R.filter(r=>r.it.class===c);if(!g.length)return'';
  const sub=c!=='balance_flow';
  return `<tr class="ex-g"><td>${esc(name(c))}</td><td>${sub?num(sum(g,'w')):''}</td>${cmp?`<td>${sub?num(sum(g,'o')):''}</td>`:''}</tr>`+
   g.map(r=>{const x=r.w??r.o,d=cmp&&r.w!=null&&r.o!=null?r.w-r.o:null;
    return `<tr class="ex-row" tabindex="0" role="button" data-k="${esc(r.k)}"><td><b>${esc(r.it.label)}</b><span class="ex-bar${RED.includes(r.k)?' r':''}"><i style="width:${Math.max(2,Math.abs(x)/mx*100).toFixed(1)}%"></i></span></td>`+
     `<td>${r.w==null?'–':num(r.w)}${cmp&&r.w!=null&&r.o==null?'<span class="dl">new</span>':d!=null&&Math.abs(d)>=5?`<span class="dl">${d>0?'+':'−'}${num(Math.abs(d))}</span>`:''}</td>`+
     (cmp?`<td class="ex-o">${r.o==null?'–':num(r.o)}</td>`:'')+'</tr>'}).join('')}).join('');
 return `<p class="plain">In ${y} a typical month brings in <b>${fmt(f.i)}</b> and sends out <b>${fmt(f.o)}</b>${f.g>=10?`; the twin also shows a funding gap of ${fmt(f.g)}`:''}.${cmp?` Without ${esc(ctx.title)}: ${fmt(f0.i)} in, ${fmt(f0.o)} out${f0.g>=10?`, funding gap ${fmt(f0.g)}`:''}.`:''}</p>
 <table class="sb ex-bud"><tr><th>CHF a month</th><th>${cmp?'With it':'Typical month'}</th>${cmp?'<th>Without</th>':''}</tr>${body}</table>
 <p class="note">Tap a line to see how the twin works it out and where each number comes from.</p>`}

function budgetSheet(ctx,y){const ep=ctx.withB&&ctx.withB.expected_path,back=`<div class="btns" style="margin-top:14px"><button class="btn" id="exBack">Back</button></div>`;
 if(!ep||!ep.months||!ep.months.length){openSheet(`<h2>Where the <em>money</em> goes</h2><p class="plain">The twin gave no monthly budget for this one.</p>${back}`,()=>{$('exBack').onclick=ctx.back});return}
 const yrs=[...new Set(ep.months.map(m=>m.slice(0,4)))];y=yrs.includes(String(y))?String(y):yrs[0];
 openSheet(`<h2>Where the <em>money</em> goes</h2><p class="lead">${esc(ctx.lead)}</p>
 <h4>Pick a year</h4><div class="chips ex-years">${yrs.map(v=>`<button data-y="${v}" class="${v===y?'on':''}">${v}</button>`).join('')}</div>
 <div id="exBody"></div>
 <p class="note">This is how the money flows in a typical case, to explain the numbers. It is not the most likely future.</p>${back}`,()=>{
  const body=$('exBody'),paint=v=>{y=v;body.innerHTML=budgetHTML(ctx,v);
   body.querySelectorAll('.ex-row').forEach(r=>{const go=()=>lineSheet(ctx,y,r.dataset.k);r.onclick=go;r.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();go()}}})};
  paint(y);
  $('sheet').querySelectorAll('[data-y]').forEach(b=>b.onclick=()=>{$('sheet').querySelectorAll('[data-y]').forEach(x=>x.classList.toggle('on',x===b));paint(b.dataset.y)});
  $('exBack').onclick=ctx.back})}

/* ---------- one line: what it is, the formula, the inputs, the sources ---------- */
function inputsHTML(inp,srcs){return `<table class="sb ex-in"><tr><th>Input</th><th>Value</th></tr>${inp.map(i=>
 `<tr><td><b>${esc(i.name)}</b><span class="dl">${ORIGIN[i.origin]||esc(i.origin||'')}${i.quality?` · <span class="ex-q ${esc(i.quality)}">${QUAL[i.quality]||esc(i.quality)}</span>`:''}${i.fallback_level&&i.fallback_level!=='exact'?` · figure at ${esc(i.fallback_level)} level`:''}${i.source_id?srcLine(i.source_id,srcs):''}</span>${noteHTML(i.source_note)}</td><td>${show(i.value,i.unit)}</td></tr>`).join('')}</table>`}

const srcCache=new Map();
function srcHTML(id,srcs){const s=srcs[id],u=s&&safe(s.url);if(!s)return `<div class="ex-src"><p class="para">${esc(id)}</p></div>`;
 const t=esc(s.citation.split(' — ').slice(0,2).join(' — '));
 return `<div class="ex-src" data-sid="${esc(id)}"><p class="para">${u?`<a href="${esc(u)}" target="_blank" rel="noopener">${t}</a>`:t}</p>
 <span class="dl">${QUAL[s.quality]||esc(s.quality||'')}${s.license?' · '+esc(s.license):''}</span>
 <button class="ex-lnk ex-about">About this source</button><div class="ex-det"></div></div>`}
function wireSources(root){root.querySelectorAll('.ex-about').forEach(b=>b.onclick=async()=>{
 const box=b.parentNode.querySelector('.ex-det'),id=b.parentNode.dataset.sid;
 if(box.dataset.on){box.innerHTML='';box.dataset.on='';return}
 box.dataset.on='1';box.innerHTML=WAIT;
 let d;try{d=await(srcCache.get(id)||(srcCache.set(id,api('/sources/'+encodeURIComponent(id))),srcCache.get(id)))}catch(e){srcCache.delete(id);d=null}
 if(!here(box)||!box.dataset.on)return;
 if(!d){box.innerHTML='<p class="note">The twin couldn’t give more about this source just now.</p>';return}
 const L=(k,v)=>v?`<p class="note"><b>${k}</b> ${esc(v)}</p>`:'';
 box.innerHTML=L('Provider',d.provider)+L('Dataset',d.dataset_title+(d.dataset_code?' ('+d.dataset_code+')':''))+L('Covers',[d.geography,d.reference_period].filter(Boolean).join(', '))+
  L('Licence',d.license)+L('Attribution',d.attribution)+L('Retrieved',d.retrieved)+L('Notes',d.notes)})}

function lineSheet(ctx,y,k){const a=itemsOf(ctx.withB).get(k),b=itemsOf(ctx.woB).get(k),it=a||b,srcs=ctx.srcs;
 const w=a?avg(a,ctx.withB.expected_path.months,y):null,o=b?avg(b,ctx.woB.expected_path.months,y):null;
 const segsOf=x=>((x&&x.segments)||[]).filter(s=>s.from_month<=y+'-12'&&s.to_month>=y+'-01'),sg=segsOf(a||b);
 const same=a&&b&&JSON.stringify(segsOf(a).map(s=>s.formula))===JSON.stringify(segsOf(b).map(s=>s.formula));
 const ids=[...new Set(sg.flatMap(s=>s.inputs.map(i=>i.source_id)).filter(Boolean))];
 openSheet(`<h2>${esc(it.label)}</h2><p class="lead">${y} · ${it.direction==='in'?'money in':'money out'} · ${esc((CLS.find(c=>c[0]===it.class)||[0,it.class])[1]).toLowerCase()}</p>
 <p class="plain">${w!=null?`In ${y} this is <b>${fmt(w)}</b> a month on average`:`Not part of your path in ${y}`}${ctx.woB?(o!=null?`; without ${esc(ctx.title)} it is <b>${fmt(o)}</b>`:w!=null?`; without ${esc(ctx.title)} it does not exist`:`; without ${esc(ctx.title)} it is <b>${fmt(o)}</b>`):''}.</p>
 <h4>What it is</h4><p class="para">${esc(WHAT_ID[k.split(':')[0]]||WHAT[it.class]||'')}</p>
 ${sg.length?`<h4>How the twin works it out</h4>${sg.map(s=>`<p class="para">${sg.length>1?`<span class="dl">${mon(s.from_month)} to ${mon(s.to_month)}</span>`:''}${esc(s.formula)}.</p>${inputsHTML(s.inputs||[],srcs)}`).join('')}`:'<p class="note">The twin gave no formula for this line.</p>'}
 ${a&&b&&!same?`<h4>Without ${esc(ctx.title)}</h4>${segsOf(b).map(s=>`<p class="para">${esc(s.formula)}.</p>`).join('')}`:''}
 <h4>Sources</h4>${ids.length?ids.map(id=>srcHTML(id,srcs)).join(''):'<p class="para">No outside source: this comes from your own transactions, your answers or the twin’s own settings.</p>'}
 <div class="btns" style="margin-top:14px"><button class="btn" id="exBack">Back</button></div>`,()=>{
  wireMore($('sheet'));wireSources($('sheet'));$('exBack').onclick=()=>budgetSheet(ctx,y)})}

/* ---------- the choice sheet ---------- */
hooks.choice.push(async(el,c,{without,with:w})=>{
 el.className='ex-blk';el.innerHTML=`<h4>Where the money goes</h4><p class="para">${WAIT}</p>`;
 let r;try{r=track(await runDetailed([without,w]))}catch(e){if(here(el))el.innerHTML='';return}
 if(!here(el))return;
 const [wo,wi]=r.branches,ep=wi&&wi.expected_path,m=Math.min(N-1,c.start+12);
 if(!ep||!ep.months.length){el.innerHTML='';return}
 const ix=Math.max(0,ep.months.indexOf(ym(m))),at=(b)=>flows(((b&&b.expected_path&&b.expected_path.line_items)||[]).map(it=>[it,it.values[ix]]));
 const f=at(wi),f0=at(wo),ctx={title:c.title,lead:`${c.title}, with and without it. Pick a year to see a typical month.`,withB:wi,woB:wo,srcs:srcMap(r.res),back:()=>openChoice(c.id)};
 el.innerHTML=`<h4>Where the money goes</h4><p class="para">A year after it starts (${ep.months[ix]?lab(mOf(ep.months[ix])):lab(m)}), a typical month brings in <b>${fmt(f.i)}</b> and sends out <b>${fmt(f.o)}</b>. Without it: ${fmt(f0.i)} in, ${fmt(f0.o)} out.</p>
 <button class="opt" id="exOpen"><b>Where the money goes</b><span>›</span><small>Every line of the monthly budget, with the formula and the official source of each number</small></button>`;
 el.querySelector('#exOpen').onclick=()=>budgetSheet(ctx,(ep.months[ix]||ym(m)).slice(0,4))});

/* ---------- About these numbers ---------- */
const GROUPS=[['Your inputs',a=>a.origin==='user'||a.origin==='profile'],['Reference data',a=>a.origin==='reference'||a.origin==='rule'],['Model defaults',()=>true]];
function assRow(a,srcs){const used=(a.used_in||[]),u=used.slice(0,3).map(esc).join(', ')+(used.length>3?' and '+(used.length-3)+' more':'');
 return `<tr><td><b>${esc(a.name)}</b><span class="dl"><span class="ex-q ${esc(a.quality||'')}">${QUAL[a.quality]||esc(a.quality||'')}</span>${u?' · used in '+u:''}${a.source_id?srcLine(a.source_id,srcs):''}</span>${noteHTML(a.source_note)}</td><td>${show(a.value,a.unit)}</td></tr>`}

hooks.about.push(el=>{
 el.className='ex-blk';
 el.innerHTML=`<h4>How your money flows today</h4>
 <button class="opt" id="exPath"><b>Where the money goes today</b><span>›</span><small>Your path as it is now: every line, with its formula and source</small></button>
 <h4>All assumptions</h4><div id="exAss"><p class="para">${WAIT}</p></div>
 <h4>This calculation</h4><div id="exCalc"><p class="para">${WAIT}</p></div>`;
 const ready=latest&&latest.pid===S.PID?Promise.resolve({res:latest.res}):runDetailed([baseEvs()]).then(track);
 const path=async()=>{const sm=el.querySelector('#exPath small'),was=sm.textContent;sm.innerHTML=WAIT;
  let r;try{r=track(await runDetailed([baseEvs()]))}catch(e){if(here(el))sm.textContent='The twin couldn’t be reached just now.';return}
  if(!here(el))return;sm.textContent=was;
  budgetSheet({title:'your path',lead:'Your path as it is now, in a typical case. Pick a year.',withB:r.branches[0],woB:null,srcs:srcMap(r.res),back:openAbout},2027)};
 el.querySelector('#exPath').onclick=path;
 Promise.all([ready,getHealth()]).then(([r,h])=>{if(!here(el))return;const res=r.res,srcs=srcMap(res),as=res.assumptions||[],left=new Set(as);
  const gs=GROUPS.map(([n,t])=>{const g=[...left].filter(t);g.forEach(x=>left.delete(x));return[n,g]}).filter(g=>g[1].length);
  const html=gs.map(([n,g])=>`<h4>${n} (${g.length})</h4><table class="sb">${g.map(a=>assRow(a,srcs)).join('')}</table>`).join('');
  const box=el.querySelector('#exAss');
  box.innerHTML=!as.length?'<p class="para">The twin lists no assumptions for this answer.</p>':as.length>6?
   `<button class="opt" id="exTog"><b>All ${as.length} assumptions</b><span>Show</span><small>${gs.map(([n,g])=>n+' '+g.length).join(' · ')}</small></button><div id="exAll" hidden>${html}</div>`:html;
  const tg=box.querySelector('#exTog');if(tg)tg.onclick=()=>{const a=box.querySelector('#exAll');a.hidden=!a.hidden;tg.querySelector('span').textContent=a.hidden?'Show':'Hide'};
  wireMore(box);
  const row=(k,v)=>v==null?'':`<tr><td>${k}</td><td>${esc(v)}</td></tr>`;
  el.querySelector('#exCalc').innerHTML=`<table class="sb">${row('Engine version',res.engine_version)}${row('Contracts version',h&&h.contracts_version)}${row('Result schema',res.schema_version)}${row('Simulated futures per branch',res.n_paths)}${row('Random seed',res.seed)}<tr><td>Reference data (hash)</td><td class="ex-hash">${esc(res.reference_data_hash)}</td></tr></table>
  <p class="note">The same request with the same seed gives the same numbers.</p>`
 }).catch(()=>{if(!here(el))return;el.querySelector('#exAss').innerHTML='<p class="para">The twin couldn’t be reached just now, so the full list isn’t available.</p>';el.querySelector('#exCalc').innerHTML=''})});
