// Choice presets: friendly categories on top of the twin's event catalogue (GET /catalog/events).
// From Daria's demo (frontend/demo2). Owned by the catalogue feature; app.js reads these objects.
import { P, PROF, OPTS, optLabel } from './app.js';

// choices: the categories are friendly presets on top of the twin's event catalogue (GET /catalog/events)
export const CATS=[
 {id:'education',name:'Education',ic:'study',tpl:['msc','epfl','phd','sch']},
 {id:'housing',name:'Housing',ic:'home',tpl:['room','flat','move','buy']},
 {id:'career',name:'Career',ic:'career',tpl:['job','work','side','hours','brk']},
 {id:'life',name:'Life',ic:'bill',tpl:['bill','ins','gift','less','save']},
 {id:'invest',name:'Invest',ic:'invest',tpl:['etf']},
 {id:'goal',name:'Goal',ic:'flag',goal:true},
];
// a short form field: [label, hint or options source]; a third entry makes it a select with fixed options
const opt=(...a)=>a.map(([value,label])=>({value,label}));
const months=a=>a.map(n=>({value:n,label:n+(n===1?' month':' months')}));
const semesters=a=>[{value:'',label:'Typical length'},...a.map(n=>({value:n,label:n+' semesters'}))];
const HOMES=[['room_in_shared_flat','Shared flat room'],['1','1 to 1.5 rooms'],['2','2 to 2.5 rooms'],['3','3 to 3.5 rooms']];
// "where I live now" first, then the twin's cities (catalogue.js fills the rest once the twin has answered)
export const JOBCITY=[{value:'',label:'Where I live now'}];
// the city of the first job after a degree: the university's city unless another is picked
export const AFTERCITY=[{value:'',label:'University’s city'}];
// "While studying"; catalogue.js drops "Reduce my job" for a twin without a job
export const WHL=opt(['side','Side job'],['none','Stop working'],['reduce','Reduce my job to …%'],['keep','Keep my full income (only if you study part-time)']);
export const FIELDS={inst:['University','institutions'],field:['Field','fields_of_study'],city:['City','cities'],occ:['Job','occupations'],
 rent:['Rent','CHF / month'],amt:['Amount','CHF / month'],once:['Amount','CHF'],dur:['Duration','months, optional'],pct:['Change','%'],
 sal:['Salary offer','CHF gross / year, optional'],wl:['Workload','%'],move:['Moving cost','CHF, optional'],
 // studies
 sem:['Duration','',semesters([2,3,4,5,6])],semd:['Duration','',semesters([6,8,10,12,14])],
 // income while studying and the job after (bachelor, master; plan 11 R10)
 whl:['While studying','',WHL],
 sidea:['Side job','CHF / month'],redp:['Job kept','% of today'],
 aft:['After the degree','',opt(['grad','A graduate job'],['none','Nothing planned yet'])],acity:['Graduate job in','',AFTERCITY],
 origin:['Fee category','',opt(['resident','Swiss or resident'],['foreign','Foreign student'])],
 house:['Housing during studies','',[{value:'',label:'Standard'},...opt(...HOMES)]],
 // buying a home
 price:['Price','CHF'],bcity:['Where','cities'],ptype:['Type','',opt(['apartment','Flat'],['house','House'])],
 rooms:['Rooms','',opt(['2','2 to 2.5'],['3','3 to 3.5'],['4','4 to 4.5'],['5_plus','5 or more'])],own:['Own funds','CHF'],
 mort:['Mortgage','',opt(['saron','SARON (variable)'],['fixed_5y','Fixed 5 years'],['fixed_10y','Fixed 10 years'])],
 // moving
 home:['New home','',[{value:'',label:'Same size as now'},...opt(...HOMES),...opt(['4','4 to 4.5 rooms'],['5_plus','5 rooms or more'])]],
 lease:['New rental contract','',opt(['yes','Yes'],['no','No'])],
 // work
 jcity:['Job location','',JOBCITY],reloc:['Move there?','',opt(['no','No'],['yes','Yes'])],
 brk:['How long','',months([1,2,3,4,5,6,9,12,18,24,36])],
 // money
 style:['Investment style','',opt(['low','Safe'],['medium','Balanced'],['high','Growth'])],
 inc:['Amount','CHF'],pcat:['Spend less on','profile_categories'],
 cut:['By','',[5,10,15,20,25,30,40,50].map(n=>({value:n,label:n+'%'}))]};
// fields that show only for one answer of another field: field → [controlling field, value]
export const WHEN={sidea:['whl','side'],redp:['whl','reduce'],acity:['aft','grad']};
export const SEL={inst:1,field:1,city:1,occ:1,bcity:1,pcat:1};
// After a short sublet the next rent is unknown. Three outcomes; the weights and rents are illustrative placeholders.
export const MKT=[{name:'Cheaper room',rent:700,p:.20},{name:'Typical room',rent:950,p:.45},{name:'Pricier room',rent:1250,p:.35}];
export const pctTo=v=>Math.round((v/(P.rent||1800)-1)*1000)/10;   // a new rent as a % change of today's rent
export const rc=(label,target,value,o={})=>({template:'recurring_change',params:{label,target,mode:o.mode||'amount',value,...(o.dir?{direction:o.dir}:{}),...(o.dur?{duration_months:o.dur}:{})}});
const num=v=>v===''||v==null?undefined:+v;   // selects return text
export const uniCity=f=>(((OPTS.institutions||[]).find(o=>o.value===f.inst)||{}).extra||{}).city_id;
// What a bachelor or master sends: the studies (income while studying as the twin's side_income_mode) and a graduate job the month the studies end (6 months a semester).
// "Keep my full income" is the twin's default and sends no mode; a job that would start after the horizon is left out.
// Reducing the job: the twin's change_workload has no effect while one studies (the job counts only in "employed" months),
// so the reduced pay is sent as the fixed income while studying: the share of the monthly income in the person's own twin.
export const jobIncome=()=>{const c=((PROF&&PROF.categories)||[]).find(x=>x.category==='income_main'),st=PROF&&PROF.context&&PROF.context.employment&&PROF.context.employment.status;
 return c&&c.stream&&['employed','part_time','self_employed'].includes(st)?c.stream.mean_chf:0};
export const reduced=f=>Math.round(jobIncome()*(Math.max(10,Math.min(100,+f.redp||50)))/100);
const studyEvs=(level,extra)=>f=>{const w=f.whl||'keep',n=num(f.sem),city=f.acity||uniCity(f);
 const evs=[{template:'start_studies',params:{level,duration_semesters:n,...extra(f),
  ...(w==='none'?{side_income_mode:'none'}:w==='side'?{side_income_mode:'fixed',side_income_monthly_chf:Math.max(0,+f.sidea||0)}
   :w==='reduce'?{side_income_mode:'fixed',side_income_monthly_chf:reduced(f)}:{side_income_mode:'keep_current'})}}];
 if(f.aft==='grad'&&n)evs.push({template:'start_job',label:'Graduate job',off:6*n,late:true,params:{occupation_id:'graduate',workload_pct:100,...(city?{city_id:city,relocate:true}:{})}});
 return evs};
// what must be filled in before saving (the form shows the message)
const studyCheck=f=>{const w=f.whl||'keep';
 if(w==='side'&&!(+f.sidea>0))return'Enter what you expect to earn a month in your side job.';
 if(w==='reduce'&&!(+f.redp>=10&&+f.redp<=100))return'Enter the share of your job you keep, between 10 and 100%.';
 if(w==='reduce'&&!jobIncome())return'Your twin shows no job income to reduce.';
 if(f.aft==='grad'&&!num(f.sem))return'Choose how many semesters the degree takes, so the graduate job starts when it ends.'};
export const TPL={
 msc:{name:'Master’s degree',ic:'study',start:20,f:{inst:'uzh',field:'business_economics',sem:'4',origin:'resident',whl:'side',sidea:'',redp:50,aft:'grad',acity:'',house:''},
  note:'Housing: a room in a shared flat if the university is in another city, otherwise you keep your home. A graduate job starts when the studies end, at typical pay for your degree; in another city, you move there.',
  check:studyCheck,
  ev:studyEvs('master',f=>({institution_id:f.inst,field_id:f.field,student_origin:f.origin||'resident',housing_rooms:f.house||undefined}))},
 epfl:{name:'Master in another city',ic:'globe',start:20,f:{inst:'epfl',field:'engineering',sem:'4',whl:'side',sidea:'',redp:50,aft:'grad',acity:''},note:'You move to the university’s city and rent a room in a shared flat. A graduate job starts when the studies end, at typical pay for your degree; in another city, you move there.',
  check:studyCheck,
  ev:studyEvs('master',f=>({institution_id:f.inst,field_id:f.field,relocate:true,housing_rooms:'room_in_shared_flat'}))},
 phd:{name:'PhD',ic:'phd',start:20,f:{inst:'eth_zurich',field:'computer_science',semd:''},note:'The twin pays you as a doctoral researcher from the published salary scale of the university (the national research-funding scale if it has none), with a step up each year. Tuition is charged where the university publishes a doctoral fee.',
  ev:f=>[{template:'start_studies',params:{level:'phd',institution_id:f.inst,field_id:f.field,duration_semesters:num(f.semd)}}]},
 sch:{name:'Scholarship',ic:'award',start:8,f:{amt:500,dur:12},ev:f=>[rc('Scholarship','new_item',f.amt,{dir:'in',dur:f.dur})]},
 room:{name:'Sublet a room',ic:'room',start:1,f:{rent:300,dur:3},fork:true,note:'A short sublet ends. The twin then runs three possible rents for your next room.',
  ev:(f,k)=>f.dur?[{...rc('Sublet','rent',pctTo(f.rent),{mode:'percent',dur:f.dur})},{...rc('Next room','rent',pctTo(MKT[k].rent),{mode:'percent'}),off:f.dur}]
              :[rc('Room','rent',pctTo(f.rent),{mode:'percent'})]},
 flat:{name:'Flatshare',ic:'flat',start:1,f:{city:'zurich'},note:'The twin uses typical rents for a room in a shared flat in that city.',
  ev:f=>[{template:'move',params:{city_id:f.city,housing_rooms:'room_in_shared_flat'}}]},
 move:{name:'Move to another city',ic:'move',start:1,f:{city:'bern',home:'room_in_shared_flat',lease:'yes',move:1500},note:'Rent, health insurance, transport and tax follow the new place. A new rental contract usually costs more than an old one; the twin adds a stated premium.',
  ev:f=>[{template:'move',params:{city_id:f.city,housing_rooms:f.home||undefined,new_lease:f.lease!=='no',...(f.move?{moving_cost_chf:f.move}:{})}}]},
 buy:{name:'Buy a home',ic:'key',start:36,f:{price:750000,bcity:'bern',ptype:'apartment',rooms:'4',own:150000,mort:'fixed_10y'},
  note:'You move there when you buy, and your rent stops. The twin checks Swiss lending rules: at least 20% of the price from your own funds (10% must be cash, not pension money) and housing costs of at most a third of your income. If they aren’t met it still shows the path and says why. Notary and land-register costs are not included.',
  ev:f=>[{template:'buy_home',params:{price_chf:Math.max(50000,f.price||0),city_id:f.bcity,property_type:f.ptype,rooms:f.rooms,down_payment_chf:Math.max(0,f.own||0),mortgage_product:f.mort}}]},
 job:{name:'First job after studies',ic:'job',start:20,f:{occ:'graduate',jcity:'',reloc:'no',wl:100,sal:0},note:'Have an offer? Enter the gross salary. Otherwise the twin uses typical Swiss pay for the job.',
  ev:f=>[{template:'start_job',params:{occupation_id:f.occ,workload_pct:Math.max(10,Math.min(100,f.wl||100)),...(f.jcity?{city_id:f.jcity,relocate:f.reloc==='yes'}:{}),...(f.sal?{known_gross_annual_salary_chf:f.sal}:{})}}]},
 work:{name:'Work alongside studies',ic:'career',start:1,f:{occ:'retail_sales_assistant',wl:40},
  ev:f=>[{template:'start_job',params:{occupation_id:f.occ,workload_pct:Math.max(10,Math.min(100,f.wl||40)),keep_current_income:true}}]},
 side:{name:'Side job',ic:'shop',start:1,f:{amt:800,dur:0},ev:f=>[rc('Side job','new_item',f.amt,{dir:'in',dur:f.dur})]},
 hours:{name:'Change workload',ic:'clock',start:36,f:{wl:80},note:'Applies to the job you have at that month, so it only changes something once a job has started. Salary, tax and social contributions follow the new workload.',
  ev:f=>[{template:'change_workload',params:{workload_pct:Math.max(10,Math.min(100,f.wl||80))}}]},
 brk:{name:'Career break',ic:'pause',start:48,f:{brk:6},note:'You earn nothing and have no unemployment insurance during the break; your spending habits stay. The job resumes afterwards at the same salary level, so it only changes something once a job has started.',
  ev:f=>[{template:'career_break',params:{duration_months:Math.max(1,Math.min(36,+f.brk||6))}}]},
 bill:{name:'Surprise bill',ic:'bill',start:6,f:{once:1500},ev:f=>[{template:'one_off',params:{label:'Surprise bill',amount_chf:f.once||1,direction:'out'}}]},
 ins:{name:'Health insurance goes up',ic:'shield',start:0,f:{pct:10},ev:f=>[rc('Health insurance','health_insurance',f.pct,{mode:'percent'})]},
 gift:{name:'Inheritance or gift',ic:'gift',start:12,f:{inc:10000},note:'One amount that arrives in the month you pick.',
  ev:f=>[{template:'one_off',params:{label:'Inheritance or gift',amount_chf:f.inc||1,direction:'in'}}]},
 less:{name:'Spend less',ic:'tag',start:0,f:{pcat:'restaurants',cut:10},note:'The categories come from your twin’s profile.',
  ev:f=>[rc('Spend less on '+optLabel('profile_categories',f.pcat).toLowerCase(),f.pcat,-(+f.cut||10),{mode:'percent'})]},
 save:{name:'Save more',ic:'invest',start:0,f:{amt:150},ev:f=>[rc('Save more','new_item',f.amt,{dir:'in'})]},
 etf:{name:'ETF savings plan',ic:'invest',start:1,f:{amt:100,style:'medium'},note:'Safe, balanced and growth have different average returns and ups and downs, based on long-run Swiss data. Past returns are no promise.',
  ev:f=>[{template:'invest_monthly',params:{amount_chf:f.amt||1,risk_tolerance:f.style||'medium'}}]},
 own:{name:'Your own',ic:'plus',start:1,f:{amt:100,dur:0},ev:f=>[rc('Your own','new_item',f.amt,{dir:'out',dur:f.dur})]},
};
