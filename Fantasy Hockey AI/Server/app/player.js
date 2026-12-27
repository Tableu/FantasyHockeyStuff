// One player's page (plan player-page.md, step 4; the design's Player card artboards): GET
// /player/<id>, opened over whatever screen his name was tapped on (App keeps that screen under it,
// so going back finds it as it was). On a phone four tabs -- Overview, Advanced, Game log, Career;
// on a PC (`wide`) the Overview stays at the left and the other three are tabs beside it.
// With no league there are no fantasy points, owner or projections; the rest is the same.
// The model's numbers (xFP/g, ROS, coming nights) are italic and muted, and say what they are.
import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.mjs';
import { api } from './api.js';
import { Photo, posLabel, dateOf, shortDay } from './layout.js';

const store = {
  get(key) { try { return localStorage.getItem(key); } catch (_) { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch (_) { /* private window */ } },
};

// A player's name as a link to his page; the bare name for one without an id.
export function PlayerLink({ id, cls = '', title, children }) {
  if (id === null || id === undefined) return html`<span class=${cls} title=${title}>${children}</span>`;
  return html`<a class=${`plink ${cls}`} href=${`#/player/${id}`} title=${title}>${children}</a>`;
}

// Each team's name and its colour for the page's header, dark enough for white text.
const TEAMS = {
  ANA: ['Anaheim Ducks', '#A8430F'], BOS: ['Boston Bruins', '#5C4700'], BUF: ['Buffalo Sabres', '#003087'],
  CAR: ['Carolina Hurricanes', '#A6192E'], CBJ: ['Columbus Blue Jackets', '#002654'], CGY: ['Calgary Flames', '#B01E2B'],
  CHI: ['Chicago Blackhawks', '#B5122B'], COL: ['Colorado Avalanche', '#6F263D'], DAL: ['Dallas Stars', '#00603F'],
  DET: ['Detroit Red Wings', '#B3152B'], EDM: ['Edmonton Oilers', '#A33E00'], FLA: ['Florida Panthers', '#9E1B32'],
  LAK: ['Los Angeles Kings', '#3B4046'], MIN: ['Minnesota Wild', '#154734'], MTL: ['Montreal Canadiens', '#A6192E'],
  NJD: ['New Jersey Devils', '#B3152B'], NSH: ['Nashville Predators', '#7A5200'], NYI: ['New York Islanders', '#00468B'],
  NYR: ['New York Rangers', '#0038A8'], OTT: ['Ottawa Senators', '#B3152B'], PHI: ['Philadelphia Flyers', '#A83A00'],
  PIT: ['Pittsburgh Penguins', '#5E4B00'], SEA: ['Seattle Kraken', '#00505C'], SJS: ['San Jose Sharks', '#006272'],
  STL: ['St. Louis Blues', '#002F87'], TBL: ['Tampa Bay Lightning', '#00387B'], TOR: ['Toronto Maple Leafs', '#00205B'],
  UTA: ['Utah Mammoth', '#2A5B80'], VAN: ['Vancouver Canucks', '#00563F'], VGK: ['Vegas Golden Knights', '#5E5030'],
  WPG: ['Winnipeg Jets', '#0B2A5B'], WSH: ['Washington Capitals', '#A6192E'],
};
const POSITION = { L: 'LW', R: 'RW' };

// ---------- numbers ----------

const missing = (x) => x === null || x === undefined;
const DASH = '—';
const fixed = (d) => (x) => (missing(x) ? DASH : Number(x).toFixed(d));
const f0 = fixed(0), f1 = fixed(1), f2 = fixed(2);
const signed = (d) => (x) => {
  if (missing(x)) return DASH;
  const text = Math.abs(x).toFixed(d);
  return (Number(text) === 0 ? '' : x > 0 ? '+' : '−') + text;
};
const mmss = (seconds) => {
  if (missing(seconds)) return DASH;
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};
const minutes = (m) => mmss(missing(m) ? m : m * 60);
const savePct = (share) => (missing(share) ? DASH : share.toFixed(3).replace(/^0/, ''));
const percentSave = (p) => savePct(missing(p) ? p : p / 100);
const ordinal = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
const monthDay = (iso) => dateOf(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
const clockTime = (iso) => new Date(iso).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });

// A table as it travels, {columns, rows}, as a row object each.
const rowsOf = (table) => table.rows.map((r) => Object.fromEntries(table.columns.map((c, i) => [c, r[i]])));

// ---------- what each stat is ----------

// The scored categories in the order shown; the season block and the game log leave out what the
// league does not score (all of them with no league).
const SKATER_STATS = [['goals', 'G', 'Goals'], ['assists', 'A', 'Assists'], ['ppp', 'PPP', 'Power-play points'],
  ['shp', 'SHP', 'Short-handed points'], ['shots', 'SOG', 'Shots on goal'], ['hits', 'HIT', 'Hits'],
  ['blocks', 'BLK', 'Blocked shots'], ['pim', 'PIM', 'Penalty minutes']];
const KNOWN = new Set([...SKATER_STATS.map(([key]) => key),
  'wins', 'losses', 'ot_losses', 'shutouts', 'saves', 'goals_against', 'shots_against']);
const scoredStats = (scoring) => SKATER_STATS.filter(([key]) => ['goals', 'assists'].includes(key) || !scoring || scoring[key]);
// Scored by the league but not among the stats stored: shown as missing, never left out or 0.
const unstored = (scoring) => Object.keys(scoring || {}).filter((k) => scoring[k] && !KNOWN.has(k))
  .map((k) => [k, k.replace(/_/g, ' '), 'Scored in your league, but not stored here']);

// The advanced stats by the server's names: label, how it is written, what it is, and how its
// percentile reads: '' = high is good, 'low' = fewer is better (shown as 100 - percentile, so high
// is always good), 'flat' = neither, 'luck' = cold or hot, not good or bad.
const ADVANCED = {
  attempts_pg: ['Attempts/g', f2, 'Shot attempts per game (on goal, missed and blocked), all situations'],
  chances_pg: ['Chances/g', f2, 'Scoring chances he took per game, all situations'],
  high_danger_pg: ['High-danger/g', f2, 'High-danger chances he took per game, all situations'],
  ixg_pg: ['ixG/g', f2, 'His own expected goals per game, all situations'],
  toi_5v5_pg: ['5v5 TOI/g', minutes, 'Ice time per game at 5v5'],
  pp_toi_pg: ['PP TOI/g', minutes, 'Power-play time per game'],
  pp_share: ['PP share %', f1, "Share of his team's power-play time he was on the ice for, in games he played"],
  oz_start_pct: ['OZ start %', f1, 'Of his 5v5 shifts that began with a faceoff in either end, the share in the offensive zone. Faceoffs in the middle of a shift are not counted'],
  cf_pct: ['CF%', f1, 'Shot attempts for share with him on the ice, 5v5'],
  xg_pct: ['xG%', f1, 'Expected goals for share with him on the ice, 5v5'],
  xgf_60: ['xGF/60', f2, 'Expected goals his team creates per 60 minutes with him on the ice, 5v5'],
  goals_minus_ixg: ['G − ixG', signed(1), 'Goals minus expected goals: below zero = shooting cold', 'luck'],
  sh_pct: ['SH%', f1, 'Goals per shot on goal', 'luck'],
  sh_pct_vs_career: ['SH% vs career', signed(1), 'Shooting % minus his career shooting % before the season, in points; ranked among those with 200+ career shots', 'luck'],
  on_ice_sh_pct: ['On-ice S%', f1, "His team's shooting % with him on the ice, 5v5", 'luck'],
  ipp: ['IPP', f1, 'Share of on-ice goals he got a point on', 'luck'],
  pdo: ['PDO', f0, 'On-ice shooting % + save % at 5v5, as .xxx + .xxx (1000 = average luck)', 'luck'],
  sv_pct: ['SV%', percentSave, 'Saves per shot on goal, all situations'],
  gsax: ['GSAx', signed(1), 'Goals saved above expected: goals an average goalie would have allowed on the same shots, minus his. Scaled so the league sums to zero each season'],
  sv_pct_5v5: ['5v5 SV%', percentSave, 'Saves per shot on goal at 5v5'],
  quality_start_pct: ['Quality starts %', f0, 'Share of his starts with a save % at or above the league average'],
  start_share: ['Start share %', f0, "Share of his team's games he started"],
  shots_per_start: ['Shots/start', f1, 'Shots on goal against per start: more saves, but more goals too, so no colour; a high percentile means many', 'flat'],
  xga_per_start: ['xGA/start', f2, 'Expected goals against per start; fewer is better, so a high percentile means few', 'low'],
  high_danger_per_start: ['High-danger/start', f1, 'High-danger shots against per start; fewer is better, so a high percentile means few', 'low'],
  goals_for_per_start: ['Goals for/start', f2, 'Goals his team scored per start'],
  win_pct: ['Win %', f0, 'Share of his starts he won'],
  sv_pct_vs_career: ['SV% vs career', signed(1), 'Save % against the league average this season, minus the same for his career before it, in points; ranked among goalies with 1,500+ career shots', 'luck'],
  high_danger_sv_pct: ['HD SV%', percentSave, 'Saves per high-danger shot on goal', 'luck'],
};
// The groups of boxes: title, note, boxes across on a PC and on a phone, stats.
const SKATER_GROUPS = [
  ['Shooting', 'all situations', 4, 2, ['attempts_pg', 'chances_pg', 'high_danger_pg', 'ixg_pg']],
  ['Role', '', 4, 2, ['toi_5v5_pg', 'pp_toi_pg', 'pp_share', 'oz_start_pct']],
  ['On ice', '5v5', 3, 3, ['cf_pct', 'xg_pct', 'xgf_60']],
  ['Luck', 'tends to even out', 3, 3, ['goals_minus_ixg', 'sh_pct', 'sh_pct_vs_career', 'on_ice_sh_pct', 'ipp', 'pdo']],
];
const GOALIE_GROUPS = [
  ['Stopping pucks', 'all situations', 4, 2, ['sv_pct', 'gsax', 'sv_pct_5v5', 'quality_start_pct']],
  ['Workload', 'xGA and high-danger: fewer is better', 4, 2, ['start_share', 'shots_per_start', 'xga_per_start', 'high_danger_per_start']],
  ['Team help', 'in his starts', 2, 2, ['goals_for_per_start', 'win_pct']],
  ['Luck', 'tends to even out', 2, 2, ['sv_pct_vs_career', 'high_danger_sv_pct']],
];
// Boxes only, not in the By season table (the user, 2026-12-25).
const BOX_ONLY = new Set(['goals_minus_ixg', 'sh_pct_vs_career', 'sv_pct_vs_career']);
const PEERS = { F: 'forwards', D: 'defensemen', G: 'goalies' };
const PEER = { F: 'forward', D: 'defenseman', G: 'goalie' };

// ---------- the Overview ----------

function Strip({ data }) {
  const { season, fantasy, goalie, advanced } = data;
  if (!data.scoring) return null;                  // no league: nothing to price him with
  const now = advanced.percentiles && rowsOf(advanced.seasons).find((r) => r.season === data.season_name);
  const ros = fantasy && fantasy.ros;
  const cells = [
    ['FP', season ? f1(season.fp) : DASH, '', '', 'Fantasy points this season'],
    ['FP/g', season ? f2(season.fp_per_game) : DASH, 'you', '', 'Fantasy points per game this season'],
    goalie ? ['Starts', now ? `${f0(now.start_share)}%` : DASH, '', 'of team games', "Share of his team's games he started"]
      : ['xFP/g', season ? f2(season.xfp_per_game) : DASH, 'model', 'expected', 'Expected fantasy points per game so far: goals from his own expected goals, assists and PPP from the expected goals his team creates with him on the ice, the rest as it happened. Not a projection'],
    ['ROS', missing(ros) ? DASH : f0(ros), 'model', 'projected', 'Projected fantasy points for the rest of the season'],
  ];
  return html`<div class="pl-strip">${cells.map(([k, v, cls, sub, title]) => html`<div title=${title}>
    <span class="k">${k}</span><span class=${`v ${cls}`}>${v}</span><span class="s">${sub}</span></div>`)}</div>`;
}

function SeasonBlock({ data }) {
  const s = data.season;
  if (!s) return html`<p class="pl-none">No games this season yet.</p>`;
  const perGame = (v) => (missing(v) ? '' : `${(v / s.gp).toFixed(2)}/g`);
  const perGame1 = (v) => (missing(v) ? '' : `${(v / s.gp).toFixed(1)}/g`);
  const text = (v) => (missing(v) ? DASH : String(v));
  let cells;
  if (data.goalie) {
    cells = [['GP', text(s.gp), ''], ['W', text(s.wins), ''], ['L', text(s.losses), ''], ['OTL', text(s.ot_losses), ''], ['SO', text(s.shutouts), ''],
      ['SA', text(s.shots_against), perGame1(s.shots_against)], ['SV', text(s.saves), perGame1(s.saves)], ['GA', text(s.goals_against), perGame1(s.goals_against)],
      ['SV%', savePct(s.shots_against ? s.saves / s.shots_against : null), ''], ['GAA', s.toi ? f2((3600 * s.goals_against) / s.toi) : DASH, '']];
  } else {
    // Goals, assists and points, the scored categories, then ice time -- penalty minutes last, as the design.
    const stat = ([key, label]) => [label, text(s[key]), perGame(s[key])];
    const scored = scoredStats(data.scoring);
    const points = missing(s.goals) || missing(s.assists) ? null : s.goals + s.assists;
    cells = [['GP', text(s.gp), ''], ...scored.slice(0, 2).map(stat), ['PTS', text(points), perGame(points)],
      ...scored.slice(2).filter(([key]) => key !== 'pim').map(stat), ['TOI', mmss(s.toi_pg), 'per game'],
      ...scored.filter(([key]) => key === 'pim').map(stat)];
  }
  cells.push(...unstored(data.scoring).map(([, label]) => [label, DASH, '']));
  return html`<div class="pl-stats">${cells.map(([k, v, rate]) => html`<div>
    <span class="v">${v}</span><span class="r">${rate}</span><span class="k">${k}</span></div>`)}</div>`;
}

// One night of the week strip: {opp, value, sub, cls, title}; `live`: tonight's line, while his
// box score is not loaded yet (GET /tonight, for the players you and your opponent hold).
function nightOf(game, data, live, results) {
  const opp = `${game.home ? '' : '@'}${game.opp}`;
  if (game.played) {
    const result = results[game.date];
    return missing(game.fp) ? { opp, value: result || '', title: 'Result', cls: 'done' }
      : { opp, value: f1(game.fp), title: `Fantasy points scored${result ? ` · ${result}` : ''}`, cls: 'done scored' };
  }
  if (live) {
    return { opp, value: f1(live.line.fantasy), sub: live.done ? 'final' : 'live', cls: 'done scored', title: 'Fantasy points so far tonight' };
  }
  if (game.played === false) return { opp, value: 'DNP', cls: 'done', title: 'Did not play' };
  if (game.played === null) return { opp, value: '…', cls: 'done', title: "Last night's box score loads at 4:00 AM Pacific" };
  if (game.out) return { opp, value: 'Out', cls: 'ahead', title: 'Not expected back by then' };
  if (missing(game.projected)) return { opp, value: '', sub: game.start_utc ? clockTime(game.start_utc) : '', cls: 'ahead', title: '' };
  if (data.goalie) {
    return { opp, value: f1(data.fantasy.line), sub: `${Math.round(100 * game.start)}% start`, cls: 'ahead model',
      title: 'Projected fantasy points if he starts; below it, the chance he starts' };
  }
  return { opp, value: f1(game.projected), sub: 'proj', cls: 'ahead model', title: 'Projected fantasy points if he plays' };
}

function Week({ data, live }) {
  const [which, setWhich] = useState(0);
  const week = data.weeks[which];
  const results = Object.fromEntries(rowsOf(data.log[data.season_name]).map((r) => [r.date, `${r.result} ${r.score}`]));
  const byDate = Object.fromEntries(week.games.map((g) => [g.date, g]));
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = dateOf(week.from);
    d.setDate(d.getDate() + i);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  });
  return html`
    <div class="pl-weekbar"><h3>${monthDay(week.from)} – ${monthDay(week.to)}</h3>
      <span class="pl-pills" role="group" aria-label="Week">${['This week', 'Next week'].map((label, i) => html`
        <button type="button" class="pl-pill" aria-pressed=${which === i} onClick=${() => setWhich(i)}>${label}</button>`)}</span></div>
    <div class="pl-week">${days.map((date) => {
      const night = byDate[date] ? nightOf(byDate[date], data, live && live.date === date ? live : null, results) : null;
      return html`<div class=${`pl-day ${night ? night.cls : ''} ${date === data.today ? 'today' : ''}`} title=${night ? night.title : undefined}>
        <span class="d">${shortDay(date)} ${Number(date.slice(8))}</span>
        <span class="o">${night ? night.opp : ''}</span>
        <span class="v">${night ? night.value : ''}</span>
        <span class="s">${(night && night.sub) || ''}</span></div>`;
    })}</div>`;
}

function Overview({ data, live }) {
  return html`<div class="pl-overview">
    <${Strip} data=${data} />
    <h3 class="sh-sec">${data.season_name} season${data.scoring && html`<span>your league's scoring</span>`}</h3>
    <${SeasonBlock} data=${data} />
    <${Week} data=${data} live=${live} />
  </div>`;
}

// ---------- Advanced ----------

// Lucide's snowflake and flame: a luck stat running cold or hot.
const COLD = 'm10 20-1.25-2.5L6 18M10 4 8.75 6.5 6 6M14 20l1.25-2.5L18 18M14 4l1.25 2.5L18 6M17 21l-3-6h-4M17 3l-3 6 1.5 3M2 12h6.5L10 9M20 10l-1.5 2 1.5 2M22 12h-6.5L14 15M4 10l1.5 2L4 14M7 21l3-6-1.5-3M7 3l3 6h4';
const HOT = 'M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z';

function Box({ stat, value, percentile, median, group }) {
  const [label, write, what, kind] = ADVANCED[stat];
  const pct = missing(percentile) ? null : kind === 'low' ? 100 - percentile : percentile;
  const third = pct === null || kind === 'flat' ? '' : pct >= 67 ? 'top' : pct <= 33 ? 'bottom' : '';
  const read = kind === 'luck' && third ? (third === 'top' ? 'Running hot' : 'Running cold') : '';
  const cls = kind === 'luck' ? { top: 'hot', bottom: 'cold' }[third] || '' : { top: 'high', bottom: 'low' }[third] || '';
  const title = `${read ? `${read}. ` : ''}${what}.${missing(median) ? '' : ` Median ${PEER[group]}: ${write(median)}.`}${kind === 'luck' ? ' Mostly luck, so it tends to even out.' : ''}`;
  return html`<div class=${`pl-box ${cls}`} title=${title}>
    <span class="k">${label}${read && html`<svg role="img" aria-label=${read} width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d=${read === 'Running cold' ? COLD : HOT}></path></svg>`}</span>
    <span class="v">${write(value)}</span>
    <span class="p">${pct === null ? 'not ranked' : `${ordinal(pct)} percentile`}</span></div>`;
}

function Advanced({ data, wide }) {
  const { advanced, goalie, player } = data;
  const seasons = rowsOf(advanced.seasons);
  const now = seasons.find((r) => r.season === data.season_name);
  const peers = advanced.peers || { count: 0, medians: {} };
  const need = goalie ? '10+ starts' : '10+ GP';
  const cols = advanced.stats.filter((s) => ADVANCED[s] && !BOX_ONLY.has(s));
  return html`<div class="pl-advanced">
    <section class="pl-card">
      <h2 class="sh-sec">${wide ? 'Advanced stats · ' : ''}${data.season_name}
        <span>${peers.count ? `percentile vs ${peers.count} ${PEERS[player.group]} with ${need}` : ''}</span></h2>
      ${now ? (goalie ? GOALIE_GROUPS : SKATER_GROUPS).map(([title, note, across, onPhone, stats]) => html`
        <h3 class="sh-sec">${title}<span>${note}</span></h3>
        <div class="pl-boxes" style=${`grid-template-columns: repeat(${wide ? across : onPhone}, minmax(0, 1fr))`}>
          ${stats.map((s) => html`<${Box} stat=${s} value=${now[s]} percentile=${advanced.percentiles && advanced.percentiles[s]}
            median=${peers.medians[s]} group=${player.group} />`)}
        </div>`) : html`<p class="pl-none">No advanced stats this season yet: they are worked out overnight from his games.</p>`}
    </section>
    ${seasons.length > 0 && html`<section class="pl-card">
      <h2 class="sh-sec">By season<span>since 2023-24</span></h2>
      <div class="table-scroll"><table class="pl-table">
        <thead><tr><th scope="col" class="stick">Season</th><th scope="col" title="Games played">GP</th>
          ${cols.map((s) => html`<th scope="col" class="as-is" title=${ADVANCED[s][2]}>${ADVANCED[s][0]}</th>`)}</tr></thead>
        <tbody>${seasons.map((r) => html`<tr class=${r === now ? 'now' : ''}><th scope="row" class="stick">${r.season}</th><td>${r.gp}</td>
          ${cols.map((s) => html`<td>${ADVANCED[s][1](r[s])}</td>`)}</tr>`)}</tbody>
      </table></div>
    </section>`}
  </div>`;
}

// ---------- Game log ----------

const share = (won, lost) => (won + lost ? f1((100 * won) / (won + lost)) : DASH);

// The log's columns: [label, title, cell(row) -> text, class(row)].
function logColumns(data) {
  const zeroDim = (key) => (r) => (r[key] ? '' : 'faint');
  const count = ([key, label, title]) => [label, title, (r) => (missing(r[key]) ? DASH : r[key]), zeroDim(key)];
  const result = ['Res', 'Result', (r) => `${r.result} ${r.score}`, (r) => (r.result === 'W' ? 'good' : 'dim')];
  const fp = data.scoring ? [['FP', "Fantasy points in your league's scoring", (r) => f2(r.fp), () => 'you strong']] : [];
  if (data.goalie) {
    const decision = (r) => (r.wins ? 'W' : r.losses ? 'L' : r.ot_losses ? 'O' : DASH);
    return [result, ['Dec', 'His decision: W, L or O (overtime or shootout loss); — = none', decision, (r) => (r.wins ? 'good' : '')],
      ['SA', 'Shots against', (r) => r.shots_against], ['SV', 'Saves', (r) => r.saves], ['GA', 'Goals against', (r) => r.goals_against],
      ['SV%', 'Save %', (r) => savePct(r.shots_against ? r.saves / r.shots_against : null)],
      ['xGA', 'Expected goals against', (r) => f2(r.xga)], ['GSAx', 'Goals saved above expected that game', (r) => signed(2)(r.gsax)],
      ['TOI', 'Time on ice', (r) => mmss(r.toi)], ...fp];
  }
  const defence = data.player.group === 'D';
  const scored = scoredStats(data.scoring);
  return [result, ...scored.slice(0, 2).map(count),
    ['PTS', 'Points', (r) => r.goals + r.assists, (r) => (r.goals + r.assists ? 'strong' : 'faint')],
    ...scored.slice(2).map(count),
    ...(defence ? [] : [['FO%', 'Faceoff win %', (r) => share(r.fow, r.fol)]]),
    ['TOI', 'Time on ice', (r) => mmss(r.toi)], ['PPTOI', 'Power-play time on ice', (r) => mmss(r.pp_toi)],
    ['SHTOI', 'Short-handed time on ice', (r) => mmss(r.sh_toi)],
    defence ? ['Pr', 'Defense pair that game', (r) => r.pair || DASH] : ['Ln', 'Forward line that game', (r) => r.line || DASH],
    ['PP', 'Power-play unit that game', (r) => r.pp_unit || DASH], ...fp];
}

function GameLog({ data }) {
  const seasons = Object.keys(data.log);
  const [season, setSeason] = useState(() => seasons.find((s) => data.log[s].rows.length) || seasons[0]);
  const rows = rowsOf(data.log[season]);
  const cols = logColumns(data);
  return html`<section class="pl-card pl-fill">
    <div class="pl-bar">
      <span class="pl-pills" role="group" aria-label="Season">${seasons.map((s) => html`
        <button type="button" class="pl-pill" aria-pressed=${s === season} onClick=${() => setSeason(s)}>${s}</button>`)}</span>
      <span class="note">${rows.length} GP · newest first</span>
    </div>
    ${rows.length ? html`<div class="table-scroll" key=${season}><table class="pl-table log">
      <thead><tr><th scope="col" class="stick">Game</th>${cols.map(([label, title]) => html`<th scope="col" title=${title}>${label}</th>`)}</tr></thead>
      <tbody>${rows.map((r, i) => html`
        ${i > 0 && rows[i - 1].team !== r.team && html`<tr class="moved"><td colspan=${cols.length + 1}><span>${r.team} → ${rows[i - 1].team}</span></td></tr>`}
        <tr><th scope="row" class="stick"><span class="o">${r.home ? '' : '@'}${r.opp}</span><span class="d">${monthDay(r.date)}${r.started === false ? ' · relief' : ''}</span></th>
          ${cols.map(([, , cell, cls]) => html`<td class=${cls ? cls(r) : ''}>${cell(r)}</td>`)}</tr>`)}</tbody>
    </table></div>` : html`<p class="pl-none">No games in ${season}.</p>`}
  </section>`;
}

// ---------- Career ----------

// Every stat stored, the same columns in every league; only FP and FP/g follow its scoring. A
// counting column goes per game with the button. [label, title, cell(row, count) -> text, class].
function careerColumns(data) {
  const plain = (key) => (r) => (missing(r[key]) ? DASH : r[key]);
  const counted = (key) => (r, count) => count(r[key], r.gp);
  const fp = data.scoring ? [['FP', "Fantasy points in your league's scoring", (r, count, pg) => (pg ? f2(missing(r.fp) ? null : r.fp / r.gp) : f1(r.fp))],
    ['FP/g', 'Fantasy points per game', (r) => f2(missing(r.fp) ? null : r.fp / r.gp), 'you strong']] : [];
  if (data.goalie) {
    return [['Tm', 'Team', plain('teams'), 'dim'], ['GP', 'Games played', plain('gp')], ['GS', 'Games started', plain('starts')],
      ['W', 'Wins', plain('wins')], ['L', 'Losses', plain('losses')], ['OTL', 'Overtime and shootout losses', plain('ot_losses')], ['SO', 'Shutouts', plain('shutouts')],
      ['SV%', 'Save %', (r) => savePct(r.shots_against ? r.saves / r.shots_against : null), 'strong'],
      ['GAA', 'Goals against per 60 minutes', (r) => (r.toi ? f2((3600 * r.goals_against) / r.toi) : DASH)],
      ['SA', 'Shots against', counted('shots_against')], ['SV', 'Saves', counted('saves')], ['GA', 'Goals against', counted('goals_against')], ...fp];
  }
  const points = (r) => (missing(r.goals) || missing(r.assists) ? null : r.goals + r.assists);
  return [['Tm', 'Team', plain('teams'), 'dim'], ['GP', 'Games played', plain('gp')], ['G', 'Goals', counted('goals')], ['A', 'Assists', counted('assists')],
    ['PTS', 'Points', (r, count) => count(points(r), r.gp), 'strong'],
    ['+/-', 'Plus/minus', (r, count, pg) => signed(pg ? 2 : 0)(missing(r.plus_minus) ? null : pg ? r.plus_minus / r.gp : r.plus_minus)],
    ['PPG', 'Power-play goals', counted('ppg')], ['PPP', 'Power-play points', counted('ppp')],
    ['SHG', 'Short-handed goals', counted('shg')], ['SHP', 'Short-handed points', counted('shp')], ['SOG', 'Shots on goal', counted('shots')],
    ['SH%', 'Shooting %', (r) => (r.shots ? f1((100 * r.goals) / r.shots) : DASH)], ['HIT', 'Hits', counted('hits')], ['BLK', 'Blocked shots', counted('blocks')],
    ['PIM', 'Penalty minutes', counted('pim')], ['FOW', 'Faceoffs won (since 2023-24)', counted('fow')], ['FO%', 'Faceoff win %', (r) => f1(r.fo_pct)],
    ['TK', 'Takeaways (since 2023-24; the NHL counted about a third fewer from 2024-25)', counted('takeaways')],
    ['GV', 'Giveaways (since 2023-24; the NHL counted about half as many in 2023-24)', counted('giveaways')],
    ['TOI', 'Ice time per game', (r) => mmss(r.toi_pg)], ['PP TOI/g', 'Power-play time per game (since 2023-24)', (r) => mmss(r.pp_toi_pg)],
    ['SH TOI/g', 'Short-handed time per game (since 2023-24)', (r) => mmss(r.sh_toi_pg)], ...fp];
}

function Career({ data }) {
  const [perGame, setPerGame] = useState(() => store.get('fh.player.perGame') === '1');
  const flip = () => { setPerGame(!perGame); store.set('fh.player.perGame', perGame ? '0' : '1'); };
  const rows = rowsOf(data.career);
  const cols = careerColumns(data);
  const count = (v, gp) => (missing(v) ? DASH : perGame ? (v / gp).toFixed(data.goalie ? 1 : 2) : String(v));
  return html`<section class="pl-card pl-fill">
    <div class="pl-bar">
      <span class="note">Regular season${data.scoring ? " · FP in your league's scoring" : ''}</span>
      <button type="button" class="pl-pill" aria-pressed=${perGame} onClick=${flip}>Per game</button>
    </div>
    ${rows.length ? html`<div class="table-scroll"><table class="pl-table career">
      <thead><tr><th scope="col" class="stick">Season</th>${cols.map(([label, title]) => html`<th scope="col" title=${title}>${label}</th>`)}</tr></thead>
      <tbody>${rows.map((r) => html`<tr class=${r.season === data.season_name ? 'now' : ''}><th scope="row" class="stick">${r.season}</th>
        ${cols.map(([, , cell, cls]) => { const text = cell(r, count, perGame); return html`<td class=${text === DASH ? 'faint' : cls || ''}>${text}</td>`; })}</tr>`)}</tbody>
    </table></div>
    <p class="foot">${data.goalie ? 'This season is summed from his box scores. SV% and GAA count relief appearances.'
      : 'This season is summed from his box scores. Faceoffs won, takeaways, giveaways, and PP and SH ice time start in 2023-24; a dash is a stat not kept that season.'}</p>`
      : html`<p class="pl-none">No NHL seasons yet.</p>`}
  </section>`;
}

// ---------- the page ----------

const TABS = [['overview', 'Overview'], ['advanced', 'Advanced'], ['log', 'Game log'], ['career', 'Career']];
const STATUS_TITLE = { DTD: 'Day to day', GTD: 'Game-time decision', Q: 'Questionable', O: 'Out', OUT: 'Out', IR: 'Injured reserve', SUSP: 'Suspended' };
const TONIGHT_EVERY_MS = 30000;

function ageOn(born, today) {
  const [y, m, d] = today.split('-').map(Number), [by, bm, bd] = born.split('-').map(Number);
  return y - by - (m < bm || (m === bm && d < bd) ? 1 : 0);
}

function Head({ data, onBack, wide, from }) {
  const p = data && data.player;
  const word = data && data.fantasy;
  const owner = word && word.owner;
  const [team, color] = (p && TEAMS[p.team]) || [p ? p.team || 'No NHL team' : '', '#26334D'];
  const bio = p && [p.birth_date && `Age ${ageOn(p.birth_date, data.today)}`,
    p.height_in && `${Math.floor(p.height_in / 12)}'${p.height_in % 12}"`, p.weight_lb && `${p.weight_lb} lb`,
    p.shoots && `${data.goalie ? 'Catches' : 'Shoots'} ${p.shoots}`].filter(Boolean).join(' · ');
  const back = html`<button type="button" class="pl-back" onClick=${onBack} aria-label=${`Back to ${from}`} title=${wide ? 'Back (Esc)' : undefined}>
    <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"></path></svg>${!wide && from}</button>`;
  const held = owner && html`<span class="pl-owner"><span class="k">Owner</span>
    <span class="t">${owner.team || (word.waivers ? 'On waivers' : 'Free agent')}</span></span>`;
  // An answer saved before the server sent his status itself has only the plan's.
  const status = p && ('status' in p ? p.status : word && word.status !== 'ACTIVE' && word.status);
  const who = p && html`<div class="pl-who">
    <${Photo} src=${p.photo} name=${p.name} size=${wide ? 76 : 64} />
    <div class="t"><h1>${p.name}${status && html` <span class="pl-status" title=${STATUS_TITLE[status]}>${status}</span>`}</h1>
      <span class="tm">${posLabel(word && word.positions) || POSITION[p.position] || p.position} · ${team}</span>
      <span class="bio">${bio}</span></div></div>`;
  return html`<header class="pl-head" style=${`background: ${color}`}>
    ${wide ? html`${back}${who}${held}` : html`<div class="pl-headrow">${back}${held}</div>${who}`}
  </header>`;
}

// His live line tonight, {date, line, done}: only for a player you or your opponent hold (all that
// GET /tonight has), and only until his box score loads. Re-read while his game is on.
function useTonight(data, league) {
  const [live, setLive] = useState(null);
  const owner = data && data.fantasy && data.fantasy.owner;
  const held = !!owner && (owner.mine || owner.opponent);
  const today = data && data.today;
  const on = held && data.weeks[0].games.some((g) => g.date === today && !g.played);
  const id = data && data.player.player_id;
  useEffect(() => {
    setLive(null);
    if (!on) return undefined;
    let gone = false, timer = null;
    const read = async () => {
      let again = true;
      try {
        const got = await api.tonight(league);
        const his = got.players[id];
        const done = !!(his && his.game && ['OVER', 'OFF', 'FINAL'].includes(his.game.state));
        if (!gone) setLive(his && his.line ? { date: got.date, line: his.line, done } : null);
        again = !!(his && his.game) && !done;
      } catch (_) { /* his projection stays; asked again */ }
      if (!gone && again) timer = setTimeout(read, TONIGHT_EVERY_MS);
    };
    read();
    return () => { gone = true; clearTimeout(timer); };
  }, [on, league, id]);
  return live;
}

// `from`: the screen under it, for the back button; `nav`: the app's bottom tabs on a phone.
export function PlayerPage({ league, id, version, wide, from, onBack, nav }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState('overview');
  useEffect(() => {
    let gone = false;
    setError(null);
    api.player(league, id).then((got) => { if (!gone) setData(got); })
      .catch((e) => { if (!gone) { setData(null); setError(e); } });
    return () => { gone = true; };
  }, [league, id, version]);
  const live = useTonight(data, league);
  const tabs = wide ? [['advanced', 'Advanced stats'], ...TABS.slice(2)] : TABS;
  const shown = tabs.some(([t]) => t === tab) ? tab : tabs[0][0];
  const bar = html`<nav class="pl-tabs" aria-label="Player sections">${tabs.map(([t, label]) => html`
    <button type="button" aria-pressed=${t === shown} onClick=${() => setTab(t)}>${label}</button>`)}</nav>`;
  const section = data && (shown === 'overview' ? html`<${Overview} data=${data} live=${live} />`
    : shown === 'advanced' ? html`<${Advanced} data=${data} wide=${wide} />`
      : shown === 'log' ? html`<${GameLog} data=${data} />` : html`<${Career} data=${data} />`);
  const body = error ? html`<div class="error" role="alert">${error.status === 404 ? 'No such player.' : error.message}</div>`
    : !data ? html`<div class="empty">Loading…</div>` : null;
  return html`<div class=${`pl-page ${wide ? 'wide' : ''}`} role="dialog" aria-label=${data ? data.player.name : 'Player'}>
    <${Head} data=${data} onBack=${onBack} wide=${wide} from=${from} />
    ${wide ? body || html`<div class="pl-cols">
        <div class="pl-left"><${Overview} data=${data} live=${live} /></div>
        <div class="pl-right">${bar}<div class="pl-body" key=${shown}>${section}</div></div>
      </div>`
      : html`${!error && bar}<div class="pl-body" key=${shown}>${body || section}</div>${nav}`}
  </div>`;
}
