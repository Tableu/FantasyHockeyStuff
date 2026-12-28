// What the answers already in memory (api.js) say about a player or game whose page is being opened,
// so its header is real at once (the design canvas's Loading states page, step 3). Only what the
// page itself will say: nothing is guessed, and what no answer has is left out.
import { answersTo } from './api.js';

const TEAM = /\s*\(([A-Z]{2,3})\)\s*$/;
const rowsOf = (t) => t.rows.map((r) => Object.fromEntries(t.columns.map((c, i) => [c, r[i]])));

// Each kind of answer's word on a player, by the id his link carries: the database's in a league's
// lists and a team's page, the NHL's in the games'.
const PLAYERS = [
  [/^\/roster\b/, (d, id) => d.groups.flatMap((g) => g.rows).find((r) => r.player_id === id)],
  [/^\/players\b/, (d, id) => d.rows.find((r) => r.player_id === id)],
  [/^\/matchup\/players\b/, (d, id) => d.players.find((r) => r.player_id === id)],
  [/^\/week\/picker\b/, (d, id) => d.adds.find((r) => r.player_id === id)],
  [/^\/week\?/, (d, id) => d.nights.flatMap((n) => [...n.cells, ...n.bench]).find((c) => c.player_id === id)],
  [/^\/team\//, (d, id) => {
    const goalie = rowsOf(d.goalies).find((r) => r.id === id), row = goalie || rowsOf(d.skaters).find((r) => r.id === id);
    return row && { ...row, team: d.team, goalie: !!goalie };
  }],
  [/^\/nhl-players\b/, (d, id) => {
    const goalie = d.goalies.players.find((p) => p.id === id), p = goalie || d.skaters.players.find((x) => x.id === id);
    return p && { name: p.name, team: p.team, position: p.position, status: p.status, goalie: !!goalie, photo: p.nhl_id && p.team ? `${d.photos}${p.team}/${p.nhl_id}.png` : null };
  }],
  [/^\/(goals\b|games\/\d+(\?|$))/, (d, id) => {
    for (const g of d.goals || []) for (const p of [g.scorer, ...g.assists]) if (p.id === id) return { ...p, team: g.team };
    return null;
  }],
  [/^\/games\/\d+(\?|$)/, (d, id) => [d.away, d.home].flatMap((side) => side.players).find((p) => p.id === id)],
];

// {name, team, photo, positions (the league's), position (the NHL's), status, goalie}, each undefined where no answer has it; null for a
// player none names.
export function knownPlayer(id) {
  const him = {};
  const add = (key, value) => { if (him[key] === undefined && value !== null && value !== undefined && value !== '') him[key] = value; };
  for (const [address, find] of PLAYERS) {
    for (const { data } of answersTo(address)) {
      const row = find(data, id);
      if (!row) continue;
      const [, team] = (row.player || '').match(TEAM) || [];
      const full = row.player ? row.player.replace(TEAM, '') : row.name;
      if (full && (!him.name || (/^\S\. /.test(him.name) && !/^\S\. /.test(full)))) him.name = full;     // the full name over "S. Aho"
      add('team', row.team || team);
      add('photo', row.photo);
      add('positions', row.positions);
      add('position', row.position);
      add('status', 'flag' in row ? row.flag : row.status);
      add('goalie', row.goalie ?? ((row.positions || row.position) ? (row.positions || row.position) === 'G' : undefined));
      break;                                  // the newest of a kind is enough
    }
  }
  return him.name ? him : null;
}

// A played game as a team's page lists it, in the scoreboard's shape: no period, so none is shown.
export function knownResult(id) {
  for (const { data } of answersTo(/^\/team\//)) {
    for (const season of Object.values(data.log)) {
      const g = rowsOf(season).find((r) => r.game_id === id);
      if (g) {
        const us = { abbrev: data.team, score: g.us }, them = { abbrev: g.opp, score: g.them };
        return { id, date: g.date, state: 'OFF', away: g.home ? them : us, home: g.home ? us : them, goals_only: true };
      }
    }
  }
  return null;
}
