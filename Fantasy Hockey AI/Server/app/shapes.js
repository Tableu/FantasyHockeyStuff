// The loading states (the design canvas's Loading states page, step 2): grey shapes where a screen's
// content will land the first time it is opened, in the screen's own styles and shared parts, so
// nothing moves when it comes. What is known already -- headings, switches, column names, the days --
// is drawn for real. `.late` (app.css) holds the shapes back 0.15 s, so a quick answer shows none.
// A screen whose layout changes changes its shape here too.
import { html } from './vendor/htm-preact-3.1.1.mjs';
import { store, Sh, ShPhoto, ShLogo, Busy, Switch, Toggle, SortHead, PageTabs, Strip, StatGrid, StatBox, WeekStrip } from './ui.js';

const times = (n, draw) => Array.from({ length: n }, (_, i) => draw(i));
const NAME_W = [84, 96, 74, 102, 88, 66];
const nameW = (i) => NAME_W[i % NAME_W.length];
const still = () => {};
const DAY_ARROW = html`<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"></path></svg>`;

// Nothing in a shape can be used yet: `inert`, and a word for a screen reader.
const Hold = ({ children, cls = '' }) => html`<${Busy} /><div class=${`hold ${cls}`} inert>${children}</div>`;

// The day picker before the week is known: the day it opens on.
export const DayShape = ({ day = 'today', active = true }) => html`<div class="day-pick" inert><div class=${`day-btn ${active ? 'on' : ''}`}>
  <button type="button">${day === 'today' ? 'Today' : html`<${Sh} w=${44} />`}</button><button type="button" class="arrow" tabindex="-1">${DAY_ARROW}</button></div></div>`;

// ---------- the lists ----------

const FP_HEADS = [['fp', 'FP', 'f'], ['fp_per_game', 'FP/g', 'f'], ['ros', 'ROS', 'f ros', true]];
const SKATER_HEADS = ['GP', 'G', 'A', 'PPP', 'SHP', 'HIT', 'BLK', 'SOG', 'PIM'];
const GOALIE_HEADS = ['GP', 'W', 'L', 'OTL', 'SO', 'SV', 'GA', 'SV%'];
const seasonHeads = (labels) => html`${FP_HEADS.map(([key, label, cls, proj]) => html`<${SortHead} id=${key} label=${label} cls=${cls} proj=${proj} sort=${null} onSort=${still} />`)}
  ${labels.map((label) => html`<${SortHead} id=${label} label=${label} sort=${null} onSort=${still} />`)}`;
const seasonRows = (n, columns) => times(n, (i) => html`<tr>
  <th scope="row" class="stick"><div class="pcell"><${ShPhoto} /><span class="pn"><${Sh} w=${nameW(i)} /></span></div></th>
  ${FP_HEADS.map(([, , cls], k) => html`<td class=${cls}><${Sh} w=${[45, 30, 24][k]} /></td>`)}${times(columns, () => html`<td><${Sh} w=${16} /></td>`)}</tr>`);

// The PC's player table (playertable.js): its headings, `n` rows of shapes.
const FloatShape = ({ label, labels, n }) => html`<section class="float"><table class="pt"><thead><tr><th scope="col" class="pt-name">${label}</th>
    ${FP_HEADS.map(([key, name, , proj]) => html`<${SortHead} id=${key} label=${name} cls=${`pt-f ${key === 'fp_per_game' ? 'strong' : ''}`} proj=${proj} sort=${null} onSort=${still} />`)}
    <th scope="col" class="pt-today">Today <span class="proj word">proj</span></th>${labels.map((name) => html`<${SortHead} id=${name} label=${name} cls=${name === 'TOI' ? 'pt-toi' : ''} sort=${null} onSort=${still} />`)}</tr></thead>
  <tbody class="late">${times(n, (i) => html`<tr><th scope="row" class="pt-name"><span class="np-who big"><${ShPhoto} size=${36} /><span class="np-id"><span class="np-name"><${Sh} w=${nameW(i) + 24} /></span><span class="np-sub"><${Sh} w=${44} /></span></span></span></th>
    ${FP_HEADS.map(() => html`<td><${Sh} w=${32} /></td>`)}<td class="pt-today"><${Sh} w="100%" h=${36} /></td>${labels.map(() => html`<td><${Sh} w=${18} /></td>`)}</tr>`)}</tbody></table></section>`;

export function RosterShape({ wide }) {
  if (wide) {
    return html`<${Hold}><div class="pt-page"><div><${Toggle} on=${store.get('fh.roster.perGame') === '1'} onFlip=${still}>Per game</${Toggle}></div>
      <${FloatShape} label="Skaters" labels=${[...SKATER_HEADS, 'TOI']} n=${17} /><${FloatShape} label="Goalies" labels=${GOALIE_HEADS} n=${3} /></div></${Hold}>`;
  }
  const group = (name, labels, n) => html`<tbody><tr class="sub"><th scope="colgroup" class="stick">${name}</th>${seasonHeads(labels)}
    ${times(SKATER_HEADS.length - labels.length, () => html`<th></th>`)}</tr></tbody><tbody class="late">${seasonRows(n, SKATER_HEADS.length)}</tbody>`;
  return html`<${Hold}>
    <div class="bar start"><${Toggle} on=${store.get('fh.roster.perGame') === '1'} onFlip=${still}>Per game</${Toggle}></div>
    <div class="table-scroll"><table class="roster season">${group('Skaters', SKATER_HEADS, 17)}${group('Goalies', GOALIE_HEADS, 3)}</table></div>
  </${Hold}>`;
}

export function PlayersShape({ wide }) {
  if (wide) {
    const goalie = store.get('fh.players.kind') === 'G';
    return html`<${Hold} cls="fill"><div class="split"><div class="split-main"><div class="pt-page"><div class="fa-row"><button type="button" class="fbtn">Filter</button>
      <${Switch} label="Kind" options=${[['S', 'Skaters'], ['G', 'Goalies']]} value=${goalie ? 'G' : 'S'} onPick=${still} /><${Toggle} on=${store.get('fh.players.perGame') === '1'} onFlip=${still}>Per game</${Toggle}></div>
      <${FloatShape} label=${goalie ? 'Goalies' : 'Skaters'} labels=${goalie ? GOALIE_HEADS : [...SKATER_HEADS, 'TOI']} n=${20} /></div></div></div></${Hold}>`;
  }
  const labels = [...SKATER_HEADS, ...GOALIE_HEADS.slice(1)];
  const table = html`<div class="fa-bar">
      <div class="fa-row"><button type="button" class="fbtn"><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"></path></svg>Filter</button>
        <div class="chips"><span class="none">All teams · all positions</span></div>
        <${Toggle} on=${store.get('fh.players.perGame') === '1'} onFlip=${still}>Per game</${Toggle}></div>
      <span class="fa-note"><${Sh} w=${170} /></span></div>
    <div class="table-scroll"><table class="roster fa"><tbody><tr class="sub"><th scope="col" class="stick">Player</th>${seasonHeads(labels)}</tr></tbody>
      <tbody class="late">${seasonRows(28, labels.length)}</tbody></table></div>`;
  return html`<${Hold} cls="col">${table}</${Hold}>`;
}

// Plain rows: a name and a number, for a list in a panel.
export const RowsShape = ({ n = 8 }) => html`<${Hold}><table class="list fixed late"><tbody>${times(n, (i) => html`<tr>
  <td><${Sh} w=${nameW(i) + 20} /></td><td class="n" style="width: 80px"><${Sh} w=${34} /></td></tr>`)}</tbody></table></${Hold}>`;

export const LogShape = () => html`<${Hold}><div class="late">${times(5, () => html`<div class="log-row">
  <span class="what"><${Sh} w=${60} /></span><span class="when"><${Sh} w=${110} /></span><span class="by"><${Sh} w=${150} /></span></div>`)}</div></${Hold}>`;

export const MoreShape = () => html`<${Hold}><div class="late more-shape">${times(3, (k) => html`<h2 class="sh-sec"><${Sh} w=${70} /></h2>
  <div class="choices">${times(k === 1 ? 2 : 4, (i) => html`<div class="choice"><span><span class="name"><${Sh} w=${nameW(i)} /></span><br /><span class="sub"><${Sh} w=${170} /></span></span></div>`)}</div>`)}</div></${Hold}>`;

// ---------- Plan ----------

export function PlanShape({ wide }) {
  const night = () => html`<td class="day"><div class="cellbtn"><span class="nm"><${Sh} w=${66} /></span><span class="pt"><${Sh} w=${28} /></span></div></td>`;
  const left = 7 - ((new Date().getDay() + 6) % 7);      // the week's days still to plan, a Monday week's
  const table = html`
    <section class="today-banner"><div class="tb-head late"><span class="tb-count zero"></span>
      <span class="tb-what"><span class="tb-title"><${Sh} w=${190} /></span><span class="tb-sum"><${Sh} w=${130} /></span></span></div></section>
    <div class="plan-top late"><${Sh} w=${128} h=${30} /><span class="note"><${Sh} w=${130} /></span></div>
    <div class="plan-chips late"><div class="chips-row">${times(4, () => html`<${Sh} w=${92} h=${40} />`)}</div></div>
    <p class="plan-proj proj">All points here are projected.</p>
    <div class="table-scroll"><table class="cal"><thead><tr><th scope="col" class="slot">Slot</th>
      ${times(left, () => html`<th scope="col" class="day"><span class="t"><${Sh} w=${62} /></span><span class="p"><${Sh} w=${84} /></span></th>`)}</tr></thead>
      <tbody><tr><th scope="row" class="slot picks-h">Picks</th>${times(left, () => html`<td class="day picks"></td>`)}</tr></tbody>
      <tbody class="late">${times(15, () => html`<tr><th scope="row" class="slot"><${Sh} w=${16} /></th>${times(left, night)}</tr>`)}</tbody></table></div>`;
  if (!wide) return html`<${Hold} cls="col plan-col">${table}</${Hold}>`;
  const cell = (i) => html`<td><div class="pc-box"><div class="pc"><span class="pc-who"><span class="pc-name"><${Sh} w=${nameW(i) - 20} /></span><span class="pc-sub"><${Sh} w=${44} /></span></span><span class="pc-pts"><${Sh} w=${26} /></span></div></div></td>`;
  const who = (i) => html`<span class="np-who big"><${ShPhoto} size=${36} /><span class="np-id"><span class="np-name"><${Sh} w=${nameW(i)} /></span><span class="np-sub"><${Sh} w=${96} /></span></span></span>`;
  return html`<${Hold} cls="plan-page"><div class="plan-main">
      <div class="plan-top late"><${Sh} w=${128} h=${32} /><span class="note"><${Sh} w=${220} /></span></div>
      <div class="plan-chips late"><div class="chips-row">${times(6, () => html`<${Sh} w=${92} h=${44} />`)}</div></div>
      <div class="float"><table class="pcal"><thead><tr><th scope="col" class="slot">Slot</th>${times(left, () => html`<th scope="col"><span class="t"><${Sh} w=${70} /><${Sh} w=${36} /></span><span class="o"><${Sh} w=${38} /></span></th>`)}</tr></thead>
        <tbody class="late">${times(14, (r) => html`<tr><th scope="row" class="slot"><${Sh} w=${16} /></th>${times(left, (d) => cell(r + d))}</tr>`)}</tbody></table></div></div>
    <div class="plan-side"><div class="float"><h2 class="pm-head">Moves to make today</h2><div class="pm-move late">${times(2, (i) => html`<div class="pm-line"><${Sh} w=${44} h=${18} />${who(i)}</div>`)}</div></div>
      <div class="float"><h2 class="pm-head">Upgrades</h2><div class="late">${times(6, (i) => html`<div class="pm-up">${who(i)}<${Sh} w=${34} /></div>`)}</div></div></div></${Hold}>`;
}

// ---------- Matchup ----------

const pair = (i) => {
  const side = (right) => {
    const who = html`<span class="who"><span class="nm"><${Sh} w=${nameW(i + (right ? 2 : 0)) - 10} /></span><span class="sub"><${Sh} w=${46} /></span></span>`;
    const pts = html`<span class="pts"><${Sh} w=${34} /></span>`, face = html`<${ShPhoto} size=${36} />`;
    return html`<td><div class=${`h2h-cell ${right ? 'right' : ''}`}><div class="h2h-top">${right ? html`${pts}${who}${face}` : html`${face}${who}${pts}`}</div>
      <div class="tags"><span class="tag gm"><${Sh} w=${62} /></span></div></div></td>`;
  };
  return html`<tr>${side(false)}<td class="pos-col"></td>${side(true)}</tr>`;
};
// A PC's: the players in a box, two lines each.
const widePair = (i) => {
  const side = (right) => html`<td><div class=${`mu-cell ${right ? 'right' : ''}`}><div class="mu-who"><span class=${`np-who big ${right ? 'right' : ''}`}><${ShPhoto} size=${36} />
    <span class="np-id"><span class="np-name"><${Sh} w=${nameW(i + (right ? 2 : 0))} /></span><span class="np-sub"><${Sh} w=${110} /></span></span></span></div><span class="pts"><${Sh} w=${38} /></span></div></td>`;
  return html`<tr>${side(false)}<td class="pos-col"></td>${side(true)}</tr>`;
};
export const HeadToHeadShape = ({ wide }) => html`<${Hold} cls=${wide ? 'float mu-table' : ''}><table class="h2h"><thead><tr>
    <th scope="col" class="you"><div class="hd"><span>You</span></div></th><th scope="col" class="pos-col"></th><th scope="col" class="opp"><div class="hd"><span></span><span>Opp</span></div></th></tr></thead>
  <tbody class="grp late">${times(wide ? 12 : 10, wide ? widePair : pair)}</tbody></table></${Hold}>`;

export function MatchupShape({ view, wide }) {
  const side = (right) => html`<div class=${`ws-side ${right ? 'right' : ''}`}><span class="nm"><${Sh} w=${120} /></span><span class="pts mono"><${Sh} w=${108} h=${24} /></span><span class="proj mono"><${Sh} w=${74} /></span></div>`;
  const small = (n, w) => times(n, () => html`<td class="n"><${Sh} w=${w} /></td>`);
  const score = html`<section class="week-score"><div class="late"><div class="ws-top"><span><${Sh} w=${170} /></span><span><${Sh} w=${56} /></span></div>
      <div class="ws-grid">${side(false)}<span class="vs">vs</span>${side(true)}</div>
      <div class="ws-win"><${Sh} w="100%" h=${8} /><div class="ws-foot"><span><${Sh} w=${64} /></span><span><${Sh} w=${150} /></span></div></div></div></section>`;
  const span = html`<div class="mu-span"><${Toggle} on=${false} onFlip=${still}>Week</${Toggle}><${DayShape} /></div>`;
  const days = html`<table class="list fixed byday"><thead><tr><th scope="col">Day</th><th scope="col" class="n you">You</th><th scope="col" class="n opp">Opp</th>
        <th scope="col" class="n" style="width: 58px">+/−</th><th scope="col" class="n" style=${`width: ${wide ? 88 : 74}px`}>Running</th></tr></thead>
        <tbody class="late">${times(7, () => html`<tr><td><${Sh} w=${62} /></td>${small(4, 38)}</tr>`)}</tbody></table>`;
  const league = html`<h2 class="sh-sec">League this week</h2><table class="list fixed"><thead><tr><th scope="col" style=${`width: ${wide ? 48 : 40}px`}>#</th><th scope="col">Team</th><th scope="col" class="n" style=${`width: ${wide ? 88 : 64}px`}>Pts</th></tr></thead>
        <tbody class="late">${times(12, (i) => html`<tr><td class="n"></td><td><${Sh} w=${nameW(i) + 24} /></td>${small(1, 40)}</tr>`)}</tbody></table>`;
  if (wide) {
    return html`<${Hold} cls="mu-page"><div class="mu-main">${span}<${HeadToHeadShape} wide /></div>
      <div class="mu-side"><div class="float mu-score">${score}</div><div class="float mu-days">${days}</div><div class="float mu-league">${league}</div></div></${Hold}>`;
  }
  return html`<${Hold}>${score}
    <div class="mu-bar"><${Switch} label="View" options=${[['overview', 'Overview'], ['players', 'Players']]} value=${view} onPick=${still} />
      ${view === 'players' && span}</div>
    ${view === 'players' ? html`<${HeadToHeadShape} />` : html`<div class="mu-over">
      <h2 class="sh-sec">Tonight</h2><div class="tonight late">${times(2, () => html`<div><span class="k"><${Sh} w=${80} /></span><span class="v mono"><${Sh} w=${110} h=${17} /></span><span class="c"><${Sh} w=${140} /></span></div>`)}</div>
      <h2 class="sh-sec">Week by day</h2>${days}${league}</div>`}
  </${Hold}>`;
}

// ---------- Games ----------

// `n`: how many games the day has, where the week's calendar has said.
export const GameCardsShape = ({ n }) => html`<${Hold}><div class="game-grid late">${times(n || 6, () => html`<div class="game-card">
  <div class="game-top"><${Sh} w=${54} /></div>${times(2, () => html`<div class="game-team"><${ShLogo} /><span class="tn"><span class="ab"><${Sh} w=${34} /></span></span><span class="score"></span></div>`)}</div>`)}</div></${Hold}>`;

export const FeedShape = ({ rail }) => html`<section class=${`feed ${rail ? 'rail' : ''}`} inert aria-hidden="true"><div class="feed-bar">
    <div class="feed-toggle" style=${rail ? '' : 'padding-top: 16px'}>${!rail && html`<span class="grip"></span>`}<span class="feed-title">Goals</span></div></div>
  <div class="feed-body late"><table class="list fixed"><tbody>${times(rail ? 5 : 1, (i) => html`<tr><td class="who"><div class="who-row"><${ShPhoto} size=${36} />
    <div class="who-text"><span class="scorer"><${Sh} w=${nameW(i)} /></span><span class="meta assists"><${Sh} w=${130} /></span><span class="meta when"><${Sh} w=${74} /></span></div></div></td>
    <td class="n" style="width: 90px"><${Sh} w=${48} /></td></tr>`)}</tbody></table></div></section>`;

export function ScoreboardShape() {
  const side = (right) => html`<div class=${`side ${right ? 'right' : ''}`}>${!right && html`<${ShLogo} big />`}
    <span class="nm"><span class="ab"><${Sh} w=${36} /></span><span class="meta">${right ? 'Home' : 'Away'}</span></span>${right && html`<${ShLogo} big />`}</div>`;
  return html`<section class="scoreboard late" aria-hidden="true">${side(false)}<div class="mid"><span class="num mono"><${Sh} w=${84} h=${24} /></span>
    <span class="st"><${Sh} w=${40} /></span><span class="st-sub"></span></div>${side(true)}</section>`;
}

const UNITS = [['Forwards · 5v5', 4], ['Defence · 5v5', 3], ['Special teams', 4]];
export const LinesShape = () => html`<${Hold}><div class="bar stick-bar late"><${Sh} w=${94} h=${34} /><${Sh} w=${130} h=${34} /></div>
  <table class="list fixed lines"><thead><tr><th scope="col" style="width: 44px">Unit</th><th scope="col">Players</th><th scope="col" class="n" style="width: 66px">Shared</th></tr></thead>
    ${UNITS.map(([title, n]) => html`<tbody><tr class="per"><td colspan="3">${title}</td></tr></tbody><tbody class="late">${times(n, (i) => html`<tr>
      <td class="unit"><${Sh} w=${16} /></td><td class="wrap"><${Sh} w=${nameW(i) + 90} /></td><td class="n"><${Sh} w=${30} /></td></tr>`)}</tbody>`)}</table></${Hold}>`;

// One game's view, under the scoreboard and the tabs. `game`: what its card said, or null: nothing to
// hold a place for before it starts, and as many goals as its score.
export function GameShape({ view, fantasy, game }) {
  if (game && (game.state === 'FUT' || game.state === 'PRE')) return html`<${Busy} />`;
  const total = game && game.scores ? game.away.score + game.home.score - (game.period_type === 'SO' ? 1 : 0) : 5;
  if (view === 'lines') return html`<${LinesShape} />`;
  if (view === 'box') {
    const heads = [...(fantasy ? ['FP'] : []), 'G', 'A', 'SOG', 'HIT', 'BLK', 'PIM', 'FOW', 'FO%', 'TOI', 'PP TOI', 'SH TOI'];
    return html`<${Hold}><div class="bar stick-bar late"><${Sh} w=${94} h=${34} /></div><div class="table-scroll"><table class="list skaters">
      <thead><tr><th scope="col">Skater</th>${heads.map((h) => html`<${SortHead} id=${h} label=${h} cls="n" sort=${null} onSort=${still} />`)}</tr></thead>
      <tbody class="late">${times(18, (i) => html`<tr><th scope="row"><${Sh} w=${nameW(i)} /></th>${heads.map(() => html`<td class="n"><${Sh} w=${18} /></td>`)}</tr>`)}</tbody></table></div></${Hold}>`;
  }
  if (view === 'plays') {
    return html`<${Hold}><div class="bar plays-bar late"><${Sh} w=${120} h=${34} /><${Sh} w=${52} h=${32} /></div><table class="list plays"><thead><tr><th scope="col" class="n" style="text-align: left">Time</th><th scope="col">Tm</th><th scope="col">Event</th><th scope="col">Detail</th></tr></thead>
      <tbody><tr class="per"><td colspan="4"></td></tr></tbody><tbody class="late">${times(20, (i) => html`<tr>
      <td class="n" style="width: 52px"><${Sh} w=${32} /></td><td style="width: 38px"><${Sh} w=${24} /></td><td style="width: 50px"><${Sh} w=${28} /></td><td class="wrap"><${Sh} w=${nameW(i) + 70} /></td></tr>`)}</tbody></table></${Hold}>`;
  }
  return html`<${Hold}><div class="sum-cols"><div><h2 class="sum-h">Goals</h2>${['1st period', '2nd period', '3rd period'].map((title, k) => html`<h3 class="per">${title}</h3>
    <div class="late">${times(Math.floor((total + 2 - k) / 3), (i) => html`<div class="goal-card"><${ShPhoto} size=${34} /><span class="who"><span class="nm"><${Sh} w=${nameW(i)} /></span>
      <span class="meta"><${Sh} w=${130} /></span><span class="meta"><${Sh} w=${84} /></span></span><span class="sc"><${Sh} w=${48} /></span><span></span></div>`)}</div>`)}
    </div><div class="sum-side"><h2 class="sum-h">Game stats</h2><div class="stats late">${['Shots on goal', 'Faceoff %', 'Power play %', 'Penalty minutes'].map((label) => html`<div class="stat">
      <div class="stat-top"><span class="v"><${Sh} w=${24} /></span><span class="l">${label}</span><span class="v r"><${Sh} w=${24} /></span></div><${Sh} w="100%" h=${8} /></div>`)}</div></div></div></${Hold}>`;
}

// ---------- a player's or team's page ----------

// This week and the next, Monday to Sunday, every day held.
function weeksHeld() {
  const day = new Date();
  day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
  const iso = (n) => { const d = new Date(day); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  return [0, 7].map((from) => ({ from: iso(from), to: iso(from + 6), games: times(7, (i) => ({ date: iso(from + i) })) }));
}

// The overview: `strip` [label, what it says under], `stats` the season's labels, `boxes` [heading, labels].
export const OverviewShape = ({ strip, stats, boxes }) => html`<${Hold} cls="pl-overview">
  ${strip && html`<${Strip} cells=${strip.map(([label, under]) => [label, html`<span class="late"><${Sh} w=${46} /></span>`, '', under])} />`}
  <h3 class="sh-sec"><${Sh} w=${92} /></h3>
  <div class="late"><${StatGrid} cells=${stats.map((label) => [label, html`<${Sh} w=${26} />`, html`<${Sh} w=${34} />`])} /></div>
  ${boxes && html`<h3 class="sh-sec">${boxes[0]}</h3><div class="tm-boxes late" style="grid-template-columns: repeat(3, minmax(0, 1fr))">${boxes[1].map((label) => html`<${StatBox} label=${label} value=${html`<${Sh} w=${34} />`} rank=${html`<${Sh} w=${70} />`} />`)}</div>`}
  <${WeekStrip} weeks=${weeksHeld()} night=${() => ({ opp: html`<span class="late"><${Sh} w=${24} /></span>`, value: html`<span class="late"><${Sh} w=${20} /></span>`, sub: '', cls: '' })} />
</${Hold}>`;

// The advanced stats: `groups` [title, note, boxes across on a PC, on a phone, labels].
export const AdvancedShape = ({ wide, groups }) => html`<${Hold} cls="pl-advanced"><section class="pl-card">
  <div class="pl-spans late"><div><h2><${Sh} w=${120} /></h2><p><${Sh} w=${170} /></p></div><${Sh} w=${124} h=${34} /></div>
  ${groups.map(([title, note, across, onPhone, labels]) => html`<h3 class="sh-sec">${title}<span>${note}</span></h3>
    <div class="pl-boxes late" style=${`grid-template-columns: repeat(${wide ? across : onPhone}, minmax(0, 1fr))`}>${labels.map((label) => html`<${StatBox} label=${label} value=${html`<${Sh} w=${40} />`} rank=${html`<${Sh} w=${76} />`} />`)}</div>`)}
</section></${Hold}>`;

const HeadLine = ({ w }) => html`<span class="late"><${Sh} w=${w} /></span>`;
// What the page's header says before it knows him: PageHead's props.
export const headShape = (size) => ({ title: html`<${HeadLine} w=${170} />`, badge: html`<${ShPhoto} size=${size} />`, line: html`<${HeadLine} w=${130} />`, small: html`<${HeadLine} w=${180} />` });
export const headLines = { line: html`<${HeadLine} w=${150} />`, small: html`<${HeadLine} w=${130} />` };

// The page under its header, on tab `shown`: on a PC the overview stays at the left.
export function PageShape({ wide, shown, tabs, overview, groups }) {
  const left = html`<${OverviewShape} ...${overview} />`;
  const section = shown === 'overview' ? left : shown === 'advanced' ? html`<${AdvancedShape} wide=${wide} groups=${groups} />` : html`<${RowsShape} n=${16} />`;
  if (!wide) return section;
  return html`<div class="pl-cols"><div class="pl-left">${left}</div>
    <div class="pl-right"><div inert><${PageTabs} label="Sections" tabs=${tabs} value=${shown} onPick=${still} /></div><div class="pl-body">${section}</div></div></div>`;
}

// ---------- Teams ----------

// `views`: the tab's own [id, label]s; `beside`: the standings have a column of their own.
export function TeamsShape({ view, views, league, beside, wide }) {
  const rows = (n, w, cells) => times(n, (i) => html`<tr><th scope="row"><span class="tt-team"><${ShLogo} /><${Sh} w=${w || nameW(i)} /></span></th>${cells}</tr>`);
  const numbers = (widths) => widths.map((w) => html`<td class="n"><${Sh} w=${w} /></td>`);
  const bar = (...widths) => html`<div class="bar stick-bar">${widths.map((w) => html`<${Sh} w=${w} h=${34} />`)}</div>`;
  const key = html`<p class="tt-key"><${Sh} w=${200} /></p>`;
  const standings = html`${bar(212)}${times(beside ? 4 : 2, (k) => html`<table class="tt tt-standings"><thead><tr><th scope="col" class="tm">${['Atlantic', 'Metropolitan', 'Central', 'Pacific'][k]}</th><th scope="col" class="n">GP</th><th scope="col" class="n rec">Record</th>
    <th scope="col" class="n">Pts</th><th scope="col" class="n ten">L10</th><th scope="col" class="n strk">Strk</th></tr></thead><tbody class="late">${rows(8, 0, numbers([16, 52, 18, 38, 18]))}</tbody></table>`)}`;
  const shown = html`<div class="tt-top"><${PageTabs} label="Teams views" tabs=${views} value=${view} onPick=${still} /></div>
    ${view === 'week' ? html`${league ? bar(160, 104) : bar(160)}${key}<table class="tt tt-week"><thead><tr><th scope="col" class="tm">Team</th>
        ${times(7, () => html`<th scope="col" class="day"><${Sh} w=${18} /><br /><${Sh} w=${12} /></th>`)}<th scope="col" class="n"></th><th scope="col" class="n lt">Light</th></tr></thead>
        <tbody class="late">${rows(24, 30, html`${times(7, (d) => html`<td>${d % 2 === 0 && html`<${Sh} w="100%" h=${27} />`}</td>`)}${numbers([10, 10])}`)}</tbody></table>`
      : view === 'stats' ? html`${bar(208, 116)}${key}<table class="tt tt-stats"><thead><tr><th scope="col" class="tm">Team</th>${times(5, () => html`<th scope="col" class="n"><${Sh} w=${24} /></th>`)}</tr></thead>
        <tbody class="late">${rows(24, 0, numbers([28, 28, 28, 28, 28]))}</tbody></table>`
        : view === 'opponents' ? html`${bar(224)}${key}<ol class="tt-face late">${times(16, (i) => html`<li><span class="tt-place"><${Sh} w=${10} /></span><${ShLogo} /><span class="tt-allow"><span class="tt-line"><${Sh} w=${nameW(i)} /><${Sh} w=${28} /></span>
          <span class="tt-track"></span></span><span class="tt-next"><span><${Sh} w=${84} /></span><${Sh} w=${92} /></span></li>`)}</ol>` : standings}`;
  return html`<${Hold}>${beside ? html`<div class="tt-cols tt-pc"><section class="tt-left">${standings}</section><section class="tt-right">${shown}</section></div>` : wide ? html`<div class="tt-pc">${shown}</div>` : shown}</${Hold}>`;
}

// ---------- Players ----------

export const SEARCH_ICON = html`<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5 21 21"></path></svg>`;
// Everything but the names and numbers is nhlplayers.js's own: `look` is what the tab was left on.
export function NhlPlayersShape({ look, views, positions, spans, groups, group, columns, cards, trends, heads, count, wide, roomy, note, bands, times: isTime = [], box }) {
  const who = (i, size) => html`<span class=${`np-who ${size >= 36 ? 'big' : ''}`}><${ShPhoto} size=${size} /><span class="np-id"><span class="np-name"><${Sh} w=${nameW(i)} /></span><span class="np-sub"><${Sh} w=${44} /></span></span></span>`;
  const px = wide ? 36 : 30;
  const groupSwitch = html`<${Switch} label="Stats" options=${groups} value=${group} onPick=${still} />`;
  const side = (title, tone) => html`<section class=${wide ? 'float' : ''}><h2 class=${`np-side ${tone}`}>${title}<span>${heads[0]}</span></h2><div class="late">${times(wide ? 14 : 8, (i) => html`<div class="np-row">${who(i, px)}<span class="np-from"><${Sh} w=${84} /></span><span class="np-v"><${Sh} w=${34} /></span></div>`)}</div></section>`;
  const luck = look.trend === 2;
  return html`<${Hold}><div class="np">
    <div class="np-top"><div class="np-search"><label>${SEARCH_ICON}<input type="search" placeholder="Find a player" /></label><button type="button" class="fbtn">Filter</button></div>
      <${PageTabs} label="Players views" tabs=${views} value=${look.view} onPick=${still} /></div>
    <div class="bar np-bar"><${Switch} label="Position" options=${positions} value=${look.pos} onPick=${still} />
      ${look.view === 'trends' ? html`<${Switch} label="Trend" options=${trends} value=${look.trend} onPick=${still} />` : html`<${Switch} label="Games counted" options=${spans} value=${look.span} onPick=${still} />`}
      ${roomy && groups.length > 1 && look.view === 'stats' && groupSwitch}</div>
    ${!roomy && look.view === 'stats' && html`<div class="np-groups">${groupSwitch}</div>`}
    ${look.view === 'leaders' ? html`<div class="np-cards">${cards.map((label) => html`<section class="np-card"><h2><button type="button">${label}<span>›</span></button></h2>
        <div class="late">${times(count, (i) => html`<div class="np-row">${who(i, wide ? 36 : 26)}<span class="np-v"><${Sh} w=${20} /></span></div>`)}</div></section>`)}</div>`
      : look.view === 'stats' ? html`${note}<section class=${wide ? 'float np-float' : ''} style=${wide ? box : ''}><table class=${`tt np-table ${columns.length === 6 && !wide ? 'np-six' : ''} ${bands ? 'np-full' : ''}`}>${bands && html`<colgroup><col class="np-who-col" />${columns.map((_, i) => html`<col class=${isTime[i] ? 'np-time-col' : ''} />`)}</colgroup>`}
        <thead>${bands && html`<tr class="np-bands"><th></th>${bands.map(([label, n]) => html`<th scope="colgroup" colspan=${n} class="np-start">${label}</th>`)}</tr>`}<tr><th scope="col" class="tm">Player</th>${columns.map((label) => html`<${SortHead} id=${label} label=${label} cls="n" sort=${null} onSort=${still} />`)}</tr></thead>
        <tbody class="late">${times(20, (i) => html`<tr><th scope="row">${who(i, px)}</th>${columns.map(() => html`<td class="n"><${Sh} w=${22} /></td>`)}</tr>`)}</tbody></table></section>`
        : html`${note}<div class="np-trends">${side(heads[1], luck ? 'hot' : 'hi')}${side(heads[2], luck ? 'cold' : 'lo')}</div>`}
  </div></${Hold}>`;
}

// ---------- the app ----------

// The screen a tab opens, before the app knows its league.
export function TabShape({ tab, wide }) {
  if (tab === 'games') return html`<${GameCardsShape} />`;
  if (tab === 'settings') return html`<${MoreShape} />`;
  if (tab === 'agents') return html`<${PlayersShape} wide=${wide} />`;
  if (tab === 'plan') return html`<${PlanShape} wide=${wide} />`;
  if (tab === 'matchup') return html`<${MatchupShape} view=${store.get('fh.matchup.view') || 'players'} wide=${wide} />`;
  return html`<${RosterShape} wide=${wide} />`;
}
