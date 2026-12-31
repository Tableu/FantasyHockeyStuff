// The Plan tab (redesign plan app-redesign.md, step 3; was the Weekly planner, P3, and the AI
// suggestions, P2): today's moves and the upgrades in a banner at the top (GET /suggestions), then
// your week built from your picks (GET /week: the server puts them in on plan A's workbench and
// solves each night's lineup). The chips above the calendar draw one of the AI's week plans over
// it instead (GET /week?show=A): its picks and pickups that are not yours yet dashed, each one
// taken with a tap (POST /week/edit 'take') or the whole plan with Use (POST /week/edit 'use').
// Tap an open slot (+), one of your pickups (⇄) or a rostered player for the picker: the free
// agents who would start that night, the plans' picks first (GET /week/picker), and who each may
// drop (GET /week/drops). Every change goes through POST /week/edit and the calendar comes back as
// it now stands. The bench -- held but not starting -- is one row of counts, its players shown
// beneath it only when opened. On a PC (`wide`, plan pc-layout.md) the week is a box with a photo in
// each slot, and today's moves and the upgrades stay open beside it; the picker takes their place.
import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.mjs';
import { api, recall, remember, forgetAnswers, passing } from './api.js';
import { useEscape, NoPlan, askRefresh } from './layout.js';
import { store, PlayerLink, PlayerName, PlayerBlock, Photo, InjuryTag, isHurt, posLabel, Switch, Problem } from './ui.js';
import { PlanShape, RowsShape } from './shapes.js';

const TEAM = /\s*\(([A-Z]{2,3})\)\s*$/;
const TAGS = {
  IR: ['--ir-bg', '--text-soft'], ADD: ['--good-bg', '--good'], CLAIM: ['--note-bg', '--note'], DROP: ['--bad-bg', '--bad'],
};
const UPGRADES_SHOWN = 5;     // the banner's upgrades, best edge first, before "+N more"
const f2 = (x) => (x === null || x === undefined ? '' : Number(x).toFixed(2));
const sg = (x) => (x === null || x === undefined ? '' : (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(2));

function short(full) {
  if (!full) return '';
  const bare = full.replace(TEAM, '');
  const i = bare.indexOf(' ');
  return i > 0 ? `${bare[0]}. ${bare.slice(i + 1)}` : bare;
}
const teamOf = (full) => ((full || '').match(TEAM) || [])[1] || '';
const last = (full) => short(full).split(' ').pop();
const bare = (full) => (full || '').replace(TEAM, '');
// A player named in an answer, whose `faces` has his id, positions and photo (faces.py; none in an
// answer saved before it).
const Block = ({ of, faces = {}, status, children }) => { const f = faces[of] || {}; return html`<${PlayerBlock} id=${f.id} name=${bare(of)} title=${of} photo=${f.photo} size=${36}
  positions=${f.positions} team=${teamOf(of)} status=${status}>${children}</${PlayerBlock}>`; };

function dayTitle(iso) {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const t = new Date(y, m - 1, d);
  return `${t.toLocaleDateString('en-US', { weekday: 'short' })} ${t.toLocaleDateString('en-US', { month: 'short' })} ${d}`;
}
const weekday = (iso) => dayTitle(iso).split(' ')[0];

function tagOf(kind) {
  const k = kind.toUpperCase();
  return k.startsWith('IR') ? TAGS.IR : k.includes('CLAIM') ? TAGS.CLAIM : k === 'DROP' ? TAGS.DROP : TAGS.ADD;
}

// Today's moves and the upgrades (were the AI tab's Today and Upgrades): a count and a line,
// opened for the moves, the upgrades' edges and whether the week plans are made after today's
// upgrades (Together) or apart from them (the user, 2026-10-20).
function TodayBanner({ sugg, onTogether, busy }) {
  const [open, setOpen] = useState(false);
  const [allUps, setAllUps] = useState(false);     // the upgrades past the first UPGRADES_SHOWN
  const today = sugg.today;
  const ups = allUps ? sugg.upgrades : sugg.upgrades.slice(0, UPGRADES_SHOWN);
  const one = (m) => (m.add && m.drop ? `${m.kind.split(':')[0]} ${last(m.add)} ← ${last(m.drop)}`
    : m.add ? `${m.kind} ${last(m.add)}` : `${m.kind} ${last(m.drop)}`);
  const summary = [...today.map(one),
    sugg.clearing ? `${sugg.clearing} upgrade${sugg.clearing === 1 ? '' : 's'} clear${sugg.clearing === 1 ? 's' : ''} the bar` : 'no upgrade clears the bar']
    .join(' · ');
  const chosen = sugg.together_chosen;
  return html`<section class="today-banner" aria-label="Today's moves">
    <button type="button" class="tb-head" aria-expanded=${open} onClick=${() => setOpen(!open)}>
      <span class=${`tb-count ${today.length ? '' : 'zero'}`} aria-hidden="true">${today.length}</span>
      <span class="tb-what">
        <span class="tb-title">${today.length ? 'Moves to make today' : 'No moves today'} <span class="meta">${dayTitle(sugg.day)} · on ${sugg.platform}</span></span>
        <span class="tb-sum">${summary}</span>
      </span>
      <svg aria-hidden="true" class=${open ? 'flip' : ''} width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"></path></svg>
    </button>
    ${open && html`<div class="tb-body">
      ${today.map((m) => {
        const [bg, fg] = tagOf(m.kind);
        return html`<div class="tb-move">
          <span class="tag" style=${`background: var(${bg}); color: var(${fg})`}>${m.kind}</span>
          <span>${m.add && html`<span class="good">+</span> ${short(m.add)}`}${m.add && m.drop && html` <span class="dim">for</span> `}${m.drop && (m.add ? short(m.drop) : html`<span class="bad">−</span> ${short(m.drop)}`)}</span>
          ${m.note && html`<span></span><span class="meta">${m.note}</span>`}
        </div>`;
      })}
      <div class="tb-sec">Upgrades · gain over the bar</div>
      ${!sugg.upgrades.length && html`<div class="meta">No pickups priced.</div>`}
      ${ups.map((u) => html`<div class=${`tb-up ${u.clears ? '' : 'dim'}`}>
        <span class="who">${short(u.add)} <span class="dim">for</span> ${u.drop ? short(u.drop) : 'open spot'}${u.in_plan ? html` <span class="tag" style="background: var(--good-bg); color: var(--good)">plan</span>` : ''}</span>
        <span class=${`edge mono ${u.clears ? 'good' : 'dim'}`} title=${`gain ${sg(u.gain)} − bar ${f2(u.bar)}`}>edge ${sg(u.edge)}</span>
      </div>`)}
      ${sugg.upgrades.length > UPGRADES_SHOWN && html`<button type="button" class="link-btn you tb-more" onClick=${() => setAllUps(!allUps)}>
        ${allUps ? 'Fewer' : `+${sugg.upgrades.length - UPGRADES_SHOWN} more`}</button>`}
      <div class="tb-mode">
        <span class="meta">${modeText(sugg)}</span>
        <${Switch} label="Week plans and upgrades" options=${[[true, 'Together'], [false, 'Apart']]} value=${!!chosen} onPick=${onTogether} disabled=${busy} />
      </div>
    </div>`}
  </section>`;
}

const modeText = (sugg) => (sugg.together_chosen !== sugg.together ? 'Re-planning…'
  : sugg.together_chosen ? "Week plans are made after today's upgrades" : 'Week plans are made apart from them');

// The PC's: today's moves, a player added and dropped on a line each.
function TodayMoves({ sugg }) {
  const line = (kind, name, rate, word) => {
    const [bg, fg] = tagOf(kind);
    return html`<div class="pm-line"><span class="tag" style=${`background: var(${bg}); color: var(${fg})`}>${word}</span>
      <${Block} of=${name} faces=${sugg.faces} />
      ${rate !== null && rate !== undefined && html`<span class="proj mono" title="Projected fantasy points a game">${f2(rate)} <span class="word">a game</span></span>`}</div>`;
  };
  return html`<section class="float" aria-label="Moves to make today">
    <h2 class="pm-head"><span>Moves to make today <span class=${`tb-count ${sugg.today.length ? '' : 'zero'}`}>${sugg.today.length}</span></span>
      <span class="meta">${dayTitle(sugg.day)} · on ${sugg.platform}</span></h2>
    ${!sugg.today.length && html`<p class="pm-none">No moves today.</p>`}
    ${sugg.today.map((m) => {
      const ir = m.kind.startsWith('IR'), claim = m.kind.toUpperCase().includes('CLAIM');
      return html`<div class="pm-move">
        ${m.add && line(m.kind, m.add, m.add_rate, ir ? 'OFF IR' : claim ? 'CLAIM' : 'ADD')}
        ${m.drop && line(ir ? m.kind : 'drop', m.drop, m.drop_rate, ir ? 'TO IR' : 'DROP')}
        ${m.note && html`<p class="meta">${m.note}</p>`}</div>`;
    })}
  </section>`;
}

const UPGRADES_WIDE = 6;
function Upgrades({ sugg, onTogether, busy }) {
  const [all, setAll] = useState(false);
  const shown = all ? sugg.upgrades : sugg.upgrades.slice(0, UPGRADES_WIDE);
  return html`<section class="float" aria-label="Upgrades">
    <h2 class="pm-head"><span>Upgrades <span class="meta">${sugg.clearing ? `${sugg.clearing} clear${sugg.clearing === 1 ? 's' : ''} the bar` : 'none clears the bar'}</span></span>
      <span class="k" title="What the move gains, less the bar it has to clear">Edge</span></h2>
    ${!sugg.upgrades.length && html`<p class="pm-none">No pickups priced.</p>`}
    ${shown.map((u) => html`<div class=${`pm-up ${u.clears ? '' : 'off'}`}>
      <${Block} of=${u.add} faces=${sugg.faces}><span>· for ${u.drop ? short(u.drop) : 'an open spot'}</span></${Block}>
      ${u.in_plan && html`<span class="pm-tag" title="One of today's moves">Today</span>`}
      <span class=${`mono ${u.clears ? 'high' : 'dim'}`} title=${`gain ${sg(u.gain)} − bar ${f2(u.bar)}`}>${sg(u.edge)}</span></div>`)}
    ${sugg.upgrades.length > UPGRADES_WIDE && html`<button type="button" class="link-btn you pm-more" onClick=${() => setAll(!all)}>${all ? 'Show fewer' : `Show ${sugg.upgrades.length - UPGRADES_WIDE} more`}</button>`}
    <div class="pm-mode"><span>${modeText(sugg)}</span>
      <${Switch} label="Week plans and upgrades" options=${[[true, 'Together'], [false, 'Apart']]} value=${!!sugg.together_chosen} onPick=${onTogether} disabled=${busy} /></div>
  </section>`;
}

function Sheet({ league, week, sheet, onClose, onDone, wide }) {
  const [list, setList] = useState(null);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('All');
  const [sel, setSel] = useState(null);
  const [drops, setDrops] = useState(null);
  const [drop, setDrop] = useState(undefined);
  const [busy, setBusy] = useState(false);
  const occupant = sheet.occupant;

  const readList = () => {
    setError(null);
    api.picker(league, week, sheet.day, occupant && occupant.player_id, sheet.slot)
      .then(setList).catch((e) => setError(e.message));
  };
  useEffect(readList, []);

  const choosePlayer = (f) => {
    setSel(f);
    setError(null);
    setDrops(null);
    setDrop(undefined);
    api.drops(league, week, sheet.day, f.player_id, occupant && occupant.player_id)
      .then((got) => { setDrops(got); setDrop(got.selected); })
      .catch((e) => setError(e.message));
  };

  const add = async () => {
    if (!sel || !drops || !drops.drops.length) return;
    setBusy(true);
    try {
      await onDone(occupant
        ? { action: 'replace', day: sheet.day, add: sel.player_id, rental: occupant.player_id }
        : { action: 'pick', day: sheet.day, add: sel.player_id, drop: drop === undefined ? null : drop });
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  useEscape(true, onClose);
  const shown = list ? list.adds.filter((f) => filter === 'All' || f.positions.split('/').includes(filter)) : [];
  // A cell's or a row's tap picks a player; his page opens from his name here, in the picker's own text.
  const his = occupant && html`<${PlayerLink} id=${occupant.player_id} cls="named">${short(occupant.player)}</${PlayerLink}>`;
  const counts = list && list.counts_from !== sheet.day ? ` (adds count from ${weekday(list.counts_from)})` : '';
  const what = html`${occupant
    ? (occupant.rental ? html`Replacing ${his} from this night`
      : html`Swapping out ${his} from this night: <span class="bad">he is dropped for good</span>, and the week gain does not count what he is worth after this week`)
    : wide ? 'Open that night' : 'Open'}${counts}.`;
  // The plans that pick him, on a PC: the first by name, and how many more.
  const planTag = (f) => { const by = [...new Set(f.plans.split(', ').map((x) => x.replace(' alt', '')))]; return html`<span class="pm-tag" title=${`In plan${by.length > 1 ? 's' : ''} ${by.join(', ')}`}>${by[0]}${by.length > 1 ? ` +${by.length - 1}` : ''}</span>`; };
  const wideRow = (f) => { const on = !!sel && sel.player_id === f.player_id; return html`<tr class=${on ? 'sel' : ''} tabindex="0" aria-selected=${on}
      onClick=${(e) => { if (!e.target.closest('a')) choosePlayer(f); }} onKeyDown=${(e) => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); choosePlayer(f); } }}>
    <th scope="row"><div><${Block} of=${f.player} faces=${list.faces} status=${f.status}>${f.days && html`<span>· ${f.days.map(weekday).join(' ')}</span>`}</${Block}>${f.plans && planTag(f)}</div></th>
    <td>${f2(f.pts)}</td><td class=${f.gain < 0 ? 'low' : 'high'}>${sg(f.gain)}</td><td class="dim">${f.games}</td></tr>`; };
  return html`
    ${!wide && html`<div class="scrim" onClick=${onClose}></div>`}
    <section class=${wide ? 'float plan-pick' : 'sheet'} role=${wide ? 'region' : 'dialog'} aria-label=${`Add on ${dayTitle(sheet.day)}`}>
      ${wide ? html`<h2 class="pm-head"><span>${dayTitle(sheet.day)} · ${sheet.slot} slot</span>
          <button type="button" class="pm-close" aria-label="Close" title="Close (Esc)" onClick=${onClose}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"></path></svg></button></h2>
        <p class="pm-what">${what}</p>` : html`<div class="sheet-head">
        <span class="title">${dayTitle(sheet.day)} · ${sheet.slot} slot</span>
        <span class="sub">${what}
          ${occupant
            ? `Free agents who can play ${sheet.slot === 'BN' ? 'any position' : `the ${sheet.slot} slot`} that night: the AI's picks first, then the most points that night. Week: the week's lineup points with the swap.`
            : `Free agents who can play the ${sheet.slot} slot and would start that night: the AI's picks first, then the most points that night. Week: the lineup points he adds this week.`}</span>
      </div>`}
      ${error && html`<${Problem} onRetry=${!list ? readList : sel && !drops ? () => choosePlayer(sel) : null}>${error}</${Problem}>`}
      ${list && list.positions.length > 1 && html`
        <div class="filters"><span>Position</span>
          <${Switch} label="Position filter" options=${['All', ...list.positions].map((q) => [q, q])} value=${filter} onPick=${setFilter} /></div>`}
      <div class="adds">
        ${!list ? !error && html`<${RowsShape} />` : !shown.length
          ? html`<p class="foot">${list.dropped_by
            ? `${short(list.occupant_name)} is already dropped on ${dayTitle(list.dropped_by.day)} for ${short(list.dropped_by.add_name)}: take that pick out to swap him out here.`
            : list.moves_full ? "Your picks use up the week's moves left: take one out to add here."
            : 'No free agent who plays that night would start.'}</p>`
          : wide ? html`<table class="pm-adds"><thead><tr><th scope="col">Free agents</th><th scope="col" title="Points that night">Pts</th>
              <th scope="col" title=${occupant ? "The week's lineup points with the swap" : 'The lineup points he adds this week'}>Week</th><th scope="col" title="Games left this week">Left</th></tr></thead>
              <tbody>${shown.map(wideRow)}</tbody></table>`
          : html`<table class="list fixed">
            <thead><tr><th scope="col" style="width: 34px">AI</th><th scope="col">Player</th>
              <th scope="col" class="n" style="width: 50px">Pts</th><th scope="col" class="n" style="width: 58px">Week</th>
              <th scope="col" class="n" style="width: 48px">Left</th></tr></thead>
            <tbody>${shown.map((f) => html`
              <tr class=${sel && sel.player_id === f.player_id ? 'sel' : f.plans ? 'mine' : ''}>
                <td class="state">${f.plans ? 'AI' : ''}</td>
                <td><button type="button" class="link" aria-pressed=${!!sel && sel.player_id === f.player_id}
                  onClick=${() => choosePlayer(f)}>${short(f.player)}${' '}<${InjuryTag} status=${f.status} />${' '}<span class="meta">${posLabel(f.positions)} · ${teamOf(f.player)}</span>${f.days && html`<span class="days">${f.days.map(weekday).join(' ')}</span>`}</button></td>
                <td class="n">${f2(f.pts)}</td><td class="n good">${sg(f.gain)}</td><td class="n dim">${f.games}</td>
              </tr>`)}</tbody></table>`}
      </div>
      <div class="drops">
        <div class="drops-head">${sel ? html`Drop for <${PlayerLink} id=${sel.player_id} cls="named">${short(sel.player)}</${PlayerLink}> <span>· week gain with each</span>` : 'Pick a player for his drops'}</div>
        <div role="radiogroup" aria-label="Drop" class="drop-list">
          ${sel && !drops && !error && html`<${RowsShape} n=${4} />`}
          ${drops && !drops.drops.length && html`<p class="foot">No drop fits: no moves left — take a pick out.</p>`}
          ${drops && drops.drops.map((d) => html`
            <button type="button" role="radio" aria-checked=${d.player_id === drop} onClick=${() => setDrop(d.player_id)}>
              <span class="dot"></span>
              <span class="who">${d.player_id === null ? 'Open roster spot' : short(d.player)}${' '}<span class="meta">${d.player_id === null ? 'nobody dropped' : teamOf(d.player)}${sel && sel.plan_drop === d.player_id && d.player_id !== null ? " · AI's drop" : ''}</span></span>
              <span class="good mono">${sg(d.gain)}</span>
            </button>`)}
        </div>
      </div>
      <div class="sheet-foot">
        <button type="button" class="btn" onClick=${onClose}>Cancel</button>
        <button type="button" class="btn primary" disabled=${busy || !sel || !drops || !drops.drops.length} onClick=${add}>Add${wide && sel ? ` ${short(sel.player)}` : ''}</button>
      </div>
    </section>`;
}

export function Plan({ league, version, wide }) {
  const [week, setWeek] = useState('this');
  // The chip shown: a week plan's label, or 'mine' for your picks alone; A until changed, kept here.
  const [show, setShow] = useState(() => store.get('fh.plan.show') || 'A');
  const [error, setError] = useState(null);
  const [tries, setTries] = useState(0);
  const [sheet, setSheet] = useState(null);
  const [busy, setBusy] = useState(false);
  const [benchOpen, setBenchOpen] = useState(false);     // the bench rows: closed until opened
  const asked = show === 'mine' ? undefined : show;
  const askWeek = () => api.week(league, week, asked), askSugg = () => api.suggestions(league, week);
  const [data, setData] = useState(() => recall(askWeek));
  const [sugg, setSugg] = useState(() => recall(askSugg));
  const edits = useRef(0);       // a read asked for before an edit answers with the week before it

  useEffect(() => {
    let gone = false;
    const before = edits.current;
    const last = recall(askWeek);
    if (last) setData(last);
    setError(null);
    askWeek()
      .then((got) => { if (!gone && before === edits.current) setData(got); })
      .catch((e) => { if (!gone && before === edits.current) { if (!passing(e)) setData(null); setError(e); } });
    return () => { gone = true; };
  }, [league, version, week, show, tries]);

  useEffect(() => {
    let gone = false;
    const last = recall(askSugg);
    if (last) setSugg(last);
    askSugg()
      .then((got) => { if (!gone) setSugg(got); })
      .catch((e) => { if (!gone && !passing(e)) setSugg(null); });     // the banner waits; the calendar stands alone
    return () => { gone = true; };
  }, [league, version, week, tries]);

  const retry = () => setTries((n) => n + 1);
  const choose = (label) => { setShow(label); store.set('fh.plan.show', label); setSheet(null); };
  const edit = async (body) => {
    setBusy(true);
    edits.current += 1;
    try {
      const got = await api.weekEdit(league, { week, show: asked, ...body });
      // Every chip's week holds your picks, and this week's roster carries into the next.
      forgetAnswers((address) => /^\/week\?/.test(address) && (week === 'this' || address.includes('week=next')));
      remember(askWeek, got);
      setData(got);
      setError(null);
    } catch (e) {
      setError(e);
      throw e;
    } finally {
      setBusy(false);
    }
  };
  const tryEdit = (body) => edit(body).catch(() => { /* shown in the error line */ });
  // Saved, then re-planned (a 'plan' on the kept read, in App's refresh strip): the screen
  // re-fetches when it ends.
  const setTogether = async (on) => {
    if (!sugg || on === sugg.together_chosen) return;
    setBusy(true);
    try {
      await api.together(league, { on, week });
      setSugg({ ...sugg, together_chosen: on });
      remember(askSugg, { ...sugg, together_chosen: on });
      askRefresh('plan');
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const banner = sugg && (wide ? html`<div class="plan-page"><div class="plan-side"><${TodayMoves} sugg=${sugg} /><${Upgrades} sugg=${sugg} onTogether=${setTogether} busy=${busy} /></div></div>`
    : html`<${TodayBanner} sugg=${sugg} onTogether=${setTogether} busy=${busy} />`);
  if (error && !data) {
    return error.status === 404
      ? html`<${NoPlan} />`
      : error.status === 409
        ? html`${banner}<div class="empty">${error.message}</div>`
        : html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  }
  if (!data) return html`<${PlanShape} wide=${wide} />`;
  const shown = data.shown;          // the plan drawn, or null: your picks
  const left = data.moves_left - data.used;
  const note = data.picks
    ? `${data.picks} pick${data.picks > 1 ? 's' : ''} · ${left} of ${data.moves_left} move${data.moves_left === 1 ? '' : 's'} left`
    : `No picks yet · ${data.moves_left} move${data.moves_left === 1 ? '' : 's'} left`;
  // The shown plan's picks that are not yours: by the player, its slot in the plan (to take him).
  const ghostIndex = {};
  for (const n of data.nights) for (const m of n.picks) if (m.ghost && m.index !== null) ghostIndex[m.add] = m.index;
  const ghosts = Object.keys(ghostIndex).length;
  const sheetKey = sheet && `${sheet.day}:${sheet.slot}:${sheet.occupant ? sheet.occupant.player_id : ''}`;
  // The PC's cell: his photo, name, positions and team, and his points; what a click does is heldCell's.
  const faces = data.faces || {};
  const wideCell = (n, slot, row, c, pts, extra) => {
    const take = c.ghost && ghostIndex[c.player_id] !== undefined, f = faces[c.player] || {};
    const what = take ? `plan ${shown}'s pickup, click to add him to your picks` : c.rental ? 'your pickup, click to replace' : 'rostered, click to swap for a rental';
    return html`<td><div class="pc-box"><button type="button" class=${`pc ${take ? 'ghost' : c.rental ? 'rental' : ''}${extra}`} disabled=${busy} title=${`${c.player}: ${what}`}
      aria-label=${`${dayTitle(n.day)} ${slot}: ${c.player}, ${what}`}
      onClick=${() => (take ? tryEdit({ action: 'take', label: shown, index: ghostIndex[c.player_id] }) : setSheet({ day: n.day, slot, row, occupant: c }))}>
      <${Photo} src=${f.photo} name=${c.player} size=${36} />
      <span class="pc-who"><span class="pc-name"><span>${short(c.player)}</span><${InjuryTag} status=${c.status} /></span>
        <span class="pc-sub">${[posLabel(f.positions), teamOf(c.player)].filter(Boolean).join(' · ')}${take && html`<span class="pc-plan"> · plan ${shown}</span>`}</span></span>
      <span class="pc-pts">${pts}</span></button></div></td>`;
  };
  // A held player's cell -- the shown plan's pickup not yours (dashed, tap to take), your pickup
  // (⇄, to replace) or a rostered player (to swap out) -- in slot row `row` (a lineup row's
  // index, or `b<i>` for the bench's).
  const heldCell = (n, slot, row, c, pts, extra = '') => {
    const chosen = sheet && sheet.day === n.day && sheet.row === row ? ' chosen' : '';
    if (wide) return wideCell(n, slot, row, c, pts, `${extra}${chosen}`);
    if (c.ghost && ghostIndex[c.player_id] !== undefined) {
      return html`<td class=${`day ghost${extra}${chosen}`}><button type="button" class="cellbtn" disabled=${busy} title=${c.player}
        aria-label=${`${dayTitle(n.day)} ${slot}: ${c.player}, plan ${shown}'s pickup, tap to add him to your picks`}
        onClick=${() => tryEdit({ action: 'take', label: shown, index: ghostIndex[c.player_id] })}>
        <span class="nm">+ ${short(c.player)}</span><span class="pt">${pts} · plan ${shown}</span></button></td>`;
    }
    const what = c.rental ? 'your pickup, tap to replace' : 'rostered, tap to swap for a rental';
    return html`<td class=${`day${c.rental ? ' rental' : ''}${extra}${chosen}`}><button type="button"
      class=${`cellbtn${c.rental ? '' : ' held'}`} disabled=${busy} title=${c.player}
      aria-label=${`${dayTitle(n.day)} ${slot}: ${c.player}, ${what}`}
      onClick=${() => setSheet({ day: n.day, slot, row, occupant: c })}>
      <${PlayerName} name=${`${short(c.player)}${c.rental ? ' ⇄' : ''}`} status=${c.status} /><span class="pt">${pts}</span></button></td>`;
  };
  const benchRows = Math.max(0, ...data.nights.map((n) => n.bench.length));
  const picker = sheet && html`<${Sheet} key=${sheetKey} league=${league} week=${week} sheet=${sheet} wide=${wide}
      onClose=${() => setSheet(null)} onDone=${async (body) => { await edit(body); setSheet(null); }} />`;
  const chips = data.plans.length ? [['mine', 'Mine', `${f2(data.mine_points)} pts`, false],
    ...data.plans.map((p) => [p.label, `Plan ${p.label}`, `${sg(p.points - data.mine_points)} ${wide ? 'pts' : 'vs mine'}`, p.points > data.mine_points + 0.005])] : [];
  const top = html`
    <div class="plan-top">
      ${data.has_next ? html`<${Switch} label="Week" options=${[['this', `Week ${data.week}`], ['next', `Week ${data.next_week}`]]} value=${week} onPick=${setWeek} />` : html`<span class="wk">Week ${data.which === 'next' ? data.next_week : data.week}</span>`}
      <span class="note">${wide ? 'All points are projected · ' : ''}${note}${data.left_out ? html`<span class="bad"> · ${data.left_out} left out</span>` : ''}</span>
    </div>
    ${chips.length > 0 && html`<div class="plan-chips">
      <div class="chips-row" role="group" aria-label="Show plan">
        ${chips.map(([key, label, sub, better]) => {
          const on = key === 'mine' ? !shown : shown === key;
          return html`<button type="button" class=${`pchip ${key === 'mine' ? 'mine' : ''}`} aria-pressed=${on} onClick=${() => choose(key)}>
            <span class="l">${label}</span><span class=${`s ${better && !on ? 'good' : ''}`}>${sub}</span></button>`;
        })}
      </div>
      ${shown && ghosts > 0 && html`<button type="button" class="btn primary use" disabled=${busy}
        onClick=${() => tryEdit({ action: 'use', label: shown })}>Use ${wide ? 'plan ' : ''}${shown}</button>`}
      ${!shown && data.picks > 0 && html`<button type="button" class="btn use" disabled=${busy}
        onClick=${() => tryEdit({ action: 'clear' })}>Clear picks</button>`}
    </div>`}`;
  const said = html`${data.no_plans && html`<div class="plan-none">${data.no_plans}</div>`}
    ${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}`;
  const empty = html`<div class="empty">No nights left to plan this week.</div>`;
  const calendar = html`${top}
    <p class="plan-proj proj">All points here are projected.</p>
    ${said}
    ${!data.nights.length ? empty : html`
    <div class="table-scroll">
      <table class="cal">
        <thead><tr><th scope="col" class="slot">Slot</th>
          ${data.nights.map((n) => html`<th scope="col" class="day"><span class="t">${dayTitle(n.day)}</span>
            <span class="p">${f2(n.points)} pts · <span class=${n.open ? 'bad' : ''}>${n.open} open</span></span></th>`)}
        </tr></thead>
        <tbody>
          <tr><th scope="row" class="slot picks-h">Picks</th>
            ${data.nights.map((n) => html`<td class="day picks">${n.picks.map((m) => html`
              <div class=${`pick ${m.problem ? 'out' : ''} ${m.ghost ? 'ghost' : ''}`}>
                <span>${m.ghost ? `${shown}: ` : ''}${short(m.add_name)} ${m.drop ? `← ${short(m.drop_name)}` : '(open spot)'}${m.kind === 'claim' && !m.problem ? ` · claim, from ${weekday(m.effective)}` : ''}
                  ${m.problem && html`<br /><span class="why">left out: ${m.problem}</span>`}</span>
                ${m.ghost
                  ? html`<button type="button" class="take" aria-label=${`Add ${m.add_name} to your picks`} disabled=${busy || m.index === null}
                      onClick=${() => tryEdit({ action: 'take', label: shown, index: m.index })}>+</button>`
                  : html`<button type="button" aria-label=${`Take out ${m.add_name}`} disabled=${busy}
                      onClick=${() => tryEdit({ action: 'unpick', day: m.picked, add: m.add })}>✕</button>`}
              </div>`)}</td>`)}
          </tr>
          ${data.slot_rows.map((slot, r) => html`<tr class=${r > 0 && data.slot_rows[r - 1] !== slot ? 'sep' : ''}>
            <th scope="row" class="slot">${slot}</th>
            ${data.nights.map((n) => {
              const c = n.cells[r];
              const chosen = sheet && sheet.day === n.day && sheet.row === r ? ' chosen' : '';
              if (!c.player_id) {
                return html`<td class=${`day open${chosen}`}><button type="button" class="cellbtn" disabled=${busy}
                  aria-label=${`${dayTitle(n.day)} ${slot}: open, pick a free agent`}
                  onClick=${() => setSheet({ day: n.day, slot, row: r, occupant: null })}>
                  <span class="nm">(open) +</span><span class="pt">tap to fill</span></button></td>`;
              }
              return heldCell(n, slot, r, c, f2(c.pts));
            })}
          </tr>`)}
          ${benchRows > 0 && html`<tr class="sep bench-h">
            <th scope="row" class="slot"><button type="button" class="bench-toggle" aria-expanded=${benchOpen}
              aria-label=${benchOpen ? 'Hide the bench' : 'Show the bench'} onClick=${() => setBenchOpen(!benchOpen)}>${benchOpen ? '▾' : '▸'} BN</button></th>
            ${data.nights.map((n) => {
              const plays = n.bench.filter((c) => c.plays).length;
              return html`<td class="day"><button type="button" class="cellbtn bench-sum" aria-expanded=${benchOpen}
                onClick=${() => setBenchOpen(!benchOpen)}><span class="nm">${n.bench.length} on the bench</span>
                <span class="pt">${plays} play${plays === 1 ? 's' : ''} that night</span></button></td>`;
            })}
          </tr>`}
          ${benchRows > 0 && benchOpen && Array.from({ length: benchRows }, (_, i) => html`<tr class="bench">
            <th scope="row" class="slot">BN</th>
            ${data.nights.map((n) => {
              const c = n.bench[i];
              if (!c) return html`<td class="day"></td>`;
              const pts = c.plays ? f2(c.pts) : (isHurt(c.status) ? 'not playing' : 'no game');
              return heldCell(n, 'BN', `b${i}`, c, pts, c.plays ? '' : ' idle');
            })}
          </tr>`)}
        </tbody>
      </table>
    </div>`}`;
  // Today's moves, the week and plan chips and the days' header stay at the top; only the
  // calendar's rows scroll (.plan-col).
  if (!wide) return html`<div class="plan-col">${banner}${calendar}</div>${picker}`;
  const openCell = (n, slot, r) => html`<td><div class="pc-box"><button type="button" class=${`pc open${sheet && sheet.day === n.day && sheet.row === r ? ' chosen' : ''}`} disabled=${busy}
    aria-label=${`${dayTitle(n.day)} ${slot}: open, choose a free agent`} onClick=${() => setSheet({ day: n.day, slot, row: r, occupant: null })}><span class="plus" aria-hidden="true">+</span>Open</button></div></td>`;
  const pickChip = (m) => html`<div class=${`pp ${m.problem ? 'out' : m.ghost ? 'ghost' : ''}`}><span title=${`${m.add_name}${m.drop ? ` for ${m.drop_name}` : ''}`}><b>${short(m.add_name)}</b> ${m.drop ? `for ${short(m.drop_name)}` : 'in an open spot'}${m.kind === 'claim' && !m.problem ? ` · claim, from ${weekday(m.effective)}` : ''}
      ${m.problem && html`<span class="why">left out: ${m.problem}</span>`}</span>
    ${m.ghost ? html`<button type="button" class="take" aria-label=${`Add ${m.add_name} to your picks`} title="Add to your picks" disabled=${busy || m.index === null} onClick=${() => tryEdit({ action: 'take', label: shown, index: m.index })}>+</button>`
      : html`<button type="button" aria-label=${`Take out ${m.add_name}`} title="Take out" disabled=${busy} onClick=${() => tryEdit({ action: 'unpick', day: m.picked, add: m.add })}>✕</button>`}</div>`;
  const flipBench = () => setBenchOpen(!benchOpen);
  const board = html`<section class="float" aria-label="The week, slot by slot"><table class="pcal">
    <thead><tr><th scope="col" class="slot">Slot</th>${data.nights.map((n) => html`<th scope="col"><span class="t"><b>${dayTitle(n.day)}</b><span class="mono">${f2(n.points)}</span></span>
      <span class=${`o ${n.open ? 'some' : ''}`}>${n.open ? `${n.open} open` : 'full'}</span></th>`)}</tr></thead>
    <tbody>
      ${data.nights.some((n) => n.picks.length) && html`<tr><th scope="row" class="slot">Picks</th>${data.nights.map((n) => html`<td>${n.picks.map(pickChip)}</td>`)}</tr>`}
      ${data.slot_rows.map((slot, r) => html`<tr class=${r === 0 || data.slot_rows[r - 1] !== slot ? 'sep' : ''}><th scope="row" class="slot">${slot}</th>
        ${data.nights.map((n) => { const c = n.cells[r]; return c.player_id ? heldCell(n, slot, r, c, f2(c.pts)) : openCell(n, slot, r); })}</tr>`)}
      ${benchRows > 0 && html`<tr class="sep"><th scope="row" class="slot">BN</th>${data.nights.map((n) => { const plays = n.bench.filter((c) => c.plays).length; return html`<td><div class="pc-box"><button type="button" class="pc sum"
        aria-expanded=${benchOpen} onClick=${flipBench}><span class="plus" aria-hidden="true">${benchOpen ? '▾' : '▸'}</span>${n.bench.length} on the bench${plays ? ` · ${plays} play${plays === 1 ? 's' : ''}` : ''}</button></div></td>`; })}</tr>`}
      ${benchRows > 0 && benchOpen && Array.from({ length: benchRows }, (_, i) => html`<tr><th scope="row" class="slot">BN</th>
        ${data.nights.map((n) => { const c = n.bench[i]; return c ? heldCell(n, 'BN', `b${i}`, c, c.plays ? f2(c.pts) : isHurt(c.status) ? '' : 'no game', c.plays ? '' : ' idle') : html`<td></td>`; })}</tr>`)}
    </tbody></table></section>`;
  return html`<div class="plan-page">
    <div class="plan-main">${top}${said}${data.nights.length ? board : empty}</div>
    <div class="plan-side">${picker || (sugg && html`<${TodayMoves} sugg=${sugg} /><${Upgrades} sugg=${sugg} onTogether=${setTogether} busy=${busy} />`)}
      ${!picker && html`<p class="foot">Click a slot in the week to choose who plays there that night: an open one, one of your pickups or a player you hold.</p>`}</div>
  </div>`;
}
