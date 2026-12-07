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
  $('game').textContent = g ? `${g.abbr} ${g.us} - ${g.them} ${g.opp_abbr}  (${g.clock})` + (S.playing ? '  ·  ' + S.playing : '')
    : (S.playing ? 'Playing: ' + S.playing : 'No game right now');
  $('calcard').classList.toggle('hidden', !S.tap_label);   // sports without tap calibration
  if (S.tap_label) $('tap').textContent = S.tap_label;
  if (S.cal) $('cal').textContent = S.cal; else $('cal').textContent = S.tap_help;
  $('last').textContent = S.last_score ? `Last score ${S.last_score}, ${S.ago}s ago on the live feed. Tap the green button when you see it on TV.`
    : 'Tap the green button the moment a score happens on your TV.';
  $('mute').textContent = S.muted ? 'Lights back on for this game' : 'Lights off for this game';
  $('mute').onclick = () => act(S.muted ? 'unmute' : 'mute').then(load);

  await loadTeamInfo(S.teams);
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
  for (const b of document.querySelectorAll('[id^=th_]')) b.classList.remove('on');
  const el = $('th_' + (S.theme || 'off')); if (el) el.classList.add('on');
  $('thnow').textContent = S.theme ? 'On now: ' + (S.theme_now || 'waiting for the game to end') + (S.theme === 'shuffle' ? ' (shuffling)' : '')
    : 'Pick a look. It stays on until you change it; game days take over and it comes back after.';
}

setInterval(draw, 200);
load(); setInterval(load, 3000);
setInterval(() => drawPreview($('preview')), 100);
