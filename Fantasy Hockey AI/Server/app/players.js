// The Free agents screen (redesign plan app-redesign.md, step 2): every free agent from GET /players
// (the newest plan) in one table -- FP, FP/g, ROS and GP for everyone, the skater columns, then the
// goalie columns after a line -- best first by ROS; tap a header to sort by it (again to flip).
// Per game shows the stats as rates.
// Filter: positions, status (free agent or waivers), the nights left this week he plays, teams;
// each one picked shows as a chip under the bar, tapped to take it off. On a phone the filter is a
// bottom sheet; on a PC (`wide`) a panel beside the table, which there is the Roster's (playertable.js),
// with today's games: skaters or goalies, as one can't hold both kinds' columns.
import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.mjs';
import { api } from './api.js';
import { NoPlan, useAnswer, useEscape } from './layout.js';
import { store, TEAMS as TEAM_NAMES, Photo, PlayerName, Owner, SortHead, Switch, Toggle, fullName, Problem } from './ui.js';
import { PlayersShape } from './shapes.js';
import { PlayerTable, seasonValue, statColumns } from './playertable.js';

const POSITIONS = ['C', 'LW', 'RW', 'D', 'G'];
const STATUS = { all: 'Any', fa: 'Free agent', w: 'Waivers' };
const TEAMS = Object.keys(TEAM_NAMES);
const FREE = { team: null };          // everyone listed is a free agent; only the ones on waivers say so
const NO_FILTER = { pos: [], teams: [], status: 'all', days: [] };

const f2 = (x) => (x === null || x === undefined ? '' : Number(x).toFixed(2));
const svPct = (s) => (s.sv_pct ? s.sv_pct.toFixed(3).replace(/^0/, '') : '');

// "2026-10-31" -> "Sat Oct 31" (a date, not a moment).
function dayLabel(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  const date = new Date(y, m - 1, d);
  return `${date.toLocaleDateString('en-US', { weekday: 'short' })} ${date.toLocaleDateString('en-US', { month: 'short' })} ${d}`;
}

// The table's columns: [key, label, class, what it stands for]. A player's cells in the other
// kind's columns stay blank.
function columnsOf(columns) {
  return [
    ['fp', 'FP', 'f', 'Fantasy points this season'], ['fp_per_game', 'FP/g', 'f', 'Fantasy points per game this season'],
    ['ros', 'ROS', 'f ros', 'Projected fantasy points for the rest of the season'], ['gp', 'GP', '', 'Games played'],
    ...columns.skater.map(([key, label]) => [key, label, '', '']),
    ...columns.goalie.map(([key, label], i) => [key, label, i ? '' : 'gk', '']),
    ['sv_pct', 'SV%', '', 'Save percentage'],
  ];
}

const SKATER_ONLY = (columns) => new Set(columns.skater.map(([key]) => key));
const GOALIE_ONLY = (columns) => new Set([...columns.goalie.map(([key]) => key), 'sv_pct']);

// A column's value, the league's scoring stats a game when `perGame`; FP, FP/g, ROS, GP and SV%
// stay as they are.
const NOT_A_COUNT = new Set(['fp', 'fp_per_game', 'ros', 'gp', 'sv_pct']);

function value(row, key, columns, perGame) {
  if (key === 'ros') return row.ros;
  if (row.goalie ? SKATER_ONLY(columns).has(key) : GOALIE_ONLY(columns).has(key)) return null;
  const s = row.season || {};
  const v = s[key];
  if (v === undefined) return null;
  return perGame && s.gp && v !== null && !NOT_A_COUNT.has(key) ? v / s.gp : v;
}

function cellText(row, key, columns, perGame) {
  const v = value(row, key, columns, perGame);
  if (v === null) return '';
  if (key === 'fp' || key === 'fp_per_game') return f2(v);
  if (key === 'ros') return String(Math.round(v));
  if (key === 'sv_pct') return svPct(row.season);
  return perGame && key !== 'gp' ? f2(v) : String(v);
}

// Whether a row passes the filters; `skip` leaves one filter out (a sheet option's own count).
function keeps(row, f, skip) {
  return (skip === 'pos' || !f.pos.length || row.positions.split('/').some((p) => f.pos.includes(p)))
    && (skip === 'team' || !f.teams.length || f.teams.includes(row.team))
    && (f.status === 'all' || (f.status === 'w' ? row.waivers : !row.waivers))
    && (skip === 'day' || !f.days.length || row.nights.some((d) => f.days.includes(d)));
}

// `applied`: the filters that count here (a PC's goalies have no position to pick), `positions` those offered.
function FilterPanel({ data, filter, setFilter, count, onClose, wide, positions = POSITIONS, applied = filter }) {
  const toggle = (key, v) => setFilter({ ...filter, [key]: filter[key].includes(v) ? filter[key].filter((x) => x !== v) : [...filter[key], v] });
  const any = filter.pos.length || filter.teams.length || filter.days.length || filter.status !== 'all';
  return html`<section class=${wide ? 'dock fa-filter' : 'sheet fa-sheet fa-filter'} role="dialog" aria-label="Filter free agents">
    <div class="fa-head">
      <span class="title">Filter</span>
      <span class="acts">
        <button type="button" class=${`link-btn ${any ? 'you' : 'off'}`} onClick=${() => setFilter(NO_FILTER)}>Reset</button>
        <button type="button" class="icon-btn" onClick=${onClose} aria-label="Close"><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"></path></svg></button>
      </span>
    </div>
    <div class="fa-body">
      ${positions.length > 0 && html`<h3 class="sh-sec">Position<span>any of</span></h3>
      <div class="opts five" role="group" aria-label="Position">
        ${positions.map((p) => html`<button type="button" class="opt" aria-pressed=${filter.pos.includes(p)} onClick=${() => toggle('pos', p)}>${p}</button>`)}
      </div>`}
      <h3 class="sh-sec">Status</h3>
      <div class="opts three" role="group" aria-label="Status">
        ${Object.entries(STATUS).map(([v, label]) => html`<button type="button" class="opt" aria-pressed=${filter.status === v}
          onClick=${() => setFilter({ ...filter, status: v })}>${label}</button>`)}
      </div>
      <h3 class="sh-sec">Plays on<span>${data.days.length} night${data.days.length === 1 ? '' : 's'} left this week · any of</span></h3>
      <div class="checks" role="group" aria-label="Plays on">
        ${data.days.map((d, i) => {
          const on = filter.days.includes(d.date);
          const n = data.rows.filter((r) => r.nights.includes(d.date) && keeps(r, applied, 'day')).length;
          return html`<button type="button" class="check" aria-pressed=${on} onClick=${() => toggle('days', d.date)}>
            <span class="lbl"><span class=${`box ${on ? 'on' : ''}`} aria-hidden="true">${on && html`<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"></path></svg>`}</span>
              <span>${dayLabel(d.date)}${i === 0 && d.date === data.day ? html` <span class="dim">today</span>` : ''}</span></span>
            <span class="n">${d.games === null || d.games === undefined ? '' : `${d.games} games · `}${n} FA</span>
          </button>`;
        })}
      </div>
      <h3 class="sh-sec">Team<span>${filter.teams.length ? `${filter.teams.length} picked` : 'any'}</span></h3>
      <div class="opts five teams" role="group" aria-label="Team">
        ${TEAMS.map((t) => {
          const n = data.rows.filter((r) => r.team === t && keeps(r, applied, 'team')).length;
          return html`<button type="button" class=${`opt tm ${n ? '' : 'none'}`} aria-pressed=${filter.teams.includes(t)}
            aria-label=${`${t}, ${n} free agents`} onClick=${() => toggle('teams', t)}>${t}</button>`;
        })}
      </div>
    </div>
    <div class="fa-foot"><button type="button" class="btn primary-light" onClick=${onClose}>Show ${count} players</button></div>
  </section>`;
}

export function Players({ league, version, wide }) {
  const [data, error, retry] = useAnswer(() => api.players(league), [league, version]);
  const [filter, setFilter] = useState(NO_FILTER);
  const [open, setOpen] = useState(false);
  // Skaters or goalies, on a PC; kept on this device.
  const [kind, setKind] = useState(() => (store.get('fh.players.kind') === 'G' ? 'G' : 'S'));
  // The sort: {key, desc}, ROS high to low until a header is tapped; kept on this device.
  const [sort, setSort] = useState(() => {
    try { return JSON.parse(store.get('fh.players.sort')) || { key: 'ros', desc: true }; } catch (_) { return { key: 'ros', desc: true }; }
  });
  // The stats as totals or a game each; kept on this device.
  const [perGame, setPerGame] = useState(() => store.get('fh.players.perGame') === '1');
  useEscape(open, () => setOpen(false));

  if (error && !data) return error.status === 404 ? html`<${NoPlan} />` : html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  if (!data) return html`<${PlayersShape} wide=${wide} />`;

  const cols = columnsOf(data.columns);
  // A new column sorts high to low, a second tap flips it. Blanks (a goalie in a skater column)
  // always last; ties by ROS.
  const sortBy = (key) => {
    const next = sort.key !== key ? { key, desc: true } : { key, desc: !sort.desc };
    setSort(next);
    store.set('fh.players.sort', JSON.stringify(next));
  };
  const flipPerGame = () => { setPerGame(!perGame); store.set('fh.players.perGame', perGame ? '0' : '1'); };
  const shown = data.rows.filter((r) => keeps(r, filter)).sort((a, b) => {
    const x = value(a, sort.key, data.columns, perGame), y = value(b, sort.key, data.columns, perGame);
    if (x === null && y === null) return (b.ros || 0) - (a.ros || 0);
    if (x === null) return 1;
    if (y === null) return -1;
    return x === y ? (b.ros || 0) - (a.ros || 0) : sort.desc ? y - x : x - y;
  });
  const toggle = (key, v) => setFilter({ ...filter, [key]: filter[key].filter((x) => x !== v) });
  // On a PC a position filter is the skaters'.
  const goalie = wide && kind === 'G';
  const applied = !wide ? filter : { ...filter, pos: goalie ? [] : filter.pos.filter((p) => p !== 'G') };
  const chips = [
    ...applied.pos.map((v) => [v, () => toggle('pos', v)]),
    ...filter.teams.map((v) => [v, () => toggle('teams', v)]),
    ...(filter.status !== 'all' ? [[STATUS[filter.status], () => setFilter({ ...filter, status: 'all' })]] : []),
    ...data.days.filter((d) => filter.days.includes(d.date)).map((d) => [`Plays ${dayLabel(d.date).slice(0, 3)}`, () => toggle('days', d.date)]),
  ];
  const sortCol = cols.find((c) => c[0] === sort.key) || cols[2];
  const filterButton = html`<button type="button" class=${`fbtn ${chips.length ? 'on' : ''}`} onClick=${() => setOpen(!open)} aria-haspopup="dialog" aria-expanded=${open}>
    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"></path></svg>Filter
    ${chips.length > 0 && html`<span class="fbadge">${chips.length}</span>`}</button>`;
  const chipRow = html`<div class="chips">
    ${chips.map(([label, remove]) => html`<button type="button" class="fchip" onClick=${remove} aria-label=${`Remove filter ${label}`}>${label}<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"></path></svg></button>`)}
    ${!chips.length && html`<span class="none">All teams · all positions</span>`}
  </div>`;
  const toggleRates = html`<${Toggle} on=${perGame} onFlip=${flipPerGame} title="Show the stats per game">Per game</${Toggle}>`;
  if (wide) {
    // Skaters or goalies: the filters as they are, the sort where that kind has the column.
    const stats = statColumns(data.columns[goalie ? 'goalie' : 'skater'], goalie);
    const by = ['fp', 'fp_per_game', 'ros', ...stats.map(([key]) => key)].includes(sort.key) ? sort : { key: 'ros', desc: true };
    const ofKind = data.rows.filter((r) => r.goalie === goalie);
    const rows = ofKind.filter((r) => keeps(r, applied)).sort((a, b) => {
      const x = seasonValue(a, by.key, perGame) ?? null, y = seasonValue(b, by.key, perGame) ?? null;
      if (x === null || y === null) return (x === null) - (y === null) || (b.ros || 0) - (a.ros || 0);
      return (by.desc ? y - x : x - y) || (b.ros || 0) - (a.ros || 0);
    });
    const pickKind = (to) => { setKind(to); store.set('fh.players.kind', to); };
    return html`<div class="split"><div class="split-main">
      ${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}
      <div class="pt-page"><div class="fa-row">${filterButton}<${Switch} label="Kind" options=${[['S', 'Skaters'], ['G', 'Goalies']]} value=${kind} onPick=${pickKind} />${toggleRates}${chipRow}
          <span class="fa-note">${rows.length} free agent${rows.length === 1 ? '' : 's'}</span></div>
        <${PlayerTable} label=${goalie ? 'Goalies' : 'Skaters'} rows=${rows} stats=${stats} sort=${by} onSort=${sortBy} perGame=${perGame} today=${data.today}
          nameOf=${(r) => fullName(r.player)} extra=${(r) => r.waivers && html`<${Owner} owner=${FREE} waivers />`}
          empty=${html`No free agents match these filters. <button type="button" class="link-btn you" onClick=${() => setFilter(NO_FILTER)}>Clear filters</button>`} /></div>
    </div>${open && html`<${FilterPanel} data=${{ ...data, rows: ofKind }} filter=${filter} applied=${applied} setFilter=${setFilter} count=${rows.length} onClose=${() => setOpen(false)} positions=${goalie ? [] : POSITIONS.slice(0, 4)} wide />`}</div>`;
  }

  const table = html`
    ${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}
    <div class="fa-bar">
      <div class="fa-row">
        ${filterButton}
        ${chipRow}
        ${toggleRates}
      </div>
      <span class="fa-note">${shown.length} free agent${shown.length === 1 ? '' : 's'} · best first by <b class="you">${sortCol[1]}${sort.desc ? '' : ' (lowest first)'}</b></span>
    </div>
    <div class="table-scroll"><table class="roster fa">
      <tbody>
        <tr class="sub">
          <th scope="col" class="stick">Player</th>
          ${cols.map(([key, label, cls, title]) => html`<${SortHead} id=${key} label=${label} title=${title} cls=${cls} proj=${key === 'ros'} sort=${sort} onSort=${sortBy}
            style=${key === 'fp_per_game' ? 'color: var(--text)' : ''} />`)}
        </tr>
        ${shown.map((r) => html`<tr>
          <th scope="row" class="stick">
            <div class="pcell"><${Photo} src=${r.photo} name=${r.name} />
              <span class="pcol"><${PlayerName} id=${r.player_id} name=${r.name} positions=${r.positions} status=${r.flag} title=${r.player} />
                ${r.waivers && html`<${Owner} owner=${FREE} waivers />`}</span></div>
          </th>
          ${cols.map(([key, , cls]) => html`<td class=${key === 'ros' ? `${cls} proj` : cls} style=${key === 'fp_per_game' ? 'font-weight: 600' : ''}>${cellText(r, key, data.columns, perGame)}</td>`)}
        </tr>`)}
        ${!shown.length && html`<tr><td colspan=${cols.length + 1} class="txt fa-empty"><div>No free agents match these filters.
          <button type="button" class="link-btn you" onClick=${() => setFilter(NO_FILTER)}>Clear filters</button></div></td></tr>`}
      </tbody>
    </table></div>`;
  const panel = open && html`<${FilterPanel} data=${data} filter=${filter} setFilter=${setFilter} count=${shown.length}
    onClose=${() => setOpen(false)} />`;
  return html`${table}${open && html`<div class="scrim" aria-hidden="true" onClick=${() => setOpen(false)}></div>`}${panel}`;
}
