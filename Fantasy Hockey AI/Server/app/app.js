// The phone app's shell (plan P0): header with the league, the day, how fresh each step is and
// the gear to Settings; the running refresh's progress; the bottom bar and its More menu. Roster is roster.js (P1),
// Free agents is players.js (redesign step 2), Players nhlplayers.js, Plan is plan.js (redesign step 3: the Planner and AI in one), Games and a game's screens are games.js (P4),
// Matchup is matchup.js (P5). Everything shown comes from the plan server (api.js);
// nothing is computed here. A window WIDE_PX or wider (layout.js) gets the PC layout: every screen in
// a side menu, and Games as a list, the chosen game and the goal feed side by side.
import { html, render, useState, useEffect, useRef, useCallback, useLayoutEffect, useErrorBoundary } from './vendor/htm-preact-3.1.1.mjs';
import { api, onStale, recall, forgetAnswers } from './api.js';
import { Roster } from './roster.js';
import { Players } from './players.js';
import { Plan } from './plan.js';
import { Games, Game } from './games.js';
import { Matchup } from './matchup.js';
import { Teams, TeamsHold } from './teams.js';
import { NhlPlayers, NhlPlayersHold } from './nhlplayers.js';
import { PlayerPage } from './player.js';
import { TeamPage } from './team.js';
import { store, teamPlace, StillLoading, Problem, ThemeSwitch, PageTabs } from './ui.js';
import { TabShape, LogShape, MoreShape } from './shapes.js';
import { useWide, useEscape, REFRESH_EVENT } from './layout.js';

// The screens, as the menus group them (plan navigation; the user's choice, 2026-12-27). On a phone the
// first three are My team's tabs and the bar has My team, Matchup, Games and More, which lists them
// all; on a PC they are all in the side menu.
const FANTASY = [['roster', 'Roster'], ['agents', 'Free agents'], ['plan', 'Plan'], ['matchup', 'Matchup']];
const NHL = [['games', 'Games'], ['teams', 'Teams'], ['players', 'Players']];
const TABS = [...FANTASY, ...NHL];
const MY_TEAM = FANTASY.slice(0, 3);
const isMyTeam = (tab) => MY_TEAM.some(([id]) => id === tab);
// The tabs that need a fantasy league (a plan): a browser with none sees the rest (2026-12-25).
const FANTASY_TABS = new Set(FANTASY.map(([id]) => id));
// Settings is the header's gear, not a tab ("More" until the menu took the name; its address still works).
const ROUTES = [...TABS.map(([id]) => id), 'settings'];
const ICONS = {
  roster: 'M8 3 3 6l2 5 2-1v11h10V10l2 1 2-5-5-3a4 4 0 0 1-8 0z',
  agents: 'M15 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M8.5 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM19 8v6M16 11h6',
  plan: 'M5 5h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM4 10h16M8 3v4M16 3v4',
  matchup: 'M7 4h10v5a5 5 0 0 1-10 0zM7 5H4v2a3 3 0 0 0 3 3M17 5h3v2a3 3 0 0 1-3 3M12 14v4M8 21h8M10 18h4',
  games: 'M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM12 5v14M7 10v4M17 10v4',
  teams: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  players: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1',
  menu: 'M4 6h16M4 12h16M4 18h16',
};
const Icon = ({ of }) => html`<svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d=${ICONS[of]}></path></svg>`;
const GEAR = html`<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"></path><circle cx="12" cy="12" r="3"></circle></svg>`;
// /status `last` steps, in the header's order, with their short names.
const STEPS = [['injuries', 'Inj'], ['goalies', 'Gl'], ['projections', 'Proj'], ['league read', 'Lg'], ['lines', 'Lines']];
const MODE_LABELS = { full: 'Full', quick: 'Quick', news: 'News', league: 'League', plan: 'Re-plan',
  nightly: 'Nightly import', player_teams: 'Player teams', injuries: 'Injury listing',
  settings_check: 'Settings check', daily_plans: 'Daily plans' };
// A job still to finish: running, or queued behind another (the server runs one at a time).
const active = (job) => !!job && (job.state === 'running' || job.state === 'queued');
const STALE_MIN = 120;          // a step older than this shows amber
const PULL_PX = 70;             // how far down a pull at the top of a screen must go to refresh
const STATUS_EVERY_MS = 60000;  // follows the server's refreshes (the daily pass, other users' taps)
const JOB_EVERY_MS = 1000;


// "2026-10-10" -> "Sat Oct 10" (a date, not a moment: no time zone shift).
function dayLabel(iso) {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  const date = new Date(y, m - 1, d);
  const part = (opts) => date.toLocaleDateString('en-US', opts);
  return `${part({ weekday: 'short' })} ${part({ month: 'short' })} ${d}`;
}

// The server's local times ("2026-10-10T13:55:02", no zone) are the same zone as the phone's.
function minutesAgo(iso, now) {
  return iso ? Math.max(0, Math.round((now - new Date(iso)) / 60000)) : null;
}

function age(min) {
  if (min === null) return '—';
  if (min < 1) return 'now';
  if (min < 60) return `${min}m`;
  if (min < 48 * 60) return `${Math.round(min / 60)}h`;
  return `${Math.round(min / 1440)}d`;
}

// The time the data shown was saved while the server is out of reach (api.js onStale), else null.
function useStale() {
  const [savedAt, setSavedAt] = useState(null);
  useEffect(() => onStale(setSavedAt), []);
  return savedAt;
}

function StaleBanner({ savedAt }) {
  if (!savedAt) return null;
  const at = new Date(savedAt);
  const sameDay = at.toDateString() === new Date().toDateString();
  const when = at.toLocaleString('en-US', sameDay ? { hour: 'numeric', minute: '2-digit' }
    : { weekday: 'short', hour: 'numeric', minute: '2-digit' });
  return html`<div class="stale" role="status">Offline · showing what was saved at ${when}</div>`;
}

// Pull down at the top of the screen to run `onPull` (Quick). Engages only on a mostly vertical
// drag from the top, so a sideways swipe of a wide table still scrolls it. Returns how far it is
// pulled, for the indicator.
function usePull(ref, onPull, enabled) {
  const [pull, setPull] = useState(0);
  const latest = useRef(onPull);
  latest.current = onPull;
  useEffect(() => {
    const el = ref.current;
    if (!el || !enabled) return undefined;
    let start = null, dist = 0, engaged = false;
    // At the top: the screen, and any box inside it the touch starts in (a table that scrolls on
    // its own, its header held at its top) -- a pull down in a scrolled table scrolls it back.
    const atTop = (target) => {
      for (let n = target; n && n !== el; n = n.parentElement) if (n.scrollTop > 0) return false;
      return el.scrollTop <= 0;
    };
    const down = (e) => {
      start = atTop(e.target) && e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
      dist = 0; engaged = false;
    };
    const move = (e) => {
      if (!start) return;
      const dx = e.touches[0].clientX - start.x, dy = e.touches[0].clientY - start.y;
      if (!engaged) {
        if (Math.abs(dx) > 10 && Math.abs(dx) >= dy) { start = null; return; }   // a sideways swipe
        if (dy < 10) return;
        engaged = true;
      }
      dist = Math.max(0, dy);
      setPull(Math.min(dist, PULL_PX * 1.6));
      if (e.cancelable) e.preventDefault();
    };
    const up = () => {
      if (engaged && dist >= PULL_PX) latest.current();
      start = null; dist = 0; engaged = false;
      setPull(0);
    };
    el.addEventListener('touchstart', down, { passive: true });
    el.addEventListener('touchmove', move, { passive: false });
    el.addEventListener('touchend', up);
    el.addEventListener('touchcancel', up);
    return () => {
      el.removeEventListener('touchstart', down);
      el.removeEventListener('touchmove', move);
      el.removeEventListener('touchend', up);
      el.removeEventListener('touchcancel', up);
    };
  }, [enabled]);
  return pull;
}

function clock(iso) {
  return iso ? new Date(iso).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }) : '—';
}

// The route: a tab (#/roster ...), or one game (#/game/<id>/<view>), which opens full screen. A player
// (#/player/<id>) or a team (#/team/<abbreviation>, and /<game>/<view> for a game in it) is a page that
// opens over what it was tapped on. `pages`: the open ones, oldest first, all kept as they are, so
// Back finds each on the same tab, scroll and sort; `tab` and `game` stay the screen's under them.
const PAGES_KEPT = 8;               // open pages past this many are read again on the way back
const playerNames = {};             // id -> his last name, once his page has loaded: the next page's Back

const samePage = (a, b) => a.kind === b.kind && a.id === b.id;
// What a page opened from this route says beside its back arrow; undefined: the tab's name (App).
function placeOf(route) {
  const top = route.pages[route.pages.length - 1];
  if (top) return top.kind === 'team' ? (top.game ? 'Game' : teamPlace(top.id)) : playerNames[top.id] || 'Player';
  return route.game ? 'Game' : (TABS.find(([id]) => id === route.tab) || [])[1];
}

function readHash() {
  const path = location.hash.replace(/^#\/?/, '');
  const player = path.match(/^player\/(\d+)$/);
  if (player) return { page: { kind: 'player', id: Number(player[1]) } };
  const team = path.match(/^team\/([A-Z]{3})(?:\/(\d+)\/(summary|box|plays|lines))?$/);
  if (team) return { page: { kind: 'team', id: team[1], game: team[2] ? Number(team[2]) : null, view: team[3] || 'summary' } };
  const game = path.match(/^game\/(\d+)(?:\/(summary|box|plays|lines))?$/);
  if (game) return { tab: 'games', game: Number(game[1]), view: game[2] || 'summary' };
  // The Planner and AI tabs are Plan now, More is Settings: their old links land there.
  if (path === 'planner' || path === 'ai') return { tab: 'plan' };
  if (path === 'more') return { tab: 'settings' };
  // null: the default tab, Roster with a league and Games without (App decides).
  return { tab: ROUTES.includes(path) ? path : null };
}

// The next route from the last one and the address, `depth` steps into the app.
function nextRoute(was, next, depth, from) {
  if (!next.page) return { ...next, pages: [], depth };
  const { tab, game, view } = was;
  let pages = was.pages.filter((p) => p.depth <= depth);        // gone back past the others
  const top = pages[pages.length - 1];
  if (top && samePage(top, next.page)) pages = [...pages.slice(0, -1), { ...top, ...next.page }];
  else if (depth > was.depth) pages = [...pages, { ...next.page, depth, from }].slice(-PAGES_KEPT);
  else pages = [{ ...next.page, depth, from }];                 // back to one no longer kept
  return { tab, game, view, pages, depth };
}

// Each history entry carries how many of the app's own steps are behind it -- with none there is
// nothing to go back to (the app was opened there, by a link or a reload) -- and its page's `from`.
function useRoute() {
  const [route, setRoute] = useState(() => {
    if (!history.state) history.replaceState({ depth: 0 }, '');
    const { depth, from } = history.state;
    return nextRoute({ tab: null, pages: [], depth: -1 }, readHash(), depth, from);
  });
  const last = useRef(route);
  useEffect(() => {
    const on = () => {
      const was = last.current;
      if (!history.state) history.replaceState({ depth: was.depth + 1, from: placeOf(was) }, '');
      last.current = nextRoute(was, readHash(), history.state.depth, history.state.from);
      setRoute(last.current);
    };
    addEventListener('hashchange', on);
    return () => removeEventListener('hashchange', on);
  }, []);
  return route;
}

function Freshness({ status, now }) {
  if (!status) return html`<div class="fresh">…</div>`;
  const last = status.last || {};
  const shown = STEPS.filter(([key]) => key in last);
  if (!shown.length) return html`<div class="fresh">No refresh on this server today</div>`;
  return html`<div class="fresh">${shown.map(([key, label], i) => {
    const min = minutesAgo(last[key], now);
    return html`${i ? ' · ' : ''}<span class=${min > STALE_MIN ? 'warn' : ''}>${label} ${age(min)}</span>`;
  })}</div>`;
}

// Each league's team name as last told, kept on this device: the header's before the first status.
const teamNames = () => { try { return JSON.parse(store.get('fh.teams')) || {}; } catch (_) { return {}; } };

function Header({ status, league, onLeague, job, onRefresh, now, wide, tab, fantasy, onAdd }) {
  const [open, setOpen] = useState(false);
  const teams = (status && status.teams) || {};
  const leagues = (status && status.leagues) || [];
  const team = (fantasy && ((teams[league] && teams[league].team) || (!status && teamNames()[league]))) || 'Fantasy Hockey';
  const running = active(job);
  useEscape(open, () => setOpen(false));
  return html`
    <header class="top">
      <div class="top-row">
        <button type="button" class="league-btn" aria-haspopup="true" aria-expanded=${open}
          onClick=${() => setOpen(!open)} disabled=${leagues.length < 2}>
          <span class="team">${team}</span>
          ${leagues.length > 1 && html`<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"></path></svg>`}
          <span class="day">${status ? dayLabel(status.day) : ''}</span>
        </button>
        <div class="refresh">
          ${status && !fantasy && html`<button type="button" class="btn small" onClick=${onAdd}
            title="Add your Fleaflicker or ESPN league for its roster, plan and matchup">Add your league</button>`}
          ${wide && fantasy && html`<button type="button" class="btn small" disabled=${running} onClick=${() => onRefresh('quick')}
            title="Quick: injuries, goalies and the roster, for this league (the rest are in Settings)">Refresh</button>`}
          <a href="#/settings" class="gear" aria-current=${tab === 'settings' ? 'page' : undefined}
            aria-label="Settings: refresh, leagues and appearance" title="Settings">${GEAR}</a>
        </div>
      </div>
      ${fantasy && html`<${Freshness} status=${status} now=${now} />`}
      ${open && html`
        <div class="menu" role="menu" aria-label="League">
          ${leagues.map((name) => html`
            <button type="button" role="menuitemradio" aria-pressed=${name === league} aria-checked=${name === league}
              onClick=${() => { setOpen(false); onLeague(name); }}>
              ${(teams[name] && teams[name].team) || name}
              <span>${name} · ${(teams[name] && teams[name].platform) || ''}</span>
            </button>`)}
        </div>`}
    </header>`;
}

function JobStrip({ job, onClose }) {
  if (!job) return null;
  const last = job.lines.length ? job.lines[job.lines.length - 1].replace(/^\d\d:\d\d:\d\d\s+/, '') : 'starting…';
  if (active(job)) {
    return html`<div class="job" role="status"><span class="spin" aria-hidden="true"></span>
      <span>${MODE_LABELS[job.mode] || job.mode}</span>
      <span class="line">${job.state === 'queued' ? 'waiting for the refresh before it…' : last}</span></div>`;
  }
  const failed = job.state === 'failed';
  return html`<div class="job" role="status">
    <span class=${failed ? 'state-failed' : 'state-done'}>${failed ? 'Refresh failed' : 'Refresh done'}</span>
    <span class="line">${job.error || ''}</span>
    <button type="button" onClick=${onClose} aria-label="Close">Close</button></div>`;
}

// A screen that throws shows what went wrong and a way out, instead of leaving the app frozen
// (Preact keeps the last good page and stops updating). Keyed by the route, so moving on resets it;
// `on`: what else does, without a fresh screen (a game's views).
function Guard({ on, children }) {
  const [error, reset] = useErrorBoundary();
  useEffect(reset, [on]);
  if (error) {
    return html`<div class="error" role="alert">This screen hit an error: ${String(error.message || error)}.
      <br /><button type="button" class="btn small" style="margin-top: 8px" onClick=${() => { reset(); location.reload(); }}>Reload</button>
      ${' '}<a href="#/roster">Back to Roster</a></div>`;
  }
  return children;
}

// A group of the menu: its heading and screens.
const Group = ({ title, tabs, tab, onPick }) => html`<div class="menu-group"><h2>${title}</h2>
  ${tabs.map(([id, label]) => html`<a href=${`#/${id}`} aria-current=${id === tab ? 'page' : undefined} onClick=${onPick}><${Icon} of=${id} />${label}</a>`)}</div>`;

// A PC's side menu.
const SideMenu = ({ tab, fantasy }) => html`<nav class="sidebar" aria-label="Main"><div class="brand">Fantasy Hockey</div>
  ${fantasy && html`<${Group} title="Fantasy" tabs=${FANTASY} tab=${tab} />`}<${Group} title="NHL" tabs=${NHL} tab=${tab} /></nav>`;

// A phone's bottom bar, with the menu More opens above it. My team goes back to its last tab. With no
// league the three NHL screens fit the bar, so there is no More.
function BottomBar({ tab, fantasy }) {
  const [open, setOpen] = useState(false);
  const nav = useRef(null), more = useRef(null);
  const close = () => setOpen(false);
  useEscape(open, () => { close(); if (more.current) more.current.focus(); });
  // Open: the keyboard starts on the screen you are on, and going on past the menu closes it.
  useEffect(() => {
    if (!open) return undefined;
    (nav.current.querySelector('.menu-sheet [aria-current]') || nav.current.querySelector('.menu-sheet a')).focus({ preventScroll: true });
    const on = (e) => { if (nav.current && !nav.current.contains(e.target)) close(); };
    document.addEventListener('focusin', on);
    return () => document.removeEventListener('focusin', on);
  }, [open]);
  useEffect(close, [tab]);
  const button = (id, label, icon, on) => html`<a href=${`#/${id}`} aria-current=${on && !open ? 'page' : undefined} onClick=${close}><${Icon} of=${icon} /><span>${label}</span></a>`;
  if (!fantasy) return html`<nav class="tabs" aria-label="Main">${NHL.map(([id, label]) => button(id, label, id, id === tab))}</nav>`;
  const last = store.get(LAST_KEY);
  return html`<nav class=${`tabs ${open ? 'open' : ''}`} aria-label="Main" ref=${nav}>
    ${open && html`<div class="menu-over"><div class="menu-scrim" aria-hidden="true" onClick=${close}></div>
      <div class="menu-sheet" id="all-screens"><${Group} title="Fantasy" tabs=${FANTASY} tab=${tab} onPick=${close} /><${Group} title="NHL" tabs=${NHL} tab=${tab} onPick=${close} /></div></div>`}
    ${button(isMyTeam(tab) ? tab : isMyTeam(last) ? last : 'roster', 'My team', 'roster', isMyTeam(tab))}
    ${button('matchup', 'Matchup', 'matchup', tab === 'matchup')}${button('games', 'Games', 'games', tab === 'games')}
    <button type="button" ref=${more} class=${open || tab === 'teams' || tab === 'players' ? 'on' : ''} aria-expanded=${open} aria-controls=${open ? 'all-screens' : undefined} onClick=${() => setOpen(!open)}><${Icon} of="menu" /><span>More</span></button>
  </nav>`;
}
const LAST_KEY = 'fh.myteam';       // My team's last tab, kept on this device

function RefreshLog({ version }) {
  const [jobs, setJobs] = useState(() => recall(() => api.jobs()));
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null);
  const [lines, setLines] = useState({});
  const read = () => { setError(null); api.jobs().then(setJobs).catch((e) => setError(e.message)); };
  useEffect(read, [version]);
  const toggle = (job) => {
    if (open === job.id) { setOpen(null); return; }
    setOpen(job.id);
    api.job(job.id, 0).then((got) => setLines((all) => ({ ...all, [job.id]: got.lines }))).catch((e) => setError(e.message));
  };
  if (error) return html`<${Problem} onRetry=${read}>${error}</${Problem}>`;
  if (!jobs) return html`<${LogShape} />`;
  if (!jobs.length) return html`<div class="empty">No refresh since the server started.</div>`;
  return html`<div>${jobs.map((job) => {
    const secs = job.finished ? Math.round((new Date(job.finished) - new Date(job.started)) / 1000) : null;
    return html`
      <button type="button" class="log-row" aria-expanded=${open === job.id} onClick=${() => toggle(job)}>
        <span class="what">${MODE_LABELS[job.mode] || job.mode} · <span class=${`state-${job.state}`}>${job.state}</span></span>
        <span class="when">${clock(job.started)}${secs !== null ? ` · ${secs} s` : ''}</span>
        <span class="by">${job.by}</span>
        ${job.error && html`<span class="err">${job.error}</span>`}
      </button>
      ${open === job.id && html`<pre class="lines">${(lines[job.id] || ['…']).join('\n')}</pre>`}`;
  })}</div>`;
}

// Adding a league (server.py POST /leagues): the league's link, then -- a private ESPN league --
// its cookies, then which team is yours. Opened from the header (no league yet) and from Settings.
// The browser's cookie is all that ties the leagues to it (auth.py): no account, no password.
function AddLeague({ onAdded, onCancel }) {
  const [url, setUrl] = useState('');
  const [s2, setS2] = useState('');
  const [swid, setSwid] = useState('');
  const [needCookies, setNeedCookies] = useState(false);
  const [preview, setPreview] = useState(null);
  const [team, setTeam] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const ask = () => ({ url: url.trim(), ...(s2 && swid ? { espn_s2: s2.trim(), swid: swid.trim() } : {}) });
  const lookUp = async (e) => {
    e.preventDefault();
    if (!url.trim() || busy) return;
    setBusy(true); setError(null); setPreview(null); setTeam(null);
    try {
      setPreview(await api.previewLeague(ask()));
    } catch (err) {
      if (err.status === 401 && err.data.needs_cookies) setNeedCookies(true);
      setError(err.status === 0 ? "Can't reach the server" : err.message);
    } finally {
      setBusy(false);
    }
  };
  const add = async () => {
    if (team === null || busy) return;
    setBusy(true); setError(null);
    try {
      const got = await api.addLeague({ ...ask(), team_id: team });
      onAdded(got.league, got.job);
    } catch (err) {
      setError(err.status === 0 ? "Can't reach the server" : err.message);
      setBusy(false);
    }
  };
  const sum = preview && preview.summary;
  return html`<div class="app"><div class="login add-league">
    <h1>Fantasy Hockey</h1>
    <form onSubmit=${lookUp} class="add-step">
      <label for="league-url">Your league's page</label>
      <input id="league-url" type="url" inputmode="url" autocomplete="off" autofocus
        placeholder="fleaflicker.com/nhl/leagues/… or fantasy.espn.com/hockey/league?leagueId=…"
        value=${url} onInput=${(e) => { setUrl(e.currentTarget.value); setPreview(null); }} />
      ${needCookies && html`
        <p class="note">This ESPN league is private. While logged in to ESPN, open your browser's
          developer tools → Application (Storage) → Cookies → espn.com, and copy <b>espn_s2</b> and <b>SWID</b>.
          They let this server read your league (it never changes anything); they stop working when you log out of ESPN.</p>
        <label for="espn-s2">espn_s2</label>
        <input id="espn-s2" autocomplete="off" value=${s2} onInput=${(e) => setS2(e.currentTarget.value)} />
        <label for="espn-swid">SWID</label>
        <input id="espn-swid" autocomplete="off" placeholder="{…}" value=${swid} onInput=${(e) => setSwid(e.currentTarget.value)} />`}
      <button type="submit" class="btn" disabled=${busy || !url.trim() || (needCookies && !(s2 && swid))}>
        ${busy && !preview ? 'Looking it up…' : 'Look it up'}</button>
    </form>
    ${error && html`<${Problem}>${error}</${Problem}>`}
    ${preview && html`
      <div class="add-step">
        <p class="note">${sum.teams} teams · ${sum.slots}${sum.bench != null ? ` · bench ${sum.bench}` : ''}${sum.moves_per_week ? ` · ${sum.moves_per_week >= 99 ? 'unlimited' : sum.moves_per_week} moves a week` : ''}<br />${sum.points}</p>
        ${preview.problem
          ? html`<div class="error" role="alert">Can't plan this league: ${preview.problem}</div>`
          : html`
            <label>Which team is yours?</label>
            <div class="choices" role="radiogroup" aria-label="Your team">
              ${preview.teams.map((t) => html`
                <button type="button" class="choice" role="radio" aria-checked=${team === t.id} aria-pressed=${team === t.id}
                  onClick=${() => setTeam(t.id)}>
                  <span><span class="name">${t.name}</span>
                  ${t.linked && html`<br /><span class="sub">Someone added this team already: you'll share its picks</span>`}</span>
                  ${team === t.id && html`<span class="mark">Yours</span>`}
                </button>`)}
            </div>
            <button type="button" class="btn primary" disabled=${busy || team === null} onClick=${add}>
              ${busy ? 'Adding…' : 'Add league'}</button>`}
      </div>`}
    <p class="note">Your leagues are kept for this browser only, by a cookie: no account or password.
      Clear this site's cookies and you'll add them again.</p>
    ${onCancel && html`<button type="button" class="btn" onClick=${onCancel}>Cancel</button>`}
  </div></div>`;
}

// The refreshes Settings offers, each for the league on screen (the daily pass does every league once a day).
const REFRESHES = [
  ['league', 'League', 'Made a move? Read the roster again', '~7 s'],
  ['news', 'News', 'Injuries and goalies, on the roster as last read', '~12 s'],
  ['quick', 'Quick', 'News and the roster', '~12 s'],
  ['full', 'Full', 'Everything, line charts too', '~20 s'],
];

// Settings for a browser with no league: what a league adds, and the server's day.
function MoreNoLeague({ status, onAdd }) {
  return html`<div class="more">
    <div class="more-league">
    <h2 class="sh-sec">Fantasy league</h2>
    <p class="empty" style="padding-top: 0; padding-bottom: 8px">Add your Fleaflicker or ESPN league to see your
      roster, the free agents worth adding, a plan for the week and your matchup. Games shows your players and
      their fantasy points once it's added.</p>
    <div style="padding: 0 12px 16px"><button type="button" class="btn" onClick=${onAdd}>Add a league</button></div>
    </div>
    <div class="more-look">
    <h2 class="sh-sec">Appearance<span>this browser</span></h2>
    <${ThemeSwitch} />
    </div>
    <div class="more-server">
    <h2 class="sh-sec">Server</h2>
    <table class="kv"><tbody><tr><th scope="row">Server day</th><td>${dayLabel(status.day)}</td></tr></tbody></table>
    </div>
  </div>`;
}

function Settings({ status, league, onLeague, version, onLogout, onRefresh, running, onAdd, onRemove }) {
  if (!status) return html`<${MoreShape} />`;
  if (!(status.features ? status.features.fantasy : status.league)) return html`<${MoreNoLeague} status=${status} onAdd=${onAdd} />`;
  const teams = status.teams || {};
  const last = status.last || {};
  const rows = [
    ['Server day', dayLabel(status.day)],
    ['Daily plan', `${status.daily ? `${status.daily.lead_min} min before the first game, by ${status.daily.latest}` : '—'}`
      + `${status.daily && status.daily.last ? ` · last ${new Date(status.daily.last).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' })}` : ''}`],
    ['Plan', status.plan_file || 'none saved yet'],
    ['Plan saved', status.plan_saved_at ? clock(status.plan_saved_at) : '—'],
    ...Object.entries(last).map(([step, when]) => [step[0].toUpperCase() + step.slice(1), clock(when)]),
  ];
  if (status.skip_snapshots) rows.push(['Reports', 'scheduled snapshots']);
  // The daily jobs the server runs (scheduled.py), when it runs them: their times and last run.
  for (const job of Object.values(status.scheduled || {})) {
    const times = job.times.map((t) => {
      const [h, m] = t.split(':').map(Number);
      const at = h * 60 + m + (job.shift_min || 0);
      return `${String(Math.floor(at / 60) % 24).padStart(2, '0')}:${String(at % 60).padStart(2, '0')}`;
    }).join(', ');
    rows.push([job.label, `${times} · last ${job.last ? new Date(job.last).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' }) : 'never'}`]);
  }
  if (status.league_file) rows.push(['League', `${status.league_file} (not the platform)`]);
  return html`<div class="more">
    <div class="more-refresh">
    <h2 class="sh-sec">Refresh<span>this league${status.tap_wait_s ? ` · again in ${Math.ceil(status.tap_wait_s / 60)} min` : ''}<span class="pull-hint"> · pull down = Quick</span></span></h2>
    <div class="choices" role="group" aria-label="Refresh">
      ${REFRESHES.map(([mode, label, what, takes]) => html`
        <button type="button" class="choice" disabled=${running} onClick=${() => onRefresh(mode)}>
          <span><span class="name">${label}</span><br /><span class="sub">${what}</span></span>
          <span class="sub">${takes}</span>
        </button>`)}
    </div>
    </div>
    <div class="more-league">
    <h2 class="sh-sec">League</h2>
    <div class="choices" role="group" aria-label="League">
      ${status.leagues.map((name) => html`
        <div class="league-row">
          <button type="button" class="choice" aria-pressed=${name === league} onClick=${() => onLeague(name)}>
            <span><span class="name">${(teams[name] && teams[name].team) || name}</span><br />
            <span class="sub">${name} · ${(teams[name] && teams[name].platform) || ''}</span></span>
            ${name === league && html`<span class="mark">Shown</span>`}
          </button>
          <button type="button" class="btn small remove" onClick=${() => onRemove(name)}
            aria-label=${`Remove ${(teams[name] && teams[name].team) || name}`}>Remove</button>
        </div>`)}
    </div>
    <div style="padding: 10px 12px"><button type="button" class="btn" onClick=${onAdd}>Add a league</button></div>
    </div>
    <div class="more-log">
    <h2 class="sh-sec">Refresh log<span>tap one for its lines</span></h2>
    <${RefreshLog} version=${version} />
    </div>
    <div class="more-look">
    <h2 class="sh-sec">Appearance<span>this browser</span></h2>
    <${ThemeSwitch} />
    </div>
    <div class="more-server">
    <h2 class="sh-sec">Server</h2>
    <table class="kv"><tbody>
      ${rows.map(([k, v]) => html`<tr><th scope="row">${k}</th><td>${v}</td></tr>`)}
    </tbody></table>
    </div>
    <div class="more-device">
    <h2 class="sh-sec">This browser</h2>
    <p class="empty" style="padding-top: 0; padding-bottom: 8px">Your leagues are kept for this browser by a cookie,
      not an account: forget it (or clear this site's cookies) and you'll add them again.</p>
    <div style="padding: 0 12px 16px"><button type="button" class="btn" onClick=${onLogout}>Forget this browser</button></div>
    </div>
  </div>`;
}

function App() {
  const route = useRoute();
  const [league, setLeague] = useState(() => store.get('fh.league') || null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [job, setJob] = useState(null);
  const [now, setNow] = useState(() => new Date());
  const [version, setVersion] = useState(0);     // bumps when a refresh ends: screens re-fetch
  const [adding, setAdding] = useState(false);     // the add-league screen, from the header or Settings
  const wide = useWide();
  const savedAt = useStale();
  const screen = useRef(null);
  const tracking = useRef(null);
  // Another tab starts at its top: one shown at once would keep the last one's place.
  useLayoutEffect(() => { if (screen.current) screen.current.scrollTop = 0; }, [league, route.tab]);
  const statusAsked = useRef(0);    // the newest status request: an older answer is dropped
  // A browser with no league sees only the tabs that need none (status.features); a fantasy tab's
  // link lands on Games. Before the first status: the route as asked (screens wait for it).
  // A server from before features (2026-12-25): a league named is a fantasy league.
  // Before the first status: a browser that had a league is taken to have it still.
  const fantasy = status ? !!(status.features ? status.features.fantasy : status.league) : !!league;
  const tab = !status ? route.tab || (league ? 'roster' : 'games') : (!route.tab || (!fantasy && FANTASY_TABS.has(route.tab)))
    ? (fantasy ? 'roster' : 'games') : route.tab;

  useEffect(() => { if (isMyTeam(tab)) store.set(LAST_KEY, tab); }, [tab]);
  const opening = route.game ? 'games' : tab;       // what shows before the first status
  const holding = opening === 'teams' ? html`<${TeamsHold} league=${league} wide=${wide} />` : opening === 'players' ? html`<${NhlPlayersHold} wide=${wide} />`
    : html`<${TabShape} tab=${opening} wide=${wide} />`;

  // Only the newest request's answer is shown: a poll for the league just left can come back
  // after the switch, and would put its day and freshness under the new league's name.
  const loadStatus = useCallback(async (name) => {
    const asked = ++statusAsked.current;
    try {
      let got;
      try {
        got = await api.status(name || undefined);
      } catch (e) {
        if (e.status !== 404 || !name) throw e;
        if (asked !== statusAsked.current) return;
        got = await api.status();             // a league this browser doesn't have: its first, or none
      }
      if (asked !== statusAsked.current) return;
      setStatus(got);
      store.set('fh.teams', JSON.stringify(Object.fromEntries(Object.entries(got.teams || {}).map(([name, t]) => [name, t.team]))));
      setError(null);
      setNow(new Date());
      if (got.league !== name) { setLeague(got.league); store.set('fh.league', got.league || ''); }
      if (got.job && got.job.mine && tracking.current !== got.job.id) track(got.job);
    } catch (e) {
      if (asked !== statusAsked.current) return;
      // A server from before 2026-12-25 asks a browser with no league to add one: the same as
      // today's no-league status.
      if (e.status === 404 && e.data && e.data.add) {
        setStatus({ league: null, leagues: [], teams: {}, day: null, features: { fantasy: false } });
        setLeague(null); store.set('fh.league', ''); setError(null);
        return;
      }
      setError(e.message);
    }
  }, []);

  // Follow a job to its end: its lines as they come, then the status again.
  const track = useCallback(async (start) => {
    tracking.current = start.id;
    let current = { ...start, lines: start.lines || [] };
    setJob(current);
    setVersion((v) => v + 1);                // the refresh log shows it running
    while (active(current) && tracking.current === start.id) {
      await new Promise((r) => setTimeout(r, JOB_EVERY_MS));
      try {
        const got = await api.job(start.id, current.next || current.lines.length);
        current = { ...got, lines: current.lines.concat(got.lines) };
        setJob(current);
      } catch (e) {
        current = { ...current, state: 'failed', error: e.message };
        setJob(current);
      }
    }
    setVersion((v) => v + 1);
  }, []);

  useEffect(() => {
    loadStatus(league);
    const timer = setInterval(() => loadStatus(league), STATUS_EVERY_MS);
    const onShow = () => { if (document.visibilityState === 'visible') loadStatus(league); };
    document.addEventListener('visibilitychange', onShow);
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', onShow); };
  }, [league]);

  useEffect(() => { if (version) loadStatus(league); }, [version]);

  // The league shown chosen again changes nothing: clearing the status would leave the header
  // and Settings blank until the next status poll, since only a new league reloads it.
  const chooseLeague = (name) => {
    if (name === league) return;
    store.set('fh.league', name); setLeague(name); setStatus(recall(() => api.status(name)));
  };
  const refresh = async (mode) => {
    try {
      track(await api.refresh(league, mode));
    } catch (e) {
      setError(e.message);
    }
  };
  const running = active(job);
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    const on = (e) => refreshRef.current((e.detail && e.detail.mode) || 'quick');
    addEventListener(REFRESH_EVENT, on);
    return () => removeEventListener(REFRESH_EVENT, on);
  }, []);
  const askStatus = () => { setError(null); loadStatus(league); };
  const closeJob = () => { tracking.current = null; setJob(null); };
  // A league added: shown, and its first read and plan followed.
  const added = (name, started) => {
    store.set('fh.league', name);
    forgetAnswers();
    setAdding(false); setError(null); setStatus(null);
    setLeague(name);
    // The league shown added again (this browser's link to it lost, then re-made): the league
    // doesn't change, so nothing else reloads the status just cleared.
    if (name === league) loadStatus(name);
    if (started) track(started);
    location.hash = '#/roster';
  };
  const remove = async (name) => {
    try {
      const got = await api.removeLeague(name);
      forgetAnswers();
      const next = (got.leagues || [])[0] || null;
      store.set('fh.league', next || '');
      setStatus(null);
      setLeague(next);            // none left: the status without one, and only Games
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };
  // Forgotten: the cookie and the saved screens go, so the browser keeps no league data.
  const logout = async () => {
    try { await api.forget(); } catch (_) { /* out of reach: the copy still goes */ }
    try { await caches.delete('fh-data-v1'); } catch (_) { /* no Cache API */ }
    forgetAnswers();
    store.set('fh.league', ''); store.set('fh.teams', '');
    setStatus(null); setLeague(null); setJob(null);
    if (!league) loadStatus(null);  // no league before either: nothing else reloads the status
  };
  // The open pages over the screen, the last on top. Back is the browser's own, so a page leaves the
  // history -- unless the app was opened on it, when there is none to go back to.
  const under = `#/${route.game ? `game/${route.game}/${route.view}` : tab || ''}`;
  const closePage = () => { if (route.depth) history.back(); else location.hash = under; };
  const open = route.pages.length > 0;
  const fromTab = route.game ? 'Game' : (TABS.find(([id]) => id === tab) || [, 'Settings'])[1];
  const page = (nav) => status && route.pages.map((p, i) => {
    const shared = { league, version, wide, nav, onBack: closePage, from: p.from || fromTab, covered: i < route.pages.length - 1 };
    return html`<${Guard} key=${`${p.kind}${p.id}@${p.depth}`}>${p.kind === 'player'
      ? html`<${PlayerPage} ...${shared} id=${p.id} onName=${(name) => { playerNames[p.id] = name.split(' ').slice(1).join(' ') || name; }} />`
      : html`<${TeamPage} ...${shared} team=${p.id} game=${p.game} view=${p.view} />`}</${Guard}>`;
  });
  const pull = usePull(screen, () => refresh('quick'), fantasy && !wide && !route.game && !['games', 'teams', 'players'].includes(tab)
    && !running);

  if (adding) return html`<${AddLeague} onAdded=${added} onCancel=${() => setAdding(false)} />`;
  const openAdd = () => setAdding(true);
  if (wide) {
    // The PC layout: the sidebar, then the header and the screen. Games keeps its list, the chosen
    // game and the goal feed side by side, each scrolling on its own, as the Planner does.
    const games = tab === 'games' || !!route.game;
    const fill = games || tab === 'plan' || tab === 'agents';
    return html`<div class="app wide">
      <${SideMenu} tab=${tab} fantasy=${fantasy} />
      <div class="col" inert=${open}>
        <${Header} status=${status} league=${league} onLeague=${chooseLeague} job=${job} onRefresh=${refresh} now=${now} wide=${wide} tab=${tab} fantasy=${fantasy} onAdd=${openAdd} />
        <${JobStrip} job=${job} onClose=${closeJob} />
        <${StaleBanner} savedAt=${savedAt} />
        ${error && !savedAt && html`<${Problem} onRetry=${status ? null : askStatus}>${error}</${Problem}>`}
        <main class=${`screen ${fill ? 'fill' : ''}`} ref=${screen}>
          <${Guard} key=${`${league}/${games ? 'games' : tab}`}>
          ${!status ? !error && (holding)
            : games ? html`<${Games} league=${league} version=${version} wide selected=${route.game || null} view=${route.view || 'summary'} />`
              : tab === 'settings' ? html`<${Settings} status=${status} league=${league} onLeague=${chooseLeague} version=${version} onLogout=${logout} onRefresh=${refresh} running=${running} onAdd=${openAdd} onRemove=${remove} />`
                : tab === 'agents' ? html`<${Players} league=${league} version=${version} wide />`
                  : tab === 'plan' ? html`<${Plan} league=${league} version=${version} wide />`
                  : tab === 'teams' ? html`<${Teams} league=${league} version=${version} wide />`
                  : tab === 'players' ? html`<${NhlPlayers} league=${league} version=${version} wide />`
                    : tab === 'matchup' ? html`<${Matchup} league=${league} version=${version} wide />`
                      : html`<${Roster} league=${league} version=${version} wide />`}
          </${Guard}>
        </main>
      </div>
      ${page(null)}
    </div>`;
  }
  const tabs = html`<${BottomBar} tab=${tab} fantasy=${fantasy} />`;
  // One game: full screen, as the design's game screens -- no header, no tabs.
  if (route.game && status) {
    return html`<div class="app" inert=${open}><${Guard} key=${`${league}/${route.game}`} on=${route.view}><${Game} league=${league} gameId=${route.game} view=${route.view} /></${Guard}></div>${page(tabs)}`;
  }
  // Games: the app's header with the team selector (the user, 2026-10-20), no pull to refresh.
  if (tab === 'games' && status) {
    return html`<div class="app" inert=${open}>
      <${Header} status=${status} league=${league} onLeague=${chooseLeague} job=${job} onRefresh=${refresh} now=${now} wide=${wide} tab=${tab} fantasy=${fantasy} onAdd=${openAdd} />
      <${JobStrip} job=${job} onClose=${closeJob} />
      <${StaleBanner} savedAt=${savedAt} />
      <${Guard} key=${`${league}/games`}><${Games} league=${league} version=${version} /></${Guard}>
      ${tabs}
    </div>${page(tabs)}`;
  }
  return html`<div class="app" inert=${open}>
    <${Header} status=${status} league=${league} onLeague=${chooseLeague} job=${job} onRefresh=${refresh} now=${now} wide=${wide} tab=${tab} fantasy=${fantasy} onAdd=${openAdd} />
    <${JobStrip} job=${job} onClose=${closeJob} />
    <${StaleBanner} savedAt=${savedAt} />
    ${error && !savedAt && html`<${Problem} onRetry=${status ? null : askStatus}>${error}</${Problem}>`}
    ${fantasy && isMyTeam(tab) && html`<${PageTabs} label="My team" tabs=${MY_TEAM} value=${tab} href=${(id) => `#/${id}`} />`}
    <main class="screen" ref=${screen}>
      ${pull > 0 && html`<div class="pull" style=${`height: ${pull}px`} aria-hidden="true">
        <span>${pull >= PULL_PX ? 'Release to refresh' : 'Pull to refresh'}</span></div>`}
      <${Guard} key=${`${league}/${tab}`}>
      ${!status ? !error && (holding)
        : tab === 'settings'
        ? html`<${Settings} status=${status} league=${league} onLeague=${chooseLeague} version=${version} onLogout=${logout} onRefresh=${refresh} running=${running} onAdd=${openAdd} onRemove=${remove} />`
        : tab === 'teams' ? html`<${Teams} league=${league} version=${version} />`
        : tab === 'players' ? html`<${NhlPlayers} league=${league} version=${version} />`
        : tab === 'roster' && league
          ? html`<${Roster} league=${league} version=${version} />`
          : tab === 'agents' && league
            ? html`<${Players} league=${league} version=${version} />`
            : tab === 'plan' && league
              ? html`<${Plan} league=${league} version=${version} />`
              : tab === 'matchup' && league
                ? html`<${Matchup} league=${league} version=${version} />`
                : html`<${TabShape} tab=${tab} />`}
    </${Guard}></main>
    ${tabs}
  </div>${page(tabs)}`;
}

render(html`<${App} /><${StillLoading} />`, document.getElementById('root'));

if ('serviceWorker' in navigator) {
  // A new version's worker takes over (it skips waiting) while this page shows the old files:
  // reload once, so an update shows on the first open after it rather than the second.
  if (navigator.serviceWorker.controller) {
    let reloaded = false;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (!reloaded) { reloaded = true; location.reload(); }
    });
  }
  navigator.serviceWorker.register('sw.js').catch(() => { /* the app works without it */ });
}
