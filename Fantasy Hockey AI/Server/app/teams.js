// The Teams tab (plan teams-tab, the design canvas's Teams board), from GET /teams: every team at
// once. Week: the fantasy week's games, this one's or the next's -- who has the most still to play,
// on light nights, against whom (the fantasy points a team allows, in your league). Standings: by
// division, wild card or league. Stats: each team's numbers, coloured by their place. Opponents (in a
// league): who gives up the most fantasy points, and who plays them next. A team opens its page. On a
// PC the standings are a column at the left of the other views, and every table is a box of its own
// (plan pc-layout.md). The numbers are last night's.
import { html, useState } from './vendor/htm-preact-3.1.1.mjs';
import { api } from './api.js';
import { useAnswer, useWide, dateOf } from './layout.js';
import { store, teamLabel, TeamLink, Logo, Switch, PageTabs, SortHead, monthDay, Problem } from './ui.js';
import { STATS } from './team.js';
import { TeamsShape } from './shapes.js';

// The views; Opponents needs a league's scoring, and beside the standings they are no view of their own.
const VIEWS = [['week', 'Week'], ['standings', 'Standings'], ['stats', 'Stats'], ['opponents', 'Opponents']];
const viewsFor = (fantasy, beside) => VIEWS.filter(([id]) => (fantasy || id !== 'opponents') && !(beside && id === 'standings'));
const BESIDE_PX = 1280;                    // a window this wide has room for the standings beside the rest
const GROUPS = [['F', 'forwards'], ['D', 'defensemen'], ['G', 'goalies']];
const TEAM_COUNT = 32;
// A place among the teams as a tone: the best eleven, the worst eleven.
const toneOf = (place) => (place <= 11 ? 'hi' : place > TEAM_COUNT - 11 ? 'lo' : '');

// What the tab was left on, kept on this device; not the week, which goes stale.
const KEPT = 'fh.teamstab';
const kept = () => { try { return JSON.parse(store.get(KEPT)) || {}; } catch (_) { return {}; } };
// The view shown: the last one where it is offered, else Week in a league and Standings without.
const viewOf = (view, views, fantasy) => (views.some(([id]) => id === view) ? view : fantasy || !views.some(([id]) => id === 'standings') ? 'week' : 'standings');

// The tab before its data, or before the app knows its league (App).
export function TeamsHold({ league, wide }) {
  const beside = useWide(BESIDE_PX) && wide;
  const views = viewsFor(!!league, beside);
  return html`<${TeamsShape} view=${viewOf(kept().view, views, !!league)} views=${views} league=${league} beside=${beside} wide=${wide} />`;
}

const Team = ({ abbr, short }) => html`<${TeamLink} abbr=${abbr}><span class="tt-team"><${Logo} abbr=${abbr} /><span class="tt-name">${short ? abbr : teamLabel(abbr)}</span></span></${TeamLink}>`;

// ---------- the week ----------

// Each team's week: its game by date, how many are still to play and how many of those on a light
// night, and how soft their opponents are (the mean place of the points they allow; 1 = the most).
function weekRows(data, week, group) {
  const allowed = Object.fromEntries(data.teams.map((t) => [t.team, t.facing && t.facing[group]]));
  return data.teams.map((t) => {
    const games = Object.fromEntries(t.games.filter((g) => g.date in week.nights).map((g) => [g.date, { ...g, allowed: allowed[g.opp] }]));
    const left = Object.values(games).filter((g) => g.date >= data.today);
    const places = left.filter((g) => g.allowed).map((g) => g.allowed[1]);
    return { team: t.team, games, left: left.length, light: left.filter((g) => week.nights[g.date] <= data.light).length,
      soft: places.length ? places.reduce((a, b) => a + b, 0) / places.length : TEAM_COUNT };
  });
}

function sortedWeek(rows, sort, short) {
  const name = (r) => (short ? r.team : teamLabel(r.team));
  const by = { team: (a, b) => name(a).localeCompare(name(b)), left: (a, b) => a.left - b.left, light: (a, b) => a.light - b.light };
  const other = sort.key === 'light' ? by.left : by.light;
  // A tie goes to more of the other count, then the softer opponents, then the name.
  return rows.slice().sort((a, b) => (sort.desc ? -1 : 1) * by[sort.key](a, b) || -other(a, b) || a.soft - b.soft || by.team(a, b));
}

function Week({ data, wide, which, setWhich, group, setGroup, sort, setSort }) {
  const week = data.weeks[which], dates = Object.keys(week.nights).sort();
  const who = GROUPS.find(([id]) => id === group)[1];
  const rows = sortedWeek(weekRows(data, week, group), sort, !wide);
  // A name's first tap goes A to Z, a count's from the most; the second tap turns either round.
  const tap = (key) => setSort(sort.key === key ? { key, desc: !sort.desc } : { key, desc: key !== 'team' });
  const cell = (g, date) => {
    if (!g) return html`<td></td>`;
    const tone = g.allowed ? toneOf(g.allowed[1]) : '';
    const title = `${g.home ? 'vs' : 'at'} ${teamLabel(g.opp)}${g.allowed ? `: opposing ${who} score ${g.allowed[0].toFixed(1)} fantasy points ${group === 'G' ? 'a start' : 'a game'}, ${g.allowed[1]} of ${TEAM_COUNT}` : ''}`;
    return html`<td title=${title}><span class=${`tt-game ${tone} ${date < data.today ? 'gone' : ''}`}>${g.home ? '' : '@'}${g.opp}</span></td>`;
  };
  return html`
    <div class="bar stick-bar">
      <${Switch} label="Week" options=${[[0, 'This week'], [1, 'Next week']]} value=${which} onPick=${setWhich} />
      ${data.average && html`<${Switch} label="Easy or hard for" options=${GROUPS.map(([id, name]) => [id, wide ? name[0].toUpperCase() + name.slice(1) : id, wide ? undefined : name])} value=${group} onPick=${setGroup} />`}
    </div>
    <p class="tt-key">${data.average && html`<span class="hi">Green: easy for ${who}</span><span class="lo">Red: hard</span>`}<span class="light">Yellow: a light night</span></p>
    <table class="tt tt-week">
      <thead><tr>
        <${SortHead} id="team" label="Team" cls="tm" sort=${sort} onSort=${tap} />
        ${dates.map((d) => {
          const n = week.nights[d];
          return html`<th scope="col" class=${`day ${n && n <= data.light && d >= data.today ? 'light' : ''}`} title=${n ? `${n} game${n === 1 ? '' : 's'} in the league` : 'No games'}>
            ${dateOf(d).toLocaleDateString('en-US', { weekday: 'short' })}${wide ? ` ${dateOf(d).getDate()}` : ''}<br /><span class="mono">${!wide ? dateOf(d).getDate() : n ? `${n} game${n === 1 ? '' : 's'}` : 'none'}</span></th>`;
        })}
        <${SortHead} id="left" label=${which === 0 ? 'Left' : 'Gm'} cls="n" title="Games still to play" sort=${sort} onSort=${tap} />
        <${SortHead} id="light" label="Light" cls="n lt" title=${`Games on light nights: ${data.light} or fewer in the league`} sort=${sort} onSort=${tap} />
      </tr></thead>
      <tbody>${rows.map((r) => html`<tr><th scope="row"><${Team} abbr=${r.team} short=${!wide} /></th>
        ${dates.map((d) => cell(r.games[d], d))}
        <td class="n left">${r.left}</td><td class=${`n lt ${r.light ? 'some' : ''}`}>${r.light || '–'}</td></tr>`)}</tbody>
    </table>
    <p class="foot">${data.average ? `Colours: the fantasy points a team allows, the 11 that allow the most green, the 11 that allow the least red. ` : ''}Games gone are faded.</p>`;
}

// ---------- the standings ----------

const SPLITS = [['division', 'Division'], ['wild', 'Wild card'], ['league', 'League']];
const CONFERENCES = [['Eastern', ['Atlantic', 'Metropolitan']], ['Western', ['Central', 'Pacific']]];

// The tables of a split: [heading, its teams in order, the place a line is drawn under].
function tables(teams, split) {
  const of = (keep, place, line) => [teams.filter(keep).sort((a, b) => a.standing[place] - b.standing[place]), line];
  if (split === 'league') return [['NHL', ...of(() => true, 'league_place', 0)]];
  const division = (name, line, top = 99) => [name, ...of((t) => t.standing.division === name && t.standing.division_place <= top, 'division_place', line)];
  if (split === 'division') return CONFERENCES.flatMap(([, names]) => names.map((name) => division(name, 3)));
  return CONFERENCES.flatMap(([conference, names]) => [...names.map((name) => division(name, 0, 3)),
    [`${conference} wild card`, ...of((t) => t.standing.conference === conference && t.standing.division_place > 3, 'conference_place', 2)]]);
}

function Standings({ data, split, setSplit }) {
  const placed = data.teams.filter((t) => t.standing);
  if (!placed.length) return html`<p class="empty">No standings yet this season.</p>`;
  return html`
    <div class="bar stick-bar"><${Switch} label="Standings by" options=${SPLITS} value=${split} onPick=${setSplit} /></div>
    ${tables(placed, split).map(([title, teams, line]) => html`<table class="tt tt-standings">
      <thead><tr><th scope="col" class="tm">${title}</th><th scope="col" class="n" title="Games played">GP</th><th scope="col" class="n rec" title="Wins, losses, overtime losses">Record</th>
        <th scope="col" class="n" title="Points">Pts</th><th scope="col" class="n ten" title="The last ten games">L10</th><th scope="col" class="n strk" title="Streak">Strk</th></tr></thead>
      <tbody>${teams.map((t, i) => html`<tr class=${i + 1 === line ? 'cut' : ''}>
        <th scope="row"><span class="tt-place">${i + 1}</span><${Team} abbr=${t.team} /></th>
        <td class="n dim">${t.gp}</td><td class="n">${t.record.join('-')}</td><td class="n pts">${t.points}</td><td class="n dim">${t.standing.last_ten}</td>
        <td class=${`n ${{ W: 'hi', L: 'lo' }[t.standing.streak] || 'dim'}`}>${t.standing.streak}${t.standing.streak_count}</td></tr>`)}</tbody>
    </table>`)}
    ${split !== 'league' && html`<p class="foot">${split === 'division' ? 'The top three of each division are in the playoffs' : 'The first two wild cards of each conference are in the playoffs'}.</p>`}`;
}

// ---------- the stats ----------

const STAT_GROUPS = [['Main', ['goals_pg', 'goals_against_pg', 'xg_pct', 'pp_pct', 'pk_pct']], ['Offense', ['goals_pg', 'xg_pg', 'shots_pg', 'high_danger_pg', 'pp_opps_pg']],
  ['Defense', ['goals_against_pg', 'xga_pg', 'shots_against_pg', 'high_danger_against_pg', 'sv_pct']], ['Luck', ['pdo', 'goals_minus_xg', 'sh_pct_5v5', 'sv_pct_5v5']]];
// Column names short enough for a phone; the team page's otherwise.
const HEADS = { goals_pg: 'G/g', goals_against_pg: 'GA/g', high_danger_pg: 'HD/g', high_danger_against_pg: 'HDA/g', pp_opps_pg: 'PPO/g', goals_minus_xg: 'G−xG', sh_pct_5v5: 'SH%', sv_pct_5v5: 'SV%' };
const SPANS = [['season', 'Season'], ['last10', 'Last 10']];

function Stats({ data, stats: name, span, sort, change }) {
  const keys = (STAT_GROUPS.find(([id]) => id === name) || STAT_GROUPS[0])[1].filter((k) => data.stats.includes(k));
  const at = Object.fromEntries(data.stats.map((k, i) => [k, i]));
  const by = sort && keys.includes(sort.key) ? sort : { key: name === 'Main' ? 'xg_pct' : keys[0], desc: true };
  // Best first (1st), then worst first; a team with no games yet is last either way.
  const place = (t) => t[span][at[by.key]][1];
  const rows = [...data.teams.filter((t) => t[span]).sort((a, b) => (by.desc ? 1 : -1) * (place(a) - place(b)) || teamLabel(a.team).localeCompare(teamLabel(b.team))), ...data.teams.filter((t) => !t[span])];
  const luck = name === 'Luck';
  const tap = (key) => change({ statSort: { key, desc: by.key === key ? !by.desc : true } });
  return html`
    <div class="bar stick-bar tt-tight"><${Switch} label="Stats" options=${STAT_GROUPS.map(([id]) => [id, id])} value=${name} onPick=${(stats) => change({ stats, statSort: null })} />
      <${Switch} label="Games counted" options=${SPANS} value=${span} onPick=${(to) => change({ span: to })} /></div>
    <p class="tt-key">${luck ? html`<span class="hot">Orange: running hot</span><span class="cold">Blue: running cold</span><span class="dim">Both tend to even out</span>` : html`<span class="hi">Green: the best 11</span><span class="lo">Red: the worst 11</span>`}</p>
    ${!keys.length ? html`<p class="empty">No team stats yet this season.</p>` : html`<table class="tt tt-stats">
      <thead><tr><th scope="col" class="tm">Team</th>${keys.map((k) => html`<${SortHead} id=${k} label=${HEADS[k] || STATS[k][0]} title=${STATS[k][2]} cls="n" sort=${by} onSort=${tap} />`)}</tr></thead>
      <tbody>${rows.map((t) => html`<tr><th scope="row"><${Team} abbr=${t.team} /></th>${keys.map((k) => {
        if (!t[span]) return html`<td class="n dim">–</td>`;
        const [value, rank] = t[span][at[k]], tone = rank ? toneOf(rank) : '';
        return html`<td class=${`n ${luck ? { hi: 'hot', lo: 'cold' }[tone] || '' : tone}`} title=${rank ? `${rank} of ${TEAM_COUNT}` : undefined}>${STATS[k][1](value)}</td>`;
      })}</tr>`)}</tbody>
    </table>`}`;
}

// ---------- the opponents ----------

// When a team is played next: the weekday within a week, else the date.
const soon = (date, today) => ((dateOf(date) - dateOf(today)) / 864e5 < 6.5 ? dateOf(date).toLocaleDateString('en-US', { weekday: 'short' }) : monthDay(date));

function Opponents({ data, group, setGroup }) {
  const who = GROUPS.find(([id]) => id === group)[1];
  const rows = data.teams.filter((t) => t.facing && t.facing[group]).map((t) => ({ team: t.team, value: t.facing[group][0], place: t.facing[group][1],
    next: t.games.filter((g) => g.date > data.today).slice(0, 2) })).sort((a, b) => a.place - b.place || a.team.localeCompare(b.team));
  const low = Math.min(...rows.map((r) => r.value)), high = Math.max(...rows.map((r) => r.value));
  return html`
    <div class="bar stick-bar"><${Switch} label="Points allowed to" options=${GROUPS.map(([id, name]) => [id, name[0].toUpperCase() + name.slice(1)])} value=${group} onPick=${setGroup} /></div>
    <p class="tt-key"><span class="dim">${group === 'G' ? 'Fantasy points an opposing goalie scores a start.' : `Fantasy points opposing ${who} score a game, all together.`}
      ${data.average && data.average[group] !== undefined ? ` Average ${data.average[group].toFixed(1)}.` : ''}</span></p>
    ${!rows.length ? html`<p class="empty">No games to count yet this season.</p>` : html`<ol class="tt-face">${rows.map((r) => {
      const tone = toneOf(r.place);
      return html`<li><span class="tt-place">${r.place}</span><${Logo} abbr=${r.team} />
        <span class="tt-allow"><span class="tt-line"><${TeamLink} abbr=${r.team}>${teamLabel(r.team)}</${TeamLink}><span class=${`mono ${tone}`}>${r.value.toFixed(1)}</span></span>
          <span class="tt-track" aria-hidden="true"><span class=${tone} style=${`width: ${high > low ? Math.round(8 + (92 * (r.value - low)) / (high - low)) : 100}%`}></span></span></span>
        <span class="tt-next"><span class="dim">Next to play them</span>${r.next.map((g) => `${g.opp} ${soon(g.date, data.today)}`).join(', ') || '–'}</span></li>`;
    })}</ol>`}`;
}

// ---------- the tab ----------

export function Teams({ league, version, wide }) {
  const [data, error, retry] = useAnswer(() => api.teams(league), [league, version]);
  const [look, setLook] = useState(() => ({ view: null, group: 'F', sort: { key: 'left', desc: true }, split: 'division', stats: 'Main', span: 'season', statSort: null, ...kept() }));
  const beside = useWide(BESIDE_PX) && wide;
  const [picked, setPicked] = useState(null);          // the week chosen: 0 this, 1 next
  const change = (next) => setLook((was) => { const now = { ...was, ...next }; store.set(KEPT, JSON.stringify(now)); return now; });
  if (error && !data) return html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  if (!data) return html`<${TeamsHold} league=${league} wide=${wide} />`;
  const views = viewsFor(data.scoring, beside), view = viewOf(look.view, views, data.scoring);
  const setGroup = (group) => change({ group });
  const which = picked === null ? (data.today >= data.weeks[0].to ? 1 : 0) : picked;      // its last day: the next one
  const standings = html`<${Standings} data=${data} split=${look.split} setSplit=${(split) => change({ split })} />`;
  const shown = html`
    <div class="tt-top"><${PageTabs} label="Teams views" tabs=${views} value=${view} onPick=${(to) => change({ view: to })} /></div>
    ${view === 'week' ? html`<${Week} data=${data} wide=${wide} which=${which} setWhich=${setPicked} group=${look.group} setGroup=${setGroup} sort=${look.sort} setSort=${(sort) => change({ sort })} />`
      : view === 'stats' ? html`<${Stats} data=${data} stats=${look.stats} span=${look.span} sort=${look.statSort} change=${change} />`
        : view === 'opponents' ? html`<${Opponents} data=${data} group=${look.group} setGroup=${setGroup} />` : standings}`;
  return html`
    ${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}
    ${beside ? html`<div class="tt-cols tt-pc"><section class="tt-left" aria-label="Standings">${standings}</section><section class="tt-right" aria-label="Week, stats and opponents">${shown}</section></div>` : wide ? html`<div class="tt-pc">${shown}</div>` : shown}`;
}
