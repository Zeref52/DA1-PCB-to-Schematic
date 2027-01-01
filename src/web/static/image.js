// Giao diện nhánh ảnh chụp: chọn/chụp ảnh → bấm 4 góc → nắn thẳng → khoanh linh kiện, chọn chân 1,
// sửa mặt nạ đồng → phân tích → xem kết quả (đảo đồng, chân, via, net, đường đi, schematic có dây).
const $ = (id) => document.getElementById(id);
const SIDES = ['top', 'bottom'];
const state = {
  photos: { top: null, bottom: null }, files: { top: null, bottom: null },
  corners: { top: [], bottom: [] },
  flat: null, flatImg: {}, view: 'top', tool: 'box',
  components: [],                 // {ref, value, box:[x0,y0,x1,y1], pin1:[x,y]|null}  (toạ độ 0..1, nhìn từ mặt top)
  edits: { top: [], bottom: [] }, // nét cọ: {mode:'add'|'erase', r, points:[[x,y]...]} (px ảnh đã nắn)
  sel: -1, result: null, rside: 'top', selNet: null, netColor: {},
  labels: {},                     // tên net gắn theo chân: {'U1.7': 'GND'}
  selPins: new Set(), selComp: null, schZoom: 1, fixPreview: null,
};

// ======================================================================= thông báo, trạng thái bận, thanh bước
let toastT = null;
function say(msg, kind = '') {            // kind: '' | 'err' | 'wrn'
  const t = $('toast');
  if (!msg) { t.hidden = true; return; }
  t.textContent = msg; t.className = 'toast ' + kind; t.hidden = false;
  clearTimeout(toastT); toastT = setTimeout(() => (t.hidden = true), kind === 'err' ? 9000 : 4500);
  $('status').textContent = kind === 'err' ? msg : '';
}
async function busy(btn, fn) {
  if (btn) { btn.disabled = true; btn.classList.add('busy'); }
  try { return await fn(); } finally { if (btn) { btn.disabled = false; btn.classList.remove('busy'); } }
}
function updateSteps() {
  const done = [
    !!(state.photos.top || state.photos.bottom),
    !!state.flat || !!state.result,
    state.components.some((c) => !c.suggested),
    !!state.result,
  ];
  const cur = done.indexOf(false);
  document.querySelectorAll('.rail li').forEach((li, i) => {
    li.classList.toggle('done', done[i]); li.classList.toggle('current', i === cur);
  });
  $('pickTop').classList.toggle('ok', !!state.photos.top); $('pickBot').classList.toggle('ok', !!state.photos.bottom);
}

// ======================================================================= Bước 1: ảnh, cấu hình
function loadPhoto(side, file) {
  if (!file) return;
  state.files[side] = file;
  $(side === 'top' ? 'nameTop' : 'nameBot').textContent = file.name;
  const img = new Image();
  img.onload = () => { state.photos[side] = img; drawCorners(side); updateSteps(); };
  img.src = URL.createObjectURL(file);
}
$('fTop').onchange = (e) => loadPhoto('top', e.target.files[0]);
$('cTopCam').onchange = (e) => loadPhoto('top', e.target.files[0]);
$('fBot').onchange = (e) => loadPhoto('bottom', e.target.files[0]);
$('cBotCam').onchange = (e) => loadPhoto('bottom', e.target.files[0]);

const boardMM = () => { const w = +$('bw').value, h = +$('bh').value; return w > 0 && h > 0 ? [w, h] : null; };
const params = () => ({ copper_offset: +$('pOff').value, invert: $('pInv').checked, silk_mode: $('pSilk').value, channel: $('pChan').value, align: $('pAlign').checked });
const meta = () => ({ corners: state.corners, board_mm: boardMM(), components: state.components, params: params(), edits: state.edits,
  net_labels: state.labels });

$('btnSaveMeta').onclick = () => download('meta.json', JSON.stringify(meta(), null, 1), 'application/json');
$('fMeta').onchange = async (e) => {
  const m = JSON.parse(await e.target.files[0].text());
  state.corners = m.corners || state.corners;
  state.components = (m.components || []).map((c) => ({ pin1: null, value: '', ...c }));
  state.edits = { top: [], bottom: [], ...(m.edits || {}) };
  state.labels = m.net_labels || {};
  if (m.board_mm) { $('bw').value = m.board_mm[0]; $('bh').value = m.board_mm[1]; }
  const p = m.params || {};
  if (p.copper_offset != null) { $('pOff').value = p.copper_offset; $('pOffV').textContent = p.copper_offset; }
  $('pInv').checked = !!p.invert;
  if (p.silk_mode) $('pSilk').value = p.silk_mode;
  if (p.channel) $('pChan').value = p.channel;
  if ('align' in p) $('pAlign').checked = p.align;
  SIDES.forEach(drawCorners); renderCompTable(); drawFlat(); updateSteps();
  say('Đã mở cấu hình. Bấm Nắn thẳng ảnh để tiếp tục.');
};

// ======================================================================= Bước 2: 4 góc + kính lúp
const cv = { top: $('cTop'), bottom: $('cBot') }, lp = { top: $('lTop'), bottom: $('lBot') };
let cornerDrag = null;
function drawCorners(side) {
  const img = state.photos[side], c = cv[side];
  $(side === 'top' ? 'nTop' : 'nBot').textContent = `${state.corners[side].length}/4`;
  if (!img) return;
  const s = Math.min(1, 1000 / img.width);
  c.width = img.width * s; c.height = img.height * s; c.dataset.scale = s;
  const g = c.getContext('2d');
  g.drawImage(img, 0, 0, c.width, c.height);
  g.strokeStyle = g.fillStyle = '#ff3b3b'; g.lineWidth = 2; g.font = 'bold 16px Arial';
  const pts = state.corners[side].map(([x, y]) => [x * s, y * s]);
  g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  if (pts.length === 4) g.closePath();
  g.stroke();
  pts.forEach(([x, y], i) => { g.beginPath(); g.arc(x, y, 5, 0, 7); g.fill(); g.fillText(['TL', 'TR', 'BR', 'BL'][i], x + 7, y - 7); });
}
function photoXY(side, e) {   // toạ độ trên ảnh gốc
  const c = cv[side], r = c.getBoundingClientRect(), s = +c.dataset.scale;
  return [(e.clientX - r.left) * (c.width / r.width) / s, (e.clientY - r.top) * (c.height / r.height) / s];
}
function drawLoupe(side, e) {
  const img = state.photos[side], L = lp[side], c = cv[side];
  if (!img) return;
  const [x, y] = photoXY(side, e), r = c.getBoundingClientRect(), wr = c.parentElement.getBoundingClientRect();
  L.width = L.height = 140; L.style.display = 'block';
  L.style.left = `${e.clientX - wr.left + 18}px`; L.style.top = `${e.clientY - wr.top - 158}px`;
  const g = L.getContext('2d'), z = 35;               // vùng 70x70 px ảnh gốc phóng lên 140x140
  g.imageSmoothingEnabled = false;
  g.drawImage(img, x - z, y - z, 2 * z, 2 * z, 0, 0, 140, 140);
  g.strokeStyle = '#ff3b3b'; g.lineWidth = 1;
  g.beginPath(); g.moveTo(70, 0); g.lineTo(70, 140); g.moveTo(0, 70); g.lineTo(140, 70); g.stroke();
}
for (const side of SIDES) {
  const c = cv[side];
  c.onmousedown = (e) => {
    if (!state.photos[side]) return;
    const [x, y] = photoXY(side, e), tol = 14 / +c.dataset.scale;
    const k = state.corners[side].findIndex(([cx, cy]) => Math.hypot(cx - x, cy - y) < tol);
    if (k >= 0) cornerDrag = { side, k };
    else if (state.corners[side].length < 4) { state.corners[side].push([x, y]); drawCorners(side); }
  };
  c.onmousemove = (e) => {
    drawLoupe(side, e);
    if (cornerDrag && cornerDrag.side === side) { state.corners[side][cornerDrag.k] = photoXY(side, e); drawCorners(side); }
  };
  c.onmouseup = () => (cornerDrag = null);
  c.onmouseleave = () => { lp[side].style.display = 'none'; cornerDrag = null; };
}
$('btnAuto').onclick = () => busy($('btnAuto'), async () => {
  const fd = new FormData();
  for (const side of SIDES) if (state.files[side]) fd.append(side, state.files[side]);
  if (![...fd.keys()].length) { $('autoInfo').textContent = 'Hãy chọn ảnh ở Bước 1 trước.'; return; }
  $('autoInfo').textContent = 'Đang tìm góc...';
  try {
    const res = await fetch('/api/find-corners', { method: 'POST', body: fd });
    const j = await res.json();
    if (!res.ok || j.error) throw new Error(j.error || res.statusText);
    const msg = [];
    for (const side of SIDES) if (j[side]) {
      state.corners[side] = j[side].corners; drawCorners(side);
      msg.push(`${side}: ${j[side].score >= 0.9 ? 'khớp tốt' : 'cần kiểm tra kỹ'} (${Math.round(j[side].score * 100)}%)`);
    }
    $('autoInfo').textContent = msg.join(' · ') + ' – kéo góc để chỉnh nếu lệch.';
  } catch (err) { $('autoInfo').textContent = err.message; }
});
document.querySelectorAll('[data-reset]').forEach((b) => (b.onclick = () => { state.corners[b.dataset.reset] = []; drawCorners(b.dataset.reset); }));

// ======================================================================= gọi API
function formData() {
  const fd = new FormData(), m = meta();
  for (const side of SIDES) {
    if (state.files[side] && m.corners[side].length === 4) fd.append(side, state.files[side]);
    else m.corners[side] = null;
  }
  fd.append('meta', JSON.stringify(m));
  return fd;
}
async function post(url) {
  const res = await fetch(url, { method: 'POST', body: formData() });
  const j = await res.json().catch(() => ({ error: res.statusText }));
  if (!res.ok || j.error) throw new Error(j.error || res.statusText);
  return j;
}
const loadImg = (img, b64) => new Promise((ok) => { img.onload = ok; img.src = 'data:image/jpeg;base64,' + b64; });

// ======================================================================= Bước 3: nắn thẳng, công cụ
async function rectify() {
  try {
    const f = await post('/api/rectify');
    const imgs = {};
    await Promise.all(['top', 'bottom', 'top_mask', 'bottom_mask'].filter((k) => f[k]).map((k) => loadImg((imgs[k] = new Image()), f[k])));
    state.flat = f; state.flatImg = imgs;
    if (!imgs[state.view]) state.view = imgs.top ? 'top' : 'bottom';
    const al = f.align || {};
    const glare = SIDES.filter((s) => f[s + '_info'] && f[s + '_info'].glare_pct > 0)
      .map((s) => `${s} ${f[s + '_info'].glare_pct}%`);
    $('segInfo').textContent = SIDES.filter((s) => f[s + '_info']).map((s) =>
      `${s}: kênh ${f[s + '_info'].channel || 'không có đường đồng'}, tương phản ${f[s + '_info'].contrast}`).join(' · ') +
      (al.applied ? ` · đã căn mặt dưới theo ${al.inliers} lỗ khoan (dời ${al.shift_mm} mm, sai số còn ${al.rms_mm} mm)`
                  : al.reason ? ` · căn hai mặt: ${al.reason}` : '');
    $('glareWarn').textContent = glare.length ? `⚠ Ảnh có vệt chói (${glare.join(', ')} diện tích bo): đồng trong vùng chói bị bỏ qua. ` +
      'Nên chụp lại với ánh sáng tản (không bật flash, nghiêng đèn), hoặc tô đồng bằng cọ ở vùng đó.' : '';
    drawFlat(); updateSteps();
  } catch (err) { say(err.message, 'err'); }
}
$('btnRectify').onclick = () => busy($('btnRectify'), async () => {
  if (!SIDES.some((s) => state.photos[s] && state.corners[s].length === 4)) { say('Cần ít nhất một ảnh đã đặt đủ 4 góc.', 'wrn'); return; }
  await rectify();
  if (state.flat) { say('Đã nắn thẳng. Khoanh linh kiện hoặc bấm Gợi ý linh kiện.'); $('s3').scrollIntoView({ behavior: 'smooth' }); }
});
let tmr = null;
const refreshSoon = () => { clearTimeout(tmr); if (state.flat) tmr = setTimeout(rectify, 450); };
['pOff', 'pInv', 'pSilk', 'pChan', 'pAlign'].forEach((id) => ($(id).oninput = () => { $('pOffV').textContent = $('pOff').value; refreshSoon(); }));
$('showMask').onchange = drawFlat;
function setView(v) { state.view = v; $('vTop').classList.toggle('active', v === 'top'); $('vBot').classList.toggle('active', v === 'bottom'); drawFlat(); }
$('vTop').onclick = () => setView('top');
$('vBot').onclick = () => setView('bottom');
const HINTS = {
  box: 'Kéo chuột để khoanh một linh kiện rồi nhập tên (R1, U2…). Bấm vào hộp để chọn, kéo để dời, kéo góc để đổi cỡ, phím Delete để xoá.',
  pin1: 'Bấm vào chân 1 của từng linh kiện (thường là pad vuông, hoặc chân gần dấu chấm/khuyết trên thân IC).',
  add: 'Tô thêm đồng ở chỗ đường mạch bị đứt trên mặt nạ (bật "Mặt nạ đồng" để thấy).',
  erase: 'Xoá đồng ở chỗ hai đường mạch bị dính nhau trên mặt nạ (bật "Mặt nạ đồng" để thấy).',
};
document.querySelectorAll('[data-tool]').forEach((b) => (b.onclick = () => {
  state.tool = b.dataset.tool;
  document.querySelectorAll('[data-tool]').forEach((x) => x.classList.toggle('active', x === b));
  $('toolHint').textContent = HINTS[state.tool];
  if ((state.tool === 'add' || state.tool === 'erase') && !$('showMask').checked) { $('showMask').checked = true; drawFlat(); }
}));
$('btnUndo').onclick = () => { state.edits[state.view].pop(); drawFlat(); refreshSoon(); };

const cf = $('cFlat');
let act = null;   // thao tác chuột đang diễn ra
function flatXY(e) {  // toạ độ px trên ảnh đã nắn
  const r = cf.getBoundingClientRect();
  return [(e.clientX - r.left) * (cf.width / r.width), (e.clientY - r.top) * (cf.height / r.height)];
}
const W = () => state.flat.width, H = () => state.flat.height;
const boxPx = (b) => [b[0] * W(), b[1] * H(), b[2] * W(), b[3] * H()];
function hitBox(x, y) {
  let best = -1, area = Infinity;
  state.components.forEach((c, i) => {
    const [x0, y0, x1, y1] = boxPx(c.box);
    if (x >= x0 && x <= x1 && y >= y0 && y <= y1 && (x1 - x0) * (y1 - y0) < area) { best = i; area = (x1 - x0) * (y1 - y0); }
  });
  return best;
}
function hitHandle(x, y) {
  const tol = 10 * cf.width / cf.getBoundingClientRect().width;
  for (let i = 0; i < state.components.length; i++) {
    const [x0, y0, x1, y1] = boxPx(state.components[i].box);
    const corners = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
    const k = corners.findIndex(([cx, cy]) => Math.hypot(cx - x, cy - y) < tol);
    if (k >= 0) return { i, k };
  }
  return null;
}
function drawFlat(tmpBox) {
  if (!state.flat) return;
  const img = ($('showMask').checked && state.flatImg[state.view + '_mask']) || state.flatImg[state.view];
  if (!img) return;
  cf.width = W(); cf.height = H();
  const g = cf.getContext('2d');
  g.drawImage(img, 0, 0, cf.width, cf.height);
  for (const s of state.edits[state.view].concat(act && act.stroke ? [act.stroke] : [])) {   // nét cọ
    g.strokeStyle = g.fillStyle = s.mode === 'add' ? 'rgba(0,255,120,.6)' : 'rgba(255,40,40,.6)';
    g.lineWidth = 2 * s.r; g.lineCap = g.lineJoin = 'round';
    g.beginPath(); s.points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
    if (s.points.length === 1) g.lineTo(s.points[0][0] + 0.1, s.points[0][1]);
    g.stroke();
  }
  const fs = Math.max(12, cf.width / 90);
  g.font = `bold ${fs}px Arial`;
  state.components.forEach((c, i) => {
    const [x0, y0, x1, y1] = boxPx(c.box);
    g.lineWidth = i === state.sel ? 3 : 2; g.strokeStyle = i === state.sel ? '#ffeb3b' : c.suggested ? '#ff9800' : '#00e5ff';
    if (c.suggested) g.setLineDash([7, 5]);
    g.strokeRect(x0, y0, x1 - x0, y1 - y0);
    g.setLineDash([]);
    g.fillStyle = g.strokeStyle; g.fillText(c.ref, x0 + 2, y0 - 4);
    if (i === state.sel) [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].forEach(([x, y]) => g.fillRect(x - 4, y - 4, 8, 8));
    if (c.pin1) {
      const [px, py] = [c.pin1[0] * W(), c.pin1[1] * H()];
      g.fillStyle = '#ff3b3b'; g.beginPath(); g.arc(px, py, fs * 0.6, 0, 7); g.fill();
      g.fillStyle = '#fff'; g.fillText('1', px - fs * 0.28, py + fs * 0.35);
    }
  });
  if (tmpBox) { g.strokeStyle = '#00e5ff'; g.lineWidth = 2; g.setLineDash([6, 4]); g.strokeRect(...tmpBox); g.setLineDash([]); }
}
cf.onmousedown = (e) => {
  if (!state.flat) return;
  const [x, y] = flatXY(e);
  if (state.tool === 'add' || state.tool === 'erase') {
    act = { stroke: { mode: state.tool, r: +$('brush').value, points: [[Math.round(x), Math.round(y)]] } };
  } else if (state.tool === 'pin1') {
    const i = hitBox(x, y);
    if (i >= 0) { state.components[i].pin1 = [x / W(), y / H()]; state.sel = i; renderCompTable(); drawFlat(); }
  } else {
    const h = hitHandle(x, y);
    if (h) { act = { resize: h }; state.sel = h.i; }
    else {
      const i = hitBox(x, y);
      if (i >= 0) { state.sel = i; act = { move: i, from: [x, y], box: state.components[i].box.slice() }; }
      else { state.sel = -1; act = { draw: [x, y] }; }
    }
    drawFlat();
  }
};
cf.onmousemove = (e) => {
  if (!act) return;
  const [x, y] = flatXY(e);
  if (act.stroke) { act.stroke.points.push([Math.round(x), Math.round(y)]); drawFlat(); }
  else if (act.draw) drawFlat([act.draw[0], act.draw[1], x - act.draw[0], y - act.draw[1]]);
  else if (act.move != null) {
    const dx = (x - act.from[0]) / W(), dy = (y - act.from[1]) / H(), b = act.box;
    state.components[act.move].box = [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]; drawFlat();
  } else if (act.resize) {
    const b = state.components[act.resize.i].box, k = act.resize.k, nx = x / W(), ny = y / H();
    if (k === 0 || k === 3) b[0] = nx; else b[2] = nx;
    if (k === 0 || k === 1) b[1] = ny; else b[3] = ny;
    drawFlat();
  }
};
cf.onmouseup = (e) => {
  if (!act) return;
  const a = act; act = null;
  if (a.stroke) { state.edits[state.view].push(a.stroke); drawFlat(); refreshSoon(); return; }
  if (a.draw) {
    const [x, y] = flatXY(e), [x0, y0] = a.draw;
    if (Math.abs(x - x0) > 6 && Math.abs(y - y0) > 6) {
      const ref = prompt('Tên linh kiện (ví dụ R1, C2, U1):');
      if (ref && ref.trim()) {
        const value = prompt('Giá trị (không bắt buộc, ví dụ 10k):') || '';
        state.components.push({ ref: ref.trim(), value, pin1: null,
          box: [Math.min(x, x0) / W(), Math.min(y, y0) / H(), Math.max(x, x0) / W(), Math.max(y, y0) / H()] });
        state.sel = state.components.length - 1;
      }
    }
  }
  state.components.forEach((c) => { const b = c.box; c.box = [Math.min(b[0], b[2]), Math.min(b[1], b[3]), Math.max(b[0], b[2]), Math.max(b[1], b[3])]; });
  renderCompTable(); drawFlat(); updateSteps();
};
document.addEventListener('keydown', (e) => {
  if ((e.key === 'Delete' || e.key === 'Backspace') && state.sel >= 0 && document.activeElement.tagName !== 'INPUT' &&
      !document.activeElement.isContentEditable) {
    state.components.splice(state.sel, 1); state.sel = -1; renderCompTable(); drawFlat();
  }
});
function renderCompTable() {
  const tb = $('tComp').querySelector('tbody');
  tb.innerHTML = state.components.map((c, i) => `<tr class="${i === state.sel ? 'sel' : ''}">
      <td contenteditable data-i="${i}" data-k="ref" class="${c.suggested ? 'sug' : ''}" title="${c.suggested ? 'Hộp gợi ý – sửa tên để nhận' : ''}">${c.ref}</td><td contenteditable data-i="${i}" data-k="value">${c.value || ''}</td>
      <td>${c.pin1 ? 'đã chọn' : '<span class="muted">tự động</span>'}</td>
      <td>${c.box.map((v) => v.toFixed(3)).join(', ')}</td><td><button data-del="${i}">Xoá</button></td></tr>`).join('');
  tb.querySelectorAll('[contenteditable]').forEach((td) => (td.onblur = () => { const c = state.components[+td.dataset.i], v = td.textContent.trim();
    if (c[td.dataset.k] !== v) { c[td.dataset.k] = v; if (td.dataset.k === 'ref') delete c.suggested; }
    renderCompTable(); drawFlat(); }));
  tb.querySelectorAll('[data-del]').forEach((b) => (b.onclick = () => { state.components.splice(+b.dataset.del, 1); state.sel = -1; renderCompTable(); drawFlat(); }));
  updateSteps();
}

cf.ondblclick = (e) => {   // đặt tên cho hộp (nhất là hộp gợi ý)
  if (!state.flat || state.tool !== 'box') return;
  const [x, y] = flatXY(e), i = hitBox(x, y);
  if (i < 0) return;
  const c = state.components[i];
  const ref = prompt('Tên linh kiện:', c.suggested ? c.ref.replace('?', '') : c.ref);
  if (ref && ref.trim()) {
    c.ref = ref.trim(); delete c.suggested;
    const value = prompt('Giá trị (không bắt buộc):', c.value || '');
    if (value !== null) c.value = value;
  }
  state.sel = i; renderCompTable(); drawFlat();
};
$('btnSuggest').onclick = () => busy($('btnSuggest'), async () => {
  if (!state.flat) { say('Hãy nắn thẳng ảnh trước (bước 2).', 'wrn'); return; }
  try {
    state.components = state.components.filter((c) => !c.suggested);   // gợi ý lại từ đầu, giữ hộp đã nhận
    const j = await post('/api/suggest-components');
    state.components.push(...j.suggestions.map((c) => ({ ...c, suggested: true })));
    state.sel = -1; renderCompTable(); drawFlat();
    say(j.suggestions.length ? `Có ${j.suggestions.length} hộp gợi ý – kiểm tra, đặt tên, xoá hộp sai.`
                             : 'Không tìm thêm được linh kiện nào.', j.suggestions.length ? '' : 'wrn');
  } catch (err) { say(err.message, 'err'); }
});
$('btnClearSug').onclick = () => { state.components = state.components.filter((c) => !c.suggested); state.sel = -1; renderCompTable(); drawFlat(); };

// ======================================================================= Bước 4: phân tích, hiển thị
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const natural = (a, b) => String(a).localeCompare(String(b), undefined, { numeric: true });
const SUPPLY = { ground: /^(GND|AGND|DGND|PGND|VSS|EARTH|GROUND)(?![A-Z0-9])|^0V(?![\d.])/i,
                 power: /(^|[^A-Z])(VCC|VDD|VEE|VBAT|VIN)(?![A-Z])|PWR|^\+?\d+([.,]\d+)?V\d*$|^\d+V\d+$/i };
const roleOf = (name) => (SUPPLY.ground.test(name) ? 'ground' : SUPPLY.power.test(name) ? 'power' : '');

$('btnAnalyze').onclick = () => busy($('btnAnalyze'), async () => {
  if (!state.components.length &&
      !confirm('Chưa khoanh linh kiện nào (bước 3) hoặc chưa mở meta.json.\n' +
               'Nếu phân tích ngay, mọi chân sẽ bị coi là điểm đo (TP) và schematic sẽ trống.\nVẫn phân tích?')) return;
  const nSug = state.components.filter((c) => c.suggested).length;
  if (nSug && !confirm(`Còn ${nSug} hộp gợi ý chưa đặt tên (R?1, C?2…).\nVẫn phân tích với tên tạm?`)) return;
  await runAnalyze();
});
async function runAnalyze() {
  try {
    const r = await post('/api/analyze-images');
    state.result = r; state.selNet = null; state.selPins = new Set(); state.selComp = null;
    showResult();
    const e = r.checks.filter((c) => c.level === 'error').length, w = r.checks.filter((c) => c.level === 'warn').length;
    say(e || w ? `Phân tích xong: ${e} lỗi, ${w} cảnh báo – xem tab Kiểm tra.` : 'Phân tích xong, không phát hiện lỗi nào.', e ? 'err' : w ? 'wrn' : '');
    updateSteps();
    $('result').scrollIntoView({ behavior: 'smooth' });
  } catch (err) { say(err.message, 'err'); }
}

// ----- cách xem: một mặt, hai mặt cạnh nhau, nhìn xuyên (chồng hai mặt)
const MODES = { rTop: 'top', rBot: 'bottom', rBoth: 'both', rXray: 'xray' };
function setMode(m) {
  const imgs = state.result ? state.result.images : {};
  if ((m === 'both' || m === 'xray') && !(imgs.top && imgs.bottom)) { say('Cần ảnh cả hai mặt để xem kiểu này.', 'wrn'); return; }
  state.rside = m;
  Object.entries(MODES).forEach(([id, v]) => $(id).classList.toggle('active', v === m));
  $('xrayBox').hidden = m !== 'xray';
  drawBoards();
}
Object.entries(MODES).forEach(([id, v]) => ($(id).onclick = () => setMode(v)));
$('xray').oninput = () => document.querySelectorAll('.board img.under').forEach((im) => (im.style.opacity = $('xray').value / 100));
['lyIsl', 'lyPin', 'lyVia', 'lyComp'].forEach((id) => ($(id).onchange = drawBoards));
$('btnClear').onclick = () => { $('q').value = ''; selectNet(null); };

// ----- tab bên phải
document.querySelectorAll('.tab').forEach((t) => (t.onclick = () => showTab(t.id)));
function showTab(id) {
  document.querySelectorAll('.tab').forEach((t) => { t.classList.toggle('active', t.id === id); $(t.dataset.pane).hidden = t.id !== id; });
}

function colorNets() {
  const r = state.result;
  state.netColor = {};
  r.nets.forEach((n, k) => {
    const role = roleOf(n.name);
    state.netColor[n.name] = role === 'ground' ? '#c9d4ce' : role === 'power' ? '#e0803a' : `hsl(${(k * 137.5) % 360},80%,55%)`;
  });
}

function showResult() {
  const r = state.result;
  $('result').hidden = false;
  colorNets();
  const e = r.checks.filter((c) => c.level === 'error').length, w = r.checks.filter((c) => c.level === 'warn').length;
  const stat = (v, l, cls = '') => `<div class="stat ${cls}"><b>${v}</b><span>${l}</span></div>`;
  $('summary').innerHTML = stat(r.components.length, 'linh kiện') + stat(r.pins.length, 'chân') + stat(r.islands.length, 'đảo đồng') +
    stat(r.vias.length, 'via') + stat(r.nets.length, 'net') + stat(e, 'lỗi', e ? 'err' : '') + stat(w, 'cảnh báo', w ? 'wrn' : '');
  renderNets(); renderIslands(); renderChecks(); renderSch();
  let m = state.rside;
  const two = r.images.top && r.images.bottom;
  if (((m === 'both' || m === 'xray') && !two) || ((m === 'top' || m === 'bottom') && !r.images[m])) m = Object.keys(r.images)[0];
  setMode(m);
}
function renderNets() {
  const r = state.result;
  $('tNet').querySelector('tbody').innerHTML = r.nets.map((n) => {
    const role = roleOf(n.name);
    return `<tr data-net="${esc(n.name)}"><td><span class="sw" style="background:${state.netColor[n.name]}"></span><b>${esc(n.name)}</b>` +
      (role ? `<span class="role ${role}">${role === 'ground' ? 'mass' : 'nguồn'}</span>` : '') +
      (n.orig && n.orig !== n.name ? `<span class="orig">(${esc(n.orig)})</span>` : '') +
      `<button class="rename" data-rename="${esc(n.name)}" title="Đặt tên net" aria-label="Đặt tên net ${esc(n.name)}">✎</button></td>` +
      `<td>${esc(n.pins.join(', '))}</td><td>${esc(n.route_text)}</td></tr>`;
  }).join('');
  $('tNet').querySelectorAll('tr[data-net]').forEach((tr) => (tr.onclick = (ev) => {
    if (ev.target.dataset.rename) return renameNet(ev.target.dataset.rename);
    selectNet(tr.dataset.net === state.selNet ? null : tr.dataset.net);
  }));
}
function renderIslands() {
  $('tIsl').querySelector('tbody').innerHTML = state.result.islands.map((i) =>
    `<tr data-net="${esc(i.net)}" data-isl="${i.id}"><td><b>${i.id}</b></td><td>${i.side === 'top' ? 'trên' : 'dưới'}</td><td>${esc(i.net)}</td><td>${i.area_mm2}</td>
     <td>${esc(i.pins.join(', '))}</td><td>${esc(i.components.join(', '))}</td><td>${i.vias.join(', ')}</td></tr>`).join('');
  $('tIsl').querySelectorAll('tr[data-isl]').forEach((tr) => (tr.onclick = () => showIsland(tr.dataset.isl)));
}
const LV = { error: 'Lỗi', warn: 'Cảnh báo', info: 'Ghi chú' };
function renderChecks() {
  const cs = state.result.checks, bad = cs.filter((c) => c.level !== 'info').length;
  $('nChecks').textContent = cs.length ? bad || '✓' : '✓';
  $('nChecks').classList.toggle('zero', !bad);
  $('checks').innerHTML = cs.length ? cs.map((c, k) =>
    `<li class="${c.level}" data-k="${k}" tabindex="0"><span class="lv">${LV[c.level]}</span><span class="msg">${esc(c.msg)}</span>` +
    (c.fix ? ` <button class="fixbtn" data-fix="${k}">Nối thử</button>` : '') + '</li>').join('')
    : '<li class="ok">Không phát hiện lỗi: mọi linh kiện 2 chân không bị chập, không có net chỉ 1 chân, không có chân hở.</li>';
  $('checks').querySelectorAll('li[data-k]').forEach((li) => {
    li.onclick = li.onkeydown = (ev) => {
      if (ev.type === 'keydown' && ev.key !== 'Enter') return;
      const c = cs[+li.dataset.k];
      if (ev.target.dataset.fix) return tryFix(c);
      state.fixPreview = c.fix || null;
      if (c.fix && (state.rside === 'top' || state.rside === 'bottom') && state.rside !== c.fix.side && state.result.images[c.fix.side]) setMode(c.fix.side);
      $('checks').querySelectorAll('li').forEach((x) => x.classList.toggle('sel', x === li));
      focusItems(c.net, c.pins, c.refs && c.refs.length === 1 && !c.net ? c.refs[0] : null);
      $('info').innerHTML = `<b>${LV[c.level]}</b>: ${esc(c.msg)}` + (c.pins.length ? `<br>Chân liên quan: ${esc(c.pins.join(', '))}` : '');
    };
  });
}
function renderSch() {
  $('sch').innerHTML = state.result.schematic_wired_svg;
  $('sch').querySelectorAll('[data-net]').forEach((el) => (el.onclick = () => selectNet(el.dataset.net === state.selNet ? null : el.dataset.net)));
  applyZoom();
}

async function tryFix(c) {
  const f = c.fix;
  state.edits[f.side].push({ mode: f.mode, r: f.r, points: f.points.map((p) => p.slice()) });
  state.fixPreview = null;
  drawFlat();
  await busy(null, runAnalyze);
  say(`Đã tô đồng nối ${c.pins.join(' – ')} rồi phân tích lại. Nếu sai: bước 3, chọn mặt ${f.side === 'top' ? 'Trên' : 'Dưới'}, bấm Hoàn tác nét cọ.`);
}

// ----- tô sáng đồng bộ: bảng net, ảnh (mọi mặt đang xem), schematic
function focusItems(net, pins, comp) {
  state.selNet = net || null; state.selPins = new Set(pins || []); state.selComp = comp || null;
  syncHighlight();
}
function selectNet(name) {
  state.selNet = name || null; state.selPins = new Set(); state.selComp = null; state.fixPreview = null;
  if (name) {
    const n = state.result.nets.find((x) => x.name === name);
    if (n) $('info').innerHTML = `<b>${esc(n.name)}</b> nối ${n.pins.length} chân: ${esc(n.pins.join(', '))}<br>Linh kiện: ${esc(n.components.join(', '))}<br>Đường đi: ${esc(n.route_text)}`;
  }
  syncHighlight();
}
function syncHighlight() {
  const sel = state.selNet;
  $('tNet').querySelectorAll('tr[data-net]').forEach((tr) => tr.classList.toggle('sel', tr.dataset.net === sel));
  $('tIsl').querySelectorAll('tr[data-net]').forEach((tr) => tr.classList.toggle('sel', tr.dataset.net === sel));
  const row = sel && $('tNet').querySelector(`tr[data-net="${CSS.escape(sel)}"]`);
  if (row && !$('paneNets').hidden) row.scrollIntoView({ block: 'nearest' });
  $('sch').querySelectorAll('[data-net]').forEach((el) => {
    el.classList.toggle('dim', !!sel && el.dataset.net !== sel);
    el.classList.toggle('hl', el.dataset.net === sel);
  });
  drawBoards();
}
function showIsland(id) {
  const i = state.result.islands.find((x) => x.id === id);
  selectNet(i.net);
  $('info').innerHTML = `<b>Đảo ${i.id}</b> (mặt ${i.side === 'top' ? 'trên' : 'dưới'}, ${i.area_mm2} mm², net ${esc(i.net)})<br>
    Nối các chân: ${esc(i.pins.join(', ')) || '—'}<br>Đi qua linh kiện: ${esc(i.components.join(', ')) || '—'}<br>Via: ${i.vias.join(', ') || '—'}`;
}

// ----- vẽ bo: mỗi khung là ảnh + lớp SVG chú thích
function drawBoards() {
  const r = state.result;
  if (!r) return;
  const m = state.rside, box = $('boards');
  const views = m === 'both' ? ['top', 'bottom'] : m === 'xray' ? ['xray'] : [m];
  box.className = 'boards' + (m === 'both' ? ' both' : '');
  box.innerHTML = views.map((v) => `<div class="boardbox">${m === 'both' ? `<div class="cap">${v === 'top' ? 'Mặt trên' : 'Mặt dưới (đã lật cho trùng mặt trên)'}</div>` : ''}
    <div class="board" data-view="${v}"><img alt="Ảnh bo đã nắn thẳng" />${v === 'xray' ? '<img class="under" alt="" />' : ''}<svg></svg></div></div>`).join('');
  box.querySelectorAll('.board').forEach((b) => drawBoard(b, b.dataset.view));
}
function drawBoard(el, view) {
  const r = state.result, svg = el.querySelector('svg'), [img, under] = el.querySelectorAll('img');
  const Wb = r.board.width_px, Hb = r.board.height_px, ppm = r.board.px_per_mm, fs = Math.max(11, Wb / 95);
  const sides = view === 'xray' ? ['top', 'bottom'] : [view];
  img.src = 'data:image/jpeg;base64,' + r.images[view === 'xray' ? 'top' : view];
  if (under) { under.src = 'data:image/jpeg;base64,' + r.images.bottom; under.style.opacity = $('xray').value / 100; }
  svg.setAttribute('viewBox', `0 0 ${Wb} ${Hb}`);
  const focus = state.selNet || state.selPins.size || state.selComp;
  const op = (net, pin) => (!focus ? 1 : (state.selNet && net === state.selNet) || (pin && state.selPins.has(pin)) ? 1 : 0.12);
  let s = '';
  if ($('lyIsl').checked)
    for (const i of r.islands) {
      if (!sides.includes(i.side) || i.contour.length < 3) continue;
      const sel = i.net === state.selNet, dash = view === 'xray' && i.side === 'bottom';
      s += `<polygon class="isl" data-id="${i.id}" points="${i.contour.map((p) => p.join(',')).join(' ')}"
        fill="${state.netColor[i.net] || '#999'}" fill-opacity="${(dash ? 0.3 : 0.5) * op(i.net)}" stroke="${sel ? '#fff' : dash ? state.netColor[i.net] || '#999' : 'none'}"
        stroke-width="2" ${dash ? 'stroke-dasharray="6 4"' : ''}/>`;
      s += `<text x="${i.x}" y="${i.y}" font-size="${fs}" fill="#fff" stroke="#000" stroke-width="3" paint-order="stroke" opacity="${op(i.net)}" pointer-events="none">${i.id}</text>`;
    }
  if ($('lyComp').checked)
    for (const c of r.components) {
      const [x0, y0, x1, y1] = c.box, on = state.selComp === c.ref;
      s += `<rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" fill="none" stroke="${on ? '#ffeb3b' : '#00e5ff'}" stroke-width="${on ? 3 : 1.5}"/>`;
      s += `<text x="${x0 + 2}" y="${y0 - 3}" font-size="${fs}" fill="${on ? '#ffeb3b' : '#00e5ff'}" stroke="#000" stroke-width="3" paint-order="stroke">${esc(c.ref)}</text>`;
    }
  if ($('lyVia').checked)
    for (const v of r.vias)
      s += `<circle cx="${v.x}" cy="${v.y}" r="${v.r + 3}" fill="none" stroke="#ff4dff" stroke-width="2" opacity="${op(v.net)}"/>
        <text x="${v.x + 6}" y="${v.y + fs}" font-size="${fs * 0.85}" fill="#ff9dff" stroke="#000" stroke-width="3" paint-order="stroke" opacity="${op(v.net)}">${v.id}</text>`;
  if ($('lyPin').checked)
    for (const p of r.pins) {
      if (!sides.some((sd) => p.sides.includes(sd)) && !p.tht) continue;
      const hot = p.net === state.selNet || state.selPins.has(p.name);
      s += `<circle data-pin="${esc(p.name)}" cx="${p.x}" cy="${p.y}" r="${ppm * (state.selPins.has(p.name) ? 0.9 : 0.55)}" fill="rgba(0,0,0,.01)"
        stroke="${hot ? '#ffeb3b' : '#fff'}" stroke-width="${hot ? 3 : 1.5}" opacity="${op(p.net, p.name)}"/>`;
      s += `<text x="${p.x + ppm * 0.6}" y="${p.y - ppm * 0.5}" font-size="${fs * 0.85}" fill="#ffeb3b" stroke="#000" stroke-width="3" paint-order="stroke" opacity="${op(p.net, p.name)}" pointer-events="none">${p.number}</text>`;
    }
  const fx = state.fixPreview;
  if (fx && sides.includes(fx.side)) {
    const [[x1, y1], [x2, y2]] = fx.points;
    s += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#ff9a3c" stroke-width="${Math.max(3, fx.r * 2)}" stroke-dasharray="6 4" stroke-linecap="round" opacity=".95"/>
      <circle cx="${(x1 + x2) / 2}" cy="${(y1 + y2) / 2}" r="${ppm * 2.2}" fill="none" stroke="#ff9a3c" stroke-width="2"/>`;
  }
  svg.innerHTML = s;
  svg.querySelectorAll('polygon.isl').forEach((e) => (e.onclick = () => showIsland(e.dataset.id)));
  svg.querySelectorAll('circle[data-pin]').forEach((e) => (e.onclick = () => {
    const p = r.pins.find((x) => x.name === e.dataset.pin);
    selectNet(p.net === 'NC' ? null : p.net);
    $('info').innerHTML = `<b>Chân ${esc(p.name)}</b> (linh kiện ${esc(p.ref || '—')}, chân số ${p.number}${p.tht ? ', xuyên lỗ' : ''}) thuộc net <b>${esc(p.net)}</b>,
      nằm trên đảo ${Object.values(p.islands).join(', ') || '—'}`;
  }));
}

// ----- tìm net / chân / linh kiện
$('q').onkeydown = (e) => { if (e.key === 'Enter') search($('q').value); };
$('q').onsearch = () => { if (!$('q').value) selectNet(null); };
function search(text) {
  const r = state.result, t = text.trim().toLowerCase();
  if (!r || !t) return selectNet(null);
  const net = r.nets.find((n) => n.name.toLowerCase() === t || (n.orig || '').toLowerCase() === t);
  if (net) return selectNet(net.name);
  const pin = r.pins.find((p) => p.name.toLowerCase() === t);
  if (pin) {
    focusItems(pin.net === 'NC' ? null : pin.net, [pin.name]);
    return ($('info').innerHTML = `<b>Chân ${esc(pin.name)}</b> thuộc net <b>${esc(pin.net)}</b>`);
  }
  const comp = r.components.find((c) => c.ref.toLowerCase() === t);
  if (comp) {
    focusItems(null, comp.pins, comp.ref);
    const nets = [...new Set(r.pins.filter((p) => comp.pins.includes(p.name)).map((p) => `${p.name}→${p.net}`))];
    return ($('info').innerHTML = `<b>${esc(comp.ref)}</b> ${esc(comp.value || '')}: ${comp.pins.length} chân<br>${esc(nets.join(', '))}`);
  }
  const part = r.nets.filter((n) => n.name.toLowerCase().includes(t) || n.pins.some((p) => p.toLowerCase().startsWith(t)));
  if (part.length === 1) return selectNet(part[0].name);
  say(part.length ? `Có ${part.length} net khớp "${text}" – gõ đầy đủ hơn (vd U1.7).` : `Không thấy net, chân hay linh kiện "${text}".`, 'wrn');
}

// ----- đặt tên net: gắn tên vào một chân của net (giữ được khi phân tích lại)
async function renameNet(name) {
  const r = state.result, n = r.nets.find((x) => x.name === name);
  if (!n) return;
  const v = prompt(`Tên mới cho net ${name} (vd GND, VCC, +5V, CLK).\nĐể trống để trả về tên tự động ${n.orig || name}.`, n.orig && n.orig !== name ? name : '');
  if (v === null) return;
  n.pins.forEach((p) => delete state.labels[p]);
  const anchor = [...n.pins].sort(natural)[0];
  if (v.trim()) state.labels[anchor] = v.trim();
  try {
    const light = { components: r.components, pins: r.pins, islands: r.islands, vias: r.vias, nets: r.nets, bridges: r.bridges || [] };
    const res = await fetch('/api/relabel', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                              body: JSON.stringify({ result: light, net_labels: state.labels }) });
    const j = await res.json();
    if (!res.ok || j.error) throw new Error(j.error || res.statusText);
    Object.assign(r, j);
    const newName = r.nets.find((x) => x.pins.includes(anchor)).name;
    showResult(); selectNet(newName);
    say(`Đã đổi tên net ${name} thành ${newName}. Nhớ Lưu cấu hình để giữ tên cho lần sau.`);
  } catch (err) { say(err.message, 'err'); }
}

// ----- thu phóng schematic
function applyZoom() {
  const svg = $('sch').querySelector('svg');
  if (!svg) return;
  const w = +svg.getAttribute('width') || svg.viewBox.baseVal.width;
  svg.style.width = state.schZoom === 'fit' ? '100%' : `${w * state.schZoom}px`;
  svg.style.height = 'auto';
}
$('zIn').onclick = () => { state.schZoom = (state.schZoom === 'fit' ? 1 : state.schZoom) * 1.25; applyZoom(); };
$('zOut').onclick = () => { state.schZoom = (state.schZoom === 'fit' ? 1 : state.schZoom) / 1.25; applyZoom(); };
$('zFit').onclick = () => { state.schZoom = 'fit'; applyZoom(); };

// ======================================================================= tải file
function download(name, data, type) {
  const a = document.createElement('a');
  a.href = data instanceof Blob ? URL.createObjectURL(data) : URL.createObjectURL(new Blob([data], { type }));
  a.download = name; a.click();
}
$('dlJson').onclick = () => {
  const { images, overlays, schematic_wired_svg, kicad_netlist, ...rest } = state.result;
  download('ket_qua.json', JSON.stringify(rest, null, 1), 'application/json');
};
$('dlCsv').onclick = () => {
  const lines = ['net,pin,component,pin_number,islands'];
  for (const p of state.result.pins) lines.push([p.net, p.name, p.ref || '', p.number, Object.values(p.islands).join(' ')].join(','));
  download('netlist.csv', lines.join('\n'), 'text/csv');
};
$('dlNet').onclick = () => download('netlist.net', state.result.kicad_netlist, 'text/plain');
$('dlSvg').onclick = () => download('schematic.svg', state.result.schematic_wired_svg, 'image/svg+xml');
$('dlOv').onclick = async () => {
  const side = state.rside === 'bottom' ? 'bottom' : 'top';
  const b = await (await fetch('data:image/jpeg;base64,' + state.result.overlays[side])).blob();
  download(`chu_thich_${side}.jpg`, b);
};
updateSteps();
