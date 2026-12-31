// The PC's table of players (plan pc-layout.md; the design canvas's PC layout page): Roster's skaters
// and goalies and the Free agents, one box each -- photo, name, position and team; FP, FP/g and ROS;
// today's game with his projection, then what he has scored; the season's stats. The box grows with
// the window up to a cap (app.css .pt-page), so a wide one never pulls the numbers apart.
import { html } from './vendor/htm-preact-3.1.1.mjs';
import { stateLabel } from './games.js';
import { PlayerBlock, Points, SortHead } from './ui.js';

const f2 = (x) => (x === null || x === undefined ? '' : Number(x).toFixed(2));
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

// A Season column's value, the league's scoring stats a game when `perGame`; the rest stay as they are.
const NOT_A_COUNT = new Set(['fp', 'fp_per_game', 'ros', 'gp', 'sv_pct', 'toi_pg']);
export function seasonValue(row, key, perGame) {
  if (key === 'ros') return row.ros;
  const s = row.season || {};
  const v = s[key];
  return perGame && s.gp && v !== undefined && v !== null && !NOT_A_COUNT.has(key) ? v / s.gp : v;
}

// It as written; blank where there is none.
export function seasonText(row, key, perGame) {
  const v = seasonValue(row, key, perGame);
  if (v === undefined || v === null || (key === 'fp' && !row.season.gp)) return '';
  if (key === 'ros') return String(Math.round(v));
  if (key === 'sv_pct') return v ? v.toFixed(3).replace(/^0/, '') : '';
  if (key === 'toi_pg') return mmss(v);
  return key === 'fp' || key === 'fp_per_game' || (perGame && key !== 'gp') ? f2(v) : String(v);
}

const LEAD = [['fp', 'FP', 'Fantasy points this season'], ['fp_per_game', 'FP/g', 'Fantasy points per game this season'],
  ['ros', 'ROS', 'Projected fantasy points for the rest of the season']];

// The stat columns of a kind, [key, label, what it stands for]: the league's scoring stats, then a
// skater's ice time or a goalie's save percentage. `columns` as the server sends them (GP may lead).
export const statColumns = (columns, goalie) => [['gp', 'GP', 'Games played'], ...columns.filter(([key]) => key !== 'gp'),
  goalie ? ['sv_pct', 'SV%', 'Save percentage'] : ['toi_pg', 'TOI', 'Ice time per game']];

// ---------- today ----------

const STARTED = (game) => !['FUT', 'PRE'].includes(game.state);

// His game today: before it, when and what he is projected (a goalie's with his chance to start);
// once it is on, the score and, for a player you hold, his points over the projection. `tonight`: him
// in GET /tonight, null for a player it does not have. `known`: the NHL's games could be read.
export function Today({ row, tonight, known }) {
  const day = row.today || {}, game = (tonight && tonight.game) || day.game;
  if (!game && known) return html`<span class="pt-idle">No game</span>`;
  const on = game && STARTED(game), line = on && tonight && tonight.line;
  const ahead = day.projected === null || day.projected === undefined || day.out ? '' : Number(day.projected).toFixed(1);
  const under = !game ? '' : on ? `${game.score ?? 0}–${game.vs_score ?? 0} · ${stateLabel(game)}`
    : `${stateLabel(game)}${day.start === null || day.start === undefined || day.out ? '' : ` · ${Math.round(100 * day.start)}% start`}`;
  return html`<span class=${`pt-game ${on ? 'on' : ''}`}><span class="pt-vs"><b>${game ? `${game.home ? '' : '@'}${game.vs}` : 'Today'}</b><span>${under}</span></span>
    ${line ? html`<${Points} real=${f2(line.fantasy)} proj=${ahead} tone="you" />`
      : day.out ? html`<span class="pt-out" title="Not expected back by today">Out</span>` : html`<${Points} real="" proj=${ahead} />`}</span>`;
}

// ---------- the table ----------

// `rows` in the order they are shown; `stats`: statColumns; `sort`, `onSort`: SortHead's; `tonight`:
// GET /tonight's answer, null without one; `today` {date, games}: the server's day; `extra(row)`: a word
// after his position and team; `empty`: what a table with no rows says.
export function PlayerTable({ label, rows, stats, sort, onSort, perGame, tonight, today, nameOf, extra = () => null, empty }) {
  const live = tonight && today && tonight.date === today.date ? tonight.players : {};
  return html`<section class="float" aria-label=${label}><table class="pt">
    <thead><tr><th scope="col" class="pt-name">${label}</th>
      ${LEAD.map(([key, name, title]) => html`<${SortHead} id=${key} label=${name} title=${title} cls=${`pt-f ${key === 'fp_per_game' ? 'strong' : ''}`} proj=${key === 'ros'} sort=${sort} onSort=${onSort} />`)}
      <th scope="col" class="pt-today">Today <span class="proj word">proj</span></th>
      ${stats.map(([key, name, title]) => html`<${SortHead} id=${key} label=${name} title=${title} cls=${key === 'toi_pg' ? 'pt-toi' : ''} sort=${sort} onSort=${onSort} />`)}</tr></thead>
    <tbody>${rows.map((row) => html`<tr key=${row.player_id}>
      <th scope="row" class="pt-name"><${PlayerBlock} id=${row.player_id} name=${nameOf(row)} title=${row.player} photo=${row.photo} size=${44}
        positions=${row.positions} team=${row.team} status=${row.flag}>${extra(row)}</${PlayerBlock}></th>
      ${LEAD.map(([key]) => html`<td class=${key === 'ros' ? 'proj' : key === 'fp_per_game' ? 'strong' : 'main'}>${seasonText(row, key, perGame)}</td>`)}
      <td class="pt-today"><${Today} row=${row} tonight=${live[row.player_id]} known=${!today || today.games} /></td>
      ${stats.map(([key]) => { const text = seasonText(row, key, perGame); return html`<td class=${text === '0' || text === '0.00' ? 'zero' : ''}>${text}</td>`; })}</tr>`)}
      ${!rows.length && html`<tr><td colspan=${stats.length + 5} class="pt-empty">${empty}</td></tr>`}</tbody>
  </table></section>`;
}
