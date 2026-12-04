// Daria's Life Path demo (frontend/demo2) as an ES module, with extension points for src/features/*.js.
import { CATS, FIELDS, SEL, WHEN, MKT, TPL, rc, pctTo } from './presets.js';

const NS='http://www.w3.org/2000/svg', $=id=>document.getElementById(id);
const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ================= line-art icons (UBS style: thin black line, white, light grey, one red) ================= */
const IC={
 study:`<path d="M3 14l17-8 17 8-17 8z" fill="#fff"/><path d="M10 18v8c0 4 20 4 20 0v-8" fill="#e6e6e6"/><path d="M33 16v10" stroke="#E60000" stroke-width="2"/><circle cx="33" cy="27.5" r="1.8" fill="#E60000" stroke="#E60000"/>`,
 home:`<path d="M5 19L20 7l15 12"/><path d="M9 16v18h22V16" fill="#fff"/><rect x="17.5" y="24" width="6" height="10" fill="#E60000"/><rect x="11.5" y="20" width="4" height="4" fill="#e6e6e6"/><path d="M27 10v4"/>`,
 career:`<circle cx="12" cy="21" r="6" fill="#fff"/><circle cx="28" cy="21" r="6" fill="#fff"/><path d="M18 20q2-2 4 0M6 19l-3-4M34 19l3-4"/><path d="M9 19.5q1.5-2 3.5-1.6" stroke="#E60000"/>`,
 car:`<path d="M4 27v-6l5-8h19l6 8h2v6z" fill="#fff"/><path d="M11 13.5l-2.5 6.5h21l-4.5-6.5z" fill="#e6e6e6"/><path d="M4 23.5h32" stroke="#E60000" stroke-width="2"/><circle cx="11.5" cy="28" r="3.5" fill="#111"/><circle cx="28" cy="28" r="3.5" fill="#111"/>`,
 invest:`<path d="M15 9h10l-2 5h-6z" fill="#fff"/><path d="M17 14C8 18 6 34 20 34s12-16 3-20z" fill="#fff"/><path d="M16.5 26q0 2.6 3.5 2.6t3.5-2.4-3.5-2.4-3.5-2.4 3.5-2.4 3.5 2.4M20 17.5v13" stroke="#E60000"/>`,
 plus:`<circle cx="20" cy="20" r="13" fill="#fff"/><path d="M20 13v14M13 20h14"/>`,
 room:`<rect x="5" y="13" width="30" height="12" fill="#fff"/><rect x="8" y="16" width="5" height="5" fill="#e6e6e6"/><rect x="15" y="16" width="5" height="5" fill="#e6e6e6"/><rect x="22" y="16" width="5" height="5" fill="#E60000"/><rect x="29" y="16" width="3" height="5" fill="#e6e6e6"/><path d="M3 25h34"/>`,
 key:`<circle cx="13" cy="20" r="6.5" fill="#fff"/><circle cx="13" cy="20" r="2.2" fill="#E60000"/><path d="M19.5 20H35l-2.5 3M29 20v4"/>`,
 phd:`<rect x="7" y="27" width="26" height="6" fill="#fff"/><rect x="9" y="21" width="23" height="6" fill="#E60000"/><rect x="8" y="15" width="22" height="6" fill="#e6e6e6"/><path d="M12 15V9l4 2 4-2v6"/>`,
 course:`<rect x="8" y="8" width="24" height="24" fill="#fff"/><path d="M13 15h14M13 20h14M13 25h8"/><path d="M27 25l2 2 4-5" stroke="#E60000"/>`,
 job:`<rect x="6" y="14" width="28" height="18" fill="#fff"/><path d="M15 14v-4h10v4M6 22h28"/><rect x="17.5" y="20" width="5" height="5" fill="#E60000"/>`,
 shop:`<path d="M6 11h28l2 7H4z" fill="#E60000"/><path d="M8 18v15h24V18" fill="#fff"/><rect x="21" y="23" width="6" height="10" fill="#e6e6e6"/>`,
 plane:`<path d="M4 25l31-11c2.5-.7 3.2 1.6 1.2 2.7L26 21l-5 11h-4l2-9-7.5 2.7-1.2 3.7H7l.6-4.6z" fill="#fff"/><path d="M15 21l7.5-2.7" stroke="#E60000" stroke-width="2"/>`,
 shield:`<path d="M20 5l12 5v8c0 8-5 13-12 17C13 31 8 26 8 18v-8z" fill="#fff"/><path d="M14 19l4 4 8-9" stroke="#E60000" stroke-width="2"/>`,
 flag:`<path d="M12 5v30"/><path d="M12 6h18l-5 5 5 5H12z" fill="#E60000"/><path d="M8 35h8"/>`,
 lock:`<rect x="11" y="18" width="18" height="14" fill="#fff"/><path d="M14 18v-4a6 6 0 0 1 12 0v4"/><circle cx="20" cy="25" r="2" fill="#E60000" stroke="#E60000"/>`,
 food:`<circle cx="21" cy="21" r="11" fill="#fff"/><circle cx="21" cy="21" r="6" fill="#e6e6e6"/><path d="M18 21h6" stroke="#E60000" stroke-width="2"/><path d="M4 8v7q0 3 2.5 3v15M9 8v7q0 3-2.5 3M36 8c-3 2-3 8 0 11v14"/>`,
 sub:`<rect x="12" y="5" width="16" height="30" rx="2" fill="#fff"/><rect x="15" y="9" width="10" height="18" fill="#e6e6e6"/><path d="M18.5 15l5 3-5 3z" fill="#E60000" stroke="#E60000"/>`,
 bill:`<path d="M10 5h20v30l-3-2-3 2-4-2-4 2-3-2-3 2z" fill="#fff"/><path d="M14 12h12M14 17h12M14 22h7"/><path d="M21 28h5" stroke="#E60000" stroke-width="2"/>`,
 globe:`<circle cx="20" cy="20" r="13" fill="#fff"/><path d="M7 20h26M20 7c-6 7-6 19 0 26M20 7c6 7 6 19 0 26"/><path d="M10 13.5h20" stroke="#E60000"/>`,
 award:`<path d="M14 22l-3 12 5-3 3 4 1-11zM26 22l3 12-5-3-3 4-1-11z" fill="#e6e6e6"/><circle cx="20" cy="15" r="9" fill="#fff"/><circle cx="20" cy="15" r="4" fill="#E60000"/>`,
 flat:`<rect x="9" y="7" width="22" height="27" fill="#fff"/><path d="M13 12h4M23 12h4M13 18h4M23 18h4M13 24h4"/><rect x="22" y="23" width="5" height="11" fill="#E60000"/><path d="M5 34h30"/>`,
 move:`<path d="M5 13h19v15H5z" fill="#fff"/><path d="M24 18h6l5 5v5H24z" fill="#e6e6e6"/><circle cx="11" cy="29" r="3" fill="#111"/><circle cx="29" cy="29" r="3" fill="#111"/><path d="M9 18h11" stroke="#E60000" stroke-width="2"/>`,
 range:`<path d="M6 31h28M6 9v22"/><path d="M8 27C16 25 22 19 34 10L34 22C24 24 16 27 8 27z" fill="#e6e6e6"/><path d="M8 27C17 25 24 21 34 16" stroke="#E60000" stroke-width="2"/>`,
 pause:`<circle cx="20" cy="20" r="13" fill="#fff"/><path d="M16 14v12M24 14v12" stroke="#E60000" stroke-width="2.4"/>`,
};
function icon(name,cls=''){return `<svg viewBox="0 0 40 40" class="${cls}" fill="none" stroke="#111" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${IC[name]||IC.plus}</svg>`}
function inkify(root){root.querySelectorAll('.ink, .ink *').forEach(e=>{if(e.tagName!=='g'&&e.tagName!=='svg')e.setAttribute('pathLength','1')})}
function drawIn(el,delay=0,dur=1){if(reduce||!el)return;el.style.setProperty('--delay',delay+'s');el.style.setProperty('--dur',dur+'s');inkify(el);el.classList.remove('drawing');void el.getBoundingClientRect();el.classList.add('drawing')}

/* ================= time and number formats ================= */
const MN=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const N=120;                                   // months simulated: Jan 2027 … Dec 2036
const lab=m=>MN[((m%12)+12)%12]+' '+(2027+Math.floor(m/12));
const yOfM=m=>2027+m/12;                       // month index → year on the path
const decOf=y=>(y-2027)*12+11;                 // December of a year → month index
const mOf=s=>{const[y,mm]=s.split('-').map(Number);return(y-2027)*12+mm-1};   // 'YYYY-MM' → month index
const ym=m=>`${2027+Math.floor(m/12)}-${String(((m%12)+12)%12+1).padStart(2,'0')}`;
// display rules (contracts/guide/06): amounts ≥ 10k to the nearest 100, else to 10; whole percent with < 1 % and > 99 %
const rnd=n=>Math.abs(n)>=10000?Math.round(n/100)*100:Math.round(n/10)*10;
const fmt=n=>(n<-.5?'CHF −':'CHF ')+Math.abs(rnd(n)).toLocaleString('de-CH');
const pc=x=>x==null?'–':x<.005?'<1%':x>.995?'>99%':Math.round(x*100)+'%';
const kf=n=>{const a=Math.abs(n),s=n<-.5?'−':'';return s+(a>=1000?(Math.round(a/100)/10)+'k':String(Math.round(a)))};
const R=v=>v;

/* ================= state ================= */
// The person comes from the bank data through the twin's API (profile P00911, Aline). These are only the shapes.
const API=import.meta.env.VITE_API_BASE||'http://localhost:8000';
// the person the twin is built for; restart(pid) switches to another one
export const S={PID:'P00911'};
// extension points for src/features/*.js (see README): each list entry is called with (container, …)
export const hooks={
 answers:()=>({}),   // extra questionnaire answers sent with every profile build
 profile:[],         // (profile) after a profile is loaded
 summ:[],            // (choice) → extra words for a choice's one-line summary
 choice:[],          // (el, choice, {without, with}) inside the choice sheet
 goal:[],            // (el, goal) inside the goal sheet
 compare:[],         // (el, {now, a, b, ca, cb}) inside the compare sheet
 about:[],           // (el) inside "About these numbers"
 box:[],             // (button, item) after a box beside the road is drawn (item.kind: past, habit, choice, goal, cmp)
 views:{},           // name → {title, lead?, render(el, scenario)}: the Money and Range tabs (plan 11 R5)
 beforeStart:null,   // async () before the twin boots (e.g. pick a person)
};
const P={name:'Aline',scarf:0,age:21,city:'Zurich',nw0:0,liq0:0,inv0:0,rent:0,income:0,spend:0,
 past:[{name:'Matura',y:2024.3,ic:'study',det:'Done'},{name:'Bachelor at university',y:2024.8,ic:'study',det:'In progress'}],
 habits:[]};
let PROF=null,OPTS={},online=null;
const META={disclaimer:'Simulations under stated assumptions, not forecasts or financial advice.',assumptions:[],sources:{},confidence:null};
const goals=[
 {id:'em',name:'Emergency savings',ic:'shield',kind:'save',type:'emergency_fund',target:3000,due:decOf(2028),on:true,placed:null,bank:true},
];
// goals one can add at the start (plan 11 R9): name, icon, amount, year, kind, type
const GPRE=[['New laptop','course',2000,2027,'spend','other'],['Travel','plane',3000,2028,'spend','travel'],['Car','car',15000,2030,'spend','car'],['Something else','flag',2000,2028,'spend','other']];
const choices=[];          // saved options: {id,cat,tpl,title,ic,f,start}
let committed={};          // slot → choice id that is on the path
let compare=null;          // [id1,id2]
let hintOn=true, uid=1;
const C=id=>choices.find(c=>c.id===id);
const G=id=>goals.find(g=>g.id===id);
// life events, workload changes and career breaks stack up; other categories hold one choice each
const slot=c=>c.cat==='life'||['hours','brk'].includes(c.tpl)?c.cat+':'+c.id:c.cat;
const activeGoals=()=>goals.filter(g=>g.on);
const placeAt=g=>Math.min(N-1,g.due+1);             // a purchase happens the month after its goal date, so the goal is still scored on time
// plan 11 R14: a "save then buy" goal is spent on the path from the moment it is saved (unless the user keeps it as a target only, g.skip); a goal dated in the last month is bought after the horizon
const syncPlaced=()=>goals.forEach(g=>{g.placed=g.on&&g.kind==='spend'&&!g.skip&&g.due+1<N?g.due+1:null});
const optLabel=(src,v)=>{const o=(OPTS[src]||[]).find(o=>o.value===v);return o?o.label.replace(/\s*\(.*\)$/,''):String(v).replace(/_/g,' ')};

/* ================= the twin: API client, cache, offline fallback ================= */
async function api(path,body){
 const r=await fetch(API+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
 let d=null;try{d=await r.json()}catch(e){}
 if(!r.ok)throw new Error((d&&(d.message||JSON.stringify(d.detail||d)))||('HTTP '+r.status));
 return d}
const LSK='lp-twin-v1';
let LS={};try{LS=JSON.parse(localStorage.getItem(LSK)||'{}')}catch(e){LS={}}
LS.runs=LS.runs||{};
function saveLS(){const k=Object.keys(LS.runs);k.slice(0,Math.max(0,k.length-80)).forEach(x=>delete LS.runs[x]);
 try{localStorage.setItem(LSK,JSON.stringify(LS))}catch(e){LS.runs={}}}
function goalList(){return activeGoals().map(g=>({name:g.name,type:g.type||'other',target_chf:Math.max(1,Math.round(g.target)),target_month:ym(g.due),priority:g.bank?'high':'medium'}))}
let builtSig=null;
// the profile is rebuilt from the bank data plus the answers in this one call, so the goal list is always sent whole
async function ensureProfile(){const ans={...hooks.answers(),'goals.list':goalList()},sig=JSON.stringify([S.PID,ans]);if(sig===builtSig)return;
 if(S.PID.startsWith('U-')){builtSig=sig;return}   // an uploaded profile is rebuilt only by uploading again
 const p=await api('/profiles/dataset/'+S.PID,{schema_version:'1.0.0',answers:ans});
 applyProfile(p);activeGoals().forEach((g,i)=>g.gid=(p.goals[i]||{}).goal_id);builtSig=sig}
const cache=new Map();
const clean=o=>Object.fromEntries(Object.entries(o).filter(([k,v])=>v!=null&&v!==''&&!(typeof v==='number'&&isNaN(v))));
const keyOf=evs=>JSON.stringify([S.PID,hooks.answers(),goalList(),evs.map(e=>[e.template,e.start,e.params])]);
const r0=a=>a.map(v=>Math.round(v));
function mapBranch(b,res){if(!b)return null;const s=b.series,q=k=>({q10:r0(s[k].p5),q25:r0(s[k].p25),q50:r0(s[k].p50),q75:r0(s[k].p75),q90:r0(s[k].p95)});
 const g={};(b.summary.goals||[]).forEach(x=>g[x.goal_id]=x.probability);
 return{nw:q('net_worth'),liq:q('liquid'),inv:q('investments'),g,status:b.status,msgs:b.messages||[],text:b.text||{},
  warn:(res.warnings||[]).filter(w=>w.branch_id===b.branch_id).map(w=>({code:w.code,message:w.message})),
  endReal:b.summary.net_worth_end_real}}
// one request for many scenarios: each list of events becomes a child of the root; "Nothing changes" is added by the twin
async function runMany(list){
 const keys=list.map(keyOf),need=[];
 keys.forEach((k,i)=>{if(!cache.has(k)&&!need.some(n=>n.k===k))need.push({k,evs:list[i]})});
 if(need.length){
  try{await ensureProfile();
   for(let s=0;s<need.length;s+=12){const part=need.slice(s,s+12),kids=[];
    part.forEach(p=>{if(!p.evs.length)return;const i=kids.length;
     kids.push({id:'b'+i,label:'Scenario '+(i+1),children:[],events:p.evs.map((e,j)=>({id:`b${i}e${j}`,template:e.template,...(e.label?{label:e.label.slice(0,60)}:{}),
      start_month_offset:Math.max(0,Math.min(N-1,Math.round(e.start))),params:clean(e.params)}))})});
    const res=await api('/scenarios/run',{schema_version:'1.0.0',profile_id:S.PID,horizon_months:N,n_paths:1000,
     options:{output_resolution:'month',include_expected_path:false,include_uncertainty_breakdown:false,include_value_of_information:false},
     tree:{id:'root',label:'Today',events:[],children:kids}});
    META.disclaimer=res.disclaimer||META.disclaimer;META.confidence=res.confidence||META.confidence;
    (res.sources||[]).forEach(x=>META.sources[x.source_id]=x);if(res.assumptions)META.assumptions=res.assumptions;
    const by=Object.fromEntries(res.branches.map(b=>[b.branch_id,b]));let ki=0;
    part.forEach(p=>{const b=p.evs.length?by['root/b'+(ki++)]:by[res.baseline_branch_id];const r=mapBranch(b,res);if(r){cache.set(p.k,r);LS.runs[p.k]=r}})}
   online=true;LS.meta={disclaimer:META.disclaimer,confidence:META.confidence,assumptions:META.assumptions,sources:META.sources};saveLS()
  }catch(e){console.warn('twin:',e);if(String(e.message).match(/fetch|network|Failed/i))online=false;else toast('The twin couldn’t run this: '+e.message);
   need.forEach(p=>{if(LS.runs[p.k])cache.set(p.k,LS.runs[p.k])})}
  netState()}
 return keys.map(k=>cache.get(k)||null)}
// the full answer of the twin for a few scenarios: expected path with line items, uncertainty breakdown,
// value of information. Returns {res, branches} with branches aligned to the list (an empty list = baseline).
// o.compareTo = index in the list: every branch is also compared with that one (summary.delta_vs_reference,
// summary.break_even, text.conflict_lines, text.comparison_reference; request 1.1.0, result 1.3.0).
const dcache=new Map();
function runDetailed(list,o={}){const opt={expected:true,uncertainty:true,voi:true,compareTo:list.length>1?0:null,...o};   // by default compared with the first list ("without")
 const k=JSON.stringify([list.map(keyOf),opt]);if(dcache.has(k))return dcache.get(k);
 const pr=(async()=>{await ensureProfile();const kids=[];
  const ids=[];list.forEach(evs=>{if(!evs.length){ids.push('baseline');return}const i=kids.length;ids.push('root/b'+i);
   kids.push({id:'b'+i,label:'Scenario '+(i+1),children:[],events:evs.map((e,j)=>({id:`b${i}e${j}`,template:e.template,...(e.label?{label:e.label.slice(0,60)}:{}),
    start_month_offset:Math.max(0,Math.min(N-1,Math.round(e.start))),params:clean(e.params)}))})});
  const ref=opt.compareTo!=null?ids[opt.compareTo]:null;
  const res=await api('/scenarios/run',{schema_version:ref?'1.1.0':'1.0.0',profile_id:S.PID,horizon_months:N,n_paths:1000,
   options:{output_resolution:'month',include_expected_path:opt.expected,include_uncertainty_breakdown:opt.uncertainty,include_value_of_information:opt.voi,...(ref?{compare_to:ref}:{})},
   tree:{id:'root',label:'Today',events:[],children:kids}});
  (res.sources||[]).forEach(x=>META.sources[x.source_id]=x);
  const by=Object.fromEntries(res.branches.map(b=>[b.branch_id,b]));let ki=0;
  return{res,branches:list.map(evs=>evs.length?by['root/b'+(ki++)]:by[res.baseline_branch_id])}})();
 pr.catch(()=>dcache.delete(k));dcache.set(k,pr);return pr}
function blank(){const f=Array(N).fill(P.nw0),l=Array(N).fill(P.liq0),z=Array(N).fill(0),q=a=>({q10:a,q25:a,q50:a,q75:a,q90:a});
 return{nw:q(f),liq:q(l),inv:q(z),g:{},status:'offline',msgs:[],text:{},warn:[],blank:true}}
const gp=(r,g)=>r&&g.gid&&r.g[g.gid]!=null?r.g[g.gid]:null;    // the twin's chance for one goal in one scenario

// the person, from the twin's profile
function applyProfile(p){PROF=p;const cx=p.context||{},st=p.state||{},cats=p.categories||[];
 P.name=p.display_name||P.name;P.age=cx.age||P.age;P.city=optLabel('cities',cx.city_id||'zurich');
 const debt=(st.debts||[]).reduce((s,d)=>s+(d.principal_chf||0),0);
 P.inv0=st.investments_chf||0;P.liq0=(st.cash_chf||0)+P.inv0;P.nw0=P.liq0-debt;
 const mean=c=>(c.stream&&c.stream.mean_chf)||0;
 P.income=cats.filter(c=>c.class==='income'&&c.model==='stream').reduce((s,c)=>s+mean(c),0);
 P.rent=mean(cats.find(c=>c.category==='rent')||{});
 P.spend=cats.filter(c=>c.direction==='out'&&c.model==='stream').reduce((s,c)=>s+mean(c),0);
 const ICH={restaurants:'food',retail:'shop',leisure:'sub',travel:'plane',groceries:'food',telecom:'sub'},YS=[2025.35,2025.8,2026.25];
 const keep=Object.fromEntries(P.habits.map(h=>[h.cat,h.cut]));
 P.habits=cats.filter(c=>c.flexible&&c.model==='stream'&&mean(c)>0).sort((a,b)=>mean(b)-mean(a)).slice(0,3)
  .map((c,i)=>({id:'h'+i,cat:c.category,name:c.label,ic:ICH[c.category]||'bill',amt:mean(c),cut:keep[c.category]||0,y:YS[i]}));
 const bg=(p.goals||[])[0],em=G('em');
 if(bg&&!em._seen){em.name=bg.name;em.type=bg.type;em.target=bg.target_chf;em.due=Math.max(0,Math.min(N-1,mOf(bg.target_month)));em._seen=true}
 hooks.profile.forEach(h=>h(p))}
async function boot(){busy(true,'Connecting to your twin…');
 try{const[p,...o]=await Promise.all([S.PID.startsWith('U-')?api('/profiles/'+S.PID):api('/profiles/dataset/'+S.PID,{schema_version:'1.0.0',answers:hooks.answers()}),...['institutions','fields_of_study','cities','occupations'].map(k=>api('/catalog/options/'+k))]);
  ['institutions','fields_of_study','cities','occupations'].forEach((k,i)=>OPTS[k]=o[i]);
  if(!OPTS.occupations.some(x=>x.value==='graduate'))OPTS.occupations.unshift({value:'graduate',label:'Graduate job (any field)'});
  online=true;LS.prof=p;LS.opts=OPTS;saveLS();applyProfile(p)}
 catch(e){console.warn('twin offline:',e);online=false;if(LS.opts)OPTS=LS.opts;if(LS.meta)Object.assign(META,LS.meta);if(LS.prof)applyProfile(LS.prof)}
 busy(false);netState()}

// scenarios: what is on the path, as the twin's events
function evOf(c,k){const t=TPL[c.tpl];return t.ev(c.f,k??c.force??1).map(e=>({...e,label:e.params.label||e.label||c.title,start:c.start+(e.off||0)})).filter(e=>!e.late||e.start<N)}   // a later event (a job after the studies) beyond the last month is left out
function baseEvs(skip){syncPlaced();const e=[];for(const k in committed){if(k===skip)continue;const c=C(committed[k]);if(c)e.push(...evOf(c))}
 P.habits.forEach(h=>{if(h.cut)e.push({...rc('Less '+h.name.toLowerCase(),h.cat,-h.cut*100,{mode:'percent'}),start:0})});
 activeGoals().forEach(g=>{if(g.kind==='spend'&&g.placed!=null)e.push({template:'one_off',start:g.placed,label:g.name,params:{label:g.name,amount_chf:Math.round(g.target),direction:'out'}})});return e}
const evsWith=c=>[...baseEvs(slot(c)),...evOf(c)];
// money that leaves in one go: placed purchases and one-off costs of choices on the path
function spends(){syncPlaced();const s=[];activeGoals().forEach(g=>{if(g.kind==='spend'&&g.placed!=null)s.push({m:g.placed,amt:g.target,name:g.name})});
 Object.values(committed).forEach(id=>{const c=C(id);const a=c&&(c.f.once||c.f.move);if(a)s.push({m:c.start,amt:a,name:c.title})});return s}
/* ================= the road: past above, future below ================= */
const TODAY=2026.92, BORN=()=>P.birth+.5;
// the road runs top to bottom: the past above, the future below (scroll down to go forward)
const W=390,YH=170,Y0=2022.6,TOPY=40,HW=19,K=.3;   // K: the fox sits 30% down the visible road
const yOf=y=>TOPY+(y-Y0)*YH;                          // year → pixels down the map
const MAPH=yOf(2037)+470;                            // room at the end so the fox can reach 2036
const px=yy=>W/2+48*Math.sin(yy/150)+14*Math.sin(yy/57);   // the road's gentle sway
const el=(tag,attrs,parent)=>{const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);parent&&parent.appendChild(e);return e};
const posY=y=>{const yy=yOf(y);return{x:px(yy),y:yy,nx:1,ny:0,hw:HW}};
const scale=()=>1;
const ys=(a,b)=>{const o=[];for(let y=a;y<b;y+=6)o.push(y);o.push(b);return o};
const line=(L,dx)=>L.map((y,i)=>(i?'L':'M')+(px(y)+dx).toFixed(1)+' '+y.toFixed(1)).join('');
const band=(a,b)=>{const L=ys(a,b);return line(L,-HW)+line(L.slice().reverse(),HW).replace('M','L')+'Z'};
$('svg').setAttribute('height',MAPH);$('svg').setAttribute('viewBox',`0 0 ${W} ${MAPH}`);
el('path',{d:band(0,MAPH),fill:'#fff'},$('ground'));
const walked=el('path',{fill:'#e6e6e6',d:band(0,yOf(TODAY))},$('dyn'));
const ahead=el('path',{fill:'none',stroke:'#E60000','stroke-width':1.5,'stroke-dasharray':'1 7','stroke-linecap':'round',d:line(ys(yOf(TODAY),MAPH),0)},$('dyn'));
const edgeG=el('g',{class:'ink',fill:'none',stroke:'#111','stroke-width':1.5,'stroke-linecap':'round'},$('dyn'));
el('path',{d:line(ys(0,MAPH),-HW)},edgeG);el('path',{d:line(ys(0,MAPH),HW)},edgeG);
// today line
{const ty=yOf(TODAY);el('line',{x1:0,x2:W,y1:ty,y2:ty,stroke:'#111','stroke-width':1},$('years'));
 el('rect',{x:W-124,y:ty-20,width:116,height:18,fill:'#E60000'},$('years'));
 const t=el('text',{x:W-66,y:ty-7,'text-anchor':'middle','font-size':12,'font-weight':600,fill:'#fff'},$('years'));t.textContent='Today · Dec 2026'}
// year boards on the road
function drawYears(){$('years').querySelectorAll('.yb').forEach(e=>e.remove());
 for(let y=2023;y<=2036;y++){const p=posY(y),g=el('g',{class:'yb'},$('years'));
  el('rect',{x:p.x-22,y:p.y-9,width:44,height:18,fill:'#fff',stroke:'#111','stroke-width':1},g);
  const t=el('text',{x:p.x,y:p.y+4,'text-anchor':'middle','font-size':11,'font-weight':600,fill:'#111'},g);t.textContent=y}}
// scenery beside the road, in the UBS line style
const DECO=[
 (x,y)=>`<path d="M${x-46} ${y+24}l26-38 12 14 10-10 24 34z" fill="#fff"/><path d="M${x-20} ${y-14}l12 14 10-10 24 34H${x+4}z" fill="#d9d9d9" stroke="none"/><path d="M${x-46} ${y+24}l26-38 12 14 10-10 24 34z"/><path d="M${x-26} ${y-5}l6-9 5 6"/><path d="M${x-60} ${y+24}h112" stroke-width="1"/>`,
 (x,y)=>`<path d="M${x} ${y+26}v-14"/><circle cx="${x}" cy="${y}" r="13" fill="#fff"/><path d="M${x-12} ${y+26}h24" stroke-width="1"/>`,
 (x,y)=>`<path d="M${x-26} ${y+6}c0-7 8-9 12-5 2-8 14-8 16 0 6-3 12 1 10 7z" fill="#fff"/><path d="M${x+8} ${y-14}q3-3 5 0q2-3 5 0M${x-12} ${y-20}q3-3 5 0q2-3 5 0" stroke-width="1"/>`,
 (x,y)=>`<path d="M${x} ${y+22}c-1-10-9-14-12-22 7 1 12 8 12 14 0-9 3-18 9-22 1 9-4 16-8 21"/><path d="M${x-8} ${y+22}h16v8h-16z" fill="#E60000"/>`,
 (x,y)=>`<path d="M${x-14} ${y+22}v-20h28v20z" fill="#fff"/><path d="M${x-18} ${y+3}l18-14 18 14" fill="#e6e6e6"/><rect x="${x-4}" y="${y+10}" width="8" height="12" fill="#fff"/><path d="M${x-22} ${y+22}h44" stroke-width="1"/>`,
 (x,y)=>`<path d="M${x} ${y+26}v-14"/><path d="M${x} ${y-16}l11 26h-22z" fill="#fff"/><path d="M${x-12} ${y+26}h24" stroke-width="1"/>`];
{let h='',n=0;for(let y=TOPY+90;y<yOf(2037);y+=150){const side=n%2?1:-1,c=px(y),x=side<0?Math.max(40,c-118):Math.min(W-40,c+118);
  h+=`<g class="ink" stroke="#111" stroke-width="1.3" fill="none" stroke-linejoin="round" stroke-linecap="round">${DECO[n%DECO.length](x,y)}</g>`;n++}
 $('deco').innerHTML=h}
// empty slots beside the road: one dashed "+ add" box per year (drawn in renderWorld)
const SLOT_DY=[.38,.2,.56,.74,.1];   // where in the year the box may sit, in order of preference

/* ================= derived numbers for the whole screen ================= */
let V={};   // view model
async function compute(){
 const list=[baseEvs()];if(compare)compare.forEach(id=>list.push(evsWith(C(id))));
 const r=await runMany(list);
 V.base=r[0]||(V.base&&!compare?V.base:null)||blank();V.bq=V.base.nw;
 V.g={};activeGoals().forEach(g=>V.g[g.id]={p:gp(V.base,g)});
 V.c=compare?compare.map((id,i)=>{const o=r[i+1]||blank();return{c:C(id),o,q:o.nw,g:Object.fromEntries(activeGoals().map(g=>[g.id,gp(o,g)]))}}):null}
const ok=p=>p!=null&&p>=.6;
function goalState(g){const p=V.g[g.id]&&V.g[g.id].p;
 if(ok(p))return['reach',(g.kind==='spend'?'In reach · ':'On track · ')+pc(p)];
 return['locked',(g.kind==='spend'?'Not in reach yet · ':'At risk · ')+pc(p)]}

/* ================= render: HUD, world marks, compare cards, panel ================= */
let prevState={};
function renderHUD(){const h=$('hud'),gs=activeGoals();
 h.innerHTML=gs.map(g=>{const[st,txt]=goalState(g);
  return `<button class="gb ${g.kind} ${st}${g.placed!=null?' placed':''}" data-g="${g.id}" title="${g.name}: ${txt}" aria-label="${g.name}, ${g.kind==='save'?'save and keep':'save then buy'}: ${txt}"><svg class="rg" viewBox="0 0 44 44" aria-hidden="true"><circle class="tr" cx="22" cy="22" r="20"/><circle class="ar" cx="22" cy="22" r="20" pathLength="100" stroke-dasharray="0 100"/></svg><span class="v"></span><span class="ic">${icon(g.ic)}</span></button>`}).join('')
  +(gs.length<=4?`<span class="hl"><span><i></i>keep</span><span><i class="r"></i>spend</span></span>`:'');
 h.style.gap=gs.length>4?'12px':'18px';
 h.querySelectorAll('.gb').forEach(b=>{const id=b.dataset.g,st=b.classList[2];if(prevState[id]&&prevState[id]!==st)b.classList.add('pop');prevState[id]=st;b.onclick=()=>openGoal(id)});
 h.classList.toggle('off',!!compare)}
// rings follow the fox: they fill with your cash and investments (what the twin scores goals on); a purchase shows a tick once bought
function paintRings(fm){const liq=fm<0||!V.base?P.liq0:V.base.liq.q50[fm];
 $('hud').querySelectorAll('.gb').forEach(b=>{const g=G(b.dataset.g);if(!g||!V.g[g.id])return;let p,val;
  if(g.kind==='save'){p=liq/g.target;val=pc(V.g[g.id].p)}
  else{const bought=g.placed!=null&&fm>=g.placed;p=bought?1:liq/g.target;val=bought?'✓':'−'+kf(g.target)}
  p=Math.max(0,Math.min(1,p));b.querySelector('.ar').setAttribute('stroke-dasharray',`${(p*100).toFixed(1)} 100`);b.querySelector('.v').textContent=val})}

let justPlaced=null;
function renderWorld(){const w=$('world'),bx=$('boxes');w.innerHTML='';bx.innerHTML='';
 // goal markers sit on the road, just above the month the goal is due
 const gl=activeGoals().map(g=>{const m=g.kind==='spend'&&g.placed!=null?g.placed:g.due,yy=yOf(yOfM(m)-1.3/12);return{g,yy,x:px(yy)}});
 const items=[];
 P.past.forEach(e=>items.push({kind:'past',y:e.y,ic:e.ic,name:e.name,det:e.det}));
 P.habits.forEach(h=>items.push({kind:'habit',id:h.id,y:h.y,ic:h.ic,name:h.name,det:h.cut?`${fmt(h.amt)} → ${fmt(h.amt*(1-h.cut))}/mo`:`${fmt(h.amt)} a month`}));
 Object.values(committed).forEach(id=>{const c=C(id);if(c&&!(compare&&compare.includes(id)))items.push({kind:'choice',id:c.id,y:yOfM(c.start),ic:c.ic,name:c.title,det:summ(c)})});
 activeGoals().forEach(g=>{if(g.kind==='spend'&&g.placed!=null)items.push({kind:'goal',id:g.id,y:yOfM(g.placed),ic:g.ic,name:g.name,det:'−'+fmt(g.target)+' · '+lab(g.placed)})});
 if(compare)compare.forEach((id,i)=>{const c=C(id);items.push({kind:'cmp',i,id,y:yOfM(c.start),ic:c.ic,name:c.title,det:summ(c)})});
 items.sort((a,b)=>(a.kind==='cmp'?0:1)-(b.kind==='cmp'?0:1)||a.y-b.y||(a.i||0)-(b.i||0));   // the two compared choices get their spot first
 const occ=gl.map(o=>({l:o.x-115,r:o.x+115,t:o.yy-30,b:o.yy+22}));     // keep goal labels readable
 {const ty=yOf(TODAY);occ.push({l:W-130,r:W,t:ty-24,b:ty+2})}
 for(let y=2023;y<=2036;y++){const yy=yOf(y),x=px(yy);occ.push({l:x-24,r:x+24,t:yy-11,b:yy+11})}   // year boards
 const hit=a=>occ.some(o=>a.l<o.r&&o.l<a.r&&a.t<o.b&&o.t<a.b);
 let alt=0;
 items.forEach(it=>{const yy=yOf(it.y),x=px(yy),bw=150;let side=it.kind==='cmp'?(it.i?1:-1):(alt++%2?1:-1);
  const at=sd=>sd<0?x-HW-24-bw:x+HW+24,fits=sd=>at(sd)>=6&&at(sd)+bw<=W-10;
  if(it.kind!=='cmp'&&!fits(side)&&fits(-side))side=-side;   // never let a box cover the road
  const l=Math.max(6,Math.min(W-bw-10,at(side)));
  const b=document.createElement('button');
  b.className='bx '+(it.kind==='past'?'past':it.kind==='habit'?'habit':it.kind==='goal'?'goal':it.kind==='cmp'?'c'+(it.i+1):'');
  b.style.left=l+'px';
  b.innerHTML=`${it.kind==='cmp'?`<span class="tag" style="color:${it.i?'#E60000':'#111'}">Choice ${it.i+1}</span>`:it.kind==='habit'?'<span class="tag" style="color:#6b6b6b">Your spending</span>':''}<span class="ti">${icon(it.ic)}</span><span><b>${it.name}</b><small>${it.det}</small></span>${it.kind==='past'?`<span class="lk">${icon('lock')}</span>`:it.kind==='goal'?`<span class="lk" style="border-color:#E60000">${icon('flag')}</span>`:''}`;
  b.onclick=()=>it.kind==='past'?toast('This already happened. The past is locked.'):it.kind==='habit'?openHabit(it.id):it.kind==='goal'?openGoal(it.id):openChoice(it.id);
  bx.appendChild(b);hooks.box.forEach(h=>h(b,it));
  const bh=b.offsetHeight||48;let t=yy-bh/2,n=0;          // measure the real height, then find free space
  while(hit({l,r:l+bw,t:t-4,b:t+bh+4})&&n++<50)t+=8;
  b.style.top=t+'px';occ.push({l,r:l+bw,t:t-4,b:t+bh+4});
  const cx=side<0?l+bw:l,cy=t+bh/2,ex=x+(side<0?-HW:HW),col=it.kind==='cmp'&&it.i?'#E60000':it.kind==='past'||it.kind==='habit'?'#9b9b9b':'#111';
  el('path',{d:`M${cx} ${cy}C${(cx+ex)/2} ${cy} ${(cx+ex)/2} ${yy} ${ex} ${yy}`,fill:'none',stroke:col,'stroke-width':1},w);
  el('circle',{cx:ex,cy:yy,r:2.6,fill:'#fff',stroke:col,'stroke-width':1},w);
  if(justPlaced&&justPlaced===it.id){const sv=b.querySelector('.ti svg');sv.classList.add('ink');drawIn(sv,.2,1.1);b.classList.add('pop')}});
 // empty slots: one "+ add" per year, on alternating sides, at the first free place in that year; the month is chosen in the form
 for(let y=2027;y<=2036;y++){const side=y%2?1:-1,m=(y-2027)*12;let put=null;
  for(const dy of SLOT_DY){const yy=yOf(y+dy),x=px(yy),l=Math.max(6,Math.min(W-90,side<0?x-HW-20-74:x+HW+20)),r={l,r:l+74,t:yy-14,b:yy+14};
   if(!hit(r)){put={yy,l,r};break}}
  if(!put)continue;occ.push(put.r);
  const s=document.createElement('button');s.className='slot';s.style.left=put.l+'px';s.style.top=(put.yy-14)+'px';s.textContent='+ add';
  s.setAttribute('aria-label','Add something in '+y);s.onclick=()=>openAdd(m);bx.appendChild(s)}
 // goal markers, drawn on top of the road
 gl.forEach(({g,yy,x})=>{const v=V.g[g.id]||{},rx=12,ry=4.5;
  const grp=el('g',{class:'ms',tabindex:0,role:'button','aria-label':g.name+' goal'},w);
  el('ellipse',{class:'hit',cx:x,cy:yy,rx:rx+14,ry:ry+12,fill:'transparent',stroke:'none'},grp);
  el('ellipse',{cx:x,cy:yy,rx,ry,fill:compare?'#fff':ok(v.p)?'#E60000':'#fff',stroke:'#E60000','stroke-width':1.6},grp);
  const name=el('text',{class:'lbl',x,y:yy-ry-6,'text-anchor':'middle',fill:'#111'},grp);name.textContent=g.name;
  const lx=x-HW-8,rx2=x+HW+8;
  if(compare){[0,1].forEach(i=>{const pv=V.c[i].g[g.id],d=pv!=null&&v.p!=null?Math.round((pv-v.p)*100):0;
    const t=el('text',{class:'lbl',x:i?rx2:lx,y:yy+1,'text-anchor':i?'start':'end',fill:i?'#E60000':'#111'},grp);t.textContent=pc(pv)+' chance';
    const t2=el('text',{class:'lbl s',x:i?rx2:lx,y:yy+13,'text-anchor':i?'start':'end'},grp);t2.textContent=d===0?'same as now':(d>0?'▲ '+d+' pts':'▼ '+(-d)+' pts')+' vs now'})}
  else{const t=el('text',{class:'lbl',x:rx2,y:yy+4,'text-anchor':'start',fill:'#111'},grp);t.textContent=pc(v.p)}
  const go=()=>compare?openCompare(g.id):openGoal(g.id);grp.onclick=go;grp.onkeydown=e=>{if(e.key==='Enter')go()}});
 justPlaced=null}

function renderCompare(){const box=$('cmp');box.classList.toggle('on',!!compare);$('cbar').classList.toggle('on',!!compare);document.querySelector('.scene').classList.toggle('cmpmode',!!compare);
 if(!compare){box.innerHTML='';return}
 box.innerHTML=V.c.map((x,i)=>`<button class="cc" data-i="${i}"><i style="background:${i?'#E60000':'#111'}"></i><b>${x.c.title}</b><small>${summ(x.c)}</small><em>Choose this</em></button>`).join('');
 box.querySelectorAll('.cc').forEach(b=>b.onclick=()=>commit(V.c[+b.dataset.i].c.id,true));
 const[a,b]=V.c,mm=N-1,d=a.q.q50[mm]-b.q.q50[mm];
 let best=null;activeGoals().forEach(g=>{const pa=a.g[g.id],pb=b.g[g.id];if(pa==null||pb==null)return;const x=pa-pb;if(!best||Math.abs(x)>Math.abs(best.x))best={g,x}});
 $('cbarTxt').innerHTML=`By ${lab(mm)}, <b>${a.c.title}</b> typically leaves your net worth <b>${fmt(Math.abs(d))} ${d>=0?'higher':'lower'}</b> than <b style="color:#E60000">${b.c.title}</b>.${best&&Math.round(best.x*100)?` Biggest goal gap: ${best.g.name}, ${pc(a.g[best.g.id])} vs <b style="color:#E60000">${pc(b.g[best.g.id])}</b>.`:''}`}

// the twin is asked: show a small pill; when it can't be reached, say so and use saved answers
let busyN=0,busyT='';
function busy(on,txt){busyN=Math.max(0,busyN+(on?1:-1));if(txt)busyT=txt;if(!busyN)busyT='';netState()}
function netState(){const b=$('busy');if(!b)return;
 if(busyN){b.textContent=busyT||'Asking your twin…';b.className='busy on'}
 else if(online===false){b.textContent='Twin offline · showing saved results';b.className='busy on off'}
 else b.className='busy'}
let upSeq=0;
async function update(){const my=++upSeq;busy(true);try{await compute()}finally{busy(false)}
 if(my!==upSeq)return;   // a newer update is on its way
 drawYears();renderHUD();renderWorld();renderCompare();
 $('nm').textContent=P.name;$('who').textContent=`${P.age} · ${P.city}`;$('discT').textContent=META.disclaimer;draw();
 if(curView!=='path')renderView()}

/* ================= the fox walks as you scroll ================= */
let cur=TODAY;
const yearAt=py=>Y0+(py-TOPY)/YH;
let prevM=null,cashS=null,cashT=0,cashUntil=0,ck=null;
function draw(){const yy=yOf(cur),x=px(yy),d=cur-TODAY,m=Math.max(0,Math.min(N-1,Math.round((cur-2027)*12)));
 $('fox').setAttribute('transform',`translate(${(x-26).toFixed(1)} ${(yy-50).toFixed(1)}) scale(1.08)`);
 const q=V.bq,fm=d<.05||!q?-1:m,bal=fm<0?P.nw0:q.q50[fm],sp=spends();
 const fl=$('foxlab');
 fl.hidden=Math.abs(d)<.1;
 if(!fl.hidden){const here=fm>=0?sp.filter(s=>s.m===fm):[];
  const l1=cur<TODAY?String(Math.floor(cur)):lab(m),l2=cur<TODAY?'In the past':!q?'':here.length&&fm>0?fmt(q.q50[fm-1])+' → '+fmt(bal):fmt(bal)+' typical';
  const l3=cur>=TODAY&&q&&fm>=0&&!V.base.blank?`<span style="display:block">90%: ${kf(q.q10[fm])} to ${kf(q.q90[fm])}</span>`:'';
  fl.style.left=(x<W-170?x+28:x-28-118)+'px';fl.style.top=(yy-48)+'px';
  fl.innerHTML=`<b>${l1}</b><span>${l2}</span>${l3}${here.map(s=>`<span style="display:block;color:#E60000">−${fmt(s.amt)} · ${s.name}</span>`).join('')}`}
 // walking forward past a purchase: the number counts down and the amount floats off
 const cross=prevM!=null&&fm>prevM?sp.filter(s=>s.m>prevM&&s.m<=fm):[];
 setCash(bal,cross.length>0);if(cross.length)flyOff(cross);
 $('cashL').textContent=fm<0?'net worth today':'typical net worth · '+lab(fm);
 prevM=fm;paintRings(fm);
 $('back').classList.toggle('on',Math.abs(d)>.15)}
function setCash(v,anim){const e=$('cash');cashT=v;
 if(cashS==null||reduce){cashS=v;e.textContent=fmt(v);return}
 if(anim){cashUntil=performance.now()+900;e.classList.add('down');setTimeout(()=>e.classList.remove('down'),1200);if(!ck)ck=requestAnimationFrame(cashTick)}
 if(!ck){cashS=v;e.textContent=fmt(v)}}
function cashTick(){cashS+=(cashT-cashS)*.1;if(performance.now()>cashUntil||Math.abs(cashT-cashS)<5)cashS=cashT;
 $('cash').textContent=fmt(cashS);ck=cashS!==cashT?requestAnimationFrame(cashTick):null}
function flyOff(list){const f=$('fly');f.textContent=list.map(s=>`−${fmt(s.amt)} · ${s.name}`).join('   ');f.classList.remove('go');void f.offsetWidth;f.classList.add('go')}
function onScroll(){const m=$('map');cur=Math.max(yearAt(0)+.05,Math.min(2036.95,yearAt(m.scrollTop+m.clientHeight*K)));draw()}
let sraf=0;$('map').addEventListener('scroll',()=>{if(!sraf)sraf=requestAnimationFrame(()=>{sraf=0;onScroll()})});
function follow(y,smooth){const m=$('map');m.scrollTo({top:Math.max(0,yOf(y)-m.clientHeight*K),behavior:smooth&&!reduce?'smooth':'auto'});if(!smooth)onScroll()}
const walkTo=y=>follow(y,true);
$('back').onclick=()=>follow(TODAY,true);

/* ================= sheets ================= */
const sheet=$('sheet');let sheetSeq=0;
function openSheet(html,after){sheetSeq++;sheet.innerHTML=`<button class="x" aria-label="Close">×</button>`+html;sheet.querySelector('.x').onclick=closeSheet;
 sheet.classList.add('on');$('scrim').classList.add('on');sheet.scrollTop=0;
 sheet.querySelectorAll('.tile svg, .drawme').forEach((s,i)=>{s.classList.add('ink');drawIn(s,.12+i*.05,.8)});after&&after()}
function closeSheet(){sheetSeq++;sheet.classList.remove('on');$('scrim').classList.remove('on')}
$('scrim').onclick=closeSheet;
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&sheet.classList.contains('on'))closeSheet()});
let tt;function toast(s){const t=$('toast');t.innerHTML=s;t.classList.add('on');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('on'),4200)}
const WAIT='<span class="wait">Asking your twin…</span>';

/* ================= sources (plan 11 R8): every source one tap from its document ================= */
const srcInfo=new Map();
const getSource=id=>{if(!srcInfo.has(id))srcInfo.set(id,api('/sources/'+encodeURIComponent(id)).catch(()=>{srcInfo.delete(id);return null}));return srcInfo.get(id)};
const escH=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const okUrl=u=>/^https?:\/\//.test(u||'')?u:null;
// a tappable source label; wireSrc(root, back) makes every label in root open the source sheet (back: how to return)
const srcLink=(id,text,note)=>`<button type="button" class="srcl" data-src="${escH(id)}"${note?` data-note="${escH(note)}"`:''}>${escH(text)}</button>`;
function wireSrc(root,back){root.querySelectorAll('[data-src]').forEach(b=>{b.onclick=e=>{e.stopPropagation();e.preventDefault();openSource(b.dataset.src,{note:b.dataset.note,back})};
 b.onkeydown=e=>e.stopPropagation()})}
// one source: who published it, where the number sits in it, and a button to the document itself
async function openSource(id,o={}){const back=o.back;
 openSheet(`<h2>Source</h2><div id="srcB"><p class="para">${WAIT}</p></div>`);const my=sheetSeq;
 const d=await getSource(id);if(my!==sheetSeq)return;
 const B=$('srcB'),bk=back?'<button class="btn" id="srcBack">Back</button>':'';
 if(!d){B.innerHTML=`<p class="para">The twin couldn’t find this source just now.</p><div class="btns">${bk}</div>`}
 else{const u=okUrl(d.url),L=(k,v)=>v?`<tr><td>${k}</td><td>${escH(v)}</td></tr>`:'';
  sheet.querySelector('h2').textContent=d.provider;
  B.innerHTML=`<p class="lead">${escH([d.geography&&d.geography.split(/[ (;]/)[0],d.reference_period].filter(Boolean).join(' · '))}</p>
  <p class="plain">${escH(d.dataset_title)}</p>
  ${o.note?`<h4>Where this number is in it</h4><p class="para">${escH(o.note)}</p>`:''}
  <div class="btns srcbtns">${u?`<a class="btn pri" id="srcDoc" href="${escH(u)}" target="_blank" rel="noopener">Open the document</a>`:''}${bk}</div>
  <p class="note">${u?`Opens ${escH(new URL(u).hostname.replace(/^www\./,''))} in a new tab.`:'This source has no link.'}</p>
  <button class="opt" id="srcMore"><b>More about this source</b><span>Show</span><small>Coverage, licence, when the twin retrieved it</small></button>
  <div id="srcMoreB" hidden><table class="sb srct">${L('Dataset',d.dataset_code)}${L('Covers',d.geography)}${L('Period',d.reference_period)}${L('Retrieved',d.retrieved)}${L('Licence',d.license)}${L('Attribution',d.attribution)}${L('Notes',d.notes)}${L('Source id',d.source_id)}</table></div>`;
  const m=$('srcMore');m.onclick=()=>{const x=$('srcMoreB');x.hidden=!x.hidden;m.querySelector('span').textContent=x.hidden?'Show':'Hide'}}
 const b=$('srcBack');if(b)b.onclick=back}
// a list of sources (a view's or "About"'s): each opens its source sheet
async function openSources(ids,o={}){ids=[...new Set(ids.filter(Boolean))];
 openSheet(`<h2>${o.title||'Sources'}</h2><p class="lead">${o.lead||'The publications, statistics and laws behind these numbers. Each one opens its document.'}</p><div id="srcL"><p class="para">${WAIT}</p></div>`);const my=sheetSeq;
 const ds=await Promise.all(ids.map(getSource));if(my!==sheetSeq)return;
 const L=ids.map((id,i)=>({id,d:ds[i]})).sort((a,b)=>String(a.d&&a.d.provider).localeCompare(String(b.d&&b.d.provider)));
 $('srcL').innerHTML=L.map(({id,d})=>`<button class="opt" data-src="${escH(id)}"><b>${escH(d?d.provider:id)}</b><span>›</span><small>${escH(d?[String(d.dataset_title).replace(/,\s*Table.*$/,''),d.reference_period].filter(Boolean).join(' · '):'')}</small></button>`).join('')
  +(o.back?'<div class="btns" style="margin-top:12px"><button class="btn" id="srcLBack">Back</button></div>':'');
 const again=()=>openSources(ids,o);wireSrc($('srcL'),again);const b=$('srcLBack');if(b)b.onclick=o.back}
// run something for an open sheet; drop the answer if the sheet was closed or replaced in the meantime
async function forSheet(list,paint){const my=sheetSeq;busy(true);let r;try{r=await runMany(list)}finally{busy(false)}if(my===sheetSeq)paint(r)}

function summ(c){const f=c.f,b=[],plus=['side','sch','save'].includes(c.tpl);
 if(f.inst)b.push(optLabel('institutions',f.inst));if(f.occ)b.push(optLabel('occupations',f.occ));if(f.city)b.push(optLabel('cities',f.city));
 if(f.rent)b.push(fmt(f.rent)+'/mo');if(f.amt)b.push((plus?'+':'')+fmt(f.amt)+'/mo');if(f.once)b.push(fmt(f.once)+' once');if(f.move)b.push(fmt(f.move)+' to move');
 if(f.pct)b.push((f.pct>0?'+':'')+f.pct+'%');if(f.sal)b.push(fmt(f.sal)+'/yr');if(f.wl)b.push(f.wl+'%');if(f.dur)b.push(f.dur+' mo');
 hooks.summ.forEach(h=>b.push(...(h(c)||[])));
 return b.filter(Boolean).join(' · ')}

// 1 · Add event or goal
let presetStart=null;
function openAdd(m){presetStart=typeof m==='number'?m:null;if(hintOn){hintOn=false;$('hint').classList.add('off');$('rays').classList.add('off')}
 openSheet(`<h2>Add an event or goal to your life path</h2>${presetStart!=null?`<p class="lead">In ${2027+Math.floor(presetStart/12)}. You pick the month next.</p>`:''}
 <div class="grid">${CATS.map(c=>`<button class="tile" data-c="${c.id}">${icon(c.ic)}<b>${c.name}</b></button>`).join('')}</div>
 <p class="note">Events are things you might do (a master’s, a flatshare). Goals are money you want: you either keep it (an emergency fund) or spend it (a laptop).</p>`,
 ()=>sheet.querySelectorAll('[data-c]').forEach(b=>b.onclick=()=>openCat(b.dataset.c)))}

// 2 · a category: presets, your saved choices; tick two to compare
let ticked=[];
function openCat(cid){const cat=CATS.find(c=>c.id===cid);if(cat.goal)return openGoalForm(cid);
 const mine=choices.filter(c=>c.cat===cid);ticked=ticked.filter(id=>mine.some(c=>c.id===id));
 openSheet(`<h2>Add ${/^[aeiou]/i.test(cat.name)?'an':'a'} <em>${cat.name.toLowerCase()}</em> choice</h2>
 <div class="grid">
  ${cat.tpl.map(id=>`<button class="tile" data-t="${id}">${icon(TPL[id].ic)}<b>${TPL[id].name}</b></button>`).join('')}
  ${mine.map(c=>`<div class="tile mine" role="button" tabindex="0" data-m="${c.id}">${committed[slot(c)]===c.id?'<span class="on">ON PATH</span>':''}${mine.length>1?`<label class="tk"><input type="checkbox" data-x="${c.id}" ${ticked.includes(c.id)?'checked':''}>compare</label>`:''}${icon(c.ic)}<b>${c.title}<small>${summ(c)}</small></b></div>`).join('')}
  <button class="tile" data-t="own">${icon('plus')}<b>Your own</b></button>
 </div>
 ${mine.length===1?`<p class="note">Add a second ${cat.name.toLowerCase()} choice to compare the two.</p>`:''}
 ${mine.length>1?'<div class="cmpbar" id="cmpbar"></div>':''}`,()=>{
 sheet.querySelectorAll('[data-t]').forEach(b=>b.onclick=()=>openForm(cid,b.dataset.t));
 sheet.querySelectorAll('[data-m]').forEach(b=>{const go=()=>openChoice(b.dataset.m);b.onclick=go;b.onkeydown=e=>{if(e.key==='Enter')go()}});
 sheet.querySelectorAll('.tk').forEach(l=>l.onclick=e=>e.stopPropagation());
 sheet.querySelectorAll('[data-x]').forEach(i=>i.onchange=()=>{const id=i.dataset.x;
  if(i.checked){ticked.push(id);if(ticked.length>2){const old=ticked.shift(),o=sheet.querySelector(`[data-x="${old}"]`);if(o)o.checked=false}}
  else ticked=ticked.filter(x=>x!==id);
  paintTicks()});
 paintTicks()})}
function paintTicks(){sheet.querySelectorAll('.tile.mine').forEach(t=>{const i=ticked.indexOf(t.dataset.m);t.classList.toggle('ticked',i>=0);t.classList.toggle('t2',i===1)});
 const b=$('cmpbar');if(!b)return;
 b.innerHTML=ticked.length===2?'<button class="btn pri" style="width:100%" id="goCmp">Compare these 2</button>':`<p>${ticked.length?'Tick one more to compare':'Tick two choices to compare them'}</p>`;
 if($('goCmp'))$('goCmp').onclick=()=>startCompare(ticked.slice())}

// 3 · the short form: only what's needed; lists come from the twin's catalogue
const monthOpts=sel=>{let s='';for(let m=0;m<N;m++)s+=`<option value="${m}" ${m===sel?'selected':''}>${lab(m)}</option>`;return s};
const optHTML=(src,v)=>(OPTS[src]||[{value:v,label:optLabel(src,v)}]).map(o=>`<option value="${o.value}" ${o.value===v?'selected':''}>${o.label.replace(/\s*\(.*\)$/,'')}</option>`).join('');
function openForm(cid,tid,editId){const cat=CATS.find(c=>c.id===cid),ex=editId?C(editId):null,t=TPL[tid];
 const n=choices.filter(c=>c.tpl===tid).length+1;
 // second room offer in the pitch story: a secure open lease at CHF 1,000
 const f=ex?ex.f:(tid==='room'&&n>1?{rent:1000,dur:0}:{...t.f}),title=ex?ex.title:t.name+(n>1?' '+n:'');
 const w=k=>WHEN[k]?` data-when="${WHEN[k].join('=')}"`:'';
 const inp=k=>SEL[k]||Array.isArray(FIELDS[k][2])?`<div class="f"${w(k)}>${FIELDS[k][0]}<select data-k="${k}" data-s="1">${Array.isArray(FIELDS[k][2])?FIELDS[k][2].map(o=>`<option value="${o.value}" ${String(o.value)===String(f[k])?'selected':''}>${o.label}</option>`).join(''):optHTML(FIELDS[k][1],f[k])}</select></div>`
  :`<div class="f"${w(k)}>${FIELDS[k][0]} <em>${FIELDS[k][1]}</em><input type="number" step="${['dur','pct','wl','redp'].includes(k)?1:50}" data-k="${k}" value="${f[k]||''}" placeholder="${k==='dur'?'open-ended':['sal','move'].includes(k)?'optional':k==='sidea'?'required':'0'}"></div>`;
 openSheet(`<h2>${ex?'Edit':'Add'} ${/^[aeiou]/i.test(cat.name)?'an':'a'} <em>${cat.name.toLowerCase()}</em> choice</h2>
 <div class="f">Title<input id="fT" value="${title}"></div>
 <div class="two">${Object.keys(t.f).map(inp).join('')}
 <div class="f">Starts<select id="fS">${monthOpts(ex?ex.start:(presetStart??t.start))}</select></div></div>
 <p class="note" id="fErr" style="display:none;color:var(--ink)"></p>
 ${t.note?`<p class="note">${t.note}</p>`:''}
 <div class="btns" style="margin-top:14px"><button class="btn" id="fSave">Save</button><button class="btn pri" id="fPut">Put on my path</button></div>`,()=>{
 const read=()=>{const o={};sheet.querySelectorAll('[data-k]').forEach(i=>{if(i.dataset.s)o[i.dataset.k]=i.value;else{const v=parseFloat(i.value);o[i.dataset.k]=isNaN(v)?0:v}});return o};
 // fields tied to another field show only for its answer; "Side job" needs its amount (the twin's typical student earnings are not in the reference data yet)
 const sync=()=>{const o=read();sheet.querySelectorAll('[data-when]').forEach(e=>{const[k,v]=e.dataset.when.split('=');e.style.display=o[k]===v?'':'none'});
  const side=t.check&&o.whl==='side'&&!(+o.sidea>0);$('fErr').style.display=side?'':'none';if(side)$('fErr').textContent='Typical student earnings will be filled in here once the twin has them.'};
 sheet.querySelectorAll('[data-k]').forEach(i=>{i.oninput=sync;i.onchange=sync});sync();
 const ok=()=>{const m=t.check&&t.check(read());if(m){$('fErr').textContent=m;$('fErr').style.display='';const bad=sheet.querySelector(m.startsWith('Enter what')?'[data-k=sidea]':m.startsWith('Enter the')?'[data-k=redp]':'[data-k=sem]');if(bad)bad.focus()}return!m};
 const save=()=>{const c=ex||{id:'c'+uid++,cat:cid,tpl:tid,ic:t.ic};c.title=$('fT').value.trim()||title;c.f=read();c.start=+$('fS').value;if(!ex)choices.push(c);return c};
 $('fSave').onclick=()=>{if(!ok())return;save();update();openCat(cid)};
 $('fPut').onclick=()=>{if(!ok())return;const c=save();commit(c.id)}})}

// 4 · a choice on the path (or saved): what the twin says, and the "what happens after?" fork
function openChoice(id){const c=C(id),on=committed[slot(c)]===id,t=TPL[c.tpl];
 const fork=t.fork&&c.f.dur>0,inv=c.tpl==='etf';
 openSheet(`<h2>${c.title}</h2><p class="lead">${summ(c)} · from ${lab(c.start)}</p>
 <div class="plain" id="pl">${WAIT}</div>
 <div id="wc"></div>
 <div id="imp"></div>
 ${t.note&&!inv?`<p class="note">${t.note}</p>`:''}
 ${inv?invHTML(c):''}
 ${fork?forkHTML(c):''}
 ${hooks.choice.map((_,i)=>`<div data-hk="c${i}"></div>`).join('')}
 <div id="hw"></div>
 <div class="vlinks"><button data-ov="money">Money<small>where the money goes</small></button><button data-ov="range">Range<small>what drives the range</small></button></div>
 <div class="btns" style="margin-top:14px">${on?`<button class="btn" id="oOff">Take off my path</button>`:`<button class="btn pri" id="oOn">Put on my path</button>`}<button class="btn" id="oEd">Edit</button></div>`,()=>{
 if($('oOn'))$('oOn').onclick=()=>commit(id);
 if($('oOff'))$('oOff').onclick=()=>{delete committed[slot(c)];closeSheet();update();toast(`${c.title} is off your path.`)};
 $('oEd').onclick=()=>openForm(c.cat,c.tpl,id);
 sheet.querySelectorAll('[data-ov]').forEach(b=>b.onclick=()=>{closeSheet();openView(b.dataset.ov,c.id)});
 hooks.choice.forEach((h,i)=>h(sheet.querySelector(`[data-hk="c${i}"]`),c,{without:baseEvs(slot(c)),with:evsWith(c)}));
 howHTML(c);
 const list=[baseEvs(slot(c)),evsWith(c)];if(fork)MKT.forEach((k,i)=>list.push([...baseEvs(slot(c)),...evOf(c,i)]));
 forSheet(list,r=>{$('pl').innerHTML=plain(c,r[0],r[1]);if(fork)paintFork(c,r.slice(2))});
 // the full answer for the same two lists (shared with the Money and Range views): impact chart, and what the ETF plan really invests
 {const my=sheetSeq;busy(true);runDetailed([baseEvs(slot(c)),evsWith(c)]).then(d=>{if(my!==sheetSeq)return;drawChanges(c,d);drawImpact(c,d,on);if(inv)drawInv(c,d)},
   e=>{if(my===sheetSeq){$('imp').innerHTML='';if(inv&&$('itx'))$('itx').textContent='The twin couldn’t give the full answer for this plan.'}}).finally(()=>busy(false))}})}
// plan 11 R12: why a choice changes the outcome. The choice's own events cut time into phases (start, end of the
// studies, a job after); per phase the twin's expected path with and without it, a typical month in the phase's
// first year: the lines that change most, before → after, and what is left over. Same cached answer as the chart.
function phasesOf(c){const ev=evOf(c).filter(e=>e.start<N),st=ev.find(e=>e.template==='start_studies'),
  sEnd=st&&+st.params.duration_semesters?st.start+6*st.params.duration_semesters:null,cuts=new Set([c.start]);
 ev.forEach(e=>{if(e.start>c.start)cuts.add(e.start)});if(sEnd!=null&&sEnd<N)cuts.add(sEnd);
 const L=[...cuts].sort((a,b)=>a-b);
 return L.slice(0,2).map((a,i)=>{const b=Math.min(L[i+1]??N,N);
  const name=st&&a===st.start?'While studying':sEnd!=null&&a>=sEnd?'After the degree':i?'From '+lab(a):'Once it starts';
  const when=b<N&&L[i+1]!=null?`${lab(a)} – ${lab(b-1)}`:`from ${lab(a)}`;
  return{name,when,from:a,to:Math.min(b,a+12)}})}
const lineMap=b=>{const ep=b&&b.expected_path;if(!ep)return null;const at=new Map(ep.months.map((m,i)=>[m,i]));
 return{at,items:new Map((ep.line_items||[]).map(i=>[i.item_id.replace(/:b\d+e(\d+)$/,':e$1'),i]))}};
function drawChanges(c,d){const box=$('wc');if(!box)return;const A=lineMap(d.branches[0]),B=lineMap(d.branches[1]);if(!A||!B){box.innerHTML='';return}
 const avg=(M,it,a,b)=>{if(!it)return 0;let s=0,n=0;for(let m=a;m<b;m++){const i=M.at.get(ym(m));if(i!=null){s+=it.values[i]||0;n++}}return n?s/n:0};
 const left=(M,a,b)=>{let s=0;M.items.forEach(it=>{const v=avg(M,it,a,b);if(it.direction==='in'&&it.class!=='balance_flow')s+=v;else if(it.direction==='out')s-=v});return s};
 const amt=v=>Math.abs(v)<5?'0':fmt(v).replace('CHF ','');
 const blocks=phasesOf(c).map(p=>{const keys=new Set([...A.items.keys(),...B.items.keys()]);
  const rows=[...keys].map(k=>{const a=avg(A,A.items.get(k),p.from,p.to),b=avg(B,B.items.get(k),p.from,p.to),it=B.items.get(k)||A.items.get(k);return{it,a,b,d:Math.abs(b-a)}})
   .filter(r=>r.d>=20).sort((x,y)=>y.d-x.d).slice(0,3);
  if(!rows.length)return'';
  const la=left(A,p.from,p.to),lb=left(B,p.from,p.to),y=ym(Math.min(N-1,p.from+6)).slice(0,4);
  return `<div class="wcp"><p class="para"><b>${p.name}</b> <span class="dl">${p.when}</span> <button class="wcy" data-y="${y}">in Money ›</button></p>
   <table class="sb wct">${rows.map(r=>`<tr><td>${r.it.label}</td><td>${amt(r.a)} → <b${r.it.class==='balance_flow'&&r.it.direction==='in'&&r.b>r.a?' style="color:#E60000"':''}>${amt(r.b)}</b></td></tr>`).join('')}
   <tr class="wcn"><td>Left over a month</td><td>${amt(la)} → <b style="color:${lb<la-5?'#E60000':'#111'}">${amt(lb)}</b></td></tr></table></div>`}).filter(Boolean);
 box.innerHTML=blocks.length?`<h4>What changes</h4><p class="note wcl">CHF a month, a typical month in the first year of each phase: without → with it.</p>${blocks.join('')}`:'';
 box.querySelectorAll('[data-y]').forEach(b=>b.onclick=()=>{S.viewYear=b.dataset.y;closeSheet();openView('money',c.id)})}
// how the twin models the choice: the effects its event catalogue lists for each event the choice sends (no numbers)
let catP=null;const catalogEvents=()=>catP||(catP=api('/catalog/events').then(d=>new Map((d.templates||[]).map(t=>[t.id,t]))).catch(()=>{catP=null;return new Map()}));
async function howHTML(c){const box=$('hw');if(!box)return;const my=sheetSeq,cat=await catalogEvents();if(my!==sheetSeq||!box.isConnected)return;
 const ids=[...new Set(evOf(c).map(e=>e.template))].filter(t=>cat.has(t));if(!ids.length)return;
 const phd=evOf(c).some(e=>e.params&&e.params.level==='phd'),fit=e=>phd||!/phd|doctoral/i.test(e);   // the doctoral-salary effect only for a PhD
 box.innerHTML=`<button class="opt" id="hwB"><b>How the twin models this</b><span>Show</span><small>What each part of this choice changes in the simulation</small></button>
 <div id="hwC" hidden>${ids.map(t=>{const x=cat.get(t);return `<p class="para"><b>${x.label}</b></p>${(x.effects||[]).filter(fit).map(e=>`<p class="note hwe">${e}</p>`).join('')}`}).join('')}</div>`;
 $('hwB').onclick=()=>{const x=$('hwC');x.hidden=!x.hidden;$('hwB').querySelector('span').textContent=x.hidden?'Show':'Hide'}}
// impact on net worth (plan 11 R11): with it minus without it, median, around a zero line; where it starts and where it breaks even
function drawImpact(c,d,on){const box=$('imp');if(!box)return;
 const[a,b]=d.branches.map(x=>x&&mapBranch(x,d.res));if(!a||!b||a.blank||b.blank||b.nw.q50.every((v,m)=>Math.abs(v-a.nw.q50[m])<50)){box.innerHTML='';return}   // nothing to show when the choice doesn't move net worth
 const diff=b.nw.q50.map((v,m)=>v-a.nw.q50[m]),sg=v=>(v<-.5?'−':'+')+fmt(Math.abs(v)),end=lab(N-1);
 const be=((d.branches[1].summary||{}).break_even||{}).month,bm=be&&be>ym(c.start)?mOf(be):null;
 const p=((d.branches[1].summary||{}).delta_vs_reference||{}).p_better_than_reference,n=p==null?null:Math.round(p*10);
 box.innerHTML=`<div class="legend"><span><i style="border-color:#111"></i>Net worth with it minus without it, typical case</span></div>
  <div class="fig"><svg id="imc" viewBox="0 0 330 150"></svg></div><div class="readout" id="imr"></div>
  ${n==null?'':`<p class="para">Better off by ${end} in ${n<=0?'fewer than 1':n>=10?'more than 9':n} of 10 futures.</p>`}`;
 const marks=[{m:c.start,label:'Starts',s:0,col:'#111'}];if(bm!=null)marks.push({m:bm,label:'Break-even',col:'#E60000',pos:'bottom',s:0});
 chart($('imc'),[{q:{q50:diff},col:'#111',name:'Difference'}],[],{diff:true,ro:$('imr'),roStart:N-1,last:N-1,marks,spans:studySpans(c),
  roText:m=>`<b>${lab(m)}</b>: <span style="color:${diff[m]<-.5?'#E60000':'#111'}">${sg(diff[m])}</span>`})}
// in plain words: net worth with vs without, the biggest goal change, and anything new the twin warns about
function plain(c,wo,w){if(!wo||!w)return'Your twin can’t be reached, and there’s no saved answer for this choice yet.';
 const m=Math.min(N-1,c.start+(c.f.dur||12)),d=w.nw.q50[m]-wo.nw.q50[m],e=w.nw.q50[N-1]-wo.nw.q50[N-1];
 let s=Math.abs(d)<50&&Math.abs(e)<50?`With <b>${c.title}</b> your net worth typically stays the same as without it.`:`With <b>${c.title}</b> your net worth is typically <b>${fmt(Math.abs(d))} ${d>=0?'higher':'lower'}</b> by ${lab(m)} than without it, and ${fmt(Math.abs(e))} ${e>=0?'higher':'lower'} by ${lab(N-1)}.`;
 let best=null;activeGoals().forEach(g=>{const a=gp(wo,g),b=gp(w,g);if(a==null||b==null)return;if(!best||Math.abs(b-a)>Math.abs(best.b-best.a))best={g,a,b}});
 if(best&&Math.round((best.b-best.a)*100))s+=` ${best.g.name}: ${pc(best.a)} → ${pc(best.b)}.`;
 if(TPL[c.tpl].fork&&c.f.dur)s+=` After the sublet there’s a ${pc(MKT[2].p)} chance your next room costs ${fmt(MKT[2].rent)}.`;
 const seen=new Set(wo.warn.map(x=>x.code)),nw=w.warn.filter(x=>!seen.has(x.code));
 // a scenario the twin flags (e.g. a purchase that fails the bank's checks): say so first, one reason per line
 const bad=w.status&&w.status!=='ok';
 if(bad){const dates=t=>String(t).replace(/\b(20\d\d)-(\d\d)\b/g,x=>lab(mOf(x)));
  const why=w.msgs.map(x=>x.message||x).filter(x=>!/capped at the 99\.9th|check passed/.test(x));
  s=`<b>This doesn’t work out as set up.</b> The twin still shows the path, and says why:${(why.length?why:['The twin flagged this scenario: '+w.status]).map(x=>`<small class="wn">${dates(x)}</small>`).join('')}<span style="display:block;margin-top:10px">${s.replace(/^With /,'If you went ahead anyway, with ')}</span>`}
 const skip=bad?new Set(['DOWN_PAYMENT_CASH_SHORT']):new Set();   // the reasons above already say it
 if(nw.length)s+=[...new Set(nw.filter(x=>!skip.has(x.code)).map(say))].map(x=>`<small class="wn">${x}</small>`).join('');
 return s}
// the twin's warning codes in plain words; anything unknown is shown as the twin wrote it
const SAY={REFERENCE_FALLBACK:'Some figures aren’t available for your city or canton, so the twin uses Swiss averages.',
 CREDIT_LIMIT_REACHED:'Your cash reaches your CHF 10,000 credit limit. The twin counts any extra spending as a funding gap (like family support or a study loan).'};
const say=w=>SAY[w.code]||w.message;
function invHTML(c){return `<h4>What the twin invests</h4>
 <div id="ichw"><div class="legend"><span><i style="border-color:#9b9b9b;border-top-style:dashed"></i>Moved into investments</span><span><i style="border-color:#E60000"></i>Worth (90% of futures shaded)</span></div>
 <div class="fig"><svg id="ich" viewBox="0 0 330 170"></svg></div><div class="readout" id="iro"></div></div><p class="para" id="itx">${WAIT}</p>
 <p class="note" id="isrc"></p>`}
// money the twin moved from cash into investments, month by month, cumulative: the expected path's "Saving moved to investments" line item
const movedOf=br=>{const it=((br&&br.expected_path||{}).line_items||[]).find(l=>l.class==='balance_flow'&&/moved to investments/i.test(l.label)),out=[];let t=0;
 for(let m=0;m<N;m++){t+=it&&it.values[m]||0;out.push(t)}return{cum:out,it}};
async function drawInv(c,d){if(!$('ich'))return;
 const[a,b]=d.branches.map(x=>x&&mapBranch(x,d.res));if(!a||!b||b.blank){$('itx').textContent='No answer from the twin.';return}
 const L=N-1,sub=k=>b.inv[k].map((v,m)=>v-a.inv[k][m]),inv={q10:sub('q10'),q50:sub('q50'),q90:sub('q90')}   // the plan's part: investments with it minus without it, at the same level of the 1,000 futures;
 const mw=movedOf(d.branches[0]).cum,mb=movedOf(d.branches[1]),moved=mb.cum.map((v,m)=>v-mw[m]),M=moved[L],planned=c.f.amt*(N-c.start);
 if(M<1)$('ichw').remove();else chart($('ich'),[{q:{q10:moved,q50:moved,q90:moved},col:'#9b9b9b',dash:'4 3',name:'Moved in',thin:true},{q:inv,col:'#E60000',name:'Worth'}],[],{band:true,last:L,ro:$('iro'),roStart:L});
 // the twin moves cash into investments only when cash is above the emergency buffer plus the monthly amount (engine rule, shown in the line item)
 const bin=mb.it&&mb.it.segments.flatMap(s=>s.inputs).find(i=>/emergency buffer/i.test(i.name)),buf=bin?bin.value:PROF&&PROF.preferences&&PROF.preferences.emergency_buffer_chf,
  need=buf!=null?` once you have more than <b>${fmt(buf+c.f.amt)}</b> in cash (${buf?`emergency buffer ${fmt(buf)} plus `:''}the ${fmt(c.f.amt)} a month)`:' once your cash is above your emergency buffer plus the monthly amount',
  low=buf?'below your buffer':'too low';
 let t=M<1?`By ${lab(L)} the twin has moved <b>nothing</b> into investments.`
  :`By ${lab(L)} the twin has moved <b>${fmt(M)}</b> into investments${M<planned*.95?` of the ${fmt(planned)} you planned`:''}. With returns they’re typically worth <b>${fmt(inv.q50[L])}</b>; in a bad case (1 in 10) ${fmt(inv.q10[L])}.`;
 if(M<planned*.9)t+=M<1?` Your cash stays ${low}, so the twin doesn’t invest. It starts${need}.`
  :` Your cash is ${low} in some months, so the twin invests less than planned. It moves money${need}.`;
 $('itx').innerHTML=t;
 // style and where its returns come from, as the twin states them
 const risk=c.f.style||'medium',as=d.res.assumptions||[],mean=as.find(x=>x.name==='portfolio return, '+risk+' risk (mean)'),sd=as.find(x=>x.name==='portfolio return, '+risk+' risk (sd)'),
  sty=((FIELDS.style[2]||[]).find(o=>o.value===risk)||{}).label||risk,src=mean&&mean.source_id,info=src&&await getSource(src);
 if($('isrc'))$('isrc').innerHTML=`${sty} style${mean?`: ${(mean.value*100).toFixed(1)}% a year on average${sd?`, ± ${(sd.value*100).toFixed(1)}%`:''}`:''}${info?`, from ${srcLink(src,info.provider+': '+String(info.dataset_title).replace(/,\s*Table.*$/,''),mean.source_note)}`:''}. Past returns are no promise. Not investment advice.`;
 if($('isrc'))wireSrc($('isrc'),()=>openChoice(c.id))}
function forkHTML(c){const end=c.start+c.f.dur;
 return `<h4>What happens after ${lab(end)}?</h4>
 <p class="para">The sublet ends after ${c.f.dur} months. Then your next room could cost:</p>
 <div class="fig"><svg viewBox="0 0 330 140" id="fork" fill="none" stroke-linecap="round"></svg></div>
 <div id="fkRows">${MKT.map(k=>`<div class="outc"><b>${k.name} · ${pc(k.p)}</b><span>${fmt(k.rent)}/mo</span><span style="grid-column:1/-1">${WAIT}</span></div>`).join('')}</div>
 <p class="note">Line width shows how likely each outcome is. The twin simulates each outcome separately. The three rents and their chances are illustrative placeholders until Zurich room-market statistics are in the reference data.</p>`}
function paintFork(c,rs){drawFork();const box=$('fkRows');if(!box)return;
 box.innerHTML=MKT.map((k,i)=>{const r=rs[i];return `<div class="outc"><b>${k.name} · ${pc(k.p)}</b><span>${fmt(k.rent)}/mo</span><span style="grid-column:1/-1">${r?`Net worth ${lab(N-1)}: ${fmt(r.nw.q50[N-1])}${activeGoals().map(g=>' · '+g.name+' '+pc(gp(r,g))).join('')}`:'No answer from the twin'}</span></div>`}).join('')}
function drawFork(){const s=$('fork');if(!s)return;const ys=[28,70,112];
 let h=`<path class="ink" d="M10 70H110" stroke="#111" stroke-width="3"/><text x="10" y="58" font-size="11" fill="#6b6b6b">sublet</text>`;
 MKT.forEach((k,i)=>{h+=`<path class="ink" d="M110 70C150 70 150 ${ys[i]} 200 ${ys[i]}" stroke="${i===2?'#E60000':i===0?'#111':'#9b9b9b'}" stroke-width="${2+k.p*18}"/>
  <text x="210" y="${ys[i]-2}" font-size="12" font-weight="600" fill="#111">${k.name}</text><text x="210" y="${ys[i]+12}" font-size="11" fill="#6b6b6b">${pc(k.p)} · ${fmt(k.rent)}</text>`});
 s.innerHTML=h;s.querySelectorAll('.ink').forEach((p,i)=>{p.setAttribute('pathLength','1');if(!reduce){p.style.setProperty('--delay',(.15+i*.18)+'s');p.parentNode.classList.add('drawing')}})}

// 5 · goals: edit, place on the path, see what it costs the others
function openGoalForm(cid,editId){const g=editId?G(editId):null;
 const presets=[['New laptop','course',2000,2027,'spend','other'],['Travel','plane',3000,2028,'spend','travel'],['Car','car',15000,2030,'spend','car'],['Emergency savings','shield',3000,2028,'save','emergency_fund'],['Something else','flag',2000,2028,'spend','other']];
 const pr=presets[0].slice();if(presetStart!=null)pr[3]=2027+Math.floor(presetStart/12);
 let ic=g?g.ic:pr[1],kind=g?g.kind:pr[4],ty=g?g.type:pr[5];
 openSheet(`<h2>${g?'Edit goal':'Add a <em>goal</em>'}</h2>
 ${g?'':`<div class="grid" style="margin-bottom:6px">${presets.map((p,i)=>`<button class="tile ${i?'':'mine'}" data-p="${i}">${icon(p[1])}<b>${p[0]}</b></button>`).join('')}</div>`}
 <div class="f">What happens to the money?<div class="chips"><button data-kd="save">Save and keep<small>like an emergency fund</small></button><button data-kd="spend">Save then buy<small>the money gets spent</small></button></div></div>
 <div class="f">Name<input id="gN" value="${g?g.name:pr[0]}"></div>
 <div class="two"><div class="f">Amount <em>CHF</em><input id="gA" type="number" step="500" value="${g?Math.round(g.target):pr[2]}"></div>
 <div class="f">By<select id="gY">${Array.from({length:10},(_,i)=>2027+i).map(y=>`<option ${y===(g?2027+Math.floor(g.due/12):pr[3])?'selected':''}>${y}</option>`).join('')}</select></div></div>
 <p class="note" id="gNote"></p>
 <button class="btn pri wide" id="gSave">Save goal</button>`,()=>{
 const paint=()=>{sheet.querySelectorAll('[data-kd]').forEach(b=>b.classList.toggle('on',b.dataset.kd===kind));
  $('gNote').textContent=kind==='spend'?'You save up first, then spend it: the money leaves your path the month after, so goals after it feel the cost.':'The money stays yours. The twin checks how likely you are to have it in cash and investments by then.'};
 sheet.querySelectorAll('[data-kd]').forEach(b=>b.onclick=()=>{kind=b.dataset.kd;paint()});
 sheet.querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{const p=presets[+b.dataset.p];ic=p[1];kind=p[4];ty=p[5];$('gN').value=p[0];$('gA').value=p[2];$('gY').value=p[3];sheet.querySelectorAll('[data-p]').forEach(x=>x.classList.toggle('mine',x===b));paint()});
 paint();
 $('gSave').onclick=()=>{const name=$('gN').value.trim()||'Goal',amt=+$('gA').value||1000,due=decOf(+$('gY').value);
  const before=Object.fromEntries(activeGoals().map(x=>[x.id,V.g[x.id]&&V.g[x.id].p])),e0=endNW();let it=g;
  if(g){g.name=name;g.target=amt;g.due=due;if(g.kind!==kind){g.kind=kind;g.skip=false}}
  else{const ex=goals.find(x=>x.name===name&&!x.on);if(ex){ex.on=true;ex.target=amt;ex.due=due;ex.kind=kind;ex.skip=false;it=ex}else goals.push(it={id:'g'+uid++,name,ic,kind,type:ty,target:amt,due,on:true,placed:null})}
  syncPlaced();if(!g&&it.placed!=null)justPlaced=it.id;closeSheet();
  update().then(()=>toast(`Goal saved: ${name}, ${fmt(amt)} by ${$('gY').value}${it.placed!=null?`, spent in ${lab(it.placed)}`:` (${kind==='save'?'save and keep':'save then buy'})`}.${changeText(before,e0)}`))}})}

// what it takes: the smallest extra monthly amount (from a short list) that lifts a goal to 60%; one request, eight scenarios
const AMTS=[100,200,300,500,800,1200,1600,2000];
const extraEvs=a=>[...baseEvs(),{...rc('Save more','new_item',a,{dir:'in'}),start:0}];

function openGoal(id){const g=G(id),v=V.g[id]||{},[st,txt]=goalState(g),spend=g.kind==='spend';syncPlaced();
 // R14: a purchase on the path shows what it costs the goals after it (a run without it); one kept as a target only shows what buying it would cost
 const bought=spend&&g.placed!=null,placing=spend&&g.skip&&g.due+1<N,at=bought?g.placed:placeAt(g),later=activeGoals().filter(x=>x!==g&&x.due>=at),helping=!ok(v.p);
 const months=!spend&&g.type==='emergency_fund'&&P.spend?` It covers <b>${(g.target/P.spend).toFixed(1)} months</b> of your usual spending if your income stops.`:'';
 openSheet(`<h2>${g.name}</h2><p class="lead">${spend?`Save up ${fmt(g.target)} by ${lab(g.due)}, then ${bought?'spend it in '+lab(g.placed):g.skip?'decide (not spent on your path for now)':'spend it after '+lab(g.due)}`:`Have ${fmt(g.target)} by ${lab(g.due)} and keep it`}.${months}</p>
 <div class="row" style="align-items:center;justify-content:flex-start;gap:14px"><span class="big">${pc(v.p)}</span><span class="para" style="margin:0">chance to ${spend?'afford it':'have it'} on time<br><b>${txt}</b></span></div>
 <p class="note">The twin counts your cash and investments (today ${fmt(P.liq0)}).</p>
 ${helping?`<div class="plain" id="gHelp">${WAIT}</div>`:''}
 <div class="fig"><svg id="gch" viewBox="0 0 330 170"></svg></div>
 <p class="note">Cash and investments across 1,000 simulated futures; the grey band holds 90% of them. Conditional outcomes, not a forecast.</p>
 ${hooks.goal.map((_,i)=>`<div data-hk="g${i}"></div>`).join('')}
 ${bought||placing?`<h4>${bought?'What buying it costs your other goals':'If you buy it in '+lab(at)}</h4><div id="gPrev">${WAIT}</div>`:''}
 <div class="btns" style="margin-top:14px">${bought?`<button class="btn" id="gUn">Don’t buy it (keep as a target only)</button>`:placing?`<button class="btn pri" id="gPl">Buy it after all</button>`:''}<button class="btn" id="gEd">Edit goal</button></div>`,()=>{
 hooks.goal.forEach((h,i)=>h(sheet.querySelector(`[data-hk="g${i}"]`),g));
 if(V.base)chart($('gch'),[{q:V.base.liq,col:'#111',dash:'4 3',name:'Cash and investments'}],[g],{band:true});
 if($('gPl'))$('gPl').onclick=()=>placeGoal(id);
 if($('gUn'))$('gUn').onclick=async()=>{const before=Object.fromEntries(activeGoals().map(x=>[x.id,V.g[x.id]&&V.g[x.id].p])),e0=endNW();
  g.skip=true;closeSheet();await update();toast(`${g.name} stays a target: the money is not spent on your path.${changeText(before,e0)}`)};
 $('gEd').onclick=()=>openGoalForm(null,id);
 const list=[];if(bought){g.skip=true;list.push(baseEvs());g.skip=false;syncPlaced()}
 else if(placing)list.push([...baseEvs(),{template:'one_off',start:at,label:g.name,params:{label:g.name,amount_chf:Math.round(g.target),direction:'out'}}]);
 if(helping)AMTS.forEach(a=>list.push(extraEvs(a)));
 if(list.length)forSheet(list,r=>{let i=0;
  if(bought||placing){const o=r[i++],row=(n,a,b,d)=>`<div class="outc"><b>${n}</b><span>${a} → ${b}${d}</span></div>`;
   // without → with the purchase: for one on the path the run without it comes first, for one not on the path the current state does
   const pr=x=>{const cur=V.g[x.id]&&V.g[x.id].p,alt=gp(o,x),[a,b]=bought?[alt,cur]:[cur,alt],d=a!=null&&b!=null?Math.round((b-a)*100):0;return row(x.name,pc(a),pc(b),d?` (${d>0?'+':''}${d})`:'')};
   const n0=V.base&&V.base.nw.q50[N-1],n1=o&&o.nw?o.nw.q50[N-1]:null,[na,nb]=bought?[n1,n0]:[n0,n1];
   $('gPrev').innerHTML=(later.length?later.map(pr).join(''):`<p class="note">No goal of yours comes after ${lab(at)}, so buying it changes no other goal.</p>`)
    +(na!=null&&nb!=null?row('Net worth '+lab(N-1),kf(na),kf(nb),''):'')+`<p class="note">Without it → with it, typical case for net worth. Goals before ${lab(at)} don’t change.</p>`}
  if(helping){const rs=r.slice(i),k=rs.findIndex(x=>ok(gp(x,g)));
   $('gHelp').innerHTML=k>=0?`To get to 60%: save <b>${fmt(AMTS[k])} more a month</b> from ${lab(0)}.<button class="btn wide" id="gSm" style="margin-top:8px">Add “Save ${fmt(AMTS[k])} more” to my path</button>`
    :`Even ${fmt(AMTS[AMTS.length-1])} more a month doesn’t get this to 60% by ${lab(g.due)} (${pc(gp(rs[rs.length-1],g))}). Try a later date, a smaller amount, or a bigger change like a job.`;
   if($('gSm'))$('gSm').onclick=()=>{const s=AMTS[k],c={id:'c'+uid++,cat:'life',tpl:'save',ic:'invest',title:`Save ${fmt(s)} more`,f:{amt:s},start:0};choices.push(c);commit(c.id)}}})})}

// a spending habit from the bank data: what if you cut it?
function openHabit(id){const h=P.habits.find(x=>x.id===id),keep=h.cut,opts=[0,.25,.5];
 const list=opts.map(x=>{h.cut=x;const e=baseEvs();return e});h.cut=keep;
 openSheet(`<h2>${h.name}</h2><p class="lead">${fmt(h.amt)} a month on average, from your account.</p>
 <p class="para">What if you spent less on this from ${lab(0)}?</p><div id="hOpts">${WAIT}</div>
 <p class="note">From your own transactions over the last ${(PROF&&PROF.history&&PROF.history.months_used)||24} months.</p>`,()=>
 forSheet(list,res=>{const end=r=>r?r.nw.q50[N-1]:null,e0=end(res[0]);
  $('hOpts').innerHTML=opts.map((x,i)=>{const r=res[i],de=r&&e0!=null?end(r)-e0:0;
   return `<button class="opt ${keep===x?'on':''}" data-cut="${x}"><b>${x?'Cut by '+x*100+'%':'Keep as is'}</b><span>${x?'save '+fmt(h.amt*x)+'/mo':fmt(h.amt)+'/mo'}</span><small>${x&&r?`Net worth ${lab(N-1)} ${de>=0?'+':'−'}${fmt(Math.abs(de)).replace('CHF ','CHF ')} · `:''}${activeGoals().map(g=>{const a=gp(res[0],g),b=gp(r,g);return g.name+' '+(x&&a!=null&&b!=null&&Math.round((b-a)*100)?pc(a)+' → '+pc(b):pc(b))}).join(' · ')}</small></button>`}).join('');
  sheet.querySelectorAll('[data-cut]').forEach(b=>b.onclick=()=>{h.cut=+b.dataset.cut;closeSheet();update();
   toast(h.cut?`<b>${h.name}</b>: cutting ${h.cut*100}% saves ${fmt(h.amt*h.cut)} a month.`:`<b>${h.name}</b> is back as it was.`)});
  // the twin may already cut flexible spending (for example once cash reaches the credit limit): then say so instead of showing no change
  if(res[2]&&e0!=null&&Math.abs(end(res[2])-e0)<h.amt*.5*12)$('hOpts').insertAdjacentHTML('beforeend',`<p class="plain">Cutting this barely changes your numbers: your twin already expects you to spend much less on ${h.name.toLowerCase()} once your cash reaches your credit limit.</p>`)}))}

const endNW=()=>V.base?V.base.nw.q50[N-1]:null;
function changeText(before,e0){const ch=activeGoals().map(x=>{const a=before[x.id],b=V.g[x.id]&&V.g[x.id].p;if(a==null||b==null)return null;const d=Math.round((b-a)*100);return d?`${x.name} ${pc(a)} → ${pc(b)}`:null}).filter(Boolean);
 const e1=endNW();if(e0!=null&&e1!=null&&Math.abs(e1-e0)>=100)ch.unshift(`Net worth ${lab(N-1)}: ${kf(e0)} → ${kf(e1)}`);return ch.length?' '+ch.join(' · ')+'.':''}
async function placeGoal(id){const g=G(id),before=Object.fromEntries(activeGoals().map(x=>[x.id,V.g[x.id]&&V.g[x.id].p])),e0=endNW();
 g.skip=false;syncPlaced();justPlaced=g.id;closeSheet();await update();
 walkTo(yOfM(g.placed));toast(`<b>${g.name}</b>: bought in ${lab(g.placed)}.${changeText(before,e0)}`)}
async function commit(id,fromCompare){const c=C(id),before=Object.fromEntries(activeGoals().map(x=>[x.id,V.g[x.id]&&V.g[x.id].p])),e0=endNW();
 committed[slot(c)]=id;if(fromCompare)compare=null;justPlaced=id;closeSheet();await update();walkTo(yOfM(c.start)+.05);
 toast(`<b>${c.title}</b> is on your path.${changeText(before,e0)}`)}

// 6 · compare mode
function startCompare(ids){compare=ids;ticked=[];closeSheet();update();follow(TODAY,true)}
$('cExit').onclick=()=>{compare=null;update()};
$('cChart').onclick=()=>openCompare();
function openCompare(gid){if(!V.c)return;const[a,b]=V.c,gs=activeGoals();
 const focus=gid?G(gid):null;
 const sentence=g=>{const pa=a.g[g.id],pb=b.g[g.id];if(pa==null||pb==null)return `${g.name}: no answer from the twin.`;const d=Math.round((pa-pb)*100);
  return d===0?`${g.name}: about the same with both (${pc(pa)}).`:`${g.name}: ${pc(Math.max(pa,pb))} with ${d>0?a.c.title:b.c.title}, ${Math.abs(d)} points more than with ${d>0?b.c.title:a.c.title}.`};
 const e=(x)=>x.q.q50[N-1],de=e(a)-e(b);
 openSheet(`<h2>${focus?focus.name+': why the numbers differ':'Your two choices'}</h2>
 <div class="legend"><span><i style="border-color:#111"></i>${a.c.title}</span><span><i style="border-color:#E60000"></i>${b.c.title}</span><span><i style="border-color:#9b9b9b;border-top-style:dashed"></i>Now</span></div>
 <div class="fig"><svg id="cch" viewBox="0 0 330 190"></svg></div>
 <div class="readout" id="ro">Move over the chart to read the months.</div>
 <label class="tog"><input type="checkbox" id="band"> Show the range of possible futures</label>
 <h4>Net worth by ${lab(N-1)}</h4>
 <table class="sb"><tr><th></th><th>Now</th><th>${a.c.title}</th><th style="color:#E60000">${b.c.title}</th></tr>
 <tr><td><b>Typical</b><span class="dl">90% of futures in between</span></td><td>${kf(V.bq.q50[N-1])}<span class="dl">${kf(V.bq.q10[N-1])} to ${kf(V.bq.q90[N-1])}</span></td><td><b>${kf(a.q.q50[N-1])}</b><span class="dl">${kf(a.q.q10[N-1])} to ${kf(a.q.q90[N-1])}</span></td><td style="color:#E60000"><b>${kf(b.q.q50[N-1])}</b><span class="dl">${kf(b.q.q10[N-1])} to ${kf(b.q.q90[N-1])}</span></td></tr></table>
 <h4>Chance to reach each goal on time</h4>
 <table class="sb"><tr><th>Goal</th><th>Now</th><th>${a.c.title}</th><th style="color:#E60000">${b.c.title}</th></tr>
 ${gs.map(g=>`<tr${focus===g?' style="background:#f4f4f4"':''}><td><b>${g.name}</b><span class="dl">${fmt(g.target)} by ${lab(g.due)}</span></td><td>${pc(V.g[g.id].p)}</td><td><b>${pc(a.g[g.id])}</b></td><td style="color:#E60000"><b>${pc(b.g[g.id])}</b></td></tr>`).join('')}</table>
 <h4>In plain words</h4><p class="para">By ${lab(N-1)}, ${de>=0?a.c.title:b.c.title} typically leaves your net worth ${fmt(Math.abs(de))} higher.</p>${(focus?[focus]:gs).map(g=>`<p class="para">${sentence(g)}</p>`).join('')}
 ${[a,b].map(x=>TPL[x.c.tpl].fork&&x.c.f.dur?`<p class="para">${x.c.title} is a ${x.c.f.dur}-month sublet; this line assumes a typical next room. <a href="#" data-fk="${x.c.id}">What happens after?</a></p>`:'').join('')}
 ${[a,b].filter(x=>x.o.text&&x.o.text.headline).map(x=>`<p class="note"><b>${x.c.title}:</b> ${x.o.text.headline}</p>`).join('')}
 ${hooks.compare.map((_,i)=>`<div data-hk="k${i}"></div>`).join('')}
 <p class="note">Each line is the typical (median) net worth across 1,000 simulated futures from your twin. Conditional outcomes, not a forecast.</p>
 <div class="btns" style="margin-top:12px"><button class="btn" data-pick="0">Choose ${a.c.title}</button><button class="btn" data-pick="1" style="border-color:#E60000;color:#E60000">Choose ${b.c.title}</button></div>`,()=>{
 const paint=()=>chart($('cch'),[{q:V.bq,col:'#9b9b9b',dash:'4 3',name:'Now',thin:true},{q:a.q,col:'#111',name:a.c.title},{q:b.q,col:'#E60000',name:b.c.title}],[],{band:$('band').checked,ro:$('ro'),last:N-1});
 paint();$('band').onchange=paint;
 hooks.compare.forEach((h,i)=>h(sheet.querySelector(`[data-hk="k${i}"]`),{now:baseEvs(),a:evsWith(a.c),b:evsWith(b.c),ca:a.c,cb:b.c}));
 sheet.querySelectorAll('[data-pick]').forEach(x=>x.onclick=()=>commit(V.c[+x.dataset.pick].c.id,true));
 sheet.querySelectorAll('[data-fk]').forEach(x=>x.onclick=e=>{e.preventDefault();openChoice(x.dataset.fk)})})}

// about these numbers: confidence, warnings, assumptions and sources, as the twin reports them
function openAbout(){const cf=META.confidence||(PROF&&PROF.confidence),h=PROF&&PROF.history,ws=[...(PROF&&PROF.warnings||[]),...(V.base?V.base.warn:[])];
 const src=Object.values(META.sources),seen=new Set();
 openSheet(`<h2>About these numbers</h2><p class="plain">${META.disclaimer}</p>
 ${cf?`<h4>How well your twin knows you</h4><p class="para"><b>${pc(cf.overall)}</b> confidence${h?`, from ${h.transactions_used} transactions over ${h.months_used} months`:''}.${cf.net_flow_mean_chf!=null?` A usual month leaves you ${fmt(cf.net_flow_mean_chf)} (90% between ${fmt(cf.net_flow_ci90_chf[0])} and ${fmt(cf.net_flow_ci90_chf[1])}).`:''}${cf.projected_overall_after_6_more_months?` With 6 more months of data: ${pc(cf.projected_overall_after_6_more_months)}.`:''}</p>`:''}
 ${ws.length?`<h4>What the twin flags</h4>${ws.filter(w=>{const k=say(w);if(seen.has(k))return false;seen.add(k);return true}).map(w=>`<p class="para wn2">${say(w)}</p>`).join('')}`:''}
 ${hooks.about.map((_,i)=>`<div data-hk="a${i}"></div>`).join('')}
 ${src.length?`<h4>Sources</h4><button class="opt" id="abSrc"><b>All ${src.length} sources</b><span>›</span><small>The official publications behind the reference figures, each with its document</small></button>`:''}
 <p class="note">Profile ${S.PID}${S.PID.startsWith('U-')?' from your upload':' from the challenge data set'}. ${online===false?'The twin is offline: these are saved results.':''}</p>`,
 // the assumptions come from the explain feature (grouped and folded); the sources fold too, so the sheet starts short
 ()=>{hooks.about.forEach((h,i)=>h(sheet.querySelector(`[data-hk="a${i}"]`)));
  const b=sheet.querySelector('#abSrc');if(b)b.onclick=()=>openSources(src.map(s=>s.source_id),{back:openAbout})})}

/* ================= views: Path · Money · Range (plan 11 R5) ================= */
// A feature registers hooks.views[name]={title, lead?, render(el, scn)}. The shell draws the frame, the scenario chips
// and the disclaimer, and calls render again whenever the path or the chosen scenario changes.
// scn = {id, name, kind:'now'|'choice'|'compare', lists, labels, c?, on?}: lists are event lists for runDetailed
// (the first one is the comparison), labels name them for the user, in the same order.
let curView='path',curScn='sel';
// the old list of single scenarios (debugging, and "Compare two" from the compare sheet)
function scenarios(){const now=baseEvs(),L=[{id:'now',name:'Your path now',kind:'now',lists:[now],labels:['Your path now']}];
 choices.forEach(c=>{const on=committed[slot(c)]===c.id;
  L.push({id:c.id,name:c.title,kind:'choice',c,on,lists:[baseEvs(slot(c)),evsWith(c)],labels:on?['Without it',`With ${c.title}`]:['Your path now',`With ${c.title}`]})});
 if(compare&&V.c){const[a,b]=V.c;L.push({id:'cmp',name:'Compare two',kind:'compare',ca:a.c,cb:b.c,lists:[now,evsWith(a.c),evsWith(b.c)],labels:['Your path now',a.c.title,b.c.title]})}
 return L}
// plan 11 R13: the views look at a set of choices together. sel: the chosen ids; null = the choices on the path
// (follows the path until the user picks). "Without them" = the path without the chosen ones; "With them" = the
// same plus all chosen ones, in one run of the twin; a chosen choice takes the place of the one in its slot.
let sel=null,selNote='',selMode='together';   // selMode: 'together' (one combined line) or 'each' (one line per choice, R13b)
const onPath=()=>choices.filter(c=>committed[slot(c)]===c.id);
const stacks=c=>slot(c)!==c.cat;
function selIds(){const s=sel||new Set(onPath().map(c=>c.id));return new Set([...s].filter(id=>C(id)))}
function selScenario(){const S_=selIds(),cs=choices.filter(c=>S_.has(c.id)).sort((a,b)=>a.start-b.start);
 if(!cs.length)return{id:'now',name:'Your path now',kind:'now',lists:[baseEvs()],labels:['Your path now'],cs:[]};
 if(selMode==='each'&&cs.length>1){const keep=onPath().filter(c=>!S_.has(c.id)),wo=keep.flatMap(c=>evOf(c)),
   withOne=c=>[...keep.filter(k=>slot(k)!==slot(c)).flatMap(k=>evOf(k)),...evOf(c)],
   slots=cs.map(slot),clash=slots.length!==new Set(slots).size,taken=new Set(slots),
   all=clash?null:[...keep.filter(k=>!taken.has(slot(k))).flatMap(k=>evOf(k)),...cs.flatMap(c=>evOf(c))];
  return{id:'each:'+cs.map(c=>c.id).join(','),name:cs.map(c=>c.title).join(' · '),kind:'each',cs,alts:cs,on:cs.every(c=>committed[slot(c)]===c.id),
   lists:[wo,...cs.map(withOne)],labels:[keep.length?'Without them':'You as today',...cs.map(c=>c.title)],all,clash}}
 const taken=new Set(cs.map(slot)),keep=onPath().filter(c=>!S_.has(c.id)),
  wo=keep.flatMap(c=>evOf(c)),wi=[...keep.filter(c=>!taken.has(slot(c))).flatMap(c=>evOf(c)),...cs.flatMap(c=>evOf(c))],
  one=cs.length===1?cs[0]:null,on=cs.every(c=>committed[slot(c)]===c.id);
 return{id:'sel:'+cs.map(c=>c.id).join(','),name:one?one.title:cs.map(c=>c.title).join(' + '),kind:one?'choice':'set',c:one||undefined,cs,on,
  lists:[wo,wi],labels:[keep.length?(one?'Without it':'Without them'):'You as today',one?`With ${one.title}`:'With them']}}
function openView(name,scnId){
 if(scnId==='cmp')curScn='cmp';
 else if(scnId==='now'){curScn='sel';sel=new Set()}
 else if(scnId&&C(scnId)){curScn='sel';sel=new Set([scnId])}
 else if(scnId==null&&curScn!=='cmp')curScn='sel';
 selNote='';curView=name;renderView()}
function toggleSel(id){const c=C(id),S_=selIds();curScn='sel';selNote='';
 if(S_.has(id))S_.delete(id);
 else if(selMode==='each'){if(S_.size>=3){selNote='At most three choices side by side. Take one off first.';sel=S_;return renderView()}S_.add(id)}
 else{const alt=stacks(c)?null:[...S_].map(C).find(o=>o&&slot(o)===slot(c));
  if(alt&&S_.size<3){selMode='each';S_.add(id);selNote=`${c.title} and ${alt.title} can’t both be on your path, so they are shown side by side, each against ${lc1(selScenarioBase())}.`}
  else{if(alt){S_.delete(alt.id);selNote=`${c.title} takes the place of ${alt.title}: one ${CATS.find(k=>k.id===c.cat)?.name.toLowerCase()||c.cat} choice at a time.`}S_.add(id)}}
 sel=S_;renderView()}
const selScenarioBase=()=>onPath().some(c=>!selIds().has(c.id))?'Your path without them':'You as today';
function setMode(m){selMode=m;selNote='';
 if(m==='together'){const S_=selIds(),seen=new Map();choices.filter(c=>S_.has(c.id)).sort((a,b)=>a.start-b.start).forEach(c=>{if(stacks(c))return;const k=slot(c);
  if(seen.has(k)){S_.delete(c.id);selNote=`${c.title} and ${seen.get(k).title} can’t both be on your path, so together shows ${seen.get(k).title}.`}else seen.set(k,c)});sel=S_}
 else{const S_=selIds(),ids=choices.filter(c=>S_.has(c.id)).sort((a,b)=>a.start-b.start).map(c=>c.id);if(ids.length>3){sel=new Set(ids.slice(0,3));selNote='At most three choices side by side: the first three are shown.'}}
 renderView()}
const LINE=[{col:'#111'},{col:'#E60000'},{col:'#9b9b9b'}];   // each choice's line in "each on its own"
// each choice against the same "without", the combined line thin, and one row per choice in a table (R13b)
function drawEachChart(box,scn,d,onPick){const B=d.branches.map(x=>x&&mapBranch(x,d.res));if(!box.isConnected||B.some(x=>!x||x.blank)){box.innerHTML='';return}
 const base=B[0].nw.q50,k=scn.cs.length,diffOf=b=>b.nw.q50.map((v,m)=>v-base[m]),sg=v=>(v<-.5?'−':'+')+fmt(Math.abs(v));
 const ser=[{q:{q50:base.map(()=>0)},col:'#9b9b9b',dash:'4 3',thin:true,name:scn.labels[0],base:true},...scn.cs.map((c,i)=>({q:{q50:diffOf(B[i+1])},col:LINE[i].col,name:c.title}))];
 if(scn.all)ser.push({q:{q50:diffOf(B[k+1])},col:'#111',dash:'4 3',thin:true,name:'All together'});
 const marks=scn.cs.map((c,i)=>({m:c.start,label:c.title.length>18?c.title.slice(0,17)+'…':c.title,col:LINE[i].col,row:i,s:i+1}));
 // one row per choice and one for all together, from the twin's paired comparison with "without"
 const goalName=id=>((d.branches[0].summary.goals||[]).find(g=>g.goal_id===id)||{}).name||'a goal';
 const row=(name,col,br,start)=>{const s=br.summary,dv=s.delta_vs_reference||{},be=(s.break_even||{}).month,p=dv.p_better_than_reference,
   gd=(dv.goal_probability_differences||[]).filter(x=>Math.abs(x.difference)>=2*(x.mc_standard_error||0)&&Math.abs(x.difference)>=.005).sort((a,b)=>Math.abs(b.difference)-Math.abs(a.difference))[0],
   bet=be==null?(dv.net_worth_end_median_difference<0?'not by '+lab(N-1):'–'):mOf(be)<=start+1?'no dip':lab(mOf(be)),
   n=p==null?'–':(x=>x<=0?'<1':x>=10?'>9':x)(Math.round(p*10));
  return `<tr><td><b style="color:${col}">${esc0(name)}</b>${gd?`<span class="dl">${esc0(goalName(gd.goal_id))} ${gd.difference>0?'+':'−'}${Math.round(Math.abs(gd.difference)*100)} pts</span>`:''}</td><td><b>${fmt(s.net_worth_end.p50)}</b><span class="dl" style="color:${dv.net_worth_end_median_difference<0?'#E60000':'#6b6b6b'}">${dv.net_worth_end_median_difference==null?'':sg(dv.net_worth_end_median_difference)}</span></td><td>${bet}</td><td>${n}/10</td></tr>`};
 const s0=d.branches[0].summary,g0=(s0.goals||[])[0];
 const rows=`<tr class="vbase"><td><b>${esc0(scn.labels[0])}</b>${g0?`<span class="dl">${esc0(g0.name)} ${pc(g0.probability)}</span>`:''}</td><td><b>${fmt(s0.net_worth_end.p50)}</b><span class="dl">the comparison</span></td><td>–</td><td>–</td></tr>`+scn.cs.map((c,i)=>row(c.title,LINE[i].col,d.branches[i+1],c.start)).join('')+(scn.all?row('All together','#111',d.branches[k+1],Math.min(...scn.cs.map(c=>c.start))):'');
 box.innerHTML=`<div class="legend">${ser.map(x=>`<span><i style="border-color:${x.col}${x.dash?';border-top-style:dashed':''}"></i>${esc0(x.name)}</span>`).join('')}</div>
  <p class="note" style="margin:2px 0 4px">Each line: net worth with that choice minus ${esc0(lc1(scn.labels[0]))} (the dashed zero line), typical case.</p>
  <div class="fig"><svg id="vsc" viewBox="0 0 330 170"></svg></div><div class="readout" id="vsr"></div>
  <table class="sb vsum"><tr><th></th><th>Net worth ${lab(N-1)}</th><th>Break-even</th><th>Better off</th></tr>${rows}</table>
  ${scn.clash&&!selNote?`<p class="note">${esc0(scn.cs.filter(c=>scn.cs.some(o=>o!==c&&slot(o)===slot(c))).map(c=>c.title).join(' and '))} can’t both be on your path, so there is no “all together” line.</p>`:''}
  <p class="note">Better off: in how many of 10 simulated futures. The twin compares, it does not rank.${onPick?' Tap the chart to see that year below.':''}</p>`;
 chart($('vsc'),ser,[],{last:N-1,ro:$('vsr'),roStart:N-1,marks,spans:scn.cs.flatMap(studySpans),onPick,
  roText:m=>`<b>${lab(m)}</b> · `+ser.map(x=>`<span style="color:${x.base?'#6b6b6b':x.col}">${esc0(x.name)} ${x.base?fmt(base[m]):sg(x.q.q50[m])}</span>`).join(' · ')})}
// the shaded months of a choice's studies, from its own events
const studySpans=c=>evOf(c).filter(e=>e.template==='start_studies').map(e=>{const sem=+(e.params.duration_semesters||0);return sem?{from:e.start,to:e.start+6*sem,label:'studying'}:null}).filter(Boolean);
// with them minus without them, each chosen choice on the timeline (plan 11 R13)
function drawSelChart(box,scn,d,onPick){
 const[a,b]=d.branches.map(x=>x&&mapBranch(x,d.res));if(!box.isConnected||!a||!b||a.blank||b.blank){box.innerHTML='';return}
 const diff=b.nw.q50.map((v,m)=>v-a.nw.q50[m]),sg=v=>(v<-.5?'−':'+')+fmt(Math.abs(v));
 const be=((d.branches[1].summary||{}).break_even||{}).month,first=Math.min(...scn.cs.map(c=>c.start)),bm=be&&mOf(be)>first?mOf(be):null;
 const p=((d.branches[1].summary||{}).delta_vs_reference||{}).p_better_than_reference,n=p==null?null:Math.round(p*10);
 const short=t=>t.length>18?t.slice(0,17)+'…':t,marks=scn.cs.map((c,i)=>({m:c.start,label:short(c.title),col:'#111',row:i%3,s:0}));
 if(bm!=null)marks.push({m:bm,label:'Break-even',col:'#E60000',pos:'bottom'});
 box.innerHTML=`<div class="legend"><span><i style="border-color:#111"></i>Net worth ${esc0(lc1(scn.labels[1]))} minus ${esc0(lc1(scn.labels[0]))}, typical case</span></div>
  <div class="fig"><svg id="vsc" viewBox="0 0 330 160"></svg></div><div class="readout" id="vsr"></div>
  ${n==null?'':`<p class="note">Better off by ${lab(N-1)} in ${n<=0?'fewer than 1':n>=10?'more than 9':n} of 10 futures.${onPick?' Tap the chart to see that year below.':''}</p>`}`;
 chart($('vsc'),[{q:{q50:diff},col:'#111',name:'Difference'}],[],{diff:true,ro:$('vsr'),roStart:N-1,last:N-1,marks,spans:scn.cs.flatMap(studySpans),onPick,
  roText:m=>`<b>${lab(m)}</b>: <span style="color:${diff[m]<-.5?'#E60000':'#111'}">${sg(diff[m])}</span>`})}
const lc1=t=>t.charAt(0).toLowerCase()+t.slice(1);
const esc0=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function renderView(){const v=$('view');
 $('tabs').querySelectorAll('button').forEach(b=>b.setAttribute('aria-current',b.dataset.v===curView?'page':'false'));
 if(curView==='path'){v.hidden=true;return}
 const cmp=curScn==='cmp'?scenarios().find(s=>s.id==='cmp'):null;if(!cmp)curScn='sel';
 const scn=cmp||selScenario(),S_=selIds(),def=hooks.views[curView],list=[...choices].sort((a,b)=>a.start-b.start);
 v.hidden=false;v.scrollTop=0;
 v.innerHTML=`<h2>${def?def.title:curView}</h2>${def&&def.lead?`<p class="lead">${def.lead}</p>`:''}
 ${list.length?`<p class="note vpick">${cmp?'Comparing two choices from your path. Tap a choice to look at choices together instead.':'Pick the choices to look at together.'}</p>
 <div class="vchips" aria-label="Choices to look at">${cmp?`<button class="on" data-cx="1">Compare two<small>${esc0(cmp.ca.title)} · ${esc0(cmp.cb.title)}</small></button>`:''}${list.map(c=>`<button data-t="${c.id}" class="${!cmp&&S_.has(c.id)?'on':''}" aria-pressed="${!cmp&&S_.has(c.id)}" title="${esc0(c.title)}">${esc0(c.title)}<small>${lab(c.start)}${committed[slot(c)]===c.id?' · on your path':''}</small></button>`).join('')}</div>
 ${!cmp&&S_.size>1?`<div class="chips vmode" role="group" aria-label="How to look at them"><button data-mode="together" class="${selMode==='together'?'on':''}">Together<small>one line, all at once</small></button><button data-mode="each" class="${selMode==='each'?'on':''}">Each on its own<small>one line each, side by side</small></button></div>`:''}
 ${selNote?`<p class="note">${esc0(selNote)}</p>`:''}`:'<p class="note">Add choices to your path to look at them here; for now this is your path as it is.</p>'}
 ${!cmp&&scn.kind!=='now'?'<div id="vchart"><p class="para">'+WAIT+'</p></div>':''}
 <div id="vbody">${def?'':'<p class="para">This view isn’t ready yet.</p>'}</div><div id="vsrc"></div><p class="note">${META.disclaimer}</p>`;
 v.querySelectorAll('[data-t]').forEach(b=>b.onclick=()=>toggleSel(b.dataset.t));
 v.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{if(b.dataset.mode!==selMode)setMode(b.dataset.mode)});
 const cx=v.querySelector('[data-cx]');if(cx)cx.onclick=()=>{curScn='sel';renderView()};
 if(def)def.render($('vbody'),scn);
 const vc=$('vchart'),pick=def&&def.year?m=>def.year(ym(m).slice(0,4)):null;
 if(vc)(scn.kind==='each'?runDetailed(scn.all?[...scn.lists,scn.all]:scn.lists).then(d=>drawEachChart(vc,scn,d,pick)):runDetailed(scn.lists).then(d=>drawSelChart(vc,scn,d,pick))).catch(()=>{if(vc.isConnected)vc.innerHTML=''});
 // the sources behind this view's numbers (the same cached answer the view uses)
 const vs=$('vsrc');if(def)runDetailed(scn.lists).then(r=>{const ids=[...new Set((r.res.sources||[]).map(s=>s.source_id))];if(!vs.isConnected||!ids.length)return;
  vs.innerHTML=`<button class="opt"><b>${ids.length} sources behind these numbers</b><span>›</span><small>Official statistics, laws and publications. Each one opens its document.</small></button>`;
  vs.firstChild.onclick=()=>openSources(ids)},()=>{})}
{const TI={path:'flag',money:'invest',range:'range'};
 $('tabs').querySelectorAll('button').forEach(b=>{b.insertAdjacentHTML('afterbegin',icon(TI[b.dataset.v]));b.onclick=()=>{closeSheet();openView(b.dataset.v)}});
 $('tabs').querySelector('[data-v="path"]').setAttribute('aria-current','page')}

// one chart for everything: lines, optional range bands, goal targets as flags
function chart(svg,series,gs,opt={}){const W=330,H=+svg.getAttribute('viewBox').split(' ')[3],pl=42,pr=10,pt=12,pb=22;
 const gm=g=>g.kind==='spend'&&g.placed!=null?g.placed-1:g.due,gv=g=>g.target;
 const last=opt.last??Math.min(N-1,Math.max(36,...gs.map(g=>gm(g)+12))),iw=W-pl-pr,ih=H-pt-pb;
 let lo=0,hi=0;series.forEach(s=>{for(let m=0;m<=last;m++){hi=Math.max(hi,opt.band?s.q.q90[m]:s.q.q50[m]);lo=Math.min(lo,opt.band?s.q.q10[m]:s.q.q50[m])}});
 gs.forEach(g=>hi=Math.max(hi,gv(g)));const pad=(hi-lo||1000)*.07;hi+=pad;if(lo<0)lo-=pad;
 const X=m=>pl+iw*m/last,Y=v=>pt+ih*(1-(v-lo)/(hi-lo||1));
 let h='';const step=[500,1000,2000,5000,10000,20000,50000,100000,200000].find(s=>(hi-lo)/s<=6)||500000;
 for(let v=Math.ceil(lo/step)*step;v<=hi;v+=step)h+=`<line x1="${pl}" x2="${W-pr}" y1="${Y(v)}" y2="${Y(v)}" stroke="${v===0?'#111':'#e0e0e0'}" stroke-width="${v===0?.8:1}"/><text x="${pl-5}" y="${Y(v)+4}" font-size="10" text-anchor="end" fill="#6b6b6b">${v===0?'0':kf(v)}</text>`;
 for(let m=0;m<=last;m+=last>60?24:12)h+=`<text x="${X(m)}" y="${H-6}" font-size="10" text-anchor="middle" fill="#6b6b6b">${2027+m/12}</text>`;
 // optional shaded periods: {from, to, label} (e.g. the months of studying)
 (opt.spans||[]).forEach(p=>{const a=X(Math.max(0,p.from)),b=X(Math.min(last,p.to));if(b>a)h+=`<rect x="${a}" y="${pt}" width="${b-a}" height="${ih}" fill="#f1f1f1"/>${p.label?`<text x="${(a+b)/2}" y="${H-pb-4}" font-size="9" text-anchor="middle" fill="#6b6b6b">${p.label}</text>`:''}`});
 if(opt.band)series.filter(s=>!s.thin).forEach(s=>{let d='';for(let m=0;m<=last;m++)d+=(m?'L':'M')+X(m).toFixed(1)+' '+Y(s.q.q90[m]).toFixed(1);for(let m=last;m>=0;m--)d+='L'+X(m).toFixed(1)+' '+Y(s.q.q10[m]).toFixed(1);
  h+=`<path d="${d}Z" fill="${s.col==='#E60000'?'rgba(230,0,0,.10)':'rgba(17,17,17,.09)'}" stroke="none"/>`});
 // opt.diff: a difference around the zero line, the area and the line in ink above zero and in red below
 if(opt.diff)series.forEach(s=>{let d='';for(let m=0;m<=last;m++)d+=(m?'L':'M')+X(m).toFixed(1)+' '+Y(s.q.q50[m]).toFixed(1);const y0=Y(0),id='dz'+(svg.id||'');
  h+=`<clipPath id="${id}a"><rect x="${pl}" y="0" width="${iw}" height="${y0+1}"/></clipPath><clipPath id="${id}b"><rect x="${pl}" y="${y0+1}" width="${iw}" height="${H}"/></clipPath>`;
  [['a','#111','rgba(17,17,17,.09)'],['b','#E60000','rgba(230,0,0,.10)']].forEach(([k,col,fl])=>h+=`<g clip-path="url(#${id}${k})"><path d="${d}L${X(last)} ${y0}L${X(0)} ${y0}Z" fill="${fl}" stroke="none"/><path class="ink" pathLength="1" d="${d}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/></g>`)});
 else series.forEach(s=>{let d='';for(let m=0;m<=last;m++)d+=(m?'L':'M')+X(m).toFixed(1)+' '+Y(s.q.q50[m]).toFixed(1);
  h+=`<path ${s.dash?'':'class="ink" pathLength="1"'} d="${d}" fill="none" stroke="${s.col}" stroke-width="${s.thin?1.2:2}" ${s.dash?`stroke-dasharray="${s.dash}"`:''} stroke-linejoin="round"/>`});
 // optional vertical markers: {m: month, label, col?, s?: series index for a dot on its line, pos?: 'bottom'}
 (opt.marks||[]).forEach(k=>{const m=Math.max(0,Math.min(last,k.m)),x=X(m),col=k.col||'#111',right=x>W-pr-84,y=(k.pos==='bottom'?H-pb-6:pt+9)+(k.row||0)*12*(k.pos==='bottom'?-1:1);
  h+=`<line x1="${x}" x2="${x}" y1="${pt}" y2="${H-pb}" stroke="${col}" stroke-width="1" stroke-dasharray="${k.dash||'2 3'}"/>`;
  if(k.s!=null&&series[k.s])h+=`<circle cx="${x}" cy="${Y(series[k.s].q.q50[m])}" r="3.2" fill="#fff" stroke="${col}" stroke-width="1.5"/>`;
  h+=`<text x="${x+(right?-4:4)}" y="${y}" font-size="10" font-weight="600" text-anchor="${right?'end':'start'}" fill="${col}" style="paint-order:stroke;stroke:#fff;stroke-width:3px">${k.label}</text>`});
 gs.forEach(g=>{const m=gm(g),x=X(Math.min(m,last)),y=Y(gv(g));
  h+=`<g stroke="#E60000" stroke-width="1.4" fill="none"><path d="M${x} ${y}v-18"/><path d="M${x} ${y-18}h11l-3 3.5 3 3.5h-11z" fill="#E60000"/><circle cx="${x}" cy="${y}" r="3" fill="#fff"/></g>
  <text x="${x-4}" y="${y-8}" font-size="10" font-weight="600" text-anchor="end" fill="#111" style="paint-order:stroke;stroke:#fff;stroke-width:3px">${g.name}</text>`});
 h+=`<line id="cur" y1="${pt}" y2="${H-pb}" stroke="#111" stroke-width=".8" stroke-dasharray="2 3" visibility="hidden"/><rect x="${pl}" y="${pt}" width="${iw}" height="${ih}" fill="transparent" id="hov"/>`;
 svg.innerHTML=h;
 if(!reduce){svg.querySelectorAll('path.ink').forEach((p,i)=>{p.style.setProperty('--delay',(.1+i*.15)+'s');p.style.setProperty('--dur','1.1s')});svg.classList.remove('drawing');void svg.getBoundingClientRect();svg.classList.add('drawing')}
 if(opt.ro){const hov=svg.querySelector('#hov'),cl=svg.querySelector('#cur');
  const show=m=>{cl.setAttribute('x1',X(m));cl.setAttribute('x2',X(m));cl.setAttribute('visibility','visible');
   opt.ro.innerHTML=opt.roText?opt.roText(m):`<b>${lab(m)}</b> · `+series.map(s=>`<span style="color:${s.col}">${s.name} ${fmt(s.q.q50[m])}</span>`).join(' · ')};
  hov.onpointermove=e=>{const r=svg.getBoundingClientRect(),xx=(e.clientX-r.left)*W/r.width;show(Math.max(0,Math.min(last,Math.round((xx-pl)/iw*last))))};
  hov.onpointerleave=()=>{cl.setAttribute('visibility','hidden');if(opt.roEnd)opt.ro.innerHTML=opt.roEnd};
  if(opt.onPick)hov.onclick=e=>{const r=svg.getBoundingClientRect(),xx=(e.clientX-r.left)*W/r.width;opt.onPick(Math.max(0,Math.min(last,Math.round((xx-pl)/iw*last))))};
  if(opt.roStart!=null){show(opt.roStart);cl.setAttribute('visibility','hidden');opt.roEnd=opt.ro.innerHTML}}}

/* ================= survey: three short steps; the money part comes from the bank data ================= */
const SCARF=['#111111','#9b9b9b','#ffffff','#1f5fbf','#2e8b57','#f08cb8','#f2c230','#7b4fa8'],SCN=['Black','Grey','White','Blue','Green','Pink','Yellow','Purple'];
function survey(stp){const s=$('survey');s.style.display='flex';
 const dots=`<div class="steps">${[0,1,2].map(i=>`<i class="${i<=stp?'on':''}"></i>`).join('')}</div>`;
 if(stp===0){s.innerHTML=`${dots}<h2>Hi ${P.name}! Meet your fox.</h2><p>Your fox walks your life path. Pick a scarf for it.</p>
  <svg viewBox="0 0 48 48" width="130" height="130" style="align-self:center;margin:8px 0" class="ink" id="svFox">${$('foxbob').innerHTML}</svg>
  <div class="f">Scarf<div class="chips" style="flex-wrap:wrap">${SCARF.map((c,i)=>`<button data-s="${i}" class="${P.scarf===i?'on':''}" style="min-width:64px"><span style="display:block;width:26px;height:12px;border:1px solid #111;background:${c};margin:0 auto 4px"></span>${SCN[i]}</button>`).join('')}</div></div>
  <div class="grow"></div><div class="btns"><button class="btn" id="svSkip">Skip</button><button class="btn pri" id="svNext">Next</button></div>`;
  const fx=$('svFox');fx.querySelectorAll('#scarf,#scarf2').forEach(p=>{p.removeAttribute('id');p.dataset.scarf='1';p.setAttribute('fill',SCARF[P.scarf])});drawIn(fx,.1,1.4);
  // a new scarf only recolours it: the fox is drawn once, not again on every pick
  s.querySelectorAll('[data-s]').forEach(b=>b.onclick=()=>{P.scarf=+b.dataset.s;
   fx.querySelectorAll('[data-scarf]').forEach(p=>p.setAttribute('fill',SCARF[P.scarf]));
   s.querySelectorAll('[data-s]').forEach(x=>x.classList.toggle('on',x===b))});
  $('svNext').onclick=()=>survey(1);$('svSkip').onclick=()=>finish()}
 if(stp===1){const cf=PROF&&PROF.confidence,h=PROF&&PROF.history;
  s.innerHTML=`${dots}<h2>What your twin learned</h2><p>${PROF?`From ${h?h.transactions_used+' transactions over '+h.months_used+' months':'your account'}. Nothing to type.`:'Your twin can’t be reached right now.'}</p>
  ${PROF?`<table class="sb"><tr><td><b>Coming in</b><span class="dl">salary or support</span></td><td>${fmt(P.income)}/mo</td></tr>
  <tr><td><b>Rent</b></td><td>${fmt(P.rent)}/mo</td></tr><tr><td><b>All regular spending</b><span class="dl">rent included</span></td><td>${fmt(P.spend)}/mo</td></tr>
  ${cf?`<tr><td><b>A usual month</b><span class="dl">90%: ${fmt(cf.net_flow_ci90_chf[0])} to ${fmt(cf.net_flow_ci90_chf[1])}</span></td><td><b>${fmt(cf.net_flow_mean_chf)}</b></td></tr>`:''}
  <tr><td><b>Net worth today</b><span class="dl">cash and investments minus debts</span></td><td>${fmt(P.nw0)}</td></tr></table>
  <p class="note">${P.past.length?`Your background: ${P.past.map(x=>x.name+' ('+x.det.toLowerCase()+')').join(', ')}. `:''}${cf?`Your twin is ${pc(cf.overall)} sure about these numbers.`:''}</p>`
  :`<button class="btn wide" id="svRetry">Try again</button>`}
  <div class="grow"></div><div class="btns"><button class="btn" id="svBack">Back</button><button class="btn pri" id="svNext">Next</button></div>`;
  if($('svRetry'))$('svRetry').onclick=async()=>{await boot();survey(1)};
  $('svBack').onclick=()=>survey(0);$('svNext').onclick=()=>survey(2)}
 if(stp===2){const yrs=d=>Array.from({length:10},(_,i)=>2027+i).map(y=>`<option ${y===d?'selected':''}>${y}</option>`).join(''),yOf=g=>2027+Math.floor(g.due/12);
  const box=g=>`<div class="gbox"><div class="t">${icon(g.ic)}<b>${g.name}</b>${g.bank?'<em>from your bank profile</em>':`<em>${g.kind==='save'?'save and keep':'save then buy'}</em>`}${g.id==='em'?'':`<button class="gdel" data-del="${g.id}">Remove</button>`}</div>
   <div class="two"><div class="f">Amount <em>CHF</em><input type="number" step="500" data-gt="${g.id}" value="${Math.round(g.target)}"></div><div class="f">By<select data-gd="${g.id}">${yrs(yOf(g))}</select></div></div></div>`;
  const on=activeGoals().sort((a,b)=>(b.id==='em')-(a.id==='em'));
  s.innerHTML=`${dots}<h2>What do you want?</h2><p>Your goals become badges. Every choice you try is checked against them. Start with a safety net, then add what you save for.</p>
  ${on.map(box).join('')}
  <button class="gadd" id="svAdd">+ Add a goal</button>
  <div class="gbox gform" id="svF" hidden>
   <div class="chips">${GPRE.map((p,i)=>`<button data-p="${i}" class="${i?'':'on'}">${p[0]}</button>`).join('')}</div>
   <div class="f">Name<input id="svN" value="${GPRE[0][0]}"></div>
   <div class="two"><div class="f">Amount <em>CHF</em><input id="svA" type="number" step="500" value="${GPRE[0][2]}"></div><div class="f">By<select id="svY">${yrs(GPRE[0][3])}</select></div></div>
   <div class="f">What happens to the money?<div class="chips"><button data-kd="save">Save and keep</button><button data-kd="spend" class="on">Save then buy</button></div></div>
   <div class="btns"><button class="btn" id="svFX">Cancel</button><button class="btn pri" id="svFA">Add goal</button></div></div>
  <div class="grow"></div><div class="btns"><button class="btn" id="svBack">Back</button><button class="btn pri" id="svGo">Start my path</button></div>`;
  // what is typed in the goal boxes is kept before anything re-draws the step
  const keep=()=>activeGoals().forEach(g=>{const t=s.querySelector(`[data-gt="${g.id}"]`),d=s.querySelector(`[data-gd="${g.id}"]`);if(!t||!d)return;
   const v=parseFloat(t.value);if(!isNaN(v)&&v>0)g.target=v;const y=+d.value;if(y!==yOf(g))g.due=decOf(y)});
  s.querySelectorAll('[data-del]').forEach(b=>b.onclick=()=>{keep();const i=goals.findIndex(g=>g.id===b.dataset.del);if(i>=0)goals.splice(i,1);survey(2)});
  let pi=0,kind=GPRE[0][4];const F=$('svF');
  const paintK=()=>F.querySelectorAll('[data-kd]').forEach(b=>b.classList.toggle('on',b.dataset.kd===kind));
  F.querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{pi=+b.dataset.p;const p=GPRE[pi];F.querySelectorAll('[data-p]').forEach(x=>x.classList.toggle('on',x===b));
   $('svN').value=p[0];$('svA').value=p[2];$('svY').value=p[3];kind=p[4];paintK()});
  F.querySelectorAll('[data-kd]').forEach(b=>b.onclick=()=>{kind=b.dataset.kd;paintK()});
  $('svAdd').onclick=()=>{F.hidden=false;$('svAdd').hidden=true;F.scrollIntoView({block:'nearest',behavior:reduce?'auto':'smooth'})};
  $('svFX').onclick=()=>{F.hidden=true;$('svAdd').hidden=false};
  $('svFA').onclick=()=>{keep();const p=GPRE[pi],name=$('svN').value.trim()||p[0],amt=+$('svA').value||p[2];
   goals.push({id:'g'+uid++,name,ic:p[1],kind,type:p[5],target:amt,due:decOf(+$('svY').value),on:true,placed:null});survey(2)};
  $('svBack').onclick=()=>{keep();survey(1)};$('svGo').onclick=()=>{keep();finish()}}}
function finish(){$('survey').style.display='none';
 ['scarf','scarf2'].forEach(i=>$(i).setAttribute('fill',SCARF[P.scarf]));
 update();
 // opening: the landscape draws itself, then the road, then the badges
 drawIn($('sky'),0,1.2);drawIn($('mtn'),.15,1.4);drawIn($('dyn'),.5,1.4);drawIn($('deco'),.8,1.4);follow(TODAY,false);
 if(!reduce){[$('years'),$('world'),$('boxes'),$('fox'),$('hud')].forEach((e,i)=>{e.classList.remove('fadein');void e.getBoundingClientRect();e.style.animationDelay=(1+i*.25)+'s';e.classList.add('fadein')})}}

$('fab').onclick=()=>openAdd();
$('disc').onclick=()=>openAbout();
const fit=()=>$('phone').style.transform=`translate(-50%,-50%) scale(${Math.min(1,(innerHeight-24)/846,(innerWidth-24)/392)})`;
addEventListener('resize',fit);fit();
inkify(document);
drawYears();follow(TODAY,false);
// start the app: optional step before the twin (e.g. pick a person), then the survey
async function start(){if(hooks.beforeStart)await hooks.beforeStart();await boot();survey(0);update()}
// switch to another person: forget everything that belonged to the previous one
async function restart(pid){S.PID=pid;cache.clear();dcache.clear();builtSig=null;
 for(const k in committed)delete committed[k];compare=null;choices.length=0;P.habits=[];
 const em=G('em');if(em)em._seen=false;
 await boot();survey(0);await update()}
// debug hook for testing
window.__lp={P,S,goals,choices,committed:()=>committed,V:()=>V,update,runMany,runDetailed,baseEvs,cache,META,openChoice,openGoal,openAbout,openAdd,openCompare,commit,restart,openView,scenarios};

export {mapBranch,P,PROF,OPTS,online,META,goals,choices,committed,V,TODAY,N,
 C,G,slot,activeGoals,optLabel,api,ensureProfile,runMany,runDetailed,gp,evOf,baseEvs,evsWith,
 IC,icon,inkify,drawIn,lab,yOfM,decOf,mOf,ym,fmt,pc,kf,
 openSheet,closeSheet,toast,forSheet,WAIT,summ,say,SAY,chart,update,follow,commit,
 openAdd,openCat,openForm,openChoice,openGoal,openGoalForm,openAbout,openCompare,survey,busy,start,restart,
 openView,renderView,scenarios,getSource,srcLink,wireSrc,openSource,openSources};
