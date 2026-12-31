// One team's page (plan team-page.md, step 3; the design's Team page artboards): GET /team/<abbreviation>,
// opened over whatever screen the team was tapped on, on the player page's frame. On a phone five
// tabs -- Overview, Advanced, Lines, Players, Games; on a PC (`wide`) the Overview stays at the left.
// A played game opens inside the page (`game`, `view`: #/team/<abbreviation>/<game>/<view>): over it on
// a phone, in the right column on a PC; the list under it stays as it was. With no league there are
// no fantasy points, owners or matchup places; the rest is the same.
import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.mjs';
import { api } from './api.js';
import { useAnswer, useEscape, dateOf, replaceHash } from './layout.js';
import { TEAMS, teamPlace, displayNames, TeamLink, Logo, PlayerName, PlayerCard, Owner, Switch, PageTabs, PageHead, SpanHead, Strip, StatGrid,
  StatBox, DayBox, WeekStrip, SortHead, monthDay, Problem } from './ui.js';
import { PageShape, headLines } from './shapes.js';
import { Game } from './games.js';

const DASH = '—';
const missing = (x) => x === null || x === undefined;
const or = (write) => (x) => (missing(x) ? DASH : write(x));
const f0 = or((x) => Number(x).toFixed(0)), f1 = or((x) => Number(x).toFixed(1)), f2 = or((x) => Number(x).toFixed(2));
const savePct = or((x) => Number(x).toFixed(3).replace(/^0/, ''));
const signed = or((x) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(1));
const mmss = or((s) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`);
const ordinal = (n) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'}`;
const rowsOf = (t) => t.rows.map((r) => Object.fromEntries(t.columns.map((c, i) => [c, r[i]])));
const clockTime = (iso) => new Date(iso).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
const record = (r) => r.join('-');
const vs = (g) => `${g.home ? '' : '@'}${g.opp}`;
const vsLink = (g) => html`${g.home ? '' : '@'}<${TeamLink} abbr=${g.opp} />`;

// ---------- the stats ----------

// [label, how it is written, what it is, 'luck' = cold or hot instead of good or bad].
export const STATS = {
  cf_pct: ['CF%', f1, 'Share of shot attempts at 5v5'], xg_pct: ['xG%', f1, 'Share of expected goals at 5v5'],
  high_danger_pct: ['High-danger %', f1, 'Share of high-danger chances at 5v5'], gf_pct: ['GF%', f1, 'Share of goals at 5v5'],
  goals_pg: ['Goals/g', f2, 'Goals per game, shootouts left out'], xg_pg: ['xGF/g', f2, 'Expected goals per game'],
  shots_pg: ['SOG/g', f1, 'Shots on goal per game'], high_danger_pg: ['High-danger/g', f1, 'High-danger chances per game'],
  goals_against_pg: ['Against/g', f2, 'Goals against per game, shootouts left out'], xga_pg: ['xGA/g', f2, 'Expected goals against per game'],
  shots_against_pg: ['SA/g', f1, 'Shots against per game'], high_danger_against_pg: ['High-danger/g', f1, 'High-danger chances against per game'],
  pp_pct: ['PP%', f1, 'Power-play goals per power-play chance'], pp_goals_60: ['PP goals/60', f2, 'Power-play goals per 60 minutes of power play'],
  pp_xg_60: ['PP xG/60', f2, 'Expected goals per 60 minutes of power play'], pp_opps_pg: ['PP opps/g', f2, 'Power-play opportunities per game'],
  pk_pct: ['PK%', f1, 'Share of times shorthanded survived without a goal against'],
  pk_ga_60: ['PK GA/60', f2, 'Goals against per 60 minutes shorthanded, 1st = fewest'],
  pk_xga_60: ['PK xGA/60', f2, 'Expected goals against per 60 minutes shorthanded, 1st = fewest'],
  pk_opps_pg: ['Shorthanded/g', f2, 'Times shorthanded per game, 1st = fewest'],
  sv_pct: ['SV%', savePct, 'Saves per shot on goal, all situations'],
  gsax: ['GSAx', signed, 'Goals saved above expected, scaled so the league sums to zero'],
  goals_minus_xg: ['G − xG', signed, 'Goals minus expected goals, all situations: below zero = shooting cold', 'luck'],
  sh_pct_5v5: ['SH% 5v5', f1, 'Shooting % at 5v5', 'luck'], sv_pct_5v5: ['SV% 5v5', savePct, 'Save % at 5v5', 'luck'],
  pdo: ['PDO', f0, 'Shooting % + save % at 5v5; 1000 = average luck', 'luck'],
  hits_pg: ['HIT/g', f1, 'Hits per game, 1st = most'], blocks_pg: ['BLK/g', f1, 'Blocked shots per game, 1st = most'],
  pim_pg: ['PIM/g', f1, 'Penalty minutes per game, 1st = most'],
};
// [title, note, boxes across on a PC, on a phone, stats].
const GROUPS = [
  ['5v5 play', 'share of both teams’', 4, 2, ['cf_pct', 'xg_pct', 'high_danger_pct', 'gf_pct']],
  ['Offense', 'all situations', 4, 2, ['goals_pg', 'xg_pg', 'shots_pg', 'high_danger_pg']],
  ['Defense', 'fewer is better', 4, 2, ['goals_against_pg', 'xga_pg', 'shots_against_pg', 'high_danger_against_pg']],
  ['Special teams', 'power play and penalty kill', 4, 2, ['pp_pct', 'pp_goals_60', 'pp_xg_60', 'pp_opps_pg', 'pk_pct', 'pk_ga_60', 'pk_xga_60', 'pk_opps_pg']],
  ['Goaltending', 'all situations', 2, 2, ['sv_pct', 'gsax']],
  ['Luck', 'tends to even out', 4, 2, ['goals_minus_xg', 'sh_pct_5v5', 'sv_pct_5v5', 'pdo']],
];
// The Overview's ten, and the By season table's columns, under shorter names.
const SHORT = { goals_pg: 'G/g', goals_against_pg: 'GA/g', pp_goals_60: 'PP G/60', high_danger_pct: 'HD%' };
const SEASON_STATS = ['goals_pg', 'goals_against_pg', 'shots_pg', 'shots_against_pg', 'sv_pct', 'pp_goals_60', 'pk_ga_60', 'hits_pg', 'blocks_pg', 'pim_pg'];
const NO_BETTER_END = new Set(['hits_pg', 'blocks_pg', 'pim_pg']);
const BY_SEASON = ['goals_pg', 'goals_against_pg', 'xg_pg', 'xga_pg', 'shots_pg', 'shots_against_pg', 'cf_pct', 'xg_pct', 'high_danger_pct',
  'pp_pct', 'pk_pct', 'pp_goals_60', 'pk_ga_60', 'sv_pct', 'gsax', 'sh_pct_5v5', 'pdo'];
const TEAM_COUNT = 32;
// A place among the teams as a tone: the best eleven, the worst eleven.
const toneOf = (place) => (missing(place) ? '' : place <= 11 ? 'high' : place > TEAM_COUNT - 11 ? 'low' : '');

// ---------- the Overview ----------

const FACING = [['F', 'Forwards', 'forwards', 'a game, all of them together'], ['D', 'Defensemen', 'defensemen', 'a game, all of them together'],
  ['G', 'Goalies', 'goalies', 'a start']];

function nightOf(g) {
  const opp = vs(g);
  if (g.played) return { opp, value: `${g.result} ${g.score}`, cls: g.result === 'W' ? 'done won' : 'done', title: `Open ${opp}, ${monthDay(g.date)}: ${g.result} ${g.score}` };
  const time = g.start_utc ? clockTime(g.start_utc) : '';
  return { opp, value: time.replace(' PM', 'p').replace(' AM', 'a'), sub: g.light ? 'light' : '', cls: g.light ? 'ahead light' : 'ahead',
    title: `${opp}, ${monthDay(g.date)}${time ? `, ${time}` : ''}${g.light ? ': a light night (under half the teams play), so your lineup has room' : ''}` };
}

function Overview({ data }) {
  const { standing, record: r, stats, facing } = data;
  const now = stats.season;
  const points = 2 * r.all[0] + r.all[2];
  const place = teamPlace(data.team);
  return html`<div class="pl-overview">
    <${Strip} cells=${[
      ['Points', points, '', standing ? `${ordinal(standing.league_place)} in NHL` : '', 'Standings points this season'],
      ['Last 10', record(r.last10), '', '', 'Wins, losses, overtime losses in the last ten games'],
      ['Home', record(r.home), '', '', 'Record at home'], ['Road', record(r.road), '', '', 'Record on the road']]} />
    <h3 class="sh-sec">${data.season_name} season<span>rank of ${TEAM_COUNT}, 1st = best</span></h3>
    ${now ? html`<${StatGrid} cells=${SEASON_STATS.map((s) => {
      const [label, write, what] = STATS[s], [value, rank] = now[s];
      return [SHORT[s] || label, write(value), missing(rank) ? '' : ordinal(rank), NO_BETTER_END.has(s) ? '' : toneOf(rank), what];
    })} />` : html`<p class="pl-none">No games this season yet.</p>`}
    ${facing && html`<h3 class="sh-sec">Facing ${place}<span>FP their opponents score · your league's scoring</span></h3>
      <div class="tm-boxes" style="grid-template-columns: repeat(3, minmax(0, 1fr))">${FACING.filter(([g]) => facing[g]).map(([g, label, who, per]) => {
        const f = facing[g];
        return html`<${StatBox} label=${label} value=${f1(f.value)} rank=${`${ordinal(f.place)} most · avg ${f1(f.average)}`} tone=${toneOf(f.place)}
          title=${`Fantasy points opposing ${who} score ${per} against ${place}. League average ${f1(f.average)}. Green = a good matchup for your players`} />`;
      })}</div>`}
    <${WeekStrip} weeks=${data.weeks} today=${data.today} night=${nightOf} href=${(g) => (g.played ? gameHref(data.team, g.game_id) : null)} />
  </div>`;
}

// ---------- Advanced ----------

function Advanced({ data, wide, span, setSpan }) {
  const now = data.stats[span];
  const seasons = rowsOf(data.seasons);
  if (!data.stats.season) return html`<p class="pl-none">No games this season yet.</p>`;
  const [first, last] = data.last10_dates || [];
  return html`<div class="pl-advanced">
    <section class="pl-card" aria-label="Advanced stats">
      <${SpanHead} wide=${wide} season=${data.season_name} span=${span} onPick=${setSpan}
        note=${span === 'season' ? `${now.gp} games · rank of ${TEAM_COUNT} teams, 1st = best` : `${monthDay(first)} – ${monthDay(last)} · rank against every team’s last 10`} />
      ${GROUPS.map(([title, note, across, onPhone, stats]) => html`
        <h3 class="sh-sec">${title}<span>${note}</span></h3>
        <div class="tm-boxes" style=${`grid-template-columns: repeat(${wide ? across : onPhone}, minmax(0, 1fr))`}>${stats.map((s) => {
          const [label, write, what, luck] = STATS[s], [value, rank, median] = now[s];
          const tone = toneOf(rank);
          const count = s === 'pp_pct' ? ` ${now.pp_goals} goals on ${now.pp_opps} chances.` : s === 'pk_pct' ? ` ${now.pk_goals_against} goals against on ${now.pk_opps} times shorthanded.`
            : s === 'pp_opps_pg' ? ` ${now.pp_opps} in ${now.gp} games.` : s === 'pk_opps_pg' ? ` ${now.pk_opps} in ${now.gp} games.` : '';
          return html`<${StatBox} label=${label} value=${write(value)} rank=${missing(rank) ? 'not ranked' : ordinal(rank)}
            tone=${luck ? { high: 'hot', low: 'cold' }[tone] || '' : tone} title=${`${what}.${count} Median team: ${write(median)}.`} />`;
        })}</div>`)}
    </section>
    <section class="pl-card" aria-label="By season">
      <h2 class="sh-sec">By season<span>since ${seasons[seasons.length - 1].season}</span></h2>
      <div class="table-scroll"><table class="pl-table">
        <thead><tr><th scope="col" class="stick">Season</th><th scope="col" title="Wins, losses, overtime losses">Record</th><th scope="col" title="Standings points">PTS</th>
          ${BY_SEASON.map((s) => html`<th scope="col" class="as-is" title=${STATS[s][2]}>${SHORT[s] || STATS[s][0]}</th>`)}</tr></thead>
        <tbody>${seasons.map((r) => html`<tr class=${r.season === data.season_name ? 'now' : ''}><th scope="row" class="stick">${r.season}</th>
          <td>${r.wins}-${r.losses}-${r.ot_losses}</td><td>${r.points}</td>${BY_SEASON.map((s) => html`<td>${STATS[s][1](r[s])}</td>`)}</tr>`)}</tbody>
      </table></div>
    </section>
  </div>`;
}

// ---------- Lines ----------

function Lines({ data, wide }) {
  const lines = data.lines;
  if (!lines) return html`<p class="pl-none">No games this season yet.</p>`;
  const skaters = Object.fromEntries(rowsOf(data.skaters).map((r) => [r.id, r]));
  const goalies = Object.fromEntries(rowsOf(data.goalies).map((r) => [r.id, r]));
  const dressed = Object.entries(lines.names);
  const last = displayNames(dressed, 'last'), full = lines.names;
  // `kind`: which of his times that game stands at the card's right: 0 at 5v5, 1 on the power play,
  // 2 killing one (none in an answer from before them, or a game without shifts).
  const timed = lines.toi && Object.keys(lines.toi).length > 0;
  const card = (id, names, kind) => {
    const r = skaters[id], owner = data.owners && data.owners[id], ice = timed && lines.toi[id];
    return html`<${PlayerCard} id=${id} name=${names[id]} title=${full[id]} status=${r && r.status}
      value=${data.scoring ? f2(r && r.fp_per_game) : undefined} time=${ice ? mmss(ice[kind]) : undefined} timeTitle=${['Time at 5v5', 'Power-play time', 'Penalty-kill time'][kind]} owner=${owner} waivers=${owner && owner.waivers} />`;
  };
  const units = (list, across, names, kind) => list.map((u) => html`<div class="tm-unit" style=${`grid-template-columns: repeat(${across}, minmax(0, 1fr))`}>${u.map((id) => card(id, names, kind))}</div>`);
  const nameOf = (id) => (goalies[id] ? goalies[id].name : full[id] || '');
  // On a PC under the pairs, where the column has the room; last on a phone.
  const starters = lines.goalies.length > 0 && html`<h3 class="sh-sec">Goalies<span>starts in the last ${lines.goalie_games} games</span></h3>
        ${lines.goalies.map(({ id, starts }) => {
          const g = goalies[id], owner = data.owners && data.owners[id];
          return html`<div class="tm-goalie"><div class="who"><${PlayerName} id=${id} name=${nameOf(id)} status=${g && g.status} />
              ${owner && html`<${Owner} owner=${owner} waivers=${owner.waivers} />`}
              ${g && html`<span class="sub">${savePct(g.sv_pct)} SV% · ${signed(g.gsax)} GSAx</span>`}</div>
            <span class="track" aria-hidden="true"><span style=${`width: ${100 * starts / lines.goalie_games}%`}></span></span><span class="n">${starts}</span></div>`;
        })}`;
  return html`<section class="pl-card tm-lines" aria-label="Lines">
    <h2 class="sh-sec"><b>Last game · ${monthDay(lines.date)} ${lines.home ? 'vs ' : '@'}<${TeamLink} abbr=${lines.opp} /></b>${data.scoring && html`<span>${timed ? 'FP per game · ice time' : 'FP per game under each name'}</span>`}</h2>
    <div class="tm-two"><div>
      <h3 class="sh-sec">Forward lines${timed && html`<span>5v5 time</span>`}</h3>${units(lines.forwards, 3, last, 0)}
      <h3 class="sh-sec">Defense pairs${timed && html`<span>5v5 time</span>`}</h3>${units(lines.pairs, 2, full, 0)}
      ${lines.others.length > 0 && html`<h3 class="sh-sec">Also dressed<span>in no line or pair that game</span></h3>${units([lines.others], 3, last, 0)}`}
      ${wide && starters}
    </div><div>
      ${lines.power_plays.map((p, i) => html`<h3 class="sh-sec">Power play ${i + 1}<span>${timed ? 'PP time · ' : ''}${p.share}% of the ${timed ? 'team’s' : 'time that game'}</span></h3>${units([p.players], 3, last, 1)}`)}
      ${(lines.penalty_kills || []).map((p, i) => html`<h3 class="sh-sec">Penalty kill ${i + 1}<span>${timed ? 'PK time · ' : ''}${p.share}% of the ${timed ? 'team’s' : 'time that game'}</span></h3>${units([p.players], 2, wide ? full : last, 2)}`)}
      ${!wide && starters}
    </div></div>
  </section>`;
}

// ---------- Players ----------

// [key, label, what it stands for, how it is written, class].
const count = (x) => (missing(x) ? DASH : String(x));
const PRICED = (skater) => [['fp_per_game', 'FP/g', "Fantasy points per game, your league's scoring", f2, 'you strong'],
  ...(skater ? [['fp_last10', 'L10', 'Fantasy points per game over his last 10', f2]] : []), ['fp', 'FP', 'Fantasy points this season', f1]];
const SKATER_COLUMNS = [['goals', 'G', 'Goals', count], ['assists', 'A', 'Assists', count], ['ppp', 'PPP', 'Power-play points', count],
  ['shp', 'SHP', 'Short-handed points', count], ['shots', 'SOG', 'Shots on goal', count], ['hits', 'HIT', 'Hits', count], ['blocks', 'BLK', 'Blocked shots', count],
  ['pim', 'PIM', 'Penalty minutes', count], ['toi_pg', 'TOI', 'Ice time per game', mmss], ['pp_toi_pg', 'PPTOI', 'Power-play time per game', mmss]];
const GOALIE_COLUMNS = [['wins', 'W', 'Wins', count], ['losses', 'L', 'Losses', count], ['ot_losses', 'OTL', 'Overtime losses', count], ['shutouts', 'SO', 'Shutouts', count],
  ['sv_pct', 'SV%', 'Save %', savePct], ['gaa', 'GAA', 'Goals against per 60 minutes', f2], ['gsax', 'GSAx', 'Goals saved above expected', signed]];

function Players({ data, wide, kind, setKind, sorts, setSort }) {
  const skaters = kind === 'skaters';
  const rows = rowsOf(data[kind]);
  const cols = [['gp', 'GP', 'Games played', count], ...(skaters ? [] : [['starts', 'GS', 'Games started', count]]),
    ...(data.scoring ? PRICED(skaters) : []), ...(skaters ? SKATER_COLUMNS : GOALIE_COLUMNS)];
  // By fantasy points, or ice time with no league; a goalie by starts. A header's second tap flips it.
  const sort = sorts[kind] || { key: skaters ? (data.scoring ? 'fp' : 'toi_pg') : 'starts', desc: true };
  const tap = (key) => setSort(kind, sort.key === key ? { key, desc: !sort.desc } : { key, desc: true });
  const shown = rows.slice().sort((a, b) => {
    const x = a[sort.key], y = b[sort.key];
    if (missing(x) || missing(y)) return missing(x) && missing(y) ? 0 : missing(x) ? 1 : -1;
    return sort.desc ? y - x : x - y;
  });
  const names = displayNames(rows.map((r) => [r.id, r.name]), wide ? 'full' : 'short');
  return html`<section class="pl-card pl-fill" aria-label="Players">
    <div class="pl-bar"><${Switch} label="Position" options=${[['skaters', 'Skaters'], ['goalies', 'Goalies']]} value=${kind} onPick=${setKind} />
      ${data.scoring && html`<span class="note">your league's scoring</span>`}</div>
    <div class="table-scroll" key=${kind}><table class="pl-table names">
      <thead><tr><th scope="col" class="stick">Player</th>
        ${data.owners && html`<th scope="col" class="txt" title="The fantasy team that holds him; FA = free agent">Owner</th>`}
        ${cols.map(([key, label, title]) => html`<${SortHead} id=${key} label=${label} title=${title} cls=${/[a-z]/.test(label) ? 'as-is' : ''} sort=${sort} onSort=${tap} />`)}</tr></thead>
      <tbody>${shown.map((r) => { const owner = data.owners && data.owners[r.id]; return html`<tr>
        <th scope="row" class="stick"><${PlayerName} id=${r.id} name=${names[r.id]} positions=${(owner && owner.positions) || r.position} status=${r.status} title=${r.name} /></th>
        ${data.owners && html`<td class="own txt">${owner ? html`<${Owner} owner=${owner} waivers=${owner.waivers} />` : DASH}</td>`}
        ${cols.map(([key, , , write, cls = '']) => { const text = write(r[key]); return html`<td class=${text === DASH || r[key] === 0 ? 'faint' : cls}>${text}</td>`; })}</tr>`; })}</tbody>
    </table></div>
  </section>`;
}

// ---------- Games ----------

const gameHref = (team, id, view = 'summary') => `#/team/${team}/${id}/${view}`;
const bright = (mine, other) => (mine > other ? 'strong' : '');
const zero = (x) => (x ? '' : 'faint');
// [label, title, cell(row), class(row)].
const LOG = [['Res', 'Result', (g) => `${g.result} ${g.us}-${g.them}`, (g) => (g.result === 'W' ? 'good' : 'dim')],
  ['SOG', 'Shots on goal', (g) => g.shots], ['SA', 'Shots against', (g) => g.shots_against],
  ['xGF', 'Expected goals', (g) => f2(g.xg), (g) => bright(g.xg, g.xga)], ['xGA', 'Expected goals against', (g) => f2(g.xga), (g) => bright(g.xga, g.xg)],
  ['CF%', 'Share of shot attempts at 5v5', (g) => f1(g.cf_pct)], ['HDF', 'High-danger chances', (g) => g.high_danger], ['HDA', 'High-danger chances against', (g) => g.high_danger_against],
  ['PPG', 'Power-play goals', (g) => g.ppg, (g) => zero(g.ppg)], ['PPGA', 'Power-play goals against', (g) => g.ppg_against, (g) => zero(g.ppg_against)],
  ['Goalie', 'Starting goalie', (g) => (g.goalie ? g.goalie.split(' ').slice(1).join(' ') : DASH), () => 'txt dim']];
const LIST = 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01';
const CALENDAR = 'M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z';
const Icon = ({ d }) => html`<svg class="ic" aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d=${d}></path></svg>`;

function Games({ data, wide, look, setLook }) {
  const seasons = Object.keys(data.log);                    // this season, last season
  const { range, calendar } = look;
  const options = [...(calendar ? [] : [['upcoming', 'Upcoming']]), ...seasons.map((s) => [s, s])];
  const chosen = calendar && range === 'upcoming' ? seasons[0] : range;
  const place = teamPlace(data.team);
  const upcoming = chosen === 'upcoming';
  const note = calendar ? '' : upcoming ? (data.scoring ? (wide ? `${data.upcoming.length} left · matchup rank, 1st = easiest` : 'Matchup: 1st = easiest') : `${data.upcoming.length} left`)
    : `${data.log[chosen].rows.length} GP · newest first`;
  const matchups = data.scoring && data.upcoming.some((g) => g.matchup);
  return html`<section class="pl-card pl-fill" aria-label="Games">
    <div class="pl-bar"><${Switch} label="Games shown" options=${options} value=${chosen} onPick=${(v) => setLook({ range: v, month: null })} />
      <span class="tm-side">${wide && note && html`<span class="note">${note}</span>`}
        <${Switch} label="View" options=${[[false, wide ? 'List' : html`<${Icon} d=${LIST} />`, 'List'], [true, wide ? 'Calendar' : html`<${Icon} d=${CALENDAR} />`, 'Calendar']]}
          value=${calendar} onPick=${(v) => setLook({ calendar: v, month: null })} /></span></div>
    ${!wide && note && html`<div class="tm-note">${note}</div>`}
    ${calendar ? html`<${Calendar} data=${data} season=${chosen} month=${look.month} setMonth=${(month) => setLook({ month })} />`
      : html`<div class="table-scroll" key=${chosen}><table class="pl-table games">
        ${upcoming ? html`<thead><tr><th scope="col" class="stick">Game</th><th scope="col" title="Your local time">Time</th>
            ${matchups && [['F', 'forwards'], ['D', 'defensemen'], ['G', 'goalie']].map(([g, who]) => html`<th scope="col" class="as-is" title=${g === 'G'
              ? `Matchup for ${place}’s goalie: rank of the fantasy points goalies score against this opponent. 1st = most, the easiest matchup`
              : `Matchup for ${place}’s ${who}: rank of the fantasy points this opponent allows to ${who}. 1st = most, the easiest matchup`}>For ${g}</th>`)}</tr></thead>
          <tbody>${data.upcoming.map((g) => html`<tr><th scope="row" class="stick">${vsLink(g)}<span class="d">${monthDay(g.date)}</span></th>
            <td>${g.start_utc ? clockTime(g.start_utc) : DASH}</td>
            ${matchups && ['F', 'D', 'G'].map((k) => { const p = g.matchup && g.matchup[k]; return html`<td class=${toneOf(p)}>${missing(p) ? DASH : ordinal(p)}</td>`; })}</tr>`)}</tbody>`
          : html`<thead><tr><th scope="col" class="stick">Game</th>${LOG.map(([label, title]) => html`<th scope="col" class=${label === 'Goalie' ? 'txt' : /[a-z]/.test(label) && label !== 'Res' ? 'as-is' : ''} title=${title}>${label}</th>`)}</tr></thead>
          <tbody>${rowsOf(data.log[chosen]).map((g) => html`<tr class="open" onClick=${(e) => { if (!e.target.closest('a')) location.hash = gameHref(data.team, g.game_id); }}>
            <th scope="row" class="stick"><a href=${gameHref(data.team, g.game_id)} aria-label=${`Open ${vs(g)}, ${monthDay(g.date)}`}>${vs(g)}</a><span class="d">${monthDay(g.date)}</span></th>
            ${LOG.map(([, , cell, cls]) => html`<td class=${cls ? cls(g) : ''}>${cell(g)}</td>`)}</tr>`)}</tbody>`}
      </table></div>`}
  </section>`;
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

// One month of a season, Monday first as the fantasy week: the opponent and the score or start time.
function Calendar({ data, season, month, setMonth }) {
  const played = rowsOf(data.log[season]);
  const games = Object.fromEntries([...(season === data.season_name ? data.upcoming : []), ...played].map((g) => [g.date, g]));
  const months = [...new Set(Object.keys(games).map((d) => d.slice(0, 7)))].sort();
  if (!months.length) return html`<p class="pl-none">No games in ${season}.</p>`;
  const today = data.today.slice(0, 7);
  const shown = months.includes(month) ? month : season !== data.season_name || today > months[months.length - 1] ? months[months.length - 1] : months.find((m) => m >= today);
  const at = months.indexOf(shown);
  const first = dateOf(`${shown}-01`);
  const lead = (first.getDay() + 6) % 7, length = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
  const here = Object.values(games).filter((g) => g.date.startsWith(shown));
  const won = (r) => here.filter((g) => g.result === r).length, left = here.filter((g) => !g.result).length;
  const note = [here.length > left ? `${won('W')}-${won('L')}-${won('OTL')}` : '', left ? `${left} to play` : ''].filter(Boolean).join(' · ');
  const arrow = (n, label, d) => html`<button type="button" aria-label=${label} title=${label} disabled=${!months[at + n]} onClick=${() => setMonth(months[at + n])}>
    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d=${d}></path></svg></button>`;
  const night = (g) => nightOf(g.result ? { ...g, played: true, score: `${g.us}-${g.them}` } : { ...g, light: false });
  return html`<div class="tm-cal">
    <div class="tm-month">${arrow(-1, 'Previous month', 'm15 18-6-6 6-6')}${arrow(1, 'Next month', 'm9 18 6-6-6-6')}
      <h3>${first.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</h3><span class="n">${note}</span></div>
    <div class="tm-days">${DAYS.map((d) => html`<span class="wd" aria-hidden="true">${d}</span>`)}
      ${Array.from({ length: lead }, () => html`<span></span>`)}
      ${Array.from({ length }, (_, i) => {
        const date = `${shown}-${String(i + 1).padStart(2, '0')}`, g = games[date];
        return html`<${DayBox} day=${i + 1} today=${date === data.today} night=${g ? night(g) : null} href=${g && g.result ? gameHref(data.team, g.game_id) : null} />`;
      })}</div>
  </div>`;
}

// ---------- the page ----------

const TABS = [['overview', 'Overview'], ['advanced', 'Advanced'], ['lines', 'Lines'], ['players', 'Players'], ['games', 'Games']];

// What the page shows before its numbers come (shapes.js).
const overviewShape = (fantasy, place) => ({ strip: [['Points', ''], ['Last 10', ''], ['Home', ''], ['Road', '']],
  stats: SEASON_STATS.map((s) => SHORT[s] || STATS[s][0]), boxes: fantasy && [`Facing ${place}`, FACING.map(([, label]) => label)] });
const GROUPS_HELD = GROUPS.map(([title, note, across, onPhone, stats]) => [title, note, across, onPhone, stats.map((s) => STATS[s][0])]);

function Head({ data, failed, team, wide, onBack, from }) {
  const [name, color] = TEAMS[team] || [team, '#26334D'];
  const place = data && data.standing, next = data && data.upcoming[0];
  const streak = place && place.streak && `${{ W: 'won', L: 'lost', OT: 'lost in OT' }[place.streak] || place.streak} ${place.streak_count}`;
  return html`<${PageHead} wide=${wide} onBack=${onBack} from=${from} color=${color} title=${name}
    badge=${html`<span class="pl-logo"><${Logo} abbr=${team} big /></span>`}
    line=${!data ? !failed && headLines.line : [record(data.record.all), `${2 * data.record.all[0] + data.record.all[2]} points`, streak].filter(Boolean).join(' · ')}
    small=${!data ? !failed && headLines.small : place && [`${ordinal(place.division_place)} in ${place.division}`, `${ordinal(place.league_place)} in NHL`].join(' · ')}
    side=${next && ['Next game', `${vs(next)} · ${dateOf(next.date).toLocaleDateString('en-US', { weekday: 'short' })}${next.start_utc ? ` ${clockTime(next.start_utc)}` : ''}`]} />`;
}

// `game`, `view`: the game open inside the page, or null; `from`: the screen under it, for the back
// button; `nav`: the app's bottom tabs on a phone; `covered`: another page is over this one.
export function TeamPage({ league, team, game, view, version, wide, from, onBack, nav, covered }) {
  useEscape(true, onBack);
  const [data, error, retry] = useAnswer(() => api.team(league, team), [league, team, version]);
  const [tab, setTab] = useState(game ? 'games' : 'overview');
  // What each tab was left on, kept while the page is open.
  const [span, setSpan] = useState('season');
  const [kind, setKind] = useState('skaters');
  const [sorts, setSorts] = useState({});
  const [look, setLook] = useState({ range: 'upcoming', calendar: false, month: null });
  // Back from a game: the step before it, or the list when the app was opened on the game itself.
  const inside = useRef(false);
  useEffect(() => { if (!game) inside.current = true; }, [game]);
  const closeGame = () => { if (inside.current) history.back(); else replaceHash(`#/team/${team}`); };
  useEscape(!!game, closeGame);

  const place = teamPlace(team);
  const tabs = wide ? [['advanced', 'Advanced stats'], ...TABS.slice(2)] : TABS;
  const shown = tabs.some(([t]) => t === tab) ? tab : tabs[0][0];
  const pick = (t) => { setTab(t); if (game) closeGame(); };
  const bar = html`<${PageTabs} label="Team sections" tabs=${tabs} value=${shown} onPick=${pick} />`;
  const section = data && (shown === 'overview' ? html`<${Overview} data=${data} />`
    : shown === 'advanced' ? html`<${Advanced} data=${data} wide=${wide} span=${span} setSpan=${setSpan} />`
      : shown === 'lines' ? html`<${Lines} data=${data} wide=${wide} />`
        : shown === 'players' ? html`<${Players} data=${data} wide=${wide} kind=${kind} setKind=${setKind} sorts=${sorts}
            setSort=${(k, s) => setSorts({ ...sorts, [k]: s })} />`
          : html`<${Games} data=${data} wide=${wide} look=${look} setLook=${(change) => setLook({ ...look, ...change })} />`);
  const trouble = error && html`<${Problem} onRetry=${error.status === 404 ? null : retry}>${error.status === 404 ? 'No such team.' : error.message}</${Problem}>`;
  const body = error && !data ? trouble : !data ? html`<${PageShape} wide=${wide} shown=${shown} tabs=${tabs} overview=${overviewShape(!!league, place)} groups=${GROUPS_HELD} />` : null;
  const opened = game && html`<${Game} key=${game} league=${league} gameId=${game} view=${view} embedded=${wide} from=${place} onBack=${closeGame}
    onView=${(v) => replaceHash(gameHref(team, game, v))} />`;
  return html`<div class=${`pl-page ${wide ? 'wide' : ''}`} role="dialog" inert=${covered} aria-label=${(TEAMS[team] || [team])[0]}>
    <${Head} data=${data} failed=${!!error && !data} team=${team} onBack=${onBack} wide=${wide} from=${from} />
    ${data && trouble}
    ${wide ? body || html`<div class="pl-cols">
        <div class="pl-left"><${Overview} data=${data} /></div>
        <div class="pl-right">${bar}
          <div class="pl-body" key=${shown} hidden=${!!game}>${section}</div>
          ${game && html`<div class="pl-body"><div class="tm-inner"><div class="tm-back"><button type="button" onClick=${closeGame}>
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"></path></svg>All games</button></div>${opened}</div></div>`}
        </div>
      </div>`
      : html`${!(error && !data) && bar}<div class="pl-body" key=${shown}>${body || section}</div>${nav}
        ${game && html`<div class="tm-game">${opened}</div>`}`}
  </div>`;
}
