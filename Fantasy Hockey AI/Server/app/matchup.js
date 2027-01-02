// The Matchup screen (plan P5; redesign step 5), from GET /matchup: the week's score with each
// side's projection and P(win) (live through tonight's games from GET /matchup/players' live_win,
// else the plan's), then two views. Overview: tonight's live against projected, the
// week day by day (final, live, projected), and the league's week so far. Players (GET
// /matchup/players, headtohead.py): your players against your opponent's, by position, best week
// first -- the week's points, or one day from the day picker as cards, each with his portrait. The
// scores are the platform's (the server keeps them a minute, then shows the last ones,
// 'updating…', while it reads new), so this polls once a minute while
// the app is on screen. On a PC (plan pc-layout.md) both views are one page: the players' table, and
// beside it the score, the week day by day and the league, each a box of its own.
import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.mjs';
import { api, recall } from './api.js';
import { DayPicker, dayName, shortDay } from './layout.js';
import { store, Photo, PlayerLink, InjuryTag, Points, PlayerBlock, posLabel, fullName, Switch, Toggle, Problem } from './ui.js';
import { MatchupShape, HeadToHeadShape } from './shapes.js';
import { stateLabel } from './games.js';

const STARTED = new Set(['LIVE', 'CRIT', 'OVER', 'OFF', 'FINAL']);
const POSITIONS = ['C', 'LW', 'RW', 'D', 'G'];
const OUT = new Set(['BN', 'IR']);
const SLOTS = ['C', 'LW', 'RW', 'W', 'F', 'D', 'F/D', 'UTIL', 'G'];     // a lineup's slots as the PC's table lists them

const EVERY_MS = 60000;
const UPDATING_MS = 2000;      // the server gave its last scores and is reading new ones: asked again this soon
const f2 = (x) => (x === null || x === undefined ? '—' : Number(x).toFixed(2));
const sg = (x) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(2);

// The plan's puck times are UTC without a zone ("2026-10-10 23:00:00").
function puckTime(utc) {
  if (!utc) return '';
  const t = new Date(utc.replace(' ', 'T') + 'Z');
  const h = t.getHours() % 12 || 12;
  const m = String(t.getMinutes()).padStart(2, '0');
  return `${h}:${m} ${t.getHours() < 12 ? 'AM' : 'PM'}`;
}

// Under the name (the user, 2026-10-20): the opponent, @ on the road, and the score, his team's
// first, with the period and clock or Final -- before the puck drops, its time.
function gameParts(game) {
  const vs = `${game.home ? '' : '@'}${game.vs}`;
  if (!STARTED.has(game.state)) return [`${vs} ${puckTime(game.start_utc.replace('T', ' ').replace('Z', ''))}`];
  return [`${vs} ${game.score ?? 0}–${game.vs_score ?? 0}`, stateLabel(game)];
}
const gameLine = (game) => gameParts(game).join(' · ');

// His box line as tags: the league's scoring stats, the Season columns (the user, 2026-10-24), a
// goalie's SV% after them, then TOI; a stat he has none of tonight is left out.
// A goalie's goals, assists and PIM score as a skater's do: shown after his own stats when he has any.
const GOALIE_SKATER_KEYS = new Set(['goals', 'assists', 'points', 'ppp', 'shp', 'pim']);
const goalieColumns = (columns) => [...columns.goalie, ...columns.skater.filter(([key]) => GOALIE_SKATER_KEYS.has(key))];

function boxTags(line, goalie, columns) {
  if (!line) return [];
  const tags = columns.filter(([key]) => line[key]).map(([key, label]) => [label, line[key]]);
  if (goalie && line.shots_against) tags.push(['SV%', svPct(line)]);
  if (line.toi) tags.push(['TOI', line.toi]);
  return tags;
}

// The week's box lines added up, as tags: games played, then the stats as boxTags (a goalie's SV%
// over the week's shots), no TOI. The days that counted, as the week's points.
function weekTags(lines, goalie, columns) {
  if (!lines.length) return [];
  const sum = {};
  for (const line of lines) {
    for (const [k, v] of Object.entries(line)) if (typeof v === 'number') sum[k] = (sum[k] || 0) + v;
  }
  sum.gp = lines.length;
  const tags = boxTags({ ...sum, toi: null }, goalie, columns);
  return columns.some(([key]) => key === 'gp') ? tags : [['GP', lines.length], ...tags];
}

const svPct = (line) => (line.saves / line.shots_against).toFixed(3).replace(/^0/, '');


function dayLabel(iso, withMonth = true) {
  const [y, m, d] = iso.split('-').map(Number);
  const t = new Date(y, m - 1, d);
  const wd = t.toLocaleDateString('en-US', { weekday: 'short' });
  return withMonth ? `${wd} ${t.toLocaleDateString('en-US', { month: 'short' })} ${d}` : wd;
}
const ord = (n) => n + (n % 10 === 1 && n % 100 !== 11 ? 'st' : n % 10 === 2 && n % 100 !== 12 ? 'nd' : n % 10 === 3 && n % 100 !== 13 ? 'rd' : 'th');

function counts(side) {
  if (side.to_play === null || side.to_play === undefined) return null;
  return `${side.in_play} playing · ${side.to_play} to come · ${side.done} done`;
}

const playing = (d) => [d.you, d.opp].some((side) => side && side.in_play > 0);

export function Matchup({ league, version, wide }) {
  const [data, setData] = useState(() => recall(() => api.matchup(league), playing));
  const [h2h, setH2h] = useState(() => (data ? recall(() => api.matchupPlayers(league)) : null));
  const [error, setError] = useState(null);
  const [noPlayers, setNoPlayers] = useState(null);     // why the head-to-head could not be read
  const again = useRef(() => {});
  // The view (kept on this device; Players first, as the design) and the Players view's span.
  const [view, setView] = useState(() => store.get('fh.matchup.view') || 'players');
  const [day, setDay] = useState('today');    // 'today' (the default) or a date: that day; null: the week

  useEffect(() => {
    let gone = false, soon = null;
    const load = () => {
      clearTimeout(soon);
      return Promise.all([
        api.matchup(league).then((got) => { if (!gone) { setData(got); setError(null); } return got; }),
        api.matchupPlayers(league).then((got) => { if (!gone) { setH2h(got); setNoPlayers(null); } return got; }).catch((e) => { if (!gone) setNoPlayers(e); }),
      ]).then((both) => {
        clearTimeout(soon);
        if (!gone && both.some((got) => got && got.updating)) soon = setTimeout(() => { if (document.visibilityState === 'visible') load(); }, UPDATING_MS);
      }).catch((e) => { if (!gone) setError(e); });
    };
    again.current = () => { setError(null); setNoPlayers(null); load(); };
    load();
    const timer = setInterval(() => { if (document.visibilityState === 'visible') load(); }, EVERY_MS);
    const onShow = () => { if (document.visibilityState === 'visible') load(); };
    document.addEventListener('visibilitychange', onShow);
    return () => { gone = true; clearInterval(timer); clearTimeout(soon); document.removeEventListener('visibilitychange', onShow); };
  }, [league, version]);

  const retry = () => again.current();
  if (error && !data) return error.status === 409 ? html`<div class="empty" role="alert">${error.message}</div>` : html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  if (!data) return html`<${MatchupShape} view=${view} wide=${wide} />`;
  if (!data.available) return html`<div class="empty">${data.reason}</div>`;
  const { you, opp } = data;
  const lead = you.points - (opp ? opp.points : 0);
  const margin = data.projected ? data.projected.you - data.projected.opp : null;
  // P(win): the head-to-head's live one (the plan's carried through tonight's games, livewin.py)
  // where it could be made, else the newest plan's.
  const live = h2h && h2h.live_win ? h2h.live_win : null;
  const planWin = data.p_win === null || data.p_win === undefined ? null : Math.round(data.p_win * 100);
  const pwin = live ? Math.round(live.p_win * 100) : planWin;
  const rank = data.league.findIndex((t) => t.who === 'you') + 1;
  const daysLeft = data.days_left;
  const choose = (v) => { setView(v); store.set('fh.matchup.view', v); };
  // The day picker's days: the head-to-head's week, each with the day's score from the Overview's.
  const byDay = Object.fromEntries(data.days.map((d) => [d.day, d]));
  const week = h2h ? h2h.days : data.days.map((d) => ({ date: d.day, state: d.state === 'live' ? 'today' : d.state === 'proj' ? 'ahead' : 'final' }));
  const score = (d) => {
    const x = byDay[d.date];
    if (!x) return ['', ''];
    if (d.state === 'today') return ['live', 'you'];
    if (d.state === 'ahead') return [x.you_proj === null || x.you_proj === undefined ? '' : `${f2(x.you_proj)}–${f2(x.opp_proj)}`, 'proj'];
    return [`${f2(x.you)}–${f2(x.opp)}`, ''];
  };
  const span = html`<div class="mu-span">
      <${Toggle} on=${day === null} onFlip=${() => setDay(null)}>Week</${Toggle}>
      <${DayPicker} week=${week} day=${day || 'today'} onDay=${setDay} active=${day !== null} onActivate=${() => setDay('today')} right=${score} />
    </div>`;
  const problem = error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  const scoreCard = html`<section class="week-score" aria-label="Week score">
      <div class="ws-top"><span>Week ${data.period} · ${dayLabel(data.first_day)}–${dayLabel(data.last_day).split(' ').slice(1).join(' ')}</span>
        <span>${data.updating ? 'updating…' : daysLeft === 0 ? 'last day' : daysLeft === 1 ? '1 day left' : `${daysLeft} days left`}</span></div>
      <div class="ws-grid">
        <div class="ws-side"><span class="nm you">${you.name}</span><span class="pts mono">${f2(you.points)}</span>
          ${data.projected && html`<span class="proj mono">proj ${f2(data.projected.you)}</span>`}</div>
        <span class="vs">vs</span>
        <div class="ws-side right"><span class="nm opp">${opp ? opp.name : 'No opponent'}</span><span class="pts mono">${opp ? f2(opp.points) : ''}</span>
          ${data.projected && html`<span class="proj mono">proj ${f2(data.projected.opp)}</span>`}</div>
      </div>
      ${pwin !== null && html`<div class="ws-win">
        <div class="ws-bar" role="img" aria-label=${`Chance to win ${pwin}%`}><span style=${`width: ${pwin}%`}></span><span></span></div>
        <div class="ws-foot"><span>${wide ? 'Chance to win' : 'P(win)'} <b class="mono you">${pwin}%</b></span>
          <span class="dim">lead ${sg(lead)}${live || margin !== null ? html` · <span class="proj">proj margin ${sg(live ? live.margin : margin)}</span>` : ''}</span></div>
      </div>`}
      ${pwin === null && html`<div class="ws-foot"><span class="dim">lead ${sg(lead)}</span><span class="dim">No P(win) yet: refresh for this week's plan.</span></div>`}
    </section>`;
  const daysTable = html`<table class="list fixed byday">
      <thead><tr><th scope="col">Day</th><th scope="col" class="n you">You</th><th scope="col" class="n opp">Opp</th>
        <th scope="col" class="n" style="width: 58px">+/−</th><th scope="col" class="n" style=${`width: ${wide ? 88 : 74}px`}>Running</th></tr></thead>
      <tbody>${data.days.map((d) => {
        const live = d.state === 'live', proj = d.state === 'proj';
        const cell = (v, p) => (proj ? (p === null || p === undefined ? '—' : f2(p)) : live && p !== null && p !== undefined ? html`${f2(v)} <span class="proj">(${f2(p)})</span>` : f2(v));
        const diff = proj ? null : d.you - d.opp;
        return html`<tr class=${live ? 'live-row' : proj ? 'proj-row' : ''}>
          <td>${wide ? `${shortDay(d.day)} ${Number(d.day.slice(8))}` : dayLabel(d.day)}${live ? html` <span class="meta">live</span>` : proj ? html` <span class="meta">proj</span>` : ''}</td>
          <td class=${`n ${live ? 'you wrap' : ''}`}>${cell(d.you, d.you_proj)}</td>
          <td class=${`n ${live ? 'opp wrap' : ''}`}>${cell(d.opp, d.opp_proj)}</td>
          <td class=${`n ${diff === null ? '' : diff >= 0 ? 'you' : 'opp'}`}>${diff === null ? '' : sg(diff)}</td>
          <td class=${`n ${d.run === null ? '' : d.run >= 0 ? 'you' : 'opp'}`}>${d.run === null ? '' : sg(d.run)}</td>
        </tr>`;
      })}</tbody>
    </table>`;
  const daysNote = !data.has_projection && html`<p class="foot">Projected days fill in once a refresh makes this week's plan with its projection.</p>`;
  const place = html`<span>You're <b style="color: var(--text)">${ord(rank)}</b> of ${data.league.length}</span>`;
  const leagueTable = html`<table class="list fixed">
      <thead><tr><th scope="col" style=${`width: ${wide ? 48 : 40}px`}>#</th><th scope="col">Team</th><th scope="col" class="n" style=${`width: ${wide ? 88 : 64}px`}>Pts</th></tr></thead>
      <tbody>${data.league.map((t, i) => html`<tr class=${t.who ? `tint-${t.who === 'you' ? 'me' : 'opp'}` : ''}>
        <td class="n dim" style="text-align: left">${i + 1}</td>
        <td class=${t.who === 'you' ? 'you strong' : t.who === 'opp' ? 'opp strong' : ''}>${t.name}</td>
        <td class=${`n ${t.who ? 'strong' : ''}`}>${f2(t.points)}</td></tr>`)}</tbody>
    </table>`;
  const players = (shape) => (h2h ? html`<${HeadToHead} h2h=${h2h} day=${day} wide=${wide} counts=${{ me: counts(you), opp: opp && counts(opp) }} />`
    : noPlayers ? !error && html`<${Problem} onRetry=${retry}>${noPlayers.message}</${Problem}>` : shape);
  if (wide) {
    return html`${problem}<div class="mu-page">
      <div class="mu-main">${span}${players(html`<${HeadToHeadShape} wide />`)}</div>
      <div class="mu-side">
        <div class="float mu-score">${scoreCard}</div>
        <section class="float mu-days" aria-label="Week by day">${daysTable}${daysNote}</section>
        <section class="float mu-league" aria-label="League this week"><h2 class="sh-sec">League this week${place}</h2>${leagueTable}</section>
      </div>
    </div>`;
  }
  const top = html`${problem}${scoreCard}<div class="mu-bar">
    <${Switch} label="View" options=${[['overview', 'Overview'], ['players', 'Players']]} value=${view} onPick=${choose} />
    ${view === 'players' && span}</div>`;
  if (view === 'players') return html`${top}${players(html`<${HeadToHeadShape} />`)}`;
  return html`${top}<div class="mu-over">
    ${data.today && opp && html`
      <h2 class="sh-sec">Tonight<span>${dayLabel(data.today)} · live</span></h2>
      <div class="tonight">
        ${[['You', you, 'you'], ['Opponent', opp, 'opp']].map(([label, s, cls]) => html`<div>
          <span class="k">${label} · live / proj</span>
          <span class="v mono"><span class=${cls}>${f2(s.live)}</span><span class="dim"> / </span><span class="proj">${f2(s.tonight_proj)}</span></span>
          ${counts(s) && html`<span class="c">${counts(s)}</span>`}
        </div>`)}
      </div>`}

    <h2 class="sh-sec">Week by day<span>final · <span style="color: var(--text)">live</span> · <span class="proj">projected</span></span></h2>
    ${daysTable}${daysNote}
    <h2 class="sh-sec">League this week${place}</h2>
    ${leagueTable}
    <p class="foot">Week points so far, tonight's live points included, from the platform (read at most once a minute).</p></div>`;
}

// One side's player in a head-to-head row: his portrait, name, eligible positions and P% (none on the bench; IR), his game or
// team -- on a day, the stat tags from his box line beside it --, and on the right his
// points: the week's, or that day's, the projection until his game starts and then what he scored over it.
function playerCell(p, date, side, columns, past, wide) {
  if (!p) return null;
  const base = { id: p.player_id, title: fullName(p.player), positions: p.positions, team: p.team, game: null, name: wide ? fullName(p.player) : p.name, photo: p.photo, elig: posLabel(p.positions), status: p.status, prob: '', probCls: '', info: '', real: '', proj: '', tone: side, dim: false, tags: [] };
  if (!date) {
    // Days with a lineup set (a day ahead has none: slot null).
    const counted = Object.values(p.days).filter((e) => e.counts && e.slot !== null);
    const pts = counted.reduce((t, e) => t + (e.points || 0), 0);
    return { ...base, dim: !counted.length, info: p.team || '', real: f2(pts), tone: counted.length ? side : 'dim',
      tags: weekTags(counted.map((e) => e.line).filter(Boolean), p.goalie, p.goalie ? goalieColumns(columns) : columns.skater) };
  }
  const e = p.days[date];
  const bench = OUT.has(e.slot);
  // On the bench: no mark (the user, 2026-11-08). His injury tag: today's status, so none on a day
  // gone; the IR slot says IR.
  const game = e.game;
  const out = { ...base, game, status: past ? null : e.slot === 'IR' ? 'IR' : p.status, dim: bench };
  if (!game) return { ...out, info: 'No game', dim: true };
  if (STARTED.has(game.state)) {
    return { ...out, prob: bench ? '' : '✓', info: gameLine(game), proj: e.xpts === null ? '' : f2(e.xpts),
      tags: boxTags(e.line, p.goalie, p.goalie ? goalieColumns(columns) : columns.skater),
      real: e.points === null || e.points === undefined ? '' : f2(e.points), tone: bench ? 'dim' : side };
  }
  const pp = e.p_plays === null || e.p_plays === undefined ? null : Math.round(e.p_plays * 100);
  return { ...out, prob: bench || pp === null ? '' : `${pp}%`, probCls: pp !== null && pp < 90 && !bench ? 'warn' : '',
    info: gameLine(game), proj: bench ? '' : e.xpts === null ? '–' : f2(e.xpts) };
}

// The Players view, each side's players paired row by row. The week: by their first position,
// best week first, each player's points this week, bench (BN) days left out. A day: that day's
// roster as cards -- the players who play that day at the top (a game and a lineup
// slot; a day ahead has no lineup yet, so a game and not IR), the rest under Bench (the user, 2026-10-30),
// closed until tapped (the user, 2026-10-31);
// the totals add what counted (a day ahead: its projection).
function HeadToHead({ h2h, day, wide, counts: nights }) {
  const [benchOpen, setBenchOpen] = useState(false);   // the day's Bench: closed until tapped
  const entry = day === null ? null : h2h.days.find((d) => (day === 'today' ? d.state === 'today' : d.date === day));
  const date = entry ? entry.date : null;
  const past = !!entry && entry.state === 'final';
  const shown = (side) => h2h.players.filter((p) => p.side === side && (!date || p.days[date]));
  const weekPts = (p) => Object.values(p.days).filter((e) => e.counts).reduce((t, e) => t + (e.points || 0), 0);
  // The platform's points where it has them (a day gone, today, the week so far), else the players'.
  const platform = (side) => {
    const key = side === 'me' ? 'me' : 'opp';
    const of = (x) => (x && x[key] !== null && x[key] !== undefined ? x[key] : null);
    if (date) return entry.state === 'ahead' ? of(entry.projected) : of(entry.platform);
    const gone = h2h.days.filter((d) => d.state !== 'ahead');
    return gone.every((d) => d.platform && d.platform[key] !== null && d.platform[key] !== undefined)
      ? gone.reduce((t, d) => t + d.platform[key], 0) : null;
  };
  const total = (side) => platform(side) ?? shown(side).reduce((t, p) => {
    if (!date) return t + weekPts(p);
    const e = p.days[date];
    if (!e.counts) return t;
    return t + ((entry.state === 'ahead' ? e.xpts : e.points) || 0);
  }, 0);
  // The day's projection beside its total, as the Overview has it: tonight's only, none is kept for a day gone.
  const dayProj = (side) => {
    const x = entry && entry.projected && entry.projected[side];
    return x === null || x === undefined ? '' : f2(x);
  };
  const sum = (side, tone) => (entry && entry.state === 'ahead' ? html`<${Points} real="" proj=${f2(total(side))} />`
    : html`<${Points} real=${f2(total(side))} proj=${dayProj(side)} tone=${tone} />`);
  const pair = (ys, os) => Array.from({ length: Math.max(ys.length, os.length) }, (_, i) => [playerCell(ys[i], date, 'you', h2h.columns, past, wide), playerCell(os[i], date, 'opp', h2h.columns, past, wide)]);
  const rank = (p) => POSITIONS.indexOf(p.positions.split('/')[0]);
  // Plays that day: a game, and a slot that counts (a day ahead: anything but IR).
  const plays = (p) => { const e = p.days[date]; return !!e.game && e.counts; };
  const value = (p) => { const e = p.days[date]; return (entry.state === 'ahead' ? e.xpts : e.points ?? e.xpts) || 0; };
  const byDay = (list) => list.slice().sort((a, b) => rank(a) - rank(b) || value(b) - value(a));
  // A PC's day lines the lineups up slot against slot, best first; a day ahead has no slots yet.
  const slotted = (ys, os) => {
    const slot = (p) => p.days[date].slot;
    if (!wide || [...ys, ...os].some((p) => !slot(p))) return [{ pos: '', rows: pair(ys, os) }];
    const place = (x) => (SLOTS.includes(x) ? SLOTS.indexOf(x) : SLOTS.length - 1.5);
    return [...new Set([...ys, ...os].map(slot))].sort((a, b) => place(a) - place(b))
      .map((x) => ({ pos: x, rows: pair(ys.filter((p) => slot(p) === x), os.filter((p) => slot(p) === x)) }));
  };
  const groups = !date
    ? POSITIONS.map((pos) => {
      const of = (side) => shown(side).filter((p) => p.positions.split('/')[0] === pos).sort((a, b) => weekPts(b) - weekPts(a));
      return { pos, rows: pair(of('me'), of('opp')) };
    }).filter((g) => g.rows.length)
    : [...slotted(byDay(shown('me').filter(plays)), byDay(shown('opp').filter(plays))),
      { pos: '', bench: true, rows: pair(byDay(shown('me').filter((p) => !plays(p))), byDay(shown('opp').filter((p) => !plays(p)))) }]
      .filter((g) => g.rows.length);
  // The points column's header says what the slanted numbers are, when there are any.
  const slanted = html`<span class="proj word">proj</span>`;
  const head = !date ? 'Week' : entry.state === 'ahead' ? html`${shortDay(date)} · ${slanted}`
    : groups.some((g) => g.rows.some((r) => r.some((c) => c && c.proj))) ? html`Pts · ${slanted}` : shortDay(date);
  const cell = (c, right) => {
    if (!c) return html`<td></td>`;
    const pts = html`<span class="pts"><${Points} real=${c.real} proj=${c.proj} tone=${c.tone} /></span>`;
    if (wide) {
      const [first, state] = c.game ? gameParts(c.game) : [date ? '· No game' : ''];
      const on = c.game && ['LIVE', 'CRIT'].includes(c.game.state);
      const block = html`<${PlayerBlock} id=${c.id} name=${c.name} title=${c.title} photo=${c.photo} size=${36} positions=${c.positions} team=${c.team} status=${c.status} right=${right}>
        ${first && html`<span class="mu-game">${first}${state && html` · <span class=${on ? 'on' : ''}>${state}</span>`}</span>`}
        ${c.prob && html`<span class=${`pb ${c.probCls}`} title=${c.prob === '✓' ? 'He is in the lineup' : 'Chance he plays'}>${c.prob}</span>`}</${PlayerBlock}>`;
      return html`<td><div class=${`mu-cell ${right ? 'right' : ''} ${c.dim ? 'off' : ''}`}><div class="mu-who">${block}
        ${c.tags.length > 0 && html`<div class="mu-line">${c.tags.map(([k, v]) => html`<span><b>${v}</b> ${k}</span>`)}</div>`}</div>${pts}</div></td>`;
    }
    // Portrait, name with his positions and P% under it, and points on one line; under
    // them all the tags: the game (or team, or No game) first, then his box line's stats.
    const sub = right
      ? html`${c.prob && html`<span class=${`pb pb-l ${c.probCls}`} title="Chance he plays">${c.prob}</span>`}<${InjuryTag} status=${c.status} /> <span class="el el-l">${c.elig}</span>`
      : html`<span class="el">${c.elig}</span> <${InjuryTag} status=${c.status} />${c.prob && html`<span class=${`pb ${c.probCls}`} title="Chance he plays">${c.prob}</span>`}`;
    const who = html`<span class="who"><${PlayerLink} id=${c.id} cls=${`nm ${c.dim ? 'dim' : ''}`}>${c.name}</${PlayerLink}>
      <span class="sub">${sub}</span></span>`;
    const face = html`<${Photo} src=${c.photo} name=${c.name} size=${36} />`;
    const tags = (c.info || c.tags.length > 0) && html`<div class="tags">
      ${c.info && html`<span class="tag gm">${c.info}</span>`}
      ${c.tags.map(([k, v]) => html`<span class="tag"><span class="k">${k}</span> ${v}</span>`)}</div>`;
    return html`<td><div class=${`h2h-cell ${right ? 'right' : ''}`}>
      <div class="h2h-top">${right ? html`${pts}${who}${face}` : html`${face}${who}${pts}`}</div>${tags}</div></td>`;
  };
  const foot = !date
    ? `Each player's points and stats this week, from the days he was in the lineup; days on the bench don't count. Players line up by position, best week first.`
    : entry.state === 'today' ? `Each player's projection until his game starts, then his points so far with the projection under them. Totals add the points so far; players on the bench don't count.`
      : entry.state === 'final' ? `${dayName(entry, h2h.days)}: the points each player scored, his projection under them, in the slots the platform kept. Players on the bench don't count.`
        : `${dayName(entry, h2h.days)}: projected points for each player with a game; no lineup is set yet. Totals are the projection of your roster as it stands, its best lineup that night, before any of the plan's moves.`;
  const note = date && entry.state === 'ahead' ? '' : " Totals are the platform's own points.";
  const label = (side) => html`<span>${wide && entry && entry.state === 'today' ? 'So far tonight' : 'Total'}${wide && entry && entry.state === 'today' && nights[side] && html`<small>${nights[side]}</small>`}</span>`;
  const table = html`<table class="h2h">
      <thead><tr>
        <th scope="col" class="you"><div class="hd"><span>You</span><span>${head}</span></div></th>
        <th scope="col" class="pos-col"><span class="sr">Position</span></th>
        <th scope="col" class="opp"><div class="hd"><span>${head}</span><span>Opp</span></div></th>
      </tr></thead>
      ${groups.map((g) => html`<tbody class="grp">${g.bench && html`<tr class="bench-h"><td colspan="3">
        <button type="button" aria-expanded=${benchOpen} onClick=${() => setBenchOpen(!benchOpen)}>
          <span>Bench</span><span aria-hidden="true">${benchOpen ? '▴' : '▾'}</span></button></td></tr>`}
        ${(!g.bench || benchOpen) && g.rows.map(([y, o]) => html`<tr>
        ${cell(y, false)}<td class="pos-col">${g.pos}</td>${cell(o, true)}</tr>`)}</tbody>`)}
      <tbody><tr class="total">
        <td><div class="hd">${label('me')}<span class="pts">${sum('me', 'you')}</span></div></td>
        <td class="pos-col"></td>
        <td><div class="hd"><span class="pts">${sum('opp', 'opp')}</span>${label('opp')}</div></td>
      </tr></tbody>
    </table>`;
  return html`${wide ? html`<section class="float mu-table" aria-label="Players">${table}</section>` : table}
    <p class="foot">${foot}${note}</p>`;
}
