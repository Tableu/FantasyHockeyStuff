// The parts every screen shares (the design canvas's Components page, plan ui-components.md): a
// player, a team, an injury, an owner, the choice buttons, sortable headers, the page header and the
// stat and day boxes. One of each, here: a screen says what to show, this file how it looks and what
// a tap opens. tests/test_ui_parts.py fails when a screen draws its own.
import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.mjs';
import { dateOf, shortDay } from './layout.js';

export const store = {
  get(key) { try { return localStorage.getItem(key); } catch (_) { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch (_) { /* private window */ } },
};

// ---------- light and dark ----------

// The choice (dark until one is made) and what is on screen now, 'light' or 'dark'; index.html
// applies it.
const themeNow = () => document.documentElement.dataset.theme;
export function useTheme() {
  const [, redraw] = useState(0);
  useEffect(() => {
    const changed = () => redraw((n) => n + 1);
    addEventListener('fh-theme', changed);
    return () => removeEventListener('fh-theme', changed);
  }, []);
  return themeNow();
}
export function ThemeSwitch() {
  useTheme();
  return html`<${Switch} label="Appearance" value=${store.get('fh.theme') || 'dark'}
    options=${[['dark', 'Dark'], ['light', 'Light'], ['device', 'Match device']]}
    onPick=${(choice) => { store.set('fh.theme', choice); window.showTheme(); }} />`;
}

// ---------- players ----------

// A player's headshot (the NHL's, assets.nhle.com: the server sends its URL), a circle; his
// initials in the circle when there is none or it cannot load (one just traded may have none
// under his new team yet). 30 px in a phone's tables, 36 in a PC's and on cards, 64 and 76 in a page's header.
export function Photo({ src, name, size = 30 }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  const style = `width: ${size}px; height: ${size}px`;
  if (!src || failed) {
    const initials = (name || '').replace(/\(.*\)/, '').split(/[\s.]+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join('');
    return html`<span class="photo none" style=${`${style}; font-size: ${Math.round(size * 0.38)}px`} aria-hidden="true">${initials}</span>`;
  }
  return html`<span class="photo" style=${style}><img src=${src} alt="" loading="lazy" decoding="async" onError=${() => setFailed(true)} /></span>`;
}

// Eligible positions as shown: "C/LW/RW" -> "F", "LW/RW" -> "W" (the data keeps the full list,
// which filters and grouping split on "/"); the NHL's one letter for a wing as the league writes it.
const POSITION = { L: 'LW', R: 'RW' };
export function posLabel(positions) {
  if (!positions) return positions;
  const set = new Set(positions.split('/').map((p) => POSITION[p] || p));
  const has = (...ps) => ps.every((p) => set.has(p));
  if (has('C', 'LW', 'RW')) { ['C', 'LW', 'RW'].forEach((p) => set.delete(p)); return ['F', ...set].join('/'); }
  if (has('LW', 'RW')) { set.delete('LW'); set.delete('RW'); return [...set, 'W'].join('/'); }
  return [...set].join('/');
}

// His injury status today: red for one who won't play, amber for one who may. No return date (ours
// are estimates). For lists about today or later -- never inside a game's own views, where today's
// status would be wrong for a past game. Nothing when he is healthy.
const INJURY = {
  O: ['Out', 'bad'], OUT: ['Out', 'bad'], IR: ['Injured reserve', 'bad'], SUSP: ['Suspended', 'bad'],
  DTD: ['Day to day', 'warn'], GTD: ['Game-time decision', 'warn'], Q: ['Questionable', 'warn'],
};
export const isHurt = (status) => !!status && status !== 'ACTIVE';
export function InjuryTag({ status }) {
  if (!isHurt(status)) return null;
  const [title, tone] = INJURY[status] || [status, 'warn'];
  return html`<span class=${`hurt ${tone}`} title=${title}>${status}</span>`;
}

// A player's name as a link to his page; the bare name for one without an id.
export function PlayerLink({ id, cls = '', title, children }) {
  if (id === null || id === undefined) return html`<span class=${cls} title=${title}>${children}</span>`;
  return html`<a class=${`plink ${cls}`} href=${`#/player/${id}`} title=${title}>${children}</a>`;
}

// A player in a row: his name, his positions, his injury tag, always in that order; only the name
// gives way when the space is short. No `id` where a tap means something else (the Plan's cells).
export function PlayerName({ id, name, positions, status, title }) {
  return html`<span class="pn"><${PlayerLink} id=${id} cls="pn-name" title=${title}>${name}</${PlayerLink}>
    ${positions && html`<span class="pn-pos">${posLabel(positions)}</span>`}<${InjuryTag} status=${status} /></span>`;
}

// A player with his photo: his name, and under it his position, team and injury, then `children` (who
// holds him). `yours` colours the name.
export function PlayerBlock({ id, name, title, photo, size = 30, positions, team, status, yours, right, children }) {
  return html`<span class=${`np-who ${size >= 36 ? 'big' : ''} ${right ? 'right' : ''}`}><${Photo} src=${photo} name=${name} size=${size} />
    <span class="np-id"><${PlayerLink} id=${id} cls=${yours ? 'np-name you' : 'np-name'} title=${title || name}>${name}</${PlayerLink}>
      <span class="np-sub">${posLabel(positions)}${team && ` · ${team}`}<${InjuryTag} status=${status} />${children}</span></span></span>`;
}

// A plan's player as his bare name: "Sebastian Aho (CAR)" -> "Sebastian Aho".
export const fullName = (player) => (player || '').replace(/\s*\([A-Z]{2,3}\)\s*$/, '');

// Names as a list shows them, {id: name}: `style` last (a line's cards), short (J. Hughes, a phone's
// tables) or full (a PC's); two who would read the same get the next longer one. `people` [[id, full name]].
export function displayNames(people, style) {
  const forms = { last: (n) => n.split(' ').slice(1).join(' ') || n, short: (n) => (n.includes(' ') && n[1] !== '.' ? `${n[0]}. ${n.slice(n.indexOf(' ') + 1)}` : n), full: (n) => n };
  const order = ['last', 'short', 'full'];
  const shown = {};
  let left = people;
  for (const form of order.slice(order.indexOf(style))) {
    const count = {};
    for (const [, name] of left) count[forms[form](name)] = (count[forms[form](name)] || 0) + 1;
    const again = [];
    for (const [id, name] of left) {
      if (form === 'full' || count[forms[form](name)] === 1) shown[id] = forms[form](name); else again.push([id, name]);
    }
    left = again;
  }
  return shown;
}

// A player in a line, pair or power play: name and tag, then the number the screen is about and his
// owner (neither without a league); `time`: his ice time, at the right of the number.
export function PlayerCard({ id, name, title, status, value, time, timeTitle, owner, waivers }) {
  return html`<div class="pcard"><${PlayerName} id=${id} name=${name} status=${status} title=${title} />
    ${(value !== undefined || time !== undefined) && html`<span class="pcard-v"><span>${value}</span><span title=${timeTitle}>${time}</span></span>`}
    ${owner && html`<${Owner} owner=${owner} waivers=${waivers} />`}</div>`;
}

// Who holds him in the league: FA, Waivers, Yours, or the fantasy team's name -- orange for this
// week's opponent. `owner` as the player page's answer has it ({team, mine, opponent}; team null: free).
export function Owner({ owner, waivers }) {
  if (!owner) return null;
  const [text, tone, title] = owner.mine ? ['Yours', 'you', 'On your team']
    : owner.team ? [owner.team, owner.opponent ? 'opp' : 'other', owner.opponent ? `${owner.team}, your opponent this week` : owner.team]
      : waivers ? ['Waivers', 'warn', 'On waivers: a claim, not an add'] : ['FA', 'good', 'Free agent'];
  return html`<span class=${`owner ${tone}`} title=${title}>${text}</span>`;
}

// ---------- teams ----------

// Each team's name and its colour for a page's header, dark enough for white text.
export const TEAMS = {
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

const NICKNAME = / (Maple Leafs|Blue Jackets|Golden Knights|Red Wings|\S+)$/;
export const teamPlace = (abbr) => (TEAMS[abbr] ? TEAMS[abbr][0].replace(NICKNAME, '') : abbr);     // "Detroit"

// "Detroit", and which of New York's two.
export const teamLabel = (abbr) => ({ NYR: 'NY Rangers', NYI: 'NY Islanders' }[abbr] || teamPlace(abbr));

// A team's name or logo as a link to its page; the bare thing for one that has none (a team of old).
// Not inside a game's card, where the whole card opens the game.
export function TeamLink({ abbr, children }) {
  if (!TEAMS[abbr]) return html`<span>${children || abbr}</span>`;
  return html`<a class="tlink" href=${`#/team/${abbr}`} title=${TEAMS[abbr][0]}>${children || abbr}</a>`;
}

// A team's logo: the NHL's own, its version for the background it is on (assets.nhle.com, as the score feed
// links them; the service worker keeps them for offline). The abbreviation in a circle if it
// cannot load.
const logoUrl = (abbr, theme) => `https://assets.nhle.com/logos/nhl/svg/${abbr}_${theme}.svg`;

export function Logo({ abbr, big }) {
  const theme = useTheme();
  const [failed, setFailed] = useState(false);
  if (failed || !abbr) {
    return html`<span class=${`logo ${big ? 'big' : ''}`} role="img" aria-label=${`${abbr} logo`}>${abbr}</span>`;
  }
  return html`<img class=${`logo-img ${big ? 'big' : ''}`} src=${logoUrl(abbr, theme)} alt=${`${abbr} logo`}
    loading="lazy" decoding="async" onError=${() => setFailed(true)} />`;
}

// ---------- controls ----------

// A choice of a few views of the same thing: `options` [[value, label, its name when the label is an icon]].
export function Switch({ label, options, value, onPick, disabled }) {
  return html`<div class="seg" role="group" aria-label=${label}>${options.map(([v, text, name]) => html`
    <button type="button" aria-pressed=${v === value} disabled=${disabled} aria-label=${name} title=${name} onClick=${() => onPick(v)}>${text}</button>`)}</div>`;
}

// One thing on or off (Per game).
export function Toggle({ on, onFlip, title, children }) {
  return html`<button type="button" class=${`toggle ${on ? 'on' : ''}`} aria-pressed=${on} title=${title} onClick=${onFlip}>${children}</button>`;
}

// The sections of a page: `tabs` [[id, label]], as links when `href(id)` is given (a game's views
// are addresses), else buttons that call `onPick(id)`.
export function PageTabs({ label, tabs, value, onPick, href }) {
  return html`<nav class="pl-tabs" aria-label=${label}>${tabs.map(([id, text]) => (href
    ? html`<a href=${href(id)} aria-current=${id === value ? 'page' : undefined}>${text}</a>`
    : html`<button type="button" aria-pressed=${id === value} onClick=${() => onPick(id)}>${text}</button>`))}</nav>`;
}

// A column's header, tapped to sort by it: blue with an arrow on the sorted one. `sort` {key, desc}
// or null; `id`: this column's key; `title`: what the label stands for; `proj`: the column is projected.
export function SortHead({ id, label, sort, onSort, cls = '', style = '', title, proj }) {
  const on = !!sort && sort.key === id;
  return html`<th scope="col" class=${cls} style=${style} title=${title || undefined}
    aria-sort=${on ? (sort.desc ? 'descending' : 'ascending') : undefined}>
    <button type="button" class=${`sort ${on ? 'on' : ''}`} onClick=${() => onSort(id)} aria-label=${`Sort by ${title || label}`}>${label}${proj && html` <span class="proj word">proj</span>`}${on ? (sort.desc ? ' ▾' : ' ▴') : ''}</button></th>`;
}

// ---------- points ----------

// What happened is upright; what is projected is slanted and muted (class `proj`), with "proj" beside
// it or in its column's header. Points as they come: the projection
// alone before his game, then the real ones (`tone` you, opp or dim) with the projection small under
// them. Chances are a plain % that says of what; expected stats (xG, xFP/g) are of games played, so upright.
// Under a column header that says it ("Pts · proj", the user, 2026-12-27), so no word on each row.
export function Points({ real, proj, tone = '' }) {
  const ahead = proj !== '' && html`<span class=${`proj ${real === '' ? '' : 'sm'}`} title="Projected"><span class="sr">projected </span>${proj}</span>`;
  return html`<span class="points">${real !== '' && html`<span class=${tone}>${real}</span>`}${ahead}</span>`;
}

// ---------- messages ----------

// A grey shape in the place of text or a picture still on its way (shapes.js draws the screens of them).
// With `h` a block of that height; without, a bar in a line of text, which keeps the text's height
// (the zero-width space) wherever it stands.
export const Sh = ({ w, h }) => {
  const bar = html`<span class="sh" style=${`width: ${typeof w === 'number' ? `${w}px` : w}${h ? `; height: ${h}px` : ''}`}></span>`;
  return h ? bar : html`<span>\u200b${bar}</span>`;
};
export const ShPhoto = ({ size = 30 }) => html`<span class="photo sh" style=${`width: ${size}px; height: ${size}px`}></span>`;
export const ShLogo = ({ big }) => html`<span class=${`logo-img sh ${big ? 'big' : ''}`}></span>`;
// The same for a screen reader.
export const Busy = () => html`<span class="sr busy" role="status">Loading…</span>`;

// What has been on its way for SLOW_MS: a word over the shapes, one for the whole app, so nothing
// moves. It looks at the page itself for what is still on its way.
const SLOW_MS = 4000;
export function StillLoading() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const since = new WeakMap();
    const timer = setInterval(() => {
      const now = performance.now();
      setSlow([...document.querySelectorAll('.busy')].some((e) => {
        if (!since.has(e)) since.set(e, now);
        return now - since.get(e) >= SLOW_MS;
      }));
    }, 250);
    return () => clearInterval(timer);
  }, []);
  return slow ? html`<div class="slow-note" role="status">Still loading</div>` : null;
}

// What went wrong; `onRetry`: asks again.
export const Problem = ({ children, onRetry }) => html`<div class="error" role="alert"><span>${children}</span>
  ${onRetry && html`<button type="button" class="btn small" onClick=${onRetry}>Try again</button>`}</div>`;

// ---------- a player's or team's page ----------

// The page's header in the team's `color`: the way back, a `badge` (a photo or logo), the name with
// his injury status, two lines under it, and at the right `side` [what, value].
export function PageHead({ wide, onBack, from, color, badge, title, status, line, small, side }) {
  const back = html`<button type="button" class="pl-back" onClick=${onBack} aria-label=${`Back to ${from}`} title=${wide ? 'Back (Esc)' : undefined}>
    <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"></path></svg>${!wide && from}</button>`;
  const right = side && html`<span class="pl-owner"><span class="k">${side[0]}</span><span class="t">${side[1]}</span></span>`;
  const who = title && html`<div class="pl-who">${badge}
    <div class="t"><h1>${title} <${InjuryTag} status=${status} /></h1>
      <span class="tm">${line}</span><span class="bio">${small}</span></div></div>`;
  return html`<header class="pl-head" style=${`background: ${color}`}>
    ${wide ? html`${back}${who}${right}` : html`<div class="pl-headrow">${back}${right}</div>${who}`}
  </header>`;
}

// The head of a page's advanced stats: the season, what the numbers are over and ranked against
// (`note`), and Season or Last 10 when there is a last 10 (`onPick`).
export function SpanHead({ wide, season, note, span, onPick }) {
  return html`<div class="pl-spans"><div><h2>${wide ? 'Advanced stats · ' : ''}${season}</h2><p>${note}</p></div>
    ${onPick && html`<${Switch} label="Games counted" options=${[['season', 'Season'], ['last10', 'Last 10']]} value=${span} onPick=${onPick} />`}</div>`;
}

// The page's first numbers in a row: `cells` [label, value, class, under it, title].
export function Strip({ cells }) {
  return html`<div class="pl-strip">${cells.map(([k, v, cls, sub, title]) => html`<div title=${title}>
    <span class="k">${k}</span><span class=${`v ${cls}`}>${v}</span><span class="s">${sub}</span></div>`)}</div>`;
}

// The season at a glance, five across: `cells` [label, value, rate or rank, its class, title].
export function StatGrid({ cells }) {
  return html`<div class="pl-stats">${cells.map(([k, v, rate, cls = '', title]) => html`<div title=${title}>
    <span class="v">${v}</span><span class=${`r ${cls}`}>${rate}</span><span class="k">${k}</span></div>`)}</div>`;
}

// Lucide's snowflake and flame: a luck stat running cold or hot.
const COLD = 'm10 20-1.25-2.5L6 18M10 4 8.75 6.5 6 6M14 20l1.25-2.5L18 18M14 4l1.25 2.5L18 6M17 21l-3-6h-4M17 3l-3 6 1.5 3M2 12h6.5L10 9M20 10l-1.5 2 1.5 2M22 12h-6.5L14 15M4 10l1.5 2L4 14M7 21l3-6-1.5-3M7 3l3 6h4';
const HOT = 'M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z';

// One number against everyone else: `tone` high (best third), low (worst), hot or cold (luck), or none.
export function StatBox({ label, value, rank, tone = '', title }) {
  const read = { hot: 'Running hot', cold: 'Running cold' }[tone];
  return html`<div class=${`pl-box ${tone}`} title=${read ? `${read}. ${title}` : title}>
    <span class="k">${label}${read && html`<svg role="img" aria-label=${read} width="15" height="15" viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d=${tone === 'hot' ? HOT : COLD}></path></svg>`}</span>
    <span class="v">${value}</span><span class="p">${rank}</span></div>`;
}

// A day of a week strip or a calendar: `day` its name, `night` the game {opp, value, sub, cls, title}
// or null; with `href` the day opens it.
export function DayBox({ day, today, night, href }) {
  const cls = `pl-day ${night ? night.cls : ''} ${today ? 'today' : ''}`;
  const inside = html`<span class="d">${day}</span>
    <span class="o">${night ? night.opp : ''}</span>
    <span class="v">${night ? night.value : ''}</span>
    <span class="s">${(night && night.sub) || ''}</span>`;
  return href ? html`<a class=${cls} href=${href} title=${night.title} aria-label=${night.title}>${inside}</a>`
    : html`<div class=${cls} title=${night ? night.title : undefined}>${inside}</div>`;
}

const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const monthDay = (iso) => dateOf(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

// This fantasy week and next: `weeks` [{from, to, games: [{date, ...}]}], each game drawn by
// `night(game)` -> DayBox's `night`, opened by `href(game)`.
export function WeekStrip({ weeks, today, night, href = () => null }) {
  const [which, setWhich] = useState(0);
  const week = weeks[which];
  const byDate = Object.fromEntries(week.games.map((g) => [g.date, g]));
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = dateOf(week.from);
    d.setDate(d.getDate() + i);
    return isoDay(d);
  });
  return html`
    <div class="pl-weekbar"><h3>${monthDay(week.from)} – ${monthDay(week.to)}</h3>
      <${Switch} label="Week" options=${[[0, 'This week'], [1, 'Next week']]} value=${which} onPick=${setWhich} /></div>
    <div class="pl-week">${days.map((date) => { const g = byDate[date]; return html`<${DayBox} day=${`${shortDay(date)} ${Number(date.slice(8))}`}
      today=${date === today} night=${g ? night(g) : null} href=${g ? href(g) : null} />`; })}</div>`;
}
