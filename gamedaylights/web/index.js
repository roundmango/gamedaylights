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
// Brightness of the look that's on the lights now (each theme keeps its own; the Plex looks share one)
let thbDragging = false;
$('thb').oninput = (e) => { thbDragging = true; thbLabel(+e.target.value); };
$('thb').onchange = async (e) => {
  const k = S && S.theme_cur; if (!k) return;
  await act('theme_brightness', {theme: k, v: +e.target.value / 100});
  thbDragging = false; load();
};
function thbLabel(pct) {
  const k = S && S.theme_cur, name = k === 'poster' ? 'Plex poster looks' : (S.themes[k] || 'This theme');
  $('thblabel').textContent = `Brightness for ${name}: ${pct}%`;
}
$('musichue').onchange = async (e) => { await act('settings', {music_hue: e.target.value}); load(); };
$('vzalbum').onchange = async (e) => { await act('settings', {viz_album: e.target.checked}); load(); };
$('thhue').onchange = async (e) => { await act('settings', {theme_hue: e.target.checked}); load(); };

// ---- Dance to music: the phone's mic listens, and sends loudness + a beat count to the lights ----
let mic = null;
$('dance').onclick = () => (mic ? micStop() : micStart());

async function micStart() {
  if (!window.isSecureContext || !navigator.mediaDevices) {
    toast('The microphone only works over https: open this page at its https address.'); return;
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}});
  } catch (e) { toast('No microphone: ' + e.message); return; }
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const an = ctx.createAnalyser();
  an.fftSize = 2048; an.smoothingTimeConstant = 0.5; an.minDecibels = -90; an.maxDecibels = -20;
  ctx.createMediaStreamSource(stream).connect(an);
  const freq = new Uint8Array(an.frequencyBinCount), wave = new Float32Array(an.fftSize);
  const hz = ctx.sampleRate / an.fftSize, lo = Math.max(1, Math.round(40 / hz)), hi = Math.max(lo + 1, Math.round(160 / hz));
  let avg = 0, lastBeat = 0, beat = 0, peak = 0.02, lastSend = 0, lock = null;
  // 8 bands, log-spaced 50 Hz .. 10 kHz, each scaled to its own recent range (so the hi-hats move as much as the bass)
  const NB = 8, edges = [...Array(NB + 1)].map((_, i) => Math.max(1, Math.round(50 * Math.pow(200, i / NB) / hz)));
  const bmax = new Array(NB).fill(0.3), bmin = new Array(NB).fill(0.1);
  try { lock = await navigator.wakeLock.request('screen'); } catch (e) { /* the screen may sleep: keep it on */ }
  const tick = () => {
    an.getByteFrequencyData(freq);
    let bass = 0;
    for (let i = lo; i <= hi; i++) bass += freq[i];
    bass /= (hi - lo + 1) * 255;
    an.getFloatTimeDomainData(wave);
    let rms = 0;
    for (const v of wave) rms += v * v;
    rms = Math.sqrt(rms / wave.length);
    peak = Math.max(rms, peak * 0.998, 0.005);   // follows the room's volume, so quiet music still moves
    const now = performance.now();
    let hit = false;
    if (bass > avg * 1.25 + 0.02 && now - lastBeat > 280) { beat++; lastBeat = now; hit = true; }   // a kick / bass hit
    avg = avg * 0.94 + bass * 0.06;
    const bands = [];
    for (let b = 0; b < NB; b++) {
      let v = 0, n = 0;
      for (let i = edges[b]; i < Math.max(edges[b] + 1, edges[b + 1]); i++) { v = Math.max(v, freq[i] || 0); n++; }
      v /= 255;
      bmax[b] = Math.max(v, bmax[b] * 0.997, bmin[b] + 0.15);
      bmin[b] = Math.min(v, bmin[b] + 0.0008);
      bands.push(Math.round(Math.max(0, Math.min(1, (v - bmin[b]) / (bmax[b] - bmin[b]))) ** 1.5 * 100) / 100);
    }
    if (hit || now - lastSend > 50) {
      lastSend = now;
      api('mic', {loud: Math.min(1, rms / peak), beat, bands}).catch(() => {});
    }
  };
  mic = {stream, ctx, lock, timer: setInterval(tick, 25)};
  $('dance').textContent = 'Stop dancing'; $('dance').classList.add('on');
}

function micStop() {
  if (!mic) return;
  clearInterval(mic.timer);
  mic.stream.getTracks().forEach((t) => t.stop());
  mic.ctx.close();
  if (mic.lock) mic.lock.release().catch(() => {});
  mic = null;
  $('dance').textContent = 'Dance to music'; $('dance').classList.remove('on');
}
document.addEventListener('visibilitychange', () => { if (document.hidden) micStop(); });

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
  if (!$('vizs').children.length && S.visualizers) {
    for (const [k, n] of Object.entries(S.visualizers)) {
      const b = document.createElement('button'); b.id = 'vz_' + k; b.textContent = n;
      b.onclick = async () => { await act('settings', {viz: k}); load(); };
      $('vizs').appendChild(b);
    }
  }
  for (const b of $('vizs').children) b.classList.toggle('on', b.id === 'vz_' + S.viz);
  $('vzalbumrow').classList.toggle('hidden', !S.airplay);
  $('musichuerow').classList.toggle('hidden', !S.has_hue);
  if (document.activeElement !== $('musichue')) $('musichue').value = S.music_hue || 'off';
  $('vzalbum').checked = !!S.viz_album;
  const np = S.now_playing;
  $('np').classList.toggle('hidden', !np);
  if (np) {
    const key = np.title + '|' + np.art;
    if ($('np').dataset.key !== key) { $('np').dataset.key = key; $('npart').src = np.art ? 'api/airplay/art?t=' + encodeURIComponent(key) : ''; }
    $('npart').classList.toggle('hidden', !np.art);
    $('nptitle').textContent = np.title;
    $('npartist').textContent = [np.artist, np.album].filter(Boolean).join(' · ');
    $('npcols').innerHTML = np.colours.map((c) => `<span class=swatch style="background:${c}"></span>`).join('');
  }
  $('thhuerow').classList.toggle('hidden', !S.has_hue);
  $('thhue').checked = !!S.theme_hue;
  const tk = S.theme_cur;
  $('thbrow').classList.toggle('hidden', !tk);
  if (tk && !thbDragging) {
    const pct = Math.round(100 * ((S.theme_brightness || {})[tk] ?? 1));
    $('thb').value = pct; thbLabel(pct);
  }
  $('dancenote').textContent = !S.theme ? 'Pick a look above first: that\'s what dances to the music.'
    : S.dancing && !mic ? 'Dancing to music from AirPlay.'
    : S.airplay && !mic ? 'AirPlay music to "Tree" (along with your speakers) and the tree becomes a music visualizer. No AirPlay? This phone\'s microphone works too.'
    : mic ? (S.dancing ? 'Dancing. Keep this page open near the speaker.' : 'Listening...')
    : 'Uses this phone\'s microphone: the tree becomes a music visualizer, bass to treble round the tree. Keep this page open near the speaker. '
      + 'Only sound levels leave the phone, and only to your lights.';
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
