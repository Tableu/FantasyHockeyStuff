// The Players tab (plan players-tab, the design canvas's Players board), from GET /nhl-players: every
// NHL player at once, his season or his last 10 games. A search on top finds anyone and opens his
// page. Leaders: the first few in each stat, a heading opening everyone. Stats: a sortable table, in
// the player page's groups and colours. Trends: who has changed most lately, and whose luck should
// turn. In a league your players are blue and free agents tagged. The free agents worth adding are
// players.js's. The numbers are last night's. On a PC (plan pc-layout.md) each table and list is a box,
// and a window with the room shows every stat in one table under the groups' names.
import { html, useState, useMemo, useRef } from './vendor/htm-preact-3.1.1.mjs';
import { api } from './api.js';
import { useAnswer, useWide } from './layout.js';
import { store, TEAMS, Owner, Switch, PageTabs, SortHead, displayNames, Sh, Problem, PlayerBlock } from './ui.js';
import { ADVANCED, f0, f1, f2, mmss, percentSave, missing } from './player.js';
import { NhlPlayersShape, SEARCH_ICON } from './shapes.js';

const VIEWS = [['leaders', 'Leaders'], ['stats', 'Stats'], ['trends', 'Trends']];
const SPANS = [['season', 'Season'], ['last10', 'Last 10']];
const POSITIONS = [['S', 'All', 'Skaters'], ['F', 'F', 'Forwards'], ['D', 'D', 'Defensemen'], ['G', 'G', 'Goalies']];
const ROOMY_PX = 1280;                     // a window this wide shows the advanced stats in one table,
const FULL_PX = 1760;                      // and one this wide every stat
const ROWS = 50;                           // the table's rows at first, and with each "Show more"
const REGULAR = { S: 10, G: 4 };           // last games (a goalie's starts) enough for a trend
const FREE = { team: null };

// ---------- the stats ----------

// What the player page has no box for, as its ADVANCED: [column, how it is written, what it is, kind].
const whole = (x) => (missing(x) ? '—' : String(x));
const COUNTS = {
  gp: ['GP', whole, 'Games played'], goals: ['G', whole, 'Goals'], assists: ['A', whole, 'Assists'], points: ['PTS', whole, 'Points'],
  ppp: ['PPP', whole, 'Power-play points'], shp: ['SHP', whole, 'Short-handed points'], shots: ['SOG', whole, 'Shots on goal'], hits: ['HIT', whole, 'Hits'],
  blocks: ['BLK', whole, 'Blocked shots'], pim: ['PIM', whole, 'Penalty minutes'], toi_pg: ['TOI', mmss, 'Ice time per game'],
  wins: ['W', whole, 'Wins'], losses: ['L', whole, 'Losses'], ot_losses: ['OTL', whole, 'Overtime losses'], shutouts: ['SO', whole, 'Shutouts'],
  gaa: ['GAA', f2, 'Goals against per 60 minutes; fewer is better', 'low'], saves: ['SV', whole, 'Saves'],
};
// Column names short enough for a phone; the player page's otherwise.
const HEADS = {
  attempts_pg: 'Att/g', chances_pg: 'Chn/g', high_danger_pg: 'HD/g', toi_5v5_pg: '5v5', pp_toi_pg: 'PP', pp_share: 'PP%', oz_start_pct: 'OZ%', goals_minus_ixg: 'G−xG',
  sh_pct_vs_career: 'vs car', on_ice_sh_pct: 'On-ice', sv_pct_5v5: '5v5', quality_start_pct: 'QS%', start_share: 'Start%', shots_per_start: 'SA/st',
  xga_per_start: 'xGA', high_danger_per_start: 'HDA', goals_for_per_start: 'GF', win_pct: 'Win%', sv_pct_vs_career: 'vs car',
};
// Shares as whole numbers here: a phone's table has no room for more.
const WHOLE = Object.fromEntries(['pp_share', 'oz_start_pct', 'ipp'].map((key) => [key, [ADVANCED[key][0], f0, ...ADVANCED[key].slice(2)]]));
const stat = (key) => COUNTS[key] || WHOLE[key] || ADVANCED[key];
const headOf = (key) => HEADS[key] || stat(key)[0];
// The table's groups: [name, columns, the one it opens sorted by]; Main and Extra count everyone, the
// others only those with enough games to rank.
const SKATER_GROUPS = [
  ['Main', ['gp', 'goals', 'assists', 'points', 'ppp', 'shots'], 'points'], ['Extra', ['toi_pg', 'hits', 'blocks', 'pim', 'shp'], 'hits'],
  ['Shooting', ['attempts_pg', 'chances_pg', 'high_danger_pg', 'ixg_pg'], 'ixg_pg'], ['Role', ['toi_5v5_pg', 'pp_toi_pg', 'pp_share', 'oz_start_pct'], 'toi_5v5_pg'],
  ['On ice', ['cf_pct', 'xg_pct', 'xgf_60'], 'xg_pct'], ['Luck', ['goals_minus_ixg', 'sh_pct', 'sh_pct_vs_career', 'on_ice_sh_pct', 'ipp', 'pdo'], 'goals_minus_ixg'],
];
const GOALIE_GROUPS = [
  ['Main', ['gp', 'wins', 'losses', 'ot_losses', 'sv_pct', 'gaa'], 'wins'], ['Stopping', ['sv_pct', 'gsax', 'sv_pct_5v5', 'quality_start_pct', 'shutouts'], 'gsax'],
  ['Workload', ['start_share', 'shots_per_start', 'xga_per_start', 'high_danger_per_start'], 'start_share'], ['Team', ['goals_for_per_start', 'win_pct'], 'win_pct'],
  ['Luck', ['sv_pct_vs_career', 'high_danger_sv_pct'], 'sv_pct_vs_career'],
];
const COUNTED = new Set(['Main', 'Extra']);
const EVERYTHING = 'Everything';
const across = (groups, names) => groups.filter(([name]) => names.includes(name)).flatMap(([, keys]) => keys);
const ROOMY_SKATERS = [['Main', ['gp', 'goals', 'assists', 'points', 'toi_pg', 'ppp', 'shp', 'shots', 'hits', 'blocks', 'pim'], 'points'],
  ['Advanced', across(SKATER_GROUPS, ['Shooting', 'Role', 'On ice', 'Luck']), 'ixg_pg']];
const ROOMY_GOALIES = [['Main', ['gp', 'wins', 'losses', 'ot_losses', 'shutouts', 'gaa', 'saves', 'sv_pct'], 'wins'],
  ['Advanced', [...new Set(across(GOALIE_GROUPS, ['Stopping', 'Workload', 'Team', 'Luck']))].filter((k) => k !== 'shutouts'), 'gsax']];
// Every stat at once: what he has counted, then the groups, each under its name (`BANDS`, by its first column).
const FULL_SKATERS = [[EVERYTHING, ROOMY_SKATERS.flatMap(([, keys]) => keys), 'points']];
const FULL_GOALIES = [[EVERYTHING, [...ROOMY_GOALIES[0][1].filter((k) => k !== 'sv_pct'), ...ROOMY_GOALIES[1][1]], 'wins']];
const BANDS = Object.fromEntries([...SKATER_GROUPS, ...GOALIE_GROUPS].filter(([name]) => !COUNTED.has(name)).map(([name, keys]) => [keys[0], name]));
const bandsOf = ([name, keys], span) => (name !== EVERYTHING ? null : keys.reduce((bands, key, i) => {
  if (i === 0 || BANDS[key]) bands.push([i === 0 ? SPANS.find(([id]) => id === span)[1] : BANDS[key], 0]);
  bands[bands.length - 1][1] += 1;
  return bands;
}, []));
// `room`: 0 a phone or a narrow window, 1 ROOMY_PX, 2 FULL_PX.
const groupsFor = (goalie, room) => (goalie ? [GOALIE_GROUPS, ROOMY_GOALIES, FULL_GOALIES] : [SKATER_GROUPS, ROOMY_SKATERS, FULL_SKATERS])[room];
const useRoom = (wide) => { const roomy = useWide(ROOMY_PX), full = useWide(FULL_PX); return !wide ? 0 : full ? 2 : roomy ? 1 : 0; };
// A box as wide as its columns need: a short table is not pulled across a wide window.
const boxWidth = (columns) => `max-width: ${260 + 72 * columns}px`;

const SKATER_LEADERS = [['points', 'Points'], ['goals', 'Goals'], ['assists', 'Assists'], ['ppp', 'PP points'], ['shots', 'Shots'], ['hits', 'Hits'], ['blocks', 'Blocks'], ['toi_pg', 'Ice time']];
const GOALIE_LEADERS = [['wins', 'Wins'], ['sv_pct', 'Save %'], ['gsax', 'Goals saved'], ['gaa', 'GAA'], ['shutouts', 'Shutouts'], ['quality_start_pct', 'Quality starts %']];
const TIMES = new Set(['toi_pg', 'toi_5v5_pg', 'pp_toi_pg']);              // as 23:51: a wider column
const PER_GAME = new Set(['toi_pg', 'gaa', ...Object.keys(ADVANCED)]);       // a leader needs games enough to rank

// ---------- the players ----------

// The answer's rows with their numbers by name: `of(span, key)` and `rank(span, key)`, null where there is none.
function peopleOf(data) {
  const kind = (part, goalie) => {
    const at = Object.fromEntries(part.columns.map((c, i) => [c, i])), ranks = Object.fromEntries(part.stats.map((c, i) => [c, i]));
    return part.players.map((p) => {
      const owner = data.owners ? data.owners[p.id] : undefined;
      return { ...p, goalie, group: goalie ? 'G' : p.position === 'D' ? 'D' : 'F', mine: owner === 1, free: owner === 0, holder: typeof owner === 'string' ? owner : null,
        photo: p.nhl_id && p.team ? `${data.photos}${p.team}/${p.nhl_id}.png` : null, plain: plainText(p.name),
        of: (span, key) => (p[span] && at[key] !== undefined ? p[span].values[at[key]] : null),
        rank: (span, key) => (p[span] && ranks[key] !== undefined ? p[span].percentiles[ranks[key]] : null),
        ranked: (span) => !!p[span] && p[span].percentiles.some((x) => x !== null) };
    });
  };
  const skaters = kind(data.skaters, false), goalies = kind(data.goalies, true), all = [...skaters, ...goalies];
  return { skaters, goalies, all, short: displayNames(all.map((p) => [p.id, p.name]), 'short') };
}
// A name as it is typed: no accents, no capitals.
const plainText = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

// Best first by a stat: the most, or the fewest where fewer is better; a tie to fewer games, then the name.
function inOrder(people, key, span, best = true) {
  const up = (stat(key)[3] === 'low' ? -1 : 1) * (best ? 1 : -1);
  return people.filter((p) => !missing(p.of(span, key))).sort((a, b) => up * (b.of(span, key) - a.of(span, key))
    || a.of(span, 'gp') - b.of(span, 'gp') || a.name.localeCompare(b.name));
}

// His place among those he is ranked with as a colour, as on his page (player.js Box).
function toneOf(p, span, key) {
  const kind = stat(key)[3], rank = p.rank(span, key);
  if (rank === null || kind === 'flat') return '';
  const good = kind === 'low' ? 100 - rank : rank, third = good >= 67 ? 0 : good <= 33 ? 1 : 2;
  return (kind === 'luck' ? ['hot', 'cold', ''] : ['hi', 'lo', ''])[third];
}

// What he normally has in a luck stat, which its colour is against.
const usualOf = (p, span, key) => { const usual = p.of(span, `${key}_usual`); return missing(usual) ? undefined : `Usual for him: ${stat(key)[1](usual)}`; };

// Him in a list: photo, name, then his position, team, injury and whether he is free in your league.
const Who = ({ p, name, size = 30 }) => html`<${PlayerBlock} id=${p.id} name=${name} title=${p.holder ? `${p.name} · ${p.holder}` : p.name} photo=${p.photo} size=${size}
  positions=${p.position} team=${p.team} status=${p.status} yours=${p.mine}>${p.free && html`<${Owner} owner=${FREE} />`}</${PlayerBlock}>`;

// ---------- the views ----------

function Leaders({ people, nameOf, goalie, span, count, open, size }) {
  return html`<div class="np-cards">${(goalie ? GOALIE_LEADERS : SKATER_LEADERS).map(([key, label]) => html`<section class="np-card">
    <h2><button type="button" title=${`${stat(key)[2]}: see everyone`} onClick=${() => open(key)}>${label}<span aria-hidden="true">›</span></button></h2>
    ${inOrder(PER_GAME.has(key) ? people.filter((p) => p.ranked(span)) : people, key, span).slice(0, count).map((p) => html`<div class="np-row">
      <${Who} p=${p} name=${nameOf(p)} size=${size} /><span class="np-v">${stat(key)[1](p.of(span, key))}</span></div>`)}</section>`)}</div>`;
}

// What the table counts and what its colours say; `count` a shape while it is not known.
function StatsKey({ group, count, pos, ranked = !COUNTED.has(group[0]) && group[0] !== EVERYTHING }) {
  const [name, keys] = group, counted = COUNTED.has(name), kinds = new Set(counted ? [] : keys.map((k) => (stat(k)[3] === 'luck' ? 'luck' : 'rank')));
  return html`<p class="tt-key"><span class="dim">${count} ${{ S: 'skaters', F: 'forwards', D: 'defensemen', G: 'goalies' }[pos]}${ranked ? ' with enough games to rank' : ''}</span>
    ${kinds.has('rank') && html`<span class="hi">Green: best third</span><span class="lo">Red: worst third</span>`}
    ${kinds.has('luck') && html`<span class="hot">Orange: running hot</span><span class="cold">Blue: running cold</span>${pos !== 'G' && html`<span class="dim">Against his own usual</span>`}`}</p>`;
}

function Stats({ people, nameOf, group, span, sort, setSort, rows, more, pos, wide }) {
  const [name, keys, first] = group, counted = COUNTED.has(name);
  const by = sort && keys.includes(sort.key) ? sort : { key: first, desc: true };
  // By a rate, only those with enough games for one: a single good night would lead it.
  const ranked = name === EVERYTHING ? !!ADVANCED[by.key] : !counted;
  const list = inOrder(ranked ? people.filter((p) => p.ranked(span)) : people, by.key, span, by.desc);
  const bands = bandsOf(group, span), starts = (k, i) => (bands && (i === 0 || BANDS[k]) ? 'np-start' : '');
  const tap = (key) => setSort({ key, desc: by.key === key ? !by.desc : true });
  return html`
    <${StatsKey} group=${group} count=${list.length} pos=${pos} ranked=${ranked} />
    <section class=${wide ? 'float np-float' : ''} style=${wide ? boxWidth(keys.length) : ''}><table class=${`tt np-table ${keys.length === 6 && !wide ? 'np-six' : ''} ${bands ? 'np-full' : ''}`}>
      ${bands && html`<colgroup><col class="np-who-col" />${keys.map((k) => html`<col class=${TIMES.has(k) ? 'np-time-col' : ''} />`)}</colgroup>`}
      <thead>${bands && html`<tr class="np-bands"><th></th>${bands.map(([label, n]) => html`<th scope="colgroup" colspan=${n} class="np-start">${label}</th>`)}</tr>`}<tr><th scope="col" class="tm">Player</th>${keys.map((k, i) => html`<${SortHead} id=${k} label=${headOf(k)} title=${stat(k)[2]} cls=${`n ${starts(k, i)}`} sort=${by} onSort=${tap} />`)}</tr></thead>
      <tbody>${list.slice(0, rows).map((p) => html`<tr key=${p.id}><th scope="row"><${Who} p=${p} name=${nameOf(p)} size=${wide ? 36 : 30} /></th>
        ${keys.map((k, i) => html`<td class=${`n ${starts(k, i)} ${counted ? '' : toneOf(p, span, k)} ${k === by.key ? 'np-by' : ''}`} title=${usualOf(p, span, k)}>${stat(k)[1](p.of(span, k))}</td>`)}</tr>`)}</tbody>
    </table></section>
    ${list.length > rows && html`<button type="button" class="np-more" onClick=${more}>Show ${Math.min(ROWS, list.length - rows)} more of ${list.length - rows}</button>`}
    ${!list.length && html`<p class="empty">No players to show.</p>`}`;
}

const signedBy = (write) => (x) => (x > 0 ? '+' : '−') + write(Math.abs(x));
const round = (x, digits) => Number(x.toFixed(digits));
// What can change: [name, what is compared, up, down, his numbers {was, now, change} or null, how each is
// written, how the change is]. The change is between the numbers as shown.
const versus = (read, digits) => (p) => {
  const was = read(p, 'season'), now = read(p, 'last10');
  return missing(was) || missing(now) ? null : { was: round(was, digits), now: round(now, digits), change: round(now, digits) - round(was, digits) };
};
// A luck stat over what he normally has in it (the league's average before the nightly that adds his usual).
const aboveUsual = (p, key) => { const d = p.of('season', key); return missing(d) ? null : d - (p.of('season', `${key}_usual`) || 0); };
const SKATER_TRENDS = [
  ['Scoring', 'points a game, season → last 10', 'Heating up', 'Cooling off', versus((p, s) => p.of(s, 'points') / p.of(s, 'gp'), 2), f2, signedBy(f2)],
  ['Ice time', 'a game, season → last 10', 'More ice time', 'Less ice time', versus((p, s) => p.of(s, 'toi_pg'), 0), mmss, signedBy(mmss)],
  ['Luck', 'goals against what his shots usually bring him', 'Running hot', 'Running cold', (p) => { const d = aboveUsual(p, 'goals_minus_ixg'); return missing(d) ? null : { change: round(d, 1), note: `${p.of('season', 'goals')} G, ${f1(p.of('season', 'goals') - round(d, 1))} exp.` }; }, null, signedBy(f1)],
];
const GOALIE_TRENDS = [
  ['Form', 'save %, season → last 10 starts', 'Playing better', 'Playing worse', versus((p, s) => p.of(s, 'sv_pct'), 1), percentSave, signedBy((x) => (x / 100).toFixed(3).slice(1))],
  ['Starts', "share of his team's games, season → last 10", 'Starting more', 'Starting less', versus((p, s) => p.of(s, 'start_share'), 0), (x) => `${f0(x)}%`, signedBy(f0)],
  ['Luck', 'save % against his career, in points', 'Running hot', 'Running cold', (p) => { const d = p.of('season', 'sv_pct_vs_career'); return missing(d) ? null : { change: round(d, 1), note: `SV% ${percentSave(p.of('season', 'sv_pct'))}` }; }, null, signedBy(f1)],
];

const TrendsKey = ({ luck, goalie }) => html`<p class="tt-key"><span class="dim">${luck ? 'Mostly luck, so it tends to even out: hot players usually cool, cold ones usually pick up.'
  : goalie ? `Goalies with ${REGULAR.G} or more recent starts.` : 'Regulars: their last 10 games against their season.'}</span></p>`;

function Trends({ people, nameOf, trend, goalie, count, wide }) {
  const [, compared, up, down, read, write, change] = trend, luck = !write;
  const list = people.filter((p) => p.ranked('season') && p.last10 && p.of('last10', 'gp') >= REGULAR[goalie ? 'G' : 'S'])
    .map((p) => ({ p, ...read(p) })).filter((r) => r.change).sort((a, b) => b.change - a.change || a.p.name.localeCompare(b.p.name));
  const side = (title, tone, rows) => html`<section class=${wide ? 'float' : ''}><h2 class=${`np-side ${tone}`}>${title}<span>${compared}</span></h2>
    ${rows.map((r) => html`<div class="np-row"><${Who} p=${r.p} name=${nameOf(r.p)} size=${wide ? 36 : 30} /><span class="np-from">${luck ? r.note : `${write(r.was)} → ${write(r.now)}`}</span><span class=${`np-v ${tone}`}>${change(r.change)}</span></div>`)}
    ${!rows.length && html`<p class="empty">Nobody right now.</p>`}</section>`;
  return html`<${TrendsKey} luck=${luck} goalie=${goalie} />
    <div class="np-trends">${side(up, luck ? 'hot' : 'hi', list.filter((r) => r.change > 0).slice(0, count))}${side(down, luck ? 'cold' : 'lo', list.filter((r) => r.change < 0).reverse().slice(0, count))}</div>`;
}

// Anyone by part of his name, those whose first or last name starts with it first.
function Found({ people, nameOf, text, wide }) {
  const starts = (p) => p.plain.startsWith(text) || p.plain.includes(` ${text}`);
  const found = people.filter((p) => p.plain.includes(text)).sort((a, b) => starts(b) - starts(a) || b.of('season', 'gp') - a.of('season', 'gp')).slice(0, 20);
  if (!found.length) return html`<p class="empty">No player by that name this season.</p>`;
  return html`<div class=${`np-found ${wide ? 'float' : ''}`}>${found.map((p) => html`<div class="np-row"><${Who} p=${p} name=${nameOf(p)} size=${wide ? 36 : 30} /><span class="np-from">${p.goalie
    ? ['wins', 'losses', 'ot_losses'].map((k) => p.of('season', k)).join('-') : `${p.of('season', 'gp')} GP, ${p.of('season', 'points')} PTS`}</span></div>`)}</div>`;
}

// ---------- the tab ----------

// What the tab was left on, kept on this device.
const KEPT = 'fh.nhlplayers';
const FRESH = { view: 'leaders', pos: 'S', span: 'season', group: 'Main', sort: null, trend: 0 };
const kept = () => { try { return { ...FRESH, ...JSON.parse(store.get(KEPT)) }; } catch (_) { return FRESH; } };
const groupOf = (look, room) => { const groups = groupsFor(look.pos === 'G', room); return groups.find(([name]) => name === look.group) || groups[0]; };
const positions = (wide) => POSITIONS.map(([id, short, name]) => [id, wide ? name : short, wide ? undefined : name]);
const spansOf = (look) => look.view !== 'trends';

// The tab before its data, or before the app knows its league (App).
export function NhlPlayersHold({ wide }) {
  const room = useRoom(wide), look = kept(), goalie = look.pos === 'G', group = groupOf(look, room);
  return html`<${NhlPlayersShape} look=${look} views=${VIEWS} positions=${positions(wide)} spans=${SPANS} groups=${groupsFor(goalie, room).map(([name]) => [name, name])}
    group=${group[0]} columns=${group[1].map(headOf)} bands=${bandsOf(group, look.span)} times=${group[1].map((k) => TIMES.has(k))} box=${boxWidth(group[1].length)} cards=${(goalie ? GOALIE_LEADERS : SKATER_LEADERS).map(([, label]) => label)}
    trends=${(goalie ? GOALIE_TRENDS : SKATER_TRENDS).map(([name], i) => [i, name])} heads=${(goalie ? GOALIE_TRENDS : SKATER_TRENDS)[look.trend].slice(1, 4)} count=${5} wide=${wide} roomy=${room > 0}
    note=${look.view === 'trends' ? html`<${TrendsKey} luck=${look.trend === 2} goalie=${goalie} />` : html`<${StatsKey} group=${group} count=${html`<${Sh} w=${18} />`} pos=${look.pos} />`} />`;
}

export function NhlPlayers({ league, version, wide }) {
  const [data, error, retry] = useAnswer(() => api.nhlPlayers(league), [league, version]);
  const everyone = useMemo(() => data && peopleOf(data), [data]);
  const [look, setLook] = useState(kept);
  const [text, setText] = useState('');
  const [filter, setFilter] = useState({ open: false, team: '', whose: 'all' });
  const [rows, setRows] = useState(ROWS);
  const room = useRoom(wide), roomy = room > 0;
  const top = useRef(null);
  if (error && !data) return html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  if (!data) return html`<${NhlPlayersHold} wide=${wide} />`;

  // Another list starts at its top; another sort keeps the place.
  const toTop = () => { const screen = top.current && top.current.closest('.screen'); if (screen) screen.scrollTop = 0; };
  const change = (next) => {
    setLook((was) => { const now = { ...was, ...next }; store.set(KEPT, JSON.stringify(now)); return now; });
    if (!('sort' in next) || 'view' in next) { setRows(ROWS); toTop(); }
  };
  const pick = (next) => { setFilter({ ...filter, ...next }); setRows(ROWS); toTop(); };
  const goalie = look.pos === 'G', groups = groupsFor(goalie, room), group = groupOf(look, room), whose = data.owners ? filter.whose : 'all';
  const people = (goalie ? everyone.goalies : everyone.skaters).filter((p) => (look.pos === 'S' || p.group === look.pos) && (!filter.team || p.team === filter.team)
    && (whose === 'all' || (whose === 'free' ? p.free : p.mine)));
  const nameOf = (p) => (wide ? p.name : everyone.short[p.id]);
  const trends = goalie ? GOALIE_TRENDS : SKATER_TRENDS;
  const typed = plainText(text.trim()), filters = (filter.team ? 1 : 0) + (whose !== 'all' ? 1 : 0);
  const openStat = (key) => change({ view: 'stats', group: groups.find(([, keys]) => keys.includes(key))[0], sort: { key, desc: true } });
  const spans = html`<${Switch} label="Games counted" options=${SPANS} value=${look.span} onPick=${(span) => change({ span })} />`;
  const groupSwitch = html`<${Switch} label="Stats" options=${groups.map(([name]) => [name, name])} value=${group[0]} onPick=${(name) => change({ group: name, sort: null, view: 'stats' })} />`;

  return html`<div class="np" ref=${top}>
    ${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}
    <div class="np-top">
      <div class="np-search">
        <label>${SEARCH_ICON}
          <input type="search" aria-label="Find a player" placeholder="Find a player" autocomplete="off" autocorrect="off" spellcheck=${false} enterkeyhint="search" value=${text}
            onInput=${(e) => { setText(e.currentTarget.value); toTop(); }} onKeyDown=${(e) => { if (e.key === 'Escape' && text) { e.stopPropagation(); setText(''); } }} /></label>
        <button type="button" class=${`fbtn ${filters ? 'on' : ''}`} aria-expanded=${filter.open} onClick=${() => pick({ open: !filter.open })}>Filter${filters > 0 && html`<span class="fbadge">${filters}</span>`}</button>
      </div>
      ${!typed && html`<${PageTabs} label="Players views" tabs=${VIEWS} value=${look.view} onPick=${(view) => change({ view })} />`}
    </div>
    ${filter.open && !typed && html`<div class="np-filter">
      <select aria-label="Team" value=${filter.team} onChange=${(e) => pick({ team: e.currentTarget.value })}><option value="">All teams</option>${Object.keys(TEAMS).map((t) => html`<option value=${t}>${t}</option>`)}</select>
      ${data.owners && html`<${Switch} label="Whose" options=${[['all', 'Everyone'], ['free', 'Free agents'], ['mine', 'Yours']]} value=${whose} onPick=${(to) => pick({ whose: to })} />`}
      ${filters > 0 && html`<button type="button" class="link-btn you" onClick=${() => pick({ team: '', whose: 'all' })}>Clear</button>`}</div>`}
    ${typed ? html`<${Found} people=${everyone.all} nameOf=${nameOf} text=${typed} wide=${wide} />` : html`
      <div class="bar np-bar"><${Switch} label="Position" options=${positions(wide)} value=${look.pos} onPick=${(pos) => change({ pos, ...((pos === 'G') === goalie ? {} : { trend: 0, sort: null, view: look.view }) })} />
        ${spansOf(look) ? spans : html`<${Switch} label="Trend" options=${trends.map(([name], i) => [i, name])} value=${look.trend} onPick=${(trend) => change({ trend })} />`}
        ${roomy && groups.length > 1 && look.view === 'stats' && groupSwitch}</div>
      ${!roomy && look.view === 'stats' && html`<div class="np-groups">${groupSwitch}</div>`}
      ${!people.length ? html`<p class="empty">${everyone.all.length ? 'No players match these filters.' : 'No games yet this season.'}</p>`
        : look.view === 'leaders' ? html`<${Leaders} people=${people} nameOf=${nameOf} goalie=${goalie} span=${look.span} count=${5} size=${wide ? 36 : 26} open=${openStat} />`
          : look.view === 'stats' ? html`<${Stats} people=${people} nameOf=${nameOf} group=${group} span=${look.span} sort=${look.sort} setSort=${(sort) => change({ sort })}
              rows=${rows} more=${() => setRows(rows + ROWS)} pos=${look.pos} wide=${wide} />`
            : html`<${Trends} people=${people} nameOf=${nameOf} trend=${trends[look.trend] || trends[0]} goalie=${goalie} count=${wide ? 14 : 8} wide=${wide} />`}`}
  </div>`;
}
