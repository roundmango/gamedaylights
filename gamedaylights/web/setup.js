// Setup wizard: lights -> teams -> TV delay -> done. Every change is saved straight away.
const STEPS = ['lights', 'teams', 'delay', 'done'];
let cfg = null, devStatus = {}, league = null, teams = {}, hueLights = {};

function go(i) {
  STEPS.forEach((s, j) => $('step-' + s).classList.toggle('hidden', j !== i));
  [...$('steps').children].forEach((d, j) => d.classList.toggle('done', j <= i));
  history.replaceState(null, '', '#' + STEPS[i]);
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
const TYPE_NAMES = {twinkly: 'Twinkly', wled: 'WLED', hue: 'Hue bridge', preview: 'On-screen preview'};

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
  try { const {device} = await api('probe', {host}); await addDevice({type: device.type, host, name: device.name}); $('manual').value = ''; }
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
    const info = st ? (st.ok ? (st.leds ? st.leds + ' LEDs' : st.type === 'hue' ? `${st.team_lights} team, ${st.flash_lights} flash light(s)` : 'connected') : (st.error || 'not connected')) : '';
    el.innerHTML = `<div class=head><span class="dot ${dot}"></span><b>${esc(d.name || st?.name || TYPE_NAMES[d.type])}</b>
        ${d.type !== 'hue' ? '<button class="small test">Test</button>' : ''}<button class="small warn rm">Remove</button></div>
      <div class=note>${esc(TYPE_NAMES[d.type])}${d.host ? ' · ' + esc(d.host) : ''}${info ? ' · ' + esc(info) : ''}</div>
      <div class=body></div>`;
    el.querySelector('.rm').onclick = async () => { await api('devices/remove', {id: d.id}); await loadConfig(); renderDevices(); scanRender(); };
    const t = el.querySelector('.test'); if (t) t.onclick = () => act('devices/test', {id: d.id});
    const body = el.querySelector('.body');
    if (d.type === 'hue') hueBody(d, body); else pixelBody(d, body);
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

function hueBody(d, body) {
  if (!d.paired) {
    body.innerHTML = `<div class=note style="margin-top:8px">Press the round button on top of the Hue bridge, then tap Pair (within a minute).</div>
      <button class="go pair" style="font-size:17px;padding:13px">Pair</button>`;
    body.querySelector('.pair').onclick = async (e) => {
      e.target.disabled = true;
      try { toast((await api('hue/pair', {id: d.id})).msg); } catch (err) { e.target.disabled = false; return toast(err.message); }
      let j;
      do { await new Promise((ok) => setTimeout(ok, 1500)); j = await api('hue/pair?id=' + d.id); } while (j.state === 'waiting');
      toast(j.msg);
      await loadConfig(); renderDevices();
    };
    return;
  }
  body.innerHTML = `<div class=note style="margin:8px 0">For each light: <b>Team colours</b> = team colours during the game and effects on scores. <b>Flash on scores</b> = left alone, quick flash when your team scores (if it's on).</div><div class=lights><div class=note>Loading lights...</div></div>`;
  const box = body.querySelector('.lights');
  const show = (lights) => {
    box.innerHTML = '';
    let room = null;
    for (const l of lights) {
      if (l.room !== room) { room = l.room; const h = document.createElement('div'); h.className = 'note'; h.style.marginTop = '8px'; h.textContent = room || 'No room'; box.appendChild(h); }
      const row = document.createElement('div'); row.className = 'light';
      row.innerHTML = `<span>${esc(l.name)}${l.gradient ? ' <span class=note>(gradient)</span>' : ''}</span>
        <button class="small ghost blink">Blink</button>
        <select>${['none', 'team', 'flash'].map((r) => `<option value=${r} ${l.role === r ? 'selected' : ''} ${r !== 'none' && !l.color ? 'disabled' : ''}>${{none: 'Not used', team: 'Team colours', flash: 'Flash on scores'}[r]}</option>`).join('')}</select>`;
      row.querySelector('.blink').onclick = () => act('hue/identify', {id: d.id, light: l.id});
      row.querySelector('select').onchange = (e) => {
        l.role = e.target.value;
        const roles = Object.fromEntries(lights.filter((x) => x.role !== 'none').map((x) => [x.id, x.role]));
        update(d.id, {lights: roles});
      };
      box.appendChild(row);
    }
  };
  if (hueLights[d.id]) return show(hueLights[d.id]);
  api('hue/lights?id=' + d.id).then((j) => { hueLights[d.id] = j.lights; show(j.lights); })
    .catch((e) => (box.innerHTML = `<div class=note>Couldn't load lights: ${esc(e.message)}</div>`));
}

// ---------- teams ----------
async function showTeams() {
  $('opp').checked = cfg.celebrate_opp;
  const tabs = $('leaguetabs');
  if (!tabs.children.length) {
    for (const l of cfg.leagues) {
      const b = document.createElement('button'); b.textContent = l.name; b.dataset.l = l.id;
      b.onclick = () => { league = l.id; showTeams(); };
      tabs.appendChild(b);
    }
  }
  league = league || (cfg.teams[0] || 'nfl').split(':')[0];
  for (const b of tabs.children) b.classList.toggle('on', b.dataset.l === league);
  for (const l of new Set([league, ...cfg.teams.map((k) => k.split(':')[0])])) {
    if (!teams[l]) {
      try { teams[l] = (await api('teams?league=' + l)).teams; } catch (e) { $('teamgrid').innerHTML = `<div class=note>Couldn't load teams (${esc(e.message)}). Is the internet reachable?</div>`; return; }
    }
  }
  renderPicked();
  const grid = $('teamgrid'); grid.innerHTML = '';
  for (const t of teams[league]) {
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
    c.innerHTML = `${t.logo ? `<img src="${esc(t.logo)}" alt="">` : ''}${i + 1}. ${esc(t.name)} <span class=note>${esc(k.split(':')[0].toUpperCase())}</span>
      ${i > 0 ? '<button class=up title="Higher priority">↑</button>' : ''}<button class=x title=Remove>✕</button>`;
    c.querySelector('.x').onclick = () => saveTeams(cfg.teams.filter((x) => x !== k));
    const up = c.querySelector('.up');
    if (up) up.onclick = () => { const a = cfg.teams.slice(); [a[i - 1], a[i]] = [a[i], a[i - 1]]; saveTeams(a); };
    box.appendChild(c);
  });
}

async function saveTeams(list) {
  cfg.teams = list;
  await api('teams', {teams: list});
  showTeams();
}
$('opp').onchange = (e) => api('settings', {celebrate_opp: e.target.checked});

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
}
$('pregame').onchange = (e) => api('settings', {pregame_minutes: Math.max(0, +e.target.value || 0)});
$('finish').onclick = async () => { await api('settings', {setup_done: true}); location.href = './'; };

// ---------- start ----------
(async () => {
  await loadConfig();
  await loadStatus();
  $('home').classList.toggle('hidden', !cfg.setup_done);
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
