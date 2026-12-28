// The plan server's API (Server/server.py), same origin as the app. Every call but the jobs' and
// the leagues' takes ?league=; this browser's cookie rides along (auth.py) and names its leagues.

export class ApiError extends Error {
  constructor(status, detail, data) {
    super(detail);
    this.status = status;
    this.data = data || {};       // the server's detail when it is an object: {add}, {needs_cookies}
  }
}

// A failure that may pass -- no connection, the server in trouble -- and says nothing against what a
// screen already shows, unlike "no plan yet" or "no such player".
export const passing = (error) => !error.status || error.status >= 500;

// Whether the last data shown came from the app's saved copy (the server out of reach): every
// listener hears the time it was saved, or null once an answer comes from the server again.
const staleListeners = new Set();
export function onStale(listener) {
  staleListeners.add(listener);
  return () => staleListeners.delete(listener);
}

// The last answer to every question asked since the app was opened, by its address (so by league,
// week and day too), for a screen to show at once while it asks again (step 1 of the design
// canvas's Loading states page). In memory only: gone with the page, and with forgetAnswers().
const KEEP_ANSWERS = 80;                      // the oldest goes first: a player's page is 15 kB
const KEEP_MS = 3 * 3600 * 1000;              // older than this is another day's: not worth a flash
const LIVE_KEEP_MS = 60 * 1000;               // a live score older than this misleads
const answers = new Map();
let generation = 0;                           // an answer asked for before a forget is not kept after it
let addressing = false;                       // a call only says its address, asks nothing
function addressOf(ask) {
  addressing = true;
  try { return ask(); } finally { addressing = false; }
}
function keep(address, data) {
  answers.delete(address);
  answers.set(address, { data, at: Date.now() });
  if (answers.size > KEEP_ANSWERS) answers.delete(answers.keys().next().value);
}
// All of them, or those whose address `which` says yes to.
export function forgetAnswers(which = () => true) {
  for (const address of [...answers.keys()]) if (which(address)) answers.delete(address);
  generation += 1;
}
// The answers kept to the addresses matching `pattern`, {data, at}, the newest first.
export const answersTo = (pattern) => [...answers].filter(([address, a]) => pattern.test(address) && Date.now() - a.at <= KEEP_MS)
  .map(([, a]) => a).reverse();
// `data` stands as the answer to `ask`: a change's own reply says what the screen now shows.
export const remember = (ask, data) => keep(addressOf(ask), data);

// What `ask` (() => api.roster(league), say) answered last, or null. `live(data)`: whether it shows
// a game under way.
export function recall(ask, live = () => false) {
  const hit = answers.get(addressOf(ask));
  if (!hit) return null;
  const age = Date.now() - hit.at;
  return age > KEEP_MS || (age > LIVE_KEEP_MS && live(hit.data)) ? null : hit.data;
}

function call(method, path, options = {}) {
  const params = new URLSearchParams(options.query || {});
  if (options.league) params.set('league', options.league);
  const query = params.toString();
  const address = path + (query ? `?${query}` : '');
  if (addressing) return address;
  if (method !== 'GET') return request(method, address, options);
  const asked = generation;
  return request(method, address, options).then((data) => {
    if (asked === generation) keep(address, data);
    return data;
  });
}

const GIVE_UP_MS = 45 * 1000;                 // a read no answer has come to by then has failed

async function request(method, address, { body }) {
  let response;
  const stop = new AbortController();
  const timer = method === 'GET' ? setTimeout(() => stop.abort(), GIVE_UP_MS) : null;
  try {
    response = await fetch(address, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store',
      signal: stop.signal,
    });
  } catch (error) {
    throw new ApiError(0, stop.signal.aborted ? 'The server took too long to answer' : "Can't reach the server");
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok) {
    let detail = response.status >= 500 ? `The server had a problem (${response.status})` : `${response.status} ${response.statusText}`;
    let extra = null;
    try {
      const data = await response.json();
      if (data && typeof data.detail === 'string') detail = data.detail;
      else if (data && data.detail && typeof data.detail === 'object') {
        extra = data.detail;
        detail = typeof extra.detail === 'string' ? extra.detail : JSON.stringify(extra);
      }
    } catch (_) { /* not JSON */ }
    throw new ApiError(response.status, detail, extra);
  }
  const savedAt = response.headers.get('X-Saved-At');
  staleListeners.forEach((listener) => listener(savedAt));
  return response.json();
}

export const api = {
  forget: () => call('POST', '/forget', { body: {} }),
  leagues: () => call('GET', '/leagues'),
  // {url, espn_s2?, swid?} -> the league's teams and settings; a 401 with needs_cookies: a private ESPN league.
  previewLeague: (body) => call('POST', '/leagues/preview', { body }),
  addLeague: (body) => call('POST', '/leagues', { body }),
  removeLeague: (name) => call('DELETE', `/leagues/${encodeURIComponent(name)}`),
  status: (league) => call('GET', '/status', { league }),
  refresh: (league, mode) => call('POST', '/refresh', { league, body: { mode } }),
  job: (id, after = 0) => call('GET', `/jobs/${encodeURIComponent(id)}`, { query: { after } }),
  jobs: () => call('GET', '/jobs'),
  roster: (league) => call('GET', '/roster', { league }),
  players: (league) => call('GET', '/players', { league }),
  // One player's page: his id in the database, or the NHL's (the Games screens').
  player: (league, id) => call('GET', `/player/${id}`, { league }),
  // One team's page, by its abbreviation.
  team: (league, abbr) => call('GET', `/team/${abbr}`, { league }),
  // Every team: standings, stats with ranks, this week's and next week's games.
  teams: (league) => call('GET', '/teams', { league }),
  // Every NHL player: his season and last 10 games, and who holds him in the league.
  nhlPlayers: (league) => call('GET', '/nhl-players', { league }),
  tonight: (league) => call('GET', '/tonight', { league }),
  suggestions: (league, week) => call('GET', '/suggestions', { league, query: { week } }),
  pick: (league, body) => call('POST', '/choices/pick', { league, body }),
  together: (league, body) => call('POST', '/choices/together', { league, body }),
  // show: a week plan's label, drawn over your week (the Plan tab's chips).
  week: (league, week, show) => call('GET', '/week', { league, query: { week, ...(show ? { show } : {}) } }),
  picker: (league, week, day, occupant, slot) => call('GET', '/week/picker',
    { league, query: { week, day, slot, ...(occupant ? { occupant } : {}) } }),
  drops: (league, week, day, add, occupant) => call('GET', '/week/drops',
    { league, query: { week, day, add, ...(occupant ? { occupant } : {}) } }),
  weekEdit: (league, body) => call('POST', '/week/edit', { league, body }),
  games: (league, date) => call('GET', '/games', { league, query: date ? { date } : {} }),
  gamesWeek: (league) => call('GET', '/games/week', { league }),
  goals: (league) => call('GET', '/goals', { league }),
  game: (league, id) => call('GET', `/games/${id}`, { league }),
  lines: (league, id) => call('GET', `/games/${id}/lines`, { league }),
  matchup: (league) => call('GET', '/matchup', { league }),
  matchupPlayers: (league) => call('GET', '/matchup/players', { league }),
};
