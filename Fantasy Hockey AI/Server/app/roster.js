// The Roster screen (plan P1; redesign plan app-redesign.md, step 1): your lineup, bench and IR
// from GET /roster as the Season table -- each player's season in the league's scoring (tap a
// header to sort; Per game shows the stats as rates), on a PC with his game today. The day's view (each day's lineup, its
// games and live points) is the Matchup's Players view since 2026-11-08 (the user).
import { html, useState } from './vendor/htm-preact-3.1.1.mjs';
import { api } from './api.js';
import { NoPlan, useAnswer, useTonight } from './layout.js';
import { store, Photo, PlayerName, SortHead, Toggle, fullName, Problem } from './ui.js';
import { RosterShape } from './shapes.js';
import { PlayerTable, seasonValue, statColumns } from './playertable.js';

const f2 = (x) => (x === null || x === undefined ? '' : Number(x).toFixed(2));

function seasonCells(row, columns, perGame) {
  const s = row.season || {};
  const cells = [
    { text: s.gp ? f2(s.fp) : '', cls: 'f' },
    { text: s.fp_per_game === null ? '' : f2(s.fp_per_game), cls: 'f', weight: 600 },
    { text: row.ros === null || row.ros === undefined ? '' : Math.round(row.ros), cls: 'f ros proj' },
  ];
  for (const [key] of columns) {
    const v = seasonValue(row, key, perGame);
    cells.push({ text: v === undefined || v === null ? '' : perGame && key !== 'gp' ? f2(v) : String(v) });
  }
  if (row.goalie) cells.push({ text: s.sv_pct ? s.sv_pct.toFixed(3).replace(/^0/, '') : '' });
  return cells;
}

// What a header's abbreviation stands for, shown on hover.
const TITLES = {
  FP: 'Fantasy points this season', 'FP/g': 'Fantasy points per game this season',
  ROS: 'Projected fantasy points for the rest of the season',
};

function heads(goalie, columns) {
  const F = (label, strong) => ({ label, cls: 'f', strong });
  return [{ ...F('FP'), key: 'fp' }, { ...F('FP/g', true), key: 'fp_per_game' }, { ...F('ROS'), key: 'ros', cls: 'f ros', proj: true },
    ...columns.map(([key, label]) => ({ label, key })), ...(goalie ? [{ label: 'SV%', key: 'sv_pct' }] : [])]
    .map((c) => ({ ...c, title: TITLES[c.label] }));
}

// Rows by a Season column as shown, missing values last either way; ties keep the roster's order.
function sorted(rows, sort, perGame) {
  if (!sort) return rows;
  const dir = sort.desc ? -1 : 1;
  return rows.map((row, i) => [row, i]).sort(([a, i], [b, j]) => {
    const x = seasonValue(a, sort.key, perGame), y = seasonValue(b, sort.key, perGame);
    const xm = x === null || x === undefined, ym = y === null || y === undefined;
    if (xm || ym) return xm && ym ? i - j : xm ? 1 : -1;
    return x === y ? i - j : (x < y ? -1 : 1) * dir;
  }).map(([row]) => row);
}

const groupColumns = (group, columns) => (group.goalie ? columns.goalie : columns.skater);

// One group's rows in the Season table; `span` is the widest group's column count, so a group with
// fewer columns (the goalies) is padded out to the table's edge.
function Group({ group, columns, span, sort, onSort, perGame }) {
  const cols = heads(group.goalie, groupColumns(group, columns));
  const pad = Array.from({ length: Math.max(0, span - cols.length) });
  const rows = sorted(group.rows, sort, perGame);
  return html`<tbody>
    <tr class="sub">
      <th scope="colgroup" class="stick">${group.name}</th>
      ${cols.map((c) => html`<${SortHead} id=${c.key} label=${c.label} title=${c.title} cls=${c.cls} proj=${c.proj} sort=${sort} onSort=${onSort}
        style=${c.strong ? 'color: var(--text)' : ''} />`)}
      ${pad.map(() => html`<th aria-hidden="true"></th>`)}
    </tr>
    ${rows.map((row) => {
      const cells = seasonCells(row, groupColumns(group, columns), perGame);
      return html`
        <tr>
          <th scope="row" class="stick">
            <div class="pcell"><${Photo} src=${row.photo} name=${row.name} />
              <${PlayerName} id=${row.player_id} name=${row.name} positions=${row.positions} status=${row.flag} title=${row.player} /></div>
          </th>
          ${cells.map((c) => html`<td class=${c.cls || ''} style=${c.weight ? `font-weight: ${c.weight}` : ''}>${c.text}</td>`)}
          ${pad.map(() => html`<td></td>`)}
        </tr>`;
    })}
  </tbody>`;
}

// On a PC (`wide`) each group is a box of its own with today's games (playertable.js) and full names;
// on a phone one table, an initial and last name.
export function Roster({ league, version, wide }) {
  const [data, error, retry] = useAnswer(() => api.roster(league), [league, version]);
  // The sort: {key, desc}, or null for the roster's order; kept on this device.
  const [sort, setSort] = useState(() => {
    try { return JSON.parse(store.get('fh.roster.sort')) || null; } catch (_) { return null; }
  });
  // The stats as totals or a game each; kept on this device.
  const [perGame, setPerGame] = useState(() => store.get('fh.roster.perGame') === '1');

  const flipPerGame = () => { setPerGame(!perGame); store.set('fh.roster.perGame', perGame ? '0' : '1'); };
  // A column's first tap sorts it high to low, the second low to high, the third back to the roster.
  const sortBy = (key) => {
    const next = !sort || sort.key !== key ? { key, desc: true } : sort.desc ? { key, desc: false } : null;
    setSort(next);
    store.set('fh.roster.sort', JSON.stringify(next));
  };

  const held = wide && data ? data.groups.flatMap((g) => g.rows) : [];
  const tonight = useTonight(league, held.filter((r) => r.today && r.today.game).map((r) => r.player_id));

  if (error && !data) {
    return error.status === 404
      ? html`<${NoPlan} />`
      : html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`;
  }
  if (!data) return html`<${RosterShape} wide=${wide} />`;
  // The whole roster in two groups, as the design, so a sort ranks everyone you hold.
  const all = data.groups.flatMap((g) => g.rows);
  const groups = [{ name: 'Skaters', goalie: false, rows: all.filter((r) => !r.goalie) },
    { name: 'Goalies', goalie: true, rows: all.filter((r) => r.goalie) }].filter((g) => g.rows.length);
  const toggle = html`<${Toggle} on=${perGame} onFlip=${flipPerGame} title="Show the stats per game">Per game</${Toggle}>`;
  if (wide) {
    return html`${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}
      <div class="pt-page"><div>${toggle}</div>
      ${groups.map((g) => html`<${PlayerTable} key=${g.name} label=${g.name} rows=${sorted(g.rows, sort, perGame)} stats=${statColumns(groupColumns(g, data.columns), g.goalie)}
        sort=${sort} onSort=${sortBy} perGame=${perGame} tonight=${tonight} today=${data.today} nameOf=${(r) => fullName(r.player)} />`)}</div>`;
  }
  const span = Math.max(...groups.map((g) => heads(g.goalie, groupColumns(g, data.columns)).length));
  return html`
    ${error && html`<${Problem} onRetry=${retry}>${error.message}</${Problem}>`}
    <div class="bar start">
      ${toggle}
    </div>
    <div class="table-scroll"><table class="roster season">
      ${groups.map((g) => html`<${Group} key=${g.name} group=${g} columns=${data.columns} span=${span}
        sort=${sort} onSort=${sortBy} perGame=${perGame} />`)}
    </table></div>`;
}
