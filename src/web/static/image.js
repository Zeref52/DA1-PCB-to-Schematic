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
};

// ======================================================================= Bước 1: ảnh, cấu hình
function loadPhoto(side, file) {
  if (!file) return;
  state.files[side] = file;
  $(side === 'top' ? 'nameTop' : 'nameBot').textContent = file.name;
  const img = new Image();
  img.onload = () => { state.photos[side] = img; drawCorners(side); };
  img.src = URL.createObjectURL(file);
}
$('fTop').onchange = (e) => loadPhoto('top', e.target.files[0]);
$('cTopCam').onchange = (e) => loadPhoto('top', e.target.files[0]);
$('fBot').onchange = (e) => loadPhoto('bottom', e.target.files[0]);
$('cBotCam').onchange = (e) => loadPhoto('bottom', e.target.files[0]);

const boardMM = () => { const w = +$('bw').value, h = +$('bh').value; return w > 0 && h > 0 ? [w, h] : null; };
const params = () => ({ copper_offset: +$('pOff').value, invert: $('pInv').checked, silk_mode: $('pSilk').value, channel: $('pChan').value, align: $('pAlign').checked });
const meta = () => ({ corners: state.corners, board_mm: boardMM(), components: state.components, params: params(), edits: state.edits });

$('btnSaveMeta').onclick = () => download('meta.json', JSON.stringify(meta(), null, 1), 'application/json');
$('fMeta').onchange = async (e) => {
  const m = JSON.parse(await e.target.files[0].text());
  state.corners = m.corners || state.corners;
  state.components = (m.components || []).map((c) => ({ pin1: null, value: '', ...c }));
  state.edits = { top: [], bottom: [], ...(m.edits || {}) };
  if (m.board_mm) { $('bw').value = m.board_mm[0]; $('bh').value = m.board_mm[1]; }
  const p = m.params || {};
  if (p.copper_offset != null) { $('pOff').value = p.copper_offset; $('pOffV').textContent = p.copper_offset; }
  $('pInv').checked = !!p.invert;
  if (p.silk_mode) $('pSilk').value = p.silk_mode;
  if (p.channel) $('pChan').value = p.channel;
  if ('align' in p) $('pAlign').checked = p.align;
  SIDES.forEach(drawCorners); renderCompTable(); drawFlat();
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
$('btnAuto').onclick = async () => {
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
};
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
  $('status').textContent = 'Đang nắn ảnh...';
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
    $('status').textContent = '';
    drawFlat();
  } catch (err) { $('status').textContent = err.message; }
}
$('btnRectify').onclick = rectify;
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
  renderCompTable(); drawFlat();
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
$('btnSuggest').onclick = async () => {
  if (!state.flat) { $('status').textContent = 'Hãy nắn thẳng ảnh trước (Bước 2).'; return; }
  $('status').textContent = 'Đang tìm linh kiện...';
  try {
    state.components = state.components.filter((c) => !c.suggested);   // gợi ý lại từ đầu, giữ hộp đã nhận
    const j = await post('/api/suggest-components');
    state.components.push(...j.suggestions.map((c) => ({ ...c, suggested: true })));
    state.sel = -1; renderCompTable(); drawFlat();
    $('status').textContent = j.suggestions.length ? `Có ${j.suggestions.length} hộp gợi ý – kiểm tra, đặt tên, xoá hộp sai.`
                                                   : 'Không tìm thêm được linh kiện nào.';
  } catch (err) { $('status').textContent = err.message; }
};
$('btnClearSug').onclick = () => { state.components = state.components.filter((c) => !c.suggested); state.sel = -1; renderCompTable(); drawFlat(); };

// ======================================================================= Bước 4: phân tích, hiển thị
$('btnAnalyze').onclick = async () => {
  if (!state.components.length &&
      !confirm('Chưa khoanh linh kiện nào (Bước 3) hoặc chưa mở meta.json.\n' +
               'Nếu phân tích ngay, mọi chân sẽ bị coi là điểm đo (TP) và schematic sẽ trống.\nVẫn phân tích?')) return;
  const nSug = state.components.filter((c) => c.suggested).length;
  if (nSug && !confirm(`Còn ${nSug} hộp gợi ý chưa đặt tên (R?1, C?2…).\nVẫn phân tích với tên tạm?`)) return;
  $('status').textContent = 'Đang phân tích...';
  try {
    const r = await post('/api/analyze-images');
    state.result = r; state.selNet = null;
    r.nets.forEach((n, k) => (state.netColor[n.name] = `hsl(${(k * 137.5) % 360},85%,55%)`));
    showResult();
    $('status').textContent = '';
  } catch (err) { $('status').textContent = err.message; }
};
function setRSide(s) { state.rside = s; $('rTop').classList.toggle('active', s === 'top'); $('rBot').classList.toggle('active', s === 'bottom'); drawBoard(); }
$('rTop').onclick = () => setRSide('top');
$('rBot').onclick = () => setRSide('bottom');
['lyIsl', 'lyPin', 'lyVia', 'lyComp'].forEach((id) => ($(id).onchange = drawBoard));
$('btnClear').onclick = () => selectNet(null);

function showResult() {
  const r = state.result;
  $('result').hidden = false;
  $('summary').innerHTML = `<b>${r.components.length}</b> linh kiện · <b>${r.pins.length}</b> chân · <b>${r.islands.length}</b> đảo đồng ·
    <b>${r.vias.length}</b> via · <b>${r.nets.length}</b> net`;
  if (!r.images[state.rside]) state.rside = Object.keys(r.images)[0];
  $('tNet').querySelector('tbody').innerHTML = r.nets.map((n) =>
    `<tr data-net="${n.name}"><td><b style="color:${state.netColor[n.name]}">■</b> <b>${n.name}</b></td><td>${n.pins.join(', ')}</td><td>${n.route_text}</td></tr>`).join('');
  $('tNet').querySelectorAll('tr[data-net]').forEach((tr) => (tr.onclick = () => selectNet(tr.dataset.net)));
  $('tIsl').querySelector('tbody').innerHTML = r.islands.map((i) =>
    `<tr data-net="${i.net}"><td><b>${i.id}</b></td><td>${i.side === 'top' ? 'trên' : 'dưới'}</td><td>${i.net}</td><td>${i.area_mm2}</td>
     <td>${i.pins.join(', ')}</td><td>${i.components.join(', ')}</td><td>${i.vias.join(', ')}</td></tr>`).join('');
  $('sch').innerHTML = r.schematic_wired_svg;
  $('sch').querySelectorAll('[data-net]').forEach((el) => (el.onclick = () => selectNet(el.dataset.net)));
  setRSide(state.rside);
}
function selectNet(name) {
  state.selNet = name && state.selNet !== name ? name : null;
  $('tNet').querySelectorAll('tr[data-net]').forEach((tr) => tr.classList.toggle('sel', tr.dataset.net === state.selNet));
  $('sch').querySelectorAll('[data-net]').forEach((el) => {
    el.classList.toggle('dim', !!state.selNet && el.dataset.net !== state.selNet);
    el.classList.toggle('hl', el.dataset.net === state.selNet);
  });
  if (state.selNet) {
    const n = state.result.nets.find((x) => x.name === state.selNet);
    $('info').innerHTML = `<b>${n.name}</b> nối ${n.pins.length} chân: ${n.pins.join(', ')}<br>Linh kiện: ${n.components.join(', ')}<br>Đường đi: ${n.route_text}`;
  }
  drawBoard();
}
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
function drawBoard() {
  const r = state.result, side = state.rside, svg = $('ovSvg');
  const Wb = r.board.width_px, Hb = r.board.height_px, ppm = r.board.px_per_mm, fs = Math.max(11, Wb / 95);
  $('ovImg').src = 'data:image/jpeg;base64,' + r.images[side];
  svg.setAttribute('viewBox', `0 0 ${Wb} ${Hb}`);
  const op = (net) => (state.selNet && net !== state.selNet ? 0.1 : 1);
  let s = '';
  if ($('lyIsl').checked)
    for (const i of r.islands) {
      if (i.side !== side || i.contour.length < 3) continue;
      const sel = i.net === state.selNet;
      s += `<polygon class="isl" data-id="${i.id}" points="${i.contour.map((p) => p.join(',')).join(' ')}"
        fill="${state.netColor[i.net] || '#999'}" fill-opacity="${0.5 * op(i.net)}" stroke="${sel ? '#fff' : 'none'}" stroke-width="2"/>`;
      s += `<text x="${i.x}" y="${i.y}" font-size="${fs}" fill="#fff" stroke="#000" stroke-width="3" paint-order="stroke" opacity="${op(i.net)}" pointer-events="none">${i.id}</text>`;
    }
  if ($('lyComp').checked)
    for (const c of r.components) {
      const [x0, y0, x1, y1] = c.box;
      s += `<rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" fill="none" stroke="#00e5ff" stroke-width="1.5"/>`;
      s += `<text x="${x0 + 2}" y="${y0 - 3}" font-size="${fs}" fill="#00e5ff" stroke="#000" stroke-width="3" paint-order="stroke">${esc(c.ref)}</text>`;
    }
  if ($('lyVia').checked)
    for (const v of r.vias)
      s += `<circle cx="${v.x}" cy="${v.y}" r="${v.r + 3}" fill="none" stroke="#ff4dff" stroke-width="2" opacity="${op(v.net)}"/>
        <text x="${v.x + 6}" y="${v.y + fs}" font-size="${fs * 0.85}" fill="#ff9dff" stroke="#000" stroke-width="3" paint-order="stroke" opacity="${op(v.net)}">${v.id}</text>`;
  if ($('lyPin').checked)
    for (const p of r.pins) {
      if (!p.sides.includes(side) && !p.tht) continue;
      s += `<circle class="isl" data-pin="${esc(p.name)}" cx="${p.x}" cy="${p.y}" r="${ppm * 0.55}" fill="rgba(0,0,0,.01)"
        stroke="${p.net === state.selNet ? '#ffeb3b' : '#fff'}" stroke-width="${p.net === state.selNet ? 3 : 1.5}" opacity="${op(p.net)}"/>`;
      s += `<text x="${p.x + ppm * 0.6}" y="${p.y - ppm * 0.5}" font-size="${fs * 0.85}" fill="#ffeb3b" stroke="#000" stroke-width="3" paint-order="stroke" opacity="${op(p.net)}" pointer-events="none">${p.number}</text>`;
    }
  svg.innerHTML = s;
  svg.querySelectorAll('polygon.isl').forEach((el) => (el.onclick = () => {
    const i = r.islands.find((x) => x.id === el.dataset.id);
    selectNet(i.net === state.selNet ? state.selNet : i.net);
    $('info').innerHTML = `<b>Đảo ${i.id}</b> (mặt ${i.side === 'top' ? 'trên' : 'dưới'}, ${i.area_mm2} mm², net ${i.net})<br>
      Nối các chân: ${i.pins.join(', ') || '—'}<br>Đi qua linh kiện: ${i.components.join(', ') || '—'}<br>Via: ${i.vias.join(', ') || '—'}`;
  }));
  svg.querySelectorAll('circle[data-pin]').forEach((el) => (el.onclick = () => {
    const p = r.pins.find((x) => x.name === el.dataset.pin);
    selectNet(p.net);
    $('info').innerHTML = `<b>Chân ${p.name}</b> (linh kiện ${p.ref || '—'}, chân số ${p.number}${p.tht ? ', xuyên lỗ' : ''}) thuộc net <b>${p.net}</b>,
      nằm trên đảo ${Object.values(p.islands).join(', ') || '—'}`;
  }));
}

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
  const b = await (await fetch('data:image/jpeg;base64,' + state.result.overlays[state.rside])).blob();
  download(`chu_thich_${state.rside}.jpg`, b);
};
