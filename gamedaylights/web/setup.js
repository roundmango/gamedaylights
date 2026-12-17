// Setup wizard: lights -> teams -> TV delay -> done. Every change is saved straight away.
const STEPS = ['lights', 'teams', 'delay', 'done'];
let cfg = null, devStatus = {}, league = null, teams = {}, hueLights = {};

function go(i) {
  STEPS.forEach((s, j) => $('step-' + s).classList.toggle('hidden', j !== i));
  [...$('steps').children].forEach((d, j) => d.classList.toggle('done', j <= i));
  history.replaceState(null, '', '#' + STEPS[i]);
  [...$('settabs').children].forEach((b, j) => b.classList.toggle('on', j === i));
  if (STEPS[i] === 'teams') showTeams();
  if (STEPS[i] === 'done') summary();
  window.scrollTo(0, 0);
}
document.querySelectorAll('[data-next]').forEach((b) => (b.onclick = () => go(+b.dataset.next)));

async function loadConfig() { cfg = await api('config'); }
async function loadStatus() {
  try { const s = await api('status'); devStatus = Object.fromEntries(s.devices.map((d) => [d.id, d])); } catch (e) {}
}

// ---------- lights ----------
const TYPE_NAMES = {twinkly: 'Twinkly', wled: 'WLED', hue: 'Hue bridge', nanoleaf: 'Nanoleaf', govee: 'Govee', homeassistant: 'Home Assistant', preview: 'On-screen preview', sonos: 'Sonos speaker', syncbox: 'Hue Sync Box'};
const SCENE_TYPES = ['hue', 'govee', 'homeassistant', 'sonos', 'syncbox'];   // no per-LED test pattern for these

async function scan() {
  $('found').innerHTML = '<div class=note style="margin:10px 0">Looking for lights...</div>';
  $('rescan').disabled = true;
  await api('scan', {});
  let r;
  do { await new Promise((ok) => setTimeout(ok, 700)); r = await api('scan'); } while (r.running);
  $('rescan').disabled = false;
  renderFound(r.found);
}

function renderFound(found) {
  const added = new Set(cfg.devices.map((d) => d.type + '|' + d.host));
  const list = found.filter((f) => !added.has(f.type + '|' + f.host));
  if (!list.length) {
    $('found').innerHTML = `<div class=note style="margin:10px 0">${found.length ? 'Everything found is added.' : 'Nothing found on the network.'}</div>`;
    return;
  }
  $('found').innerHTML = '';
  for (const f of list) {
    const el = document.createElement('div'); el.className = 'dev';
    el.innerHTML = `<div class=head><b>${esc(f.name)}</b><button class=small>Add</button></div>
      <div class=note>${esc(TYPE_NAMES[f.type])} · ${esc(f.host)}${f.leds ? ' · ' + f.leds + ' LEDs' : ''}${f.error ? ' · not answering' : ''}</div>`;
    el.querySelector('button').onclick = () => addDevice({type: f.type, host: f.host, name: f.name});
    $('found').appendChild(el);
  }
}

async function addDevice(d) {
  try { await api('devices/add', d); } catch (e) { return toast(e.message); }
  await loadConfig(); renderDevices(); scanRender();
  setTimeout(async () => { await loadStatus(); renderDevices(); }, 2500);
}
async function scanRender() { const r = await api('scan'); renderFound(r.found); }

$('rescan').onclick = scan;
$('manualadd').onclick = async () => {
  const host = $('manual').value.trim(); if (!host) return;
  try { const {device} = await api('probe', {host}); await addDevice({type: device.type, host: device.host || host, name: device.name}); $('manual').value = ''; }
  catch (e) { toast(e.message); }
};
$('addpreview').onclick = () => addDevice({type: 'preview'});

async function update(id, fields) {
  try { await api('devices/update', Object.assign({id}, fields)); await loadConfig(); } catch (e) { toast(e.message); }
}

function renderDevices() {
  const box = $('devices');
  if (!cfg.devices.length) { box.innerHTML = '<div class=note>Nothing yet.</div>'; return; }
  box.innerHTML = '';
  for (const d of cfg.devices) {
    const st = devStatus[d.id];
    const el = document.createElement('div'); el.className = 'dev';
    const dot = !st ? '' : st.ok ? 'ok' : 'bad';
    const info = st ? (st.ok ? (st.leds ? st.leds + ' LEDs' : (st.type === 'hue' || st.type === 'homeassistant') ? `${st.team_lights} team, ${st.flash_lights} flash light(s)${st.tv_lights ? `, ${st.tv_lights} TV backlight(s)` : ''}` : st.type === 'govee' ? (st.role === 'flash' ? 'flashes on scores' : 'team colours') : 'connected') : (st.error || 'not connected')) : '';
    el.innerHTML = `<div class=head><span class="dot ${dot}"></span><b>${esc(d.name || st?.name || TYPE_NAMES[d.type])}</b>
        ${!SCENE_TYPES.includes(d.type) ? '<button class="small test">Test</button>' : ''}<button class="small warn rm">Remove</button></div>
      <div class=note>${esc(TYPE_NAMES[d.type])}${d.host ? ' · ' + esc(d.host) : ''}${info ? ' · ' + esc(info) : ''}</div>
      <div class=body></div>`;
    el.querySelector('.rm').onclick = async () => { await api('devices/remove', {id: d.id}); await loadConfig(); renderDevices(); scanRender(); };
    const t = el.querySelector('.test'); if (t) t.onclick = () => act('devices/test', {id: d.id});
    const body = el.querySelector('.body');
    if (d.type === 'hue') hueBody(d, body);
    else if (d.type === 'homeassistant') haBody(d, body);
    else if (d.type === 'govee') goveeBody(d, body);
    else if (d.type === 'nanoleaf') nanoleafBody(d, body);
    else if (d.type === 'sonos') sonosBody(d, body);
    else if (d.type === 'syncbox') syncboxBody(d, body);
    else pixelBody(d, body);
    box.appendChild(el);
  }
}

function pixelBody(d, body) {
  const lay = d.layout || {};
  const mapped = d.type === 'twinkly' && !lay.override;
  body.innerHTML = `
    <label class=note style="display:block;margin-top:8px">Brightness <input type=range min=10 max=100 value="${Math.round((d.brightness ?? 1) * 100)}" class=bri></label>
    ${d.type === 'twinkly' ? `<label class=check><input type=checkbox class=mapped ${mapped ? 'checked' : ''}> Use the shape mapped in the Twinkly app</label>` : ''}
    <div class="row lay ${mapped ? 'hidden' : ''}"><select class=shape>
      <option value=strip ${(lay.turns ?? 0) === 1 ? 'selected' : ''}>A straight strip (roofline, shelf)</option>
      <option value=tree ${(lay.turns ?? 0) !== 1 ? 'selected' : ''}>Wound round a tree</option></select>
      <label class=check style="margin:0;white-space:nowrap"><input type=checkbox class=rev ${lay.reverse ? 'checked' : ''}> Reverse</label></div>`;
  body.querySelector('.bri').onchange = (e) => update(d.id, {brightness: e.target.value / 100});
  const layout = () => {
    const tree = body.querySelector('.shape').value === 'tree';
    const l = {reverse: body.querySelector('.rev').checked};
    if (!tree) l.turns = 1; else if (d.type === 'preview') l.turns = 7;
    const m = body.querySelector('.mapped'); if (m && !m.checked) l.override = true;
    if (m) body.querySelector('.lay').classList.toggle('hidden', m.checked);
    update(d.id, {layout: l});
  };
  body.querySelector('.shape').onchange = layout;
  body.querySelector('.rev').onchange = layout;
  const m = body.querySelector('.mapped'); if (m) m.onchange = layout;
}

// Hue bridge / Nanoleaf: press (or hold) a button on the device, then the server asks for a key for 60 s.
function pairBody(d, body, help) {
  body.innerHTML = `<div class=note style="margin-top:8px">${help}</div>
    <button class="go pair" style="font-size:17px;padding:13px">Pair</button>`;
  body.querySelector('.pair').onclick = async (e) => {
    e.target.disabled = true;
    try { toast((await api('pair', {id: d.id})).msg); } catch (err) { e.target.disabled = false; return toast(err.message); }
    let j;
    do { await new Promise((ok) => setTimeout(ok, 1500)); j = await api('pair?id=' + d.id); } while (j.state === 'waiting');
    toast(j.msg);
    await loadConfig(); renderDevices();
  };
}

function nanoleafBody(d, body) {
  if (!d.paired) return pairBody(d, body, 'Hold the power button on the Nanoleaf controller for 5-7 seconds until the lights flash, then tap Pair (within a minute).');
  body.innerHTML = `<label class=note style="display:block;margin-top:8px">Brightness <input type=range min=10 max=100 value="${Math.round((d.brightness ?? 1) * 100)}" class=bri></label>
    <div class=note>Each panel is one light; effects sweep across them by their position on the wall.</div>`;
  body.querySelector('.bri').onchange = (e) => update(d.id, {brightness: e.target.value / 100});
}

function sonosBody(d, body) {
  body.innerHTML = `<label class=check style="margin-top:8px"><input type=checkbox class=on ${cfg.sound.on ? 'checked' : ''}> Play sounds on game day</label>
    <label class=note style="display:block;margin-top:8px">Sound volume <input type=range min=5 max=100 value="${d.volume ?? 40}" class=vol></label>
    <button class="small ghost" style="margin-top:6px">Play a test sound</button><div class="note res" style="margin-top:6px"></div>
    <div class=note>Which sound for which moment: Sounds, on the More tab.</div>`;
  body.querySelector('.on').onchange = async (e) => { await api('sound', {on: e.target.checked}); await loadConfig(); };
  body.querySelector('.vol').onchange = (e) => update(d.id, {volume: +e.target.value});
  const res = body.querySelector('.res');
  body.querySelector('button').onclick = async () => {
    res.textContent = 'Playing...';
    try { const j = await api('sound/test', {ref: 'horn', speaker: d.id}); res.textContent = j.msg || 'Played.'; }
    catch (e) { res.textContent = e.message; }
  };
}

function syncboxBody(d, body) {
  if (!d.paired) return pairBody(d, body, 'Hold the button on the front of the Sync Box for 3 seconds, until it blinks green, then tap Pair (within a minute).');
  const when = d.when || 'big';
  body.innerHTML = `<div class=note style="margin:8px 0">On a score it pauses syncing so the lights behind the TV can celebrate in team colours, then syncing carries on. Set those lights to <b>TV backlight</b> under your Hue bridge.</div>
    <div class=light style="border:0"><span>Celebrate on</span><select>
      <option value=big ${when === 'big' ? 'selected' : ''}>Big scores and wins</option>
      <option value=scores ${when === 'scores' ? 'selected' : ''}>Every score</option></select></div>`;
  body.querySelector('select').onchange = (e) => update(d.id, {when: e.target.value});
}

function goveeBody(d, body) {
  const role = d.role || 'team';
  body.innerHTML = `<div class=note style="margin:8px 0">Needs <b>LAN Control</b> switched on for this light in the Govee app (device settings).</div>
    <div class=light style="border:0"><span>Use it for</span><select>
      <option value=team ${role === 'team' ? 'selected' : ''}>Team colours</option>
      <option value=flash ${role === 'flash' ? 'selected' : ''}>Flash on scores</option></select></div>`;
  body.querySelector('select').onchange = (e) => update(d.id, {role: e.target.value});
}

// Home Assistant media players that play the game-day sounds.
function haSpeakers(d, body) {
  const box = document.createElement('div');
  box.innerHTML = `<h3 style="margin:14px 0 4px">Speakers for sounds</h3><div class=note>Tick the speakers that play the horn, whistle and so on. <b>Plays over the TV</b> ones dip what's on for the sound; the others stop what's playing.</div>
    <label class=note style="display:block;margin-top:8px">Sound volume <input type=range min=5 max=100 value="${d.volume ?? 40}" class=vol></label>
    <div class=spk><div class=note>Loading speakers...</div></div>`;
  body.appendChild(box);
  box.querySelector('.vol').onchange = (e) => update(d.id, {volume: +e.target.value});
  const list = box.querySelector('.spk');
  api('speakers?id=' + d.id).then(({speakers}) => {
    if (!speakers.length) { list.innerHTML = '<div class=note>No speakers in Home Assistant.</div>'; return; }
    list.innerHTML = '';
    let room = null;
    for (const s of speakers) {
      if (s.room !== room) { room = s.room; const h = document.createElement('div'); h.className = 'note'; h.style.marginTop = '8px'; h.textContent = room || 'No room'; list.appendChild(h); }
      const row = document.createElement('label'); row.className = 'light';
      row.innerHTML = `<input type=checkbox ${s.on ? 'checked' : ''}><span>${esc(s.name)} <span class=note>${s.announce ? '(plays over the TV)' : '(stops what\'s playing)'}</span></span>`;
      row.querySelector('input').onchange = (e) => {
        s.on = e.target.checked;
        update(d.id, {speakers: speakers.filter((x) => x.on).map((x) => x.id)}).then(renderSound);
      };
      list.appendChild(row);
    }
  }).catch((e) => (list.innerHTML = `<div class=note>Couldn't load speakers: ${esc(e.message)}</div>`));
}

function hueBody(d, body, intro) {
  if (!d.paired) return pairBody(d, body, 'Press the round button on top of the Hue bridge, then tap Pair (within a minute).');
  body.innerHTML = `${intro || ''}${d.type === 'hue' ? `<label class=note style="display:block;margin-top:8px">Brightness (games, scores and music) <input type=range min=10 max=100 value="${Math.round((d.brightness ?? 1) * 100)}" class=bri></label>` : ''}<div class=note style="margin:8px 0">For each light: <b>Team colours</b> = team colours during the game and effects on scores. <b>Flash on scores</b> = left alone, quick flash when your team scores (if it's on).${d.type === 'hue' ? ` <b>TV backlight</b> = a strip behind the TV: left alone (or syncing with the picture), the full celebration on scores. With Hue Sync running, add your Sync Box so it can pause syncing for it.` : ''}</div><div class=lights><div class=note>Loading lights...</div></div>`;
  const box = body.querySelector('.lights');
  const bri = body.querySelector('.bri'); if (bri) bri.onchange = (e) => update(d.id, {brightness: e.target.value / 100});
  const show = (lights) => {
    box.innerHTML = '';
    let room = null;
    for (const l of lights) {
      if (l.room !== room) { room = l.room; const h = document.createElement('div'); h.className = 'note'; h.style.marginTop = '8px'; h.textContent = room || 'No room'; box.appendChild(h); }
      const row = document.createElement('div'); row.className = 'light';
      row.innerHTML = `<span>${esc(l.name)}${l.gradient ? ' <span class=note>(gradient)</span>' : ''}${l.group ? ' <span class=note>(group)</span>' : ''}${l.sync ? ' <span class=note>(Hue Sync)</span>' : ''}${!l.color ? ' <span class=note>(no colour)</span>' : ''}</span>
        <button class="small ghost blink">Blink</button>
        <select>${['none', 'team', 'flash'].concat(d.type === 'hue' ? ['tv'] : []).map((r) => `<option value=${r} ${l.role === r ? 'selected' : ''} ${r !== 'none' && !l.color ? 'disabled' : ''}>${{none: 'Not used', team: 'Team colours', flash: 'Flash on scores', tv: 'TV backlight'}[r]}</option>`).join('')}</select>`;
      row.querySelector('.blink').onclick = () => act('identify', {id: d.id, light: l.id});
      row.querySelector('select').onchange = (e) => {
        l.role = e.target.value;
        const roles = Object.fromEntries(lights.filter((x) => x.role !== 'none').map((x) => [x.id, x.role]));
        update(d.id, {lights: roles});
      };
      box.appendChild(row);
    }
  };
  if (hueLights[d.id]) return show(hueLights[d.id]);
  api('lights?id=' + d.id).then((j) => { hueLights[d.id] = j.lights; show(j.lights); })
    .catch((e) => (box.innerHTML = `<div class=note>Couldn't load lights: ${esc(e.message)}</div>`));
}

// ---------- teams ----------
// League picker (grouped by sport) + a search box: college football alone has ~140 teams.
function buildLeaguePicker() {
  const box = $('leaguetabs');
  if (box.children.length) return;
  box.style.display = 'flex'; box.style.flexWrap = 'wrap';
  const sel = document.createElement('select'); sel.id = 'leaguesel'; sel.style.flex = '1 1 160px';
  const sports = [...new Set(cfg.leagues.map((l) => l.sport))];
  for (const sp of sports) {
    const g = document.createElement('optgroup'); g.label = sp;
    for (const l of cfg.leagues.filter((x) => x.sport === sp)) {
      const o = document.createElement('option'); o.value = l.id; o.textContent = l.name; g.appendChild(o);
    }
    sel.appendChild(g);
  }
  sel.onchange = () => { league = sel.value; $('teamsearch').value = ''; showTeams(); };
  const q = document.createElement('input'); q.type = 'text'; q.id = 'teamsearch'; q.placeholder = 'Search teams';
  q.style.flex = '1 1 140px';
  q.oninput = () => renderGrid();
  box.appendChild(sel); box.appendChild(q);
}

const leagueName = (id) => (cfg.leagues.find((l) => l.id === id) || {name: id}).name;

async function showTeams() {
  $('opp').checked = cfg.celebrate_opp;
  $('flags').checked = !!cfg.flags;
  buildLeaguePicker();
  league = league || (cfg.teams[0] || 'nfl').split(':')[0];
  $('leaguesel').value = league;
  for (const l of new Set([league, ...cfg.teams.map((k) => k.split(':')[0])])) {
    if (!teams[l]) {
      if (l === league) $('teamgrid').innerHTML = '<div class=note>Loading teams...</div>';
      try { teams[l] = (await api('teams?league=' + encodeURIComponent(l))).teams; } catch (e) { $('teamgrid').innerHTML = `<div class=note>Couldn't load teams (${esc(e.message)}). Is the internet reachable?</div>`; return; }
    }
  }
  renderPicked();
  renderGrid();
}

function renderGrid() {
  const q = ($('teamsearch').value || '').trim().toLowerCase();
  const grid = $('teamgrid'); grid.innerHTML = '';
  const list = (teams[league] || []).filter((t) => !q || t.name.toLowerCase().includes(q) || t.abbr.toLowerCase().includes(q));
  if (!list.length) { grid.innerHTML = '<div class=note>No teams match.</div>'; return; }
  for (const t of list) {
    const i = cfg.teams.indexOf(t.key);
    const el = document.createElement('div'); el.className = 'team' + (i >= 0 ? ' on' : ''); el.title = t.name;
    el.innerHTML = `${i >= 0 ? `<span class=rank>${i + 1}</span>` : ''}<img src="${esc(t.logo)}" alt="" loading=lazy><div>${esc(t.abbr)}</div>`;
    el.onclick = () => saveTeams(i >= 0 ? cfg.teams.filter((k) => k !== t.key) : cfg.teams.concat([t.key]));
    grid.appendChild(el);
  }
}

const teamByKey = (k) => (teams[k.split(':')[0]] || []).find((t) => t.key === k) || {abbr: k, name: k, logo: ''};

function renderPicked() {
  const box = $('picked');
  if (!cfg.teams.length) { box.innerHTML = '<span class=note>None yet.</span>'; return; }
  box.innerHTML = '';
  cfg.teams.forEach((k, i) => {
    const t = teamByKey(k);
    const c = document.createElement('span'); c.className = 'chip';
    c.innerHTML = `${t.logo ? `<img src="${esc(t.logo)}" alt="">` : ''}${i + 1}. ${esc(t.name)} <span class=note>${esc(leagueName(k.split(':')[0]))}</span>
      ${i > 0 ? '<button class=up title="Higher priority">↑</button>' : ''}<button class=x title=Remove>✕</button>`;
    c.querySelector('.x').onclick = () => saveTeams(cfg.teams.filter((x) => x !== k));
    const up = c.querySelector('.up');
    if (up) up.onclick = () => { const a = cfg.teams.slice(); [a[i - 1], a[i]] = [a[i], a[i - 1]]; saveTeams(a); };
    const row = document.createElement('div'); row.className = 'teamrow';
    row.appendChild(c); row.appendChild(teamSettings(k, t));
    box.appendChild(row);
  });
}

// Per-team settings: all game or just wins, which lights, how you watch (its own TV delay), win length.
const TEAM_DEFAULTS = {mode: 'all', devices: null, watch: null, win: 'full'};
function teamSettings(k, t) {
  const ts = Object.assign({}, TEAM_DEFAULTS, (cfg.team_settings || {})[k]);
  const det = document.createElement('details'); det.className = 'teamset';
  const save = async (fields) => {
    const j = await api('team', Object.assign({key: k}, fields));
    cfg.team_settings = cfg.team_settings || {}; cfg.team_settings[k] = j.team;
    det.querySelector('summary').textContent = summary(j.team);
  };
  const summary = (s) => [s.mode === 'wins' ? 'Wins only' : 'Whole game',
    s.devices ? `${s.devices.length} light${s.devices.length === 1 ? '' : 's'}` : 'All lights',
    s.watch ? cfg.presets[s.watch].label : 'Usual TV delay'].join(' · ');
  const opt = (v, cur, label) => `<option value=${v} ${v === cur ? 'selected' : ''}>${esc(label)}</option>`;
  det.innerHTML = `<summary>${esc(summary(ts))}</summary>
    <label>Lights for the ${esc(t.name)}<select class=mode>
      ${opt('all', ts.mode, 'Whole game: team colours, every score, win')}
      ${opt('wins', ts.mode, 'Wins only: just a celebration at the end')}</select></label>
    <label>Win celebration<select class=win>
      ${opt('full', ts.win, 'Full (2 minutes)')}${opt('short', ts.win, 'Short (10 seconds)')}</select></label>
    <label>How you watch them<select class=watch>
      <option value="" ${ts.watch ? '' : 'selected'}>Same as everything else</option>
      ${Object.entries(cfg.presets).map(([v, p]) => opt(v, ts.watch, p.label)).join('')}</select></label>
    <div class=note>Which lights</div><div class=devs></div>`;
  det.querySelector('.mode').onchange = (e) => save({mode: e.target.value});
  det.querySelector('.win').onchange = (e) => save({win: e.target.value});
  det.querySelector('.watch').onchange = (e) => save({watch: e.target.value || null});
  const devs = det.querySelector('.devs');
  if (!cfg.devices.length) devs.innerHTML = '<span class=note>Add lights first.</span>';
  for (const d of cfg.devices) {
    const l = document.createElement('label'); l.className = 'check';
    l.innerHTML = `<input type=checkbox ${!ts.devices || ts.devices.includes(d.id) ? 'checked' : ''}> ${esc(d.name || d.host)}`;
    l.querySelector('input').onchange = () => {
      const on = [...devs.querySelectorAll('input')].map((x, j) => x.checked && cfg.devices[j].id).filter(Boolean);
      save({devices: on.length === cfg.devices.length ? null : on});
    };
    devs.appendChild(l);
  }
  return det;
}

async function saveTeams(list) {
  cfg.teams = list;
  await api('teams', {teams: list});
  renderPicked(); renderGrid();
}
$('opp').onchange = (e) => api('settings', {celebrate_opp: e.target.checked});
$('flags').onchange = (e) => api('settings', {flags: e.target.checked});

// ---------- delay ----------
function renderPresets() {
  const box = $('presets'); box.innerHTML = '';
  for (const [k, p] of Object.entries(cfg.presets)) {
    const b = document.createElement('button'); b.className = 'preset' + (cfg.delay_preset === k ? ' on' : '');
    b.innerHTML = `${esc(p.label)}<small>about ${p.delay} seconds behind live</small>`;
    b.onclick = async () => { await api('settings', {delay_preset: k}); await loadConfig(); renderPresets(); };
    box.appendChild(b);
  }
}

// ---------- done ----------
async function summary() {
  for (const l of new Set(cfg.teams.map((k) => k.split(':')[0]))) {
    if (!teams[l]) try { teams[l] = (await api('teams?league=' + l)).teams; } catch (e) {}
  }
  const n = cfg.devices.length;
  const t = cfg.teams.map((k) => teamByKey(k).name).join(', ');
  const p = cfg.delay_preset ? cfg.presets[cfg.delay_preset].label : null;
  $('summary').innerHTML = [
    n ? `${n} light device${n > 1 ? 's' : ''} added.` : '<b>No lights added yet</b> (you can come back to this page any time).',
    t ? `Teams: ${esc(t)}.` : '<b>No teams picked yet.</b>',
    p ? `Watching on: ${esc(p)} (${cfg.delay.default}s delay to start with).` : `TV delay: ${cfg.delay.default}s to start with.`,
  ].join('<br>');
  $('pregame').value = cfg.pregame_minutes;
  renderSound();
  renderPlex();
}
// ---------- sounds ----------
let snd = null;
async function renderSound() {
  try { snd = await api('sounds'); } catch (e) { return; }
  const has = cfg.devices.some((d) => d.type === 'sonos' || (d.type === 'homeassistant' && (d.speakers || []).length));
  $('soundbody').classList.toggle('hidden', !has);
  $('soundnote').classList.toggle('hidden', has);
  if (!has) return;
  const sc = cfg.sound;
  $('soundon').checked = !!sc.on;
  $('soundurl').value = sc.url || '';
  $('soundurl').placeholder = snd.auto_url ? `Automatic: ${snd.auto_url}` : 'Automatic';
  const options = (cur, extra) => [...extra,
    ...Object.entries(snd.builtin).map(([k, l]) => [k, l]),
    ...snd.custom.map((n) => ['custom/' + n, 'Yours: ' + n]),
    ['none', 'No sound']].map(([v, l]) => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(l)}</option>`).join('');
  const row = (label, cur, extra, save) => {
    const el = document.createElement('div'); el.className = 'light';
    el.innerHTML = `<span>${esc(label)}</span><span class=ctl><select>${options(cur, extra)}</select> <button class="small ghost">▶</button></span>`;
    const sel = el.querySelector('select');
    sel.onchange = () => save(sel.value);
    el.querySelector('button').onclick = () => {
      const v = sel.value === '' ? null : sel.value;
      if (v && v !== 'none') act('sound/test', {ref: v}); };
    return el;
  };
  const cats = $('soundcats'); cats.innerHTML = '';
  for (const [k, c] of Object.entries(snd.categories)) {
    cats.appendChild(row(c.label, (sc.sounds || {})[k] || c.default || 'none', [], async (v) => {
      const s = Object.assign({}, sc.sounds, {[k]: v}); await api('sound', {sounds: s}); await loadConfig(); }));
  }
  $('soundcustom').innerHTML = snd.custom.map((n) => `<div class=light><span>${esc(n)}</span><button class="small warn" data-del="${esc(n)}">Delete</button></div>`).join('');
  $('soundcustom').querySelectorAll('[data-del]').forEach((b) => (b.onclick = async () => {
    await api('sound/delete', {name: b.dataset.del}); renderSound(); }));
  const tb = $('soundteams'); tb.innerHTML = '';
  for (const key of cfg.teams) {
    const t = teamByKey(key);
    for (const [k, label] of [['big', 'big scores'], ['win', 'wins']]) {
      tb.appendChild(row(`${t.name || key}: ${label}`, ((sc.team || {})[key] || {})[k] || '', [['', 'Same as above']], async (v) => {
        const tm = Object.assign({}, sc.team); tm[key] = Object.assign({}, tm[key], {[k]: v || undefined});
        if (!v) delete tm[key][k];
        await api('sound', {team: tm}); await loadConfig(); }));
    }
  }
}
$('soundon').onchange = async (e) => { await api('sound', {on: e.target.checked}); await loadConfig(); };
$('soundurl').onchange = async (e) => { await api('sound', {url: e.target.value}); await loadConfig(); toast('Saved'); };
$('soundup').onclick = async () => {
  const f = $('soundfile').files[0];
  if (!f) return toast('Pick a sound file first');
  const r = await fetch('api/sound/upload?name=' + encodeURIComponent(f.name), {method: 'POST', body: f});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) return toast(j.error || 'Upload failed');
  toast('Uploaded ' + f.name); $('soundfile').value = ''; renderSound();
};

$('pregame').onchange = (e) => api('settings', {pregame_minutes: Math.max(0, +e.target.value || 0)});
$('finish').onclick = async () => { await api('settings', {setup_done: true}); location.href = './'; };

// ---------- start ----------
(async () => {
  await loadConfig();
  await loadStatus();
  $('home').classList.toggle('hidden', !cfg.setup_done);
  // Set up already: this is the settings page (tabs, one Done button) rather than the first-run wizard.
  document.body.classList.toggle('edit', !!cfg.setup_done);
  if (cfg.setup_done) { $('title').textContent = 'Settings'; document.title = 'GamedayLights settings'; }
  document.querySelectorAll('[data-tab]').forEach((b) => (b.onclick = () => go(+b.dataset.tab)));
  renderDevices(); renderPresets();
  const i = STEPS.indexOf(location.hash.slice(1));
  go(i >= 0 ? i : 0);
  window.addEventListener('hashchange', () => { const j = STEPS.indexOf(location.hash.slice(1)); if (j >= 0) go(j); });
  scan();
  setInterval(async () => {
    const before = JSON.stringify(devStatus);
    await loadStatus();
    if (JSON.stringify(devStatus) !== before && !document.activeElement?.matches('input,select')) renderDevices();
  }, 4000);
})();

// Home Assistant: lights paired to HA itself (Zigbee, Z-Wave, Matter ...). In the add-on it needs nothing;
// elsewhere a long-lived access token. Then the same role picker as Hue.
function haBody(d, body) {
  if (d.paired) {
    hueBody(d, body, `<div class=note style="margin-top:8px">Lights go through Home Assistant's radio, which is slower than lights on your network: they get team colours and flashes, not animations.</div>`);
    return haSpeakers(d, body);
  }
  body.innerHTML = `<div class=note style="margin:8px 0">In Home Assistant, open your profile (bottom left), <b>Security</b> tab, <b>Long-lived access tokens</b>, <b>Create token</b>, and paste it here.</div>
    <div class=row><input type=password class=tok placeholder="Access token" autocomplete=off><button class="small go save">Save</button></div>`;
  body.querySelector('.save').onclick = async () => {
    try { await api('devices/token', {id: d.id, token: body.querySelector('.tok').value}); toast('Connected to Home Assistant'); }
    catch (e) { return toast(e.message); }
    await loadConfig(); renderDevices();
  };
}

// ---------- Plex ----------
function plexStatus(p) {
  const sw = (p.colours || []).map((c) => `<span class=swatch style="background:${c}"></span>`).join('');
  let msg;
  if (p.error) msg = esc(p.error);
  else if (!p.enabled) msg = 'Off.';
  else if (p.state === 'paused') msg = `Paused: <b>${esc(p.title)}</b>. Intermission on the tree until you play again. ${sw}`;
  else if (p.state === 'matching') msg = `Now matching: <b>${esc(p.title)}</b> (${esc(p.motion)}, round the tree every ${esc(p.period)} s) ${sw}${p.waiting ? '<br>A game is on: its lights win until it ends.' : ''}`;
  else msg = 'On. Waiting for you to press play' + (p.others ? ` (ignoring ${p.others} other stream${p.others > 1 ? 's' : ''})` : '') + '.';
  $('plexstatus').innerHTML = msg;
  const now = p.players_now || [];
  $('plexnow').innerHTML = now.length ? '<div class=note style="margin-top:8px">Playing now (tick to use only that one):</div>' + now.map((x, i) =>
    `<label class=check><input type=checkbox data-i=${i} ${x.on ? 'checked' : ''}> ${esc(x.title)} (${esc(x.product)}, ${esc(x.address)})</label>`).join('') : '';
  $('plexnow').querySelectorAll('input').forEach((c) => (c.onchange = () => {
    const x = now[c.dataset.i], list = (cfg.plex.players || []).filter((v) => v !== x.address);
    savePlex({players: c.checked ? list.concat([x.address]) : list});
  }));
}
async function renderPlex() {
  const p = cfg.plex || {};
  $('plexon').checked = !!p.enabled;
  $('plexurl').value = p.url || '';
  $('plextoken').value = '';
  $('plextoken').placeholder = p.token_set ? 'Saved (type a new one to change it)' : 'Paste your X-Plex-Token';
  $('plexusers').value = (p.users || ['1']).join(', ');
  $('plexplayers').value = (p.players || []).join(', ');
  $('seerrurl').value = p.seerr_url || '';
  $('seerrkey').value = ''; $('seerrkey').placeholder = p.seerr_key_set ? 'Saved (type a new one to change it)' : 'Paste the API key';
  $('tmdbkey').value = ''; $('tmdbkey').placeholder = p.tmdb_key_set ? 'Saved (type a new one to change it)' : 'Paste the API key';
  try { plexStatus((await api('status')).plex); } catch (e) {}
}
async function savePlex(fields) {
  try { plexStatus(await api('plex', fields)); await loadConfig(); renderPlex(); toast('Saved'); }
  catch (e) { toast(e.message); }
}
$('plexon').onchange = (e) => savePlex({enabled: e.target.checked});
$('plexurl').onchange = (e) => savePlex({url: e.target.value});
$('plextoken').onchange = (e) => { if (e.target.value.trim()) savePlex({token: e.target.value.trim()}); };
$('plexusers').onchange = (e) => savePlex({users: e.target.value});
$('plexplayers').onchange = (e) => savePlex({players: e.target.value});
$('seerrurl').onchange = (e) => savePlex({seerr_url: e.target.value});
$('seerrkey').onchange = (e) => { if (e.target.value.trim()) savePlex({seerr_key: e.target.value.trim()}); };
$('tmdbkey').onchange = (e) => { if (e.target.value.trim()) savePlex({tmdb_key: e.target.value.trim()}); };
setInterval(() => { if (!$('step-done').classList.contains('hidden')) api('status').then((s) => plexStatus(s.plex)).catch(() => {}); }, 10000);
