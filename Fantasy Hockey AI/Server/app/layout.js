// The PC layout (plan: the Fantasy Hockey PC design canvas): a window at least WIDE_PX wide gets
// the sidebar, wide tables and side panels instead of sheets; narrower ones keep the phone layout.
import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.mjs';
import { api, recall, passing } from './api.js';

export const WIDE_PX = 1024;

// A refresh asked for from inside a screen (NoPlan's button); App runs it like a tap in Settings.
export const REFRESH_EVENT = 'fh:refresh';
export function askRefresh(mode = 'quick') {
  dispatchEvent(new CustomEvent(REFRESH_EVENT, { detail: { mode } }));
}

// A screen's empty state before the day's first plan: the header has no refresh buttons.
export function NoPlan() {
  return html`<div class="empty">No plan saved for today yet.
    <br /><button type="button" class="btn primary small" style="margin-top: 10px" onClick=${() => askRefresh('quick')}>Make a plan</button>
    <span class="dim pull-hint"> or pull down</span></div>`;
}
// Whether the window is wide enough for the PC layout (or `px` wide), following it as the window is
// resized.
export function useWide(px = WIDE_PX) {
  const media = typeof matchMedia === 'function' ? matchMedia(`(min-width: ${px}px)`) : null;
  const [wide, setWide] = useState(() => !!media && media.matches);
  useEffect(() => {
    if (!media) return undefined;
    const on = () => setWide(media.matches);
    media.addEventListener('change', on);
    on();
    return () => media.removeEventListener('change', on);
  }, []);
  return wide;
}

// What a screen shows: [data, error, retry] of `ask` (() => api.roster(league)), asked again when `deps`
// change. The last answer to the same question shows at once, until the new one takes its place;
// a failure that may pass leaves it standing, with `error` beside it.
export function useAnswer(ask, deps) {
  const [got, setGot] = useState(() => ({ data: recall(ask), error: null }));
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let gone = false;
    setGot((g) => ({ data: recall(ask) || g.data, error: null }));
    ask().then((data) => { if (!gone) setGot({ data, error: null }); })
      .catch((error) => { if (!gone) setGot((g) => ({ data: passing(error) ? g.data : null, error })); });
    return () => { gone = true; };
  }, [...deps, tries]);
  return [got.data, got.error, () => setTries((n) => n + 1)];
}

// GET /tonight's answer {date, players: {id: {game, line}}} -- the players you and your opponent hold --
// for `ids`, null while there is none: read again while any of them has a game to finish. No ids, no calls.
const TONIGHT_EVERY_MS = 30000;
export const gameOver = (game) => ['OVER', 'OFF', 'FINAL'].includes(game.state);
export function useTonight(league, ids) {
  const [got, setGot] = useState(null);
  const key = ids.join();
  useEffect(() => {
    setGot(null);
    if (!key) return undefined;
    let gone = false, timer = null;
    const read = async () => {
      let again = true;
      try {
        const answer = await api.tonight(league);
        if (!gone) setGot(answer);
        again = ids.some((id) => { const his = answer.players[id]; return his && his.game && !gameOver(his.game); });
      } catch (_) { /* the projections stay; asked again */ }
      if (!gone && again) timer = setTimeout(read, TONIGHT_EVERY_MS);
    };
    read();
    return () => { gone = true; clearTimeout(timer); };
  }, [league, key]);
  return got;
}

// Esc runs `onEscape` while `active` (a panel, menu or page that is open): the one opened last only,
// so a player's page over an open panel closes first and leaves the panel.
const escapes = [];
export function useEscape(active, onEscape) {
  const latest = useRef(onEscape);
  latest.current = onEscape;
  useEffect(() => {
    if (!active) return undefined;
    const mine = {};
    escapes.push(mine);
    const on = (e) => { if (e.key === 'Escape' && !e.defaultPrevented && escapes[escapes.length - 1] === mine) { e.preventDefault(); latest.current(); } };
    document.addEventListener('keydown', on);
    return () => { document.removeEventListener('keydown', on); escapes.splice(escapes.indexOf(mine), 1); };
  }, [active]);
}

// Another address in place of this one: no step for Back (a tab or view of the page that is open).
export function replaceHash(hash) {
  history.replaceState(history.state, '', hash);
  dispatchEvent(new Event('hashchange'));
}

// "2026-10-31" as a local date (a date, not a moment: no time zone shift).
export function dateOf(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}

// A day picker's name for a day: Today, Tomorrow, else the day of the week.
export function dayName(entry, week) {
  if (entry.state === 'today') return 'Today';
  const today = week.find((d) => d.state === 'today');
  if (today && dateOf(entry.date) - dateOf(today.date) === 86400000) return 'Tomorrow';
  return dateOf(entry.date).toLocaleDateString('en-US', { weekday: 'long' });
}

export const shortDay = (iso) => dateOf(iso).toLocaleDateString('en-US', { weekday: 'short' });

// The fantasy week's day picker (Roster, Games): `week` [{date, state: final|today|ahead}], `day`
// 'today' or a date. The button shows the day; when not `active` (Roster's Season), its label
// calls `onActivate` and only the arrow opens the list. Each day shows Final / Live / To play and
// `right(d)` -> [text, class]; `unavailable(d)`: why it can't be picked, or null.
export function DayPicker({ week, day, onDay, right, active = true, onActivate, unavailable = () => null }) {
  const [open, setOpen] = useState(false);
  useEscape(open, () => setOpen(false));
  const current = week.find((d) => (day === 'today' ? d.state === 'today' : d.date === day)) || week.find((d) => d.state === 'today');
  return html`<div class="day-pick">
    <div class=${`day-btn ${active ? 'on' : ''}`}>
      <button type="button" aria-pressed=${active}
        onClick=${() => (active ? setOpen(!open) : onActivate())}>${current ? dayName(current, week) : 'Today'}</button>
      <button type="button" class="arrow" aria-haspopup="listbox" aria-expanded=${open} aria-label="Choose a day"
        onClick=${() => setOpen(!open)}><svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"></path></svg></button>
    </div>
    ${open && html`<div class="day-scrim" aria-hidden="true" onClick=${() => setOpen(false)}></div>
      <div class="day-list" role="listbox" aria-label="Day">
        ${week.map((d) => {
          const on = active && current && d.date === current.date;
          const why = unavailable(d);
          const [text, cls] = right(d);
          return html`<button type="button" role="option" aria-selected=${on} class=${on ? 'on' : ''}
            disabled=${!!why} title=${why || undefined}
            onClick=${() => { setOpen(false); onDay(d.state === 'today' ? 'today' : d.date); }}>
            <span class="what"><span class="nm">${dayName(d, week)}</span>
              <span class=${`st ${d.state === 'today' ? 'you' : ''}`}>${d.state === 'final' ? 'Final' : d.state === 'today' ? 'Live' : 'To play'}</span></span>
            <span class=${`pts ${cls || ''}`}>${text}</span>
          </button>`;
        })}
      </div>`}
  </div>`;
}
