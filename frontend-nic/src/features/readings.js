// Goal readings: what a choice does to your goals, in the twin's own terms (result 1.3.0, request 1.1.0).
// Short blocks in the choice, goal and compare sheets, a flag on the road for choices that clash with a goal,
// and a full sheet "goal by goal" that ends with "Back". Numbers and sentences come from the twin.
import './readings.css';
import { hooks, runDetailed, openSheet, openChoice, baseEvs, evsWith, slot, C, N, lab, mOf, fmt, pc, kf, WAIT } from '../app.js';

const sheet = () => document.getElementById('sheet');
const live = el => sheet().contains(el);              // false once the sheet was closed or replaced: drop late answers
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ask = async (list, o) => { try { return await runDetailed(list, o) } catch (e) { console.warn('twin:', e); return null } };
const mon = s => lab(mOf(s));                          // the twin's 'YYYY-MM' as Daria writes months
const RED = '#E60000';
const nobody = h => `${h}<p class="para">No answer from the twin.</p>`;
const andList = a => a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1];

// the twin calls the branches of a request 'Scenario 1', 'Scenario 2' … (empty list = 'Nothing changes'); in a
// sentence they read as the choice or path they are
const labelsOf = list => { let k = 0; return list.map(evs => evs.length ? 'Scenario ' + (++k) : null) };
const said = (s, pairs) => pairs.reduce((t, [l, name]) => l ? t.split(`'${l}'`).join(name) : t, esc(s));
const goalOf = (b, id) => ((b && b.summary.goals) || []).find(x => x.goal_id === id);

// a paired change in the chance of a goal: a change only when it is more than 2 standard errors and a whole point
function change(d) {
 const pts = Math.round(d.difference * 100), se = d.mc_standard_error || 0;
 return { pts, se: Math.max(1, Math.round(se * 100)), clear: pts !== 0 && Math.abs(d.difference) > 2 * se } }
const pts = c => `${Math.abs(c.pts)} point${Math.abs(c.pts) === 1 ? '' : 's'}`;
const move = c => `${c.pts > 0 ? '+' : '−'}${pts(c)} ± ${c.se}`;

// when the median of the paired net-worth difference is back at or above zero for good (summary.break_even)
function catchUp(b, who, ref, never) {
 const be = b && b.summary.break_even;
 if (!be) return '';
 const first = ((b.series || {}).months || ['2027-01'])[0];
 if (be.month === null) return `${who} doesn’t catch up with ${ref} by ${lab(N - 1)}.`;
 if (be.month <= first) return never;
 return `${who} typically catches up with ${ref} in <b>${mon(be.month)}</b>.` }

// the clear changes in the chance of each goal, one row each (goals already named in a conflict line are left out)
function clearRows(to, skip) {
 const diffs = ((to.summary.delta_vs_reference || {}).goal_probability_differences) || [], rows = [], quiet = [];
 diffs.forEach(d => { const g = goalOf(to, d.goal_id);
  if (!g || g.probability == null) return;
  const c = change(d);
  if (!c.clear) { quiet.push(g.name); return }
  if (skip.some(l => l.includes(g.name))) return;
  rows.push({ g, c, id: d.goal_id }) });
 return { rows, quiet } }

/* ---------- a choice: the short block ---------- */
function choiceBlock(el, d, c, without, w) {
 const head = '<h4>Your goals with this choice</h4>';
 const from = d && d.branches[0], to = d && d.branches[1];
 if (!to || !to.summary.delta_vs_reference) { el.innerHTML = nobody(head); return }
 const L = labelsOf([without, w]),
  pairs = [[L[0], 'your path without this choice'], [L[1], `<b>${esc(c.title)}</b>`]],
  t = to.text || {}, cl = t.conflict_lines || [], { rows, quiet } = clearRows(to, cl),
  row = ({ g, c: x, id }) => { const a = goalOf(from, id);
   return `<div class="outc"><b>${esc(g.name)}</b><span>${pc(a && a.probability)} → ${pc(g.probability)}</span><span class="rd-w">${pts(x)} ${x.pts > 0 ? 'higher' : 'lower'}, ± ${x.se} from the simulation itself</span></div>` },
  be = catchUp(to, 'Net worth with this choice', 'not doing it', 'Net worth with this choice is typically never below what it would be without it.');
 el.innerHTML = `${head}
  ${cl.map(l => `<p class="plain rd-conf">${said(l, pairs)}</p>`).join('')}
  ${rows.map(row).join('')}
  ${!cl.length && !rows.length ? `<p class="para">No clear change in the chance of ${quiet.length ? andList(quiet.map(esc)) : 'your goals'}.</p>` : quiet.length ? `<p class="note">No clear change for ${andList(quiet.map(esc))}.</p>` : ''}
  ${be ? `<p class="para">${be}</p>` : ''}
  ${t.comparison_reference ? `<p class="para">${said(t.comparison_reference, pairs)}</p>` : ''}
  <button class="opt rd-open"><b>Goal by goal</b><span>Details</span></button>`;
 el.querySelector('.rd-open').onclick = () => openGoals(c, without, w) }

hooks.choice.push((el, c, { without, with: w }) => {
 el.className = 'rd-blk';
 el.innerHTML = `<h4>Your goals with this choice</h4><p class="para">${WAIT}</p>`;
 ask([without, w]).then(d => { if (live(el)) choiceBlock(el, d, c, without, w) }) });

/* ---------- a choice: the full sheet, goal by goal ---------- */
function openGoals(c, without, w) {
 openSheet(`<h2>Your goals with <em>this choice</em></h2><p class="lead">${esc(c.title)} · from ${lab(c.start)}</p><div class="rd-blk rd-body">${WAIT}</div>
  <div class="btns" style="margin-top:14px"><button class="btn rd-back">Back</button></div>`, () => {
  const me = sheet().querySelector('.rd-body');
  sheet().querySelector('.rd-back').onclick = () => openChoice(c.id);
  ask([without, w]).then(d => { if (!live(me)) return;
   const from = d && d.branches[0], to = d && d.branches[1];
   if (!to) { me.innerHTML = '<p class="para">No answer from the twin.</p>'; return }
   const diffs = Object.fromEntries((((to.summary.delta_vs_reference || {}).goal_probability_differences) || []).map(x => [x.goal_id, x]));
   me.innerHTML = to.summary.goals.map(g => goalTable(g, goalOf(from, g.goal_id), diffs[g.goal_id])).join('') +
    `<p class="note">Chances are shares of 1,000 simulated futures. A change in chance compares the same simulated futures with and without this choice; “±” is the simulation’s own precision, and a change of less than twice that is not shown as a change. The typical future is the median. Conditional outcomes, not a forecast.</p>` }) }) }

// one goal: chance, money at the date, how far the typical future is from the target, when it gets there
function goalTable(b, a, d) {
 const when = mon(b.target_month), c = d && change(d);
 if (!b.in_horizon) return `<h4>${esc(b.name)}</h4><p class="para">The date of this goal is after the simulated period, so the twin gives no chance for it.</p>`;
 const cell = (x, strong) => { const v = x && x.liquid_at_target; return v ? `${strong ? '<b>' : ''}${kf(v.p50)}${strong ? '</b>' : ''}<span class="dl">${kf(v.p5)} to ${kf(v.p95)}</span>` : '–' };
 const gap = x => x && x.median_gap_chf != null ? `${fmt(Math.abs(x.median_gap_chf))}<span class="dl">${x.median_gap_chf > 0 ? 'short' : 'to spare'}</span>` : '–';
 const reach = x => x ? (x.month_median_reaches_target ? mon(x.month_median_reaches_target) : `not by ${lab(N - 1)}`) : '–';
 return `<h4>${esc(b.name)}</h4><p class="note" style="margin:-2px 0 2px">${fmt(b.target_chf)} by ${when}</p>
  <table class="sb rd-t"><tr><th></th><th>Without</th><th>With</th></tr>
  <tr><td><b>Chance</b></td><td>${pc(a && a.probability)}</td><td><b>${pc(b.probability)}</b>${c && c.clear ? `<span class="dl">${move(c)}</span>` : ''}</td></tr>
  <tr><td><b>Cash and investments</b><span class="dl">in ${when}: typical, and 90% of futures in between</span></td><td>${cell(a, false)}</td><td>${cell(b, true)}</td></tr>
  <tr><td><b>Typical future against the target</b><span class="dl">at ${when}</span></td><td>${gap(a)}</td><td><b>${gap(b)}</b></td></tr>
  <tr><td><b>Typical future first reaches the target</b></td><td>${reach(a)}</td><td><b>${reach(b)}</b></td></tr></table>` }

/* ---------- a goal: where a typical future stands at the date, on your current path ---------- */
hooks.goal.push((el, g) => {
 const head = '<h4>A typical future at the date</h4>';
 el.className = 'rd-blk';
 el.innerHTML = `${head}<p class="para">${WAIT}</p>`;
 ask([baseEvs()]).then(d => { if (!live(el)) return;
  if (!d) { el.innerHTML = nobody(head); return }
  const r = goalOf(d.branches[0], g.gid);
  if (!r) { el.innerHTML = ''; return }
  if (!r.in_horizon) { el.innerHTML = `${head}<p class="para">The date of this goal is after the simulated period, so the twin gives no reading for it.</p>`; return }
  const when = mon(r.target_month), gap = r.median_gap_chf, q = r.liquid_at_target;
  el.innerHTML = `${head}
   ${gap == null ? '' : `<p class="para">In a typical future you ${gap > 0 ? `are <b>${fmt(gap)} short</b> of` : `have <b>${fmt(-gap)} to spare</b> over`} ${fmt(r.target_chf)} in ${when}.</p>`}
   <p class="para">${r.month_median_reaches_target ? `A typical future first gets to the target in <b>${mon(r.month_median_reaches_target)}</b>.` : `A typical future doesn’t get to the target by ${lab(N - 1)}.`}</p>
   ${q ? `<p class="para">In 9 of 10 futures you have between <b>${fmt(q.p5)}</b> and <b>${fmt(q.p95)}</b> then.</p>` : ''}` }) });

/* ---------- two choices: the second against the first ---------- */
hooks.compare.push((el, { now, a, b, ca, cb }) => {
 const A = `<b>${esc(ca.title)}</b>`, B = `<b style="color:${RED}">${esc(cb.title)}</b>`,
  head = `<h4>How <span style="color:${RED}">${esc(cb.title)}</span> compares with ${esc(ca.title)}</h4>`;
 el.className = 'rd-blk';
 el.innerHTML = `${head}<p class="para">${WAIT}</p>`;
 ask([now, a, b], { compareTo: 1 }).then(d => { if (!live(el)) return;
  const to = d && d.branches[2], dl = to && to.summary.delta_vs_reference;
  if (!to || !dl) { el.innerHTML = nobody(head); return }
  const L = labelsOf([now, a, b]), t = to.text || {}, cl = t.conflict_lines || [],
   pairs = [[L[1], A], [L[2], B], [L[0], 'your path as it is']], be = catchUp(to, B, A, `${B} is typically never below ${A}.`);
  el.innerHTML = `${head}
   ${cl.map(l => `<p class="plain rd-conf">${said(l, pairs)}</p>`).join('')}
   ${t.comparison_reference ? `<p class="para">${said(t.comparison_reference, pairs)}</p>`
     : `<p class="para">In <b>${pc(dl.p_better_than_reference)}</b> of simulated futures ${B} leaves your net worth higher than ${A} in ${lab(N - 1)}.</p>`}
   ${be ? `<p class="para">${be}</p>` : ''}` }) });

/* ---------- the road: a flag on a choice that clashes with a goal ---------- */
hooks.box.push((button, item) => {
 if (item.kind !== 'choice') return;
 const c = C(item.id);
 if (!c) return;
 ask([baseEvs(slot(c)), evsWith(c)]).then(d => {
  if (!document.contains(button)) return;            // the boxes are drawn again on every update
  const lines = d && d.branches[1] && (d.branches[1].text || {}).conflict_lines;
  if (!lines || !lines.length) return;
  const f = document.createElement('span');
  f.className = 'rd-flag';
  f.textContent = '!';
  f.title = lines.join(' ');
  button.appendChild(f);
  button.setAttribute('aria-label', `${c.title}. This choice clearly lowers the chance of a goal. ${lines.join(' ')}`) }) });
