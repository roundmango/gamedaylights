// Game page: status, delay calibration, themes, test buttons.
let S = null, hist = [], delay = 40, dragging = false, themesBuilt = false, testsBuilt = '';
const sl = $('sl');

function fmt(c, p) {
  if (c == null) return '--:--';
  c = Math.max(0, c);
  const m = Math.floor(c / 60), x = Math.floor(c % 60);
  const pl = S ? S.period_label : 'Q';
  return pl + (p > (S ? S.periods : 4) ? 'OT' : p) + '  ' + m + ':' + String(x).padStart(2, '0');
}

// Game clock as it was at time t, from the clock samples the server took (runs between samples;
// down for most sports, up for soccer).
function clockAt(t) {
  const up = S && S.clock_up, dir = up ? -1 : 1;
  let e = null, n = null;
  for (const h of hist) { if (h.t <= t) e = h; else n = n || h; }
  if (!e) return null;
  let run = false;
  if (n) run = n.p === e.p && dir * (e.c - n.c) > 0;
  else { const i = hist.indexOf(e), pr = hist[i - 1]; run = pr && pr.p === e.p && dir * (pr.c - e.c) > 0; }
  let c = e.c;
  if (run) { c = e.c - dir * (t - e.t); if (n) c = up ? Math.min(c, n.c) : Math.max(c, n.c); }
  return fmt(c, e.p);
}

function draw() {
  $('clk').textContent = hist.length ? clockAt(Date.now() / 1000 - delay) : 'No live clock';
  $('delay').textContent = Math.round(delay) + 's';
  if (!dragging) sl.value = delay;
}

const setDelay = (v) => api('delay', {key: S.delay_key, v});
sl.addEventListener('input', () => { dragging = true; delay = +sl.value; draw(); });
sl.addEventListener('change', async () => { dragging = false; await setDelay(+sl.value); });
async function nudge(d) { delay = Math.max(0, delay + d); draw(); await setDelay(delay); }
$('minus').onclick = () => nudge(-1);
$('plus').onclick = () => nudge(1);

$('tap').onclick = async () => { const j = await act('tap'); if (j && j.msg) $('cal').textContent = j.msg; load(); };
$('saw').onclick = async () => { await act('saw'); load(); };
$('stop').onclick = () => act('stop');
$('demo').onclick = () => act('demo');
$('th_shuffle').onclick = () => theme('shuffle');
$('th_off').onclick = () => theme('off');

async function theme(v) { await act('theme', {v}); load(); }
$('thhue').onchange = async (e) => { await act('settings', {theme_hue: e.target.checked}); load(); };
$('music').onchange = async (e) => { await act('settings', {music: e.target.value || null}); load(); };

let teamInfo = {};
async function loadTeamInfo(keys) {
  const leagues = [...new Set(keys.map((k) => k.split(':')[0]))];
  for (const l of leagues) {
    if (teamInfo['_' + l]) continue;
    try { for (const t of (await api('teams?league=' + l)).teams) teamInfo[t.key] = t; teamInfo['_' + l] = 1; } catch (e) {}
  }
}

async function load() {
  S = await api('status');
  if (!dragging) delay = S.delay;
  $('delaynote').textContent = (S.delay_team ? `TV delay for ${S.delay_team}` : 'TV delay') + '. Saved when you let go of the slider.';
  const now = Date.now() / 1000;
  hist = (S.hist || []).map((h) => ({t: now - h[0], c: h[1], p: h[2]}));
  const g = S.game;
  renderBoard(g);
  $('calcard').classList.toggle('hidden', !S.tap_label);   // sports without tap calibration
  if (S.tap_label) $('tap').textContent = S.tap_label;
  if (S.cal) $('cal').textContent = S.cal; else $('cal').textContent = S.tap_help;
  $('last').textContent = S.last_score ? `Last score ${S.last_score}, ${S.ago}s ago on the live feed. Tap "I saw the score" when you see it on TV.`
    : 'Tap "I saw the score" the moment a score happens on your TV. The delay is set from when the live feed had it.';
  renderAway();

  await loadTeamInfo(S.teams);
  renderBoard(g);
  $('myteams').innerHTML = S.teams.length ? S.teams.map((k, i) => {
    const t = teamInfo[k] || {abbr: k.split(':')[1], logo: ''};
    return `<span class=chip>${t.logo ? `<img src="${esc(t.logo)}" alt="">` : ''}${i + 1}. ${esc(t.name || t.abbr)}</span>`;
  }).join('') : '<span class=note>No teams picked yet.</span>';

  // test buttons for the leagues you follow
  const leagues = [...new Set(S.teams.map((k) => k.split(':')[0]))];
  if (!leagues.length) leagues.push('nfl');
  const sig = leagues.join(',');
  if (testsBuilt !== sig) {
    const box = $('tests'); box.innerHTML = '';
    for (const l of leagues) for (const [kind, label] of S.test_buttons[l] || []) {
      const b = document.createElement('button');
      b.textContent = (leagues.length > 1 ? (S.league_names[l] || l) + ': ' : '') + label;
      b.onclick = () => act('play', {league: l, kind});
      box.appendChild(b);
    }
    for (const [kind, label] of [['win', 'Win (2 min)']]) {
      const b = document.createElement('button'); b.textContent = label;
      b.onclick = () => act('play', {league: leagues[0], kind}); box.appendChild(b);
    }
    testsBuilt = sig;
  }

  $('themecard').classList.toggle('hidden', !S.has_pixels);
  if (!themesBuilt && S.has_pixels) {
    for (const [k, n] of Object.entries(S.themes)) {
      const b = document.createElement('button'); b.id = 'th_' + k; b.textContent = n; b.onclick = () => theme(k);
      $('themes').appendChild(b);
    }
    themesBuilt = true;
  }
  $('thhuerow').classList.toggle('hidden', !S.has_hue);
  $('thhue').checked = !!S.theme_hue;
  $('musicrow').classList.toggle('hidden', !(S.sonos && S.sonos.length));
  const ms = $('music');
  if (S.sonos && ms.options.length !== S.sonos.length + 1) {
    ms.length = 1;
    for (const d of S.sonos) { const o = document.createElement('option'); o.value = d.id; o.textContent = d.name; ms.appendChild(o); }
  }
  ms.value = S.music || '';
  $('musicnow').textContent = !S.music ? 'The look pulses along while that speaker plays music (not TV sound).'
    : !S.theme ? 'Pick a look above: that\'s what dances.'
    : S.music_now ? 'Dancing to ' + S.music_now : 'Waiting for music (TV sound doesn\'t count).';
  for (const b of document.querySelectorAll('[id^=th_]')) b.classList.remove('on');
  const el = $('th_' + (S.theme || 'off')); if (el) el.classList.add('on');
  $('thnow').textContent = S.theme ? 'On now: ' + (S.theme_now || 'waiting for the game to end') + (S.theme === 'shuffle' ? ' (shuffling)' : '')
    : 'Pick a look. It stays on until you change it; game days take over and it comes back after.';
}

setInterval(draw, 200);
load(); setInterval(load, 3000);
setInterval(() => drawPreview($('preview')), 100);

// Away from home / not watching: skip a game, or pause everything (no game lights, no themes) for a while.
const when = (t) => new Date(t * 1000).toLocaleString([], Object.assign({weekday: 'short', hour: 'numeric', minute: '2-digit'},
  t * 1000 - Date.now() > 6 * 86400e3 ? {month: 'short', day: 'numeric'} : {}));   // a date when it's more than a week off
let pauseOpen = false;
function renderAway() {
  const msg = $('awaymsg'), box = $('awaybtns');
  const g = S.next_game, btn = (label, fn, cls = '') => {
    const b = document.createElement('button'); b.textContent = label; if (cls) b.className = cls;
    b.onclick = () => fn().then(load); return b;
  };
  box.innerHTML = '';
  if (S.paused_until) {
    msg.innerHTML = S.paused_until === -1 ? '<b>Paused.</b> No game lights or themes until you turn them back on.'
      : `<b>Paused until ${esc(when(S.paused_until))}.</b> No game lights or themes until then.`;
    pauseOpen = false;
    box.appendChild(btn('Turn back on', () => act('resume'), 'go'));
    return;
  }
  const skipping = g && S.skipped === g.id;
  msg.innerHTML = skipping ? `<b>Skipping ${esc(g.abbr)} vs ${esc(g.opp_abbr)}</b> (${esc(when(g.start))}).`
    : g ? (S.game ? 'Not watching tonight?' : `Not watching ${esc(g.abbr)} vs ${esc(g.opp_abbr)}?`) : 'Game lights are on.';
  if (skipping) box.appendChild(btn('Light up this game after all', () => act('unmute'), 'go'));
  else if (g) box.appendChild(btn(S.game ? 'Lights off for this game' : 'Skip this game', () => act('skip'), 'warn'));
  const d = document.createElement('details'); d.className = 'pause'; d.open = pauseOpen;
  d.ontoggle = () => (pauseOpen = d.open);   // the page refreshes every few seconds: keep it open
  d.innerHTML = '<summary>Away? Pause everything</summary><div class=grid2></div>';
  for (const [label, hours] of [['1 day', 24], ['3 days', 72], ['1 week', 168], ['Until I turn it back on', null]]) {
    d.querySelector('.grid2').appendChild(btn(label, () => api('pause', {hours})));
  }
  box.appendChild(d);
}

// The scoreboard card: both teams' logos and the score during a game, else what's next.
function teamBadge(key, abbr) {
  const t = teamInfo[key] || {};
  return `<div class=side>${t.logo ? `<img src="${esc(t.logo)}" alt="">` : `<span class=abbr>${esc(abbr)}</span>`}<small>${esc(abbr)}</small></div>`;
}
function renderBoard(g) {
  const live = $('live'), info = $('boardinfo'), score = $('score'), note = $('game');
  if (g) {
    const on = g.state === 'in';
    live.textContent = on ? '\u25CF LIVE \u00B7 ' + g.clock : g.clock;
    live.className = on ? 'live' : '';
    info.textContent = 'TV +' + Math.round(delay) + 's';
    score.innerHTML = teamBadge(g.team, g.abbr) + `<div class=nums>${g.us}<span>\u2013</span>${g.them}</div>` + teamBadge(g.opp, g.opp_abbr);
    score.classList.remove('hidden');
    note.textContent = S.playing ? 'On the lights: ' + S.playing : (S.last_score ? `Last: ${S.last_score}` : 'Lights on in team colours');
    return;
  }
  live.textContent = S.paused_until ? 'PAUSED' : 'NO GAME RIGHT NOW'; live.className = '';
  info.textContent = '';
  score.classList.add('hidden');
  const n = S.next_game;
  note.textContent = S.playing ? 'Playing: ' + S.playing
    : n ? `Next: ${n.abbr} vs ${n.opp_abbr}, ${when(n.start)}` : (S.theme_now ? 'On the lights: ' + S.theme_now : 'Nothing on the lights');
}
