// Shared helpers for both pages.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

async function api(path, body) {
  const opt = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const r = await fetch('/api/' + path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

let toastTimer;
function toast(msg) {
  if (!msg) return;
  const t = $('toast');
  t.textContent = msg; t.style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.style.display = 'none'), Math.max(3000, msg.length * 60));
}

async function act(path, body) {
  try { const j = await api(path, body || {}); toast(j.msg); return j; }
  catch (e) { toast(e.message); }
}

// Draw the first preview device as a little tree: each LED at its height (y) and angle (a) round a cone.
async function drawPreview(cv) {
  let devices;
  try { ({devices} = await api('preview')); } catch (e) { return; }
  if (!devices.length) { cv.classList.add('hidden'); return; }
  cv.classList.remove('hidden');
  const d = devices[0], n = d.y.length, dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== W * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const pts = [];
  for (let i = 0; i < n; i++) {
    const ang = d.a[i] * 2 * Math.PI, r = (1 - d.y[i] * 0.92) * H * 0.38;
    pts.push({x: W / 2 + Math.sin(ang) * r, y: H - 16 - d.y[i] * (H - 36), z: Math.cos(ang), c: '#' + d.colors.substr(i * 6, 6)});
  }
  pts.sort((p, q) => q.z - p.z);   // back first
  for (const p of pts) {
    const front = (1 - p.z) / 2;   // 0 back .. 1 front
    g.globalAlpha = 0.35 + 0.65 * front;
    g.shadowColor = p.c; g.shadowBlur = 10;
    g.fillStyle = p.c;
    g.beginPath(); g.arc(p.x, p.y, 2.2 + 2 * front, 0, 7); g.fill();
  }
  g.globalAlpha = 1; g.shadowBlur = 0;
}
