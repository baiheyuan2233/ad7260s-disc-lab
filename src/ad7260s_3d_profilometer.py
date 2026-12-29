"""
Sony Optiarc AD-7260S (MC-10045) High-Precision 3D Optical Disc Profilometer (v2)
Upgrades:
  - 48-ring high-density radial scan (6,144 samples per channel = 12,288 16-bit ADC samples)
  - True Z-sorted Shaded 3D Surface Mesh (Painter's algorithm quads + directional lighting)
  - Circular Gaussian smoothing slider (raw micro-roughness <-> macro axial warp)
  - Z-exaggeration slider, mouse-wheel zoom, 360° orbit, auto-rotate, 4 scientific colormaps
  - Interactive Polar Hover Probe (live radius mm, LBA, MSF, ADC value)

100% READ-ONLY & NON-DESTRUCTIVE.
"""
import argparse
import json
import math
import os
import struct
import time
import webbrowser
from ad7260s_laser_lab import AD7260SLab

OUT_DIR = r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research"


def get_max_lba(drv):
    st, sense, cap = drv.scsi([0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], data_in_len=8)
    if st == 0 and len(cap) >= 4:
        return struct.unpack(">I", cap[:4])[0]
    return 300000


def lba_to_radius_mm(lba, max_lba=359849):
    r0, r1 = 25.0, 58.0
    frac = max(0.0, min(1.0, lba / float(max_lba)))
    return math.sqrt(r0 * r0 + (r1 * r1 - r0 * r0) * frac)


def scan_disc(drive="E", rings=48):
    results = []
    with AD7260SLab(drive) as drv:
        st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        if st != 0:
            raise RuntimeError(f"Drive {drive}: not ready (st={st}, sense={[hex(x) for x in sense]})")
        max_lba = get_max_lba(drv)
        try:
            temp_c = drv.read_telemetry()[10]
        except Exception:
            temp_c = None

        print(f"High-precision scanning {drive}: max_lba={max_lba}, rings={rings}, temp={temp_c}C ...")
        end_lba = max(1000, min(max_lba - 32, 335000))
        for idx in range(rings):
            lba = int(150 + (end_lba - 150) * idx / max(1, rings - 1))
            drv.scsi([0x2B, 0, (lba >> 24) & 0xFF, (lba >> 16) & 0xFF, (lba >> 8) & 0xFF, lba & 0xFF, 0, 0, 0, 0])
            st_rd, _, _ = drv.scsi([0x28, 0, (lba >> 24) & 0xFF, (lba >> 16) & 0xFF, (lba >> 8) & 0xFF, lba & 0xFF, 0, 0, 1, 0], data_in_len=2048)

            fe = drv.capture_adc_scope(0)
            te = drv.capture_adc_scope(1)
            msf_f = drv.read_sfr8(0x404C)
            msf_s = drv.read_sfr8(0x404D)
            msf_m = drv.read_sfr8(0x404E)

            fe_mean = sum(fe) / len(fe)
            fe_rms = math.sqrt(sum((v - fe_mean) ** 2 for v in fe) / len(fe))
            fe_pp = max(fe) - min(fe)
            te_mean = sum(te) / len(te)
            te_rms = math.sqrt(sum((v - te_mean) ** 2 for v in te) / len(te))
            te_pp = max(te) - min(te)
            r_mm = lba_to_radius_mm(lba)

            results.append({
                "ring": idx,
                "lba": lba,
                "radius_mm": round(r_mm, 2),
                "msf": f"{msf_m:02X}:{msf_s:02X}:{msf_f:02X}",
                "read_ok": (st_rd == 0),
                "fe_pp": fe_pp,
                "fe_rms": round(fe_rms, 1),
                "te_pp": te_pp,
                "te_rms": round(te_rms, 1),
                "fe": fe,
                "te": te,
            })
            if (idx + 1) % 8 == 0 or idx == 0 or idx == rings - 1:
                print(f"  Ring {idx+1:2d}/{rings} | LBA {lba:6d} | r={r_mm:5.2f}mm | rd={'OK' if st_rd==0 else 'ER'} | FE_pp={fe_pp:5d} | TE_pp={te_pp:5d}")

        drv.scsi([0x2B, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    return {
        "drive": drive,
        "max_lba": max_lba,
        "temp_c": temp_c,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "rings": results,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>AD-7260S 高精度 3D 光学轮廓仪 v2</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #070a0f; color: #e6edf3; font-family: "Segoe UI", system-ui, sans-serif; user-select: none; }
  header { padding: 12px 20px; background: #0f141c; border-bottom: 1px solid #212936; display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
  header h1 { margin: 0; font-size: 16px; background: linear-gradient(90deg, #58a6ff, #39d353); -webkit-background-clip: text; -webkit-text-fill-color: transparent; font-weight: 700; }
  .meta { font-family: Consolas, monospace; font-size: 12px; color: #8b949e; }
  .toolbar { padding: 10px 20px; background: #0c1017; border-bottom: 1px solid #1b222d; display: flex; align-items: center; gap: 16px; flex-wrap: wrap; font-size: 12px; }
  .ctrl { display: flex; align-items: center; gap: 6px; color: #b1bac4; }
  button, select { background: #161b22; color: #e6edf3; border: 1px solid #30363d; border-radius: 6px; padding: 5px 10px; cursor: pointer; font-size: 12px; }
  button:hover { background: #21262d; }
  button.active { background: #1f6feb; border-color: #388bfd; color: #fff; }
  input[type=range] { accent-color: #388bfd; width: 95px; cursor: pointer; }
  .main { display: grid; grid-template-columns: 1fr 1.15fr; gap: 14px; padding: 14px 20px; }
  .card { background: #0d121a; border: 1px solid #1e2633; border-radius: 12px; padding: 12px 14px; position: relative; box-shadow: 0 8px 28px rgba(0,0,0,0.45); }
  .card h2 { margin: 0 0 8px; font-size: 13px; color: #c9d1d9; display: flex; justify-content: space-between; align-items: center; }
  canvas { width: 100%; display: block; background: radial-gradient(circle at center, #0e1520 0%, #06090e 100%); border-radius: 8px; }
  .full { grid-column: 1 / -1; }
  .legend { display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: #8b949e; margin-top: 8px; font-family: Consolas, monospace; }
  .bar { height: 10px; width: 220px; border-radius: 5px; border: 1px solid #2b3340; }
  #tooltip { position: absolute; pointer-events: none; background: rgba(13,17,23,0.92); border: 1px solid #388bfd; border-radius: 6px; padding: 6px 9px; font-family: Consolas, monospace; font-size: 11px; color: #e6edf3; display: none; z-index: 10; line-height: 1.45; }
</style>
</head>
<body>
<header>
  <h1>AD-7260S 高精度 3D 光学轮廓仪 v2</h1>
  <span class="meta" id="metaText"></span>
</header>

<div class="toolbar">
  <div class="ctrl">
    <button id="btnFE" class="active" onclick="setMode('fe')">聚焦误差 FE (轴向翘曲)</button>
    <button id="btnTE" onclick="setMode('te')">循迹误差 TE (径向偏心)</button>
  </div>
  <div class="ctrl">
    <span>配色:</span>
    <select id="selCmap" onchange="renderAll()">
      <option value="inferno" selected>Inferno (科研熔岩)</option>
      <option value="viridis">Viridis (经典科学)</option>
      <option value="cyber">Cyber (青紫霓虹)</option>
      <option value="turbo">Turbo (高对比彩虹)</option>
    </select>
  </div>
  <div class="ctrl">
    <span>高斯平滑:</span>
    <input type="range" id="rngSmooth" min="0" max="8" step="1" value="3" oninput="onParam()">
    <span id="valSmooth" class="meta">3</span>
  </div>
  <div class="ctrl">
    <span>3D 高度倍率:</span>
    <input type="range" id="rngZ" min="0.3" max="3.0" step="0.1" value="1.3" oninput="onParam()">
    <span id="valZ" class="meta">1.3x</span>
  </div>
  <div class="ctrl">
    <button id="btnSpin" class="active" onclick="toggleSpin()">自动旋转: 开</button>
    <button onclick="resetView()">重置视角</button>
  </div>
</div>

<div class="main">
  <div class="card">
    <h2><span>2D 高精度极坐标热力图 (悬停查看物理坐标)</span><span class="meta" id="polarRange"></span></h2>
    <canvas id="cPolar" width="560" height="560"></canvas>
    <div id="tooltip"></div>
    <div class="legend">
      <span>低谷 / 凹陷</span>
      <div class="bar" id="cbar"></div>
      <span>高峰 / 凸起</span>
    </div>
  </div>

  <div class="card">
    <h2><span>3D 实体着色形貌曲面 (左键拖动旋转 · 滚轮缩放)</span><span class="meta" id="viewInfo"></span></h2>
    <canvas id="c3d" width="660" height="560"></canvas>
    <div class="legend">
      <span>光照着色实心曲面 (Painter Z-Sort + 方向光)</span>
      <span id="defectBadge" style="color:#f78166"></span>
    </div>
  </div>

  <div class="card full">
    <h2><span>径向波动剖面曲线 (内圈 r=25mm → 外圈 r=58mm)</span><span class="meta">青色: FE_PP (轴向) | 琥珀色: TE_PP (径向) | 红点: 读取异常/瑕疵</span></h2>
    <canvas id="cRadial" width="1240" height="200"></canvas>
  </div>
</div>

<script>
const SCAN = __SCAN_JSON__;
let mode = 'fe';
let smoothRadius = 3;
let zScale = 1.3;
let rotZ = 0.5, rotX = 0.85, zoom = 1.0;
let autoSpin = true, dragging = false, lastX = 0, lastY = 0;
let smoothedData = [];
let dataMin = 0, dataMax = 1;

const CMAPS = {
  inferno: [[10,8,28],[87,16,110],[188,55,84],[249,142,9],[252,255,164]],
  viridis: [[68,1,84],[59,82,139],[33,145,140],[94,201,98],[253,231,37]],
  cyber:   [[8,14,38],[22,68,145],[0,196,214],[170,85,255],[255,120,220]],
  turbo:   [[24,36,120],[0,150,220],[40,230,140],[255,210,50],[235,55,55]]
};

document.getElementById('metaText').textContent =
  `Drive ${SCAN.drive}: | ${SCAN.rings.length} 圈 × 128 点 | max_lba=${SCAN.max_lba} | Temp=${SCAN.temp_c}°C | ${SCAN.timestamp}`;

const errRings = SCAN.rings.filter(r => !r.read_ok);
document.getElementById('defectBadge').textContent = errRings.length
  ? `检测到 ${errRings.length} 处读取异常区 (r=${errRings.map(r=>r.radius_mm+'mm').join(', ')})`
  : '全盘读取正常 (0 读取错误)';

function sampleColor(t, shade=1.0) {
  t = Math.max(0, Math.min(1, t));
  const stops = CMAPS[document.getElementById('selCmap').value] || CMAPS.inferno;
  const p = t * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(p));
  const f = p - i;
  const r = Math.min(255, Math.round((stops[i][0] + (stops[i+1][0] - stops[i][0]) * f) * shade));
  const g = Math.min(255, Math.round((stops[i][1] + (stops[i+1][1] - stops[i][1]) * f) * shade));
  const b = Math.min(255, Math.round((stops[i][2] + (stops[i+1][2] - stops[i][2]) * f) * shade));
  return `rgb(${r},${g},${b})`;
}

function updateColorbar() {
  const stops = CMAPS[document.getElementById('selCmap').value] || CMAPS.inferno;
  const css = stops.map(c => `rgb(${c[0]},${c[1]},${c[2]})`).join(', ');
  document.getElementById('cbar').style.background = `linear-gradient(90deg, ${css})`;
}

function recomputeSmoothed() {
  const nr = SCAN.rings.length;
  const r = smoothRadius;
  // Circular Gaussian smoothing along each ring, then light radial blend
  const temp = SCAN.rings.map(ring => {
    const src = ring[mode];
    const n = src.length;
    if (r === 0) return src.slice();
    const out = new Array(n);
    const sigma = Math.max(0.8, r * 0.55);
    const weights = [];
    let wsum = 0;
    for (let k = -r; k <= r; k++) {
      const w = Math.exp(-(k * k) / (2 * sigma * sigma));
      weights.push(w); wsum += w;
    }
    for (let i = 0; i < n; i++) {
      let acc = 0;
      for (let k = -r; k <= r; k++) {
        acc += src[(i + k + n) % n] * weights[k + r];
      }
      out[i] = acc / wsum;
    }
    return out;
  });

  // Optional 1-pass radial smoothing when smoothRadius >= 2
  smoothedData = temp.map((row, ri) => {
    if (r < 2) return row;
    const prev = temp[Math.max(0, ri - 1)];
    const next = temp[Math.min(nr - 1, ri + 1)];
    return row.map((v, k) => 0.25 * prev[k] + 0.5 * v + 0.25 * next[k]);
  });

  dataMin = Infinity; dataMax = -Infinity;
  for (const row of smoothedData) {
    for (const v of row) {
      if (v < dataMin) dataMin = v;
      if (v > dataMax) dataMax = v;
    }
  }
  if (dataMax === dataMin) dataMax = dataMin + 1;
  document.getElementById('polarRange').textContent = `${Math.round(dataMin)} .. ${Math.round(dataMax)} LSB`;
}

function drawPolar() {
  const c = document.getElementById('cPolar');
  const ctx = c.getContext('2d');
  const w = c.width, h = c.height, cx = w/2, cy = h/2;
  ctx.clearRect(0, 0, w, h);

  const R_in = 92, R_out = 258;
  const nr = smoothedData.length;
  const dr = (R_out - R_in) / nr;
  const span = dataMax - dataMin;

  for (let ri = 0; ri < nr; ri++) {
    const r0 = R_in + ri * dr;
    const r1 = r0 + dr + 0.9;
    const row = smoothedData[ri];
    const n = row.length;
    const dth = (Math.PI * 2) / n;
    for (let k = 0; k < n; k++) {
      ctx.fillStyle = sampleColor((row[k] - dataMin) / span);
      const a0 = k * dth;
      const a1 = a0 + dth + 0.012;
      ctx.beginPath();
      ctx.arc(cx, cy, r1, a0, a1);
      ctx.arc(cx, cy, r0, a1, a0, true);
      ctx.closePath();
      ctx.fill();
    }
  }

  // Subtle concentric radius rings & labels
  ctx.strokeStyle = 'rgba(255,255,255,0.18)';
  ctx.lineWidth = 1;
  ctx.font = '10px Consolas';
  ctx.fillStyle = 'rgba(255,255,255,0.55)';
  ctx.textAlign = 'left';
  for (const mm of [25, 35, 45, 58]) {
    const rr = R_in + (R_out - R_in) * (mm - 25) / (58 - 25);
    ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2); ctx.stroke();
    ctx.fillText(mm + 'mm', cx + 4, cy - rr + 11);
  }

  // Inner hub
  ctx.fillStyle = '#070a0f';
  ctx.beginPath(); ctx.arc(cx, cy, 46, 0, Math.PI * 2); ctx.fill();
  ctx.strokeStyle = '#30363d'; ctx.lineWidth = 1.5; ctx.stroke();
  ctx.fillStyle = '#8b949e'; ctx.font = 'bold 12px Consolas'; ctx.textAlign = 'center';
  ctx.fillText('CD-R', cx, cy + 4);
}

function draw3D() {
  const c = document.getElementById('c3d');
  const ctx = c.getContext('2d');
  const w = c.width, h = c.height, cx = w/2, cy = h/2 + 24;
  ctx.clearRect(0, 0, w, h);

  const nr = smoothedData.length;
  const span = dataMax - dataMin;
  const mid = (dataMin + dataMax) / 2;
  const stepA = 2; // 64 angular quads per ring
  const nA = 128 / stepA;
  const cz = Math.cos(rotZ), sz = Math.sin(rotZ);
  const cxR = Math.cos(rotX), sxR = Math.sin(rotX);

  function proj(x, y, z) {
    const x1 = x * cz - y * sz;
    const y1 = x * sz + y * cz;
    const y2 = y1 * cxR - z * sxR;
    const z2 = y1 * sxR + z * cxR;
    const persp = (580 * zoom) / (600 + z2);
    return [cx + x1 * persp, cy + y2 * persp, z2];
  }

  // Precompute projected grid vertices
  const verts = [];
  for (let ri = 0; ri < nr; ri++) {
    const rad = 68 + (165 * ri) / Math.max(1, nr - 1);
    const row = smoothedData[ri];
    const vrow = [];
    for (let ai = 0; ai < nA; ai++) {
      const k = ai * stepA;
      const th = (k / 128) * Math.PI * 2;
      const val = row[k];
      const z = ((val - mid) / span) * 62 * zScale;
      const p = proj(rad * Math.cos(th), rad * Math.sin(th), z);
      vrow.push({ x: p[0], y: p[1], depth: p[2], t: (val - dataMin) / span, z });
    }
    verts.push(vrow);
  }

  // Build shaded quads & sort back-to-front (Painter's algorithm)
  const quads = [];
  for (let ri = 0; ri < nr - 1; ri++) {
    for (let ai = 0; ai < nA; ai++) {
      const ai2 = (ai + 1) % nA;
      const p00 = verts[ri][ai];
      const p01 = verts[ri][ai2];
      const p11 = verts[ri + 1][ai2];
      const p10 = verts[ri + 1][ai];
      const depth = (p00.depth + p01.depth + p11.depth + p10.depth) * 0.25;
      const avgT = (p00.t + p01.t + p11.t + p10.t) * 0.25;
      // Simple slope-based directional lighting for crisp 3D relief
      const dzR = (p10.z - p00.z);
      const dzA = (p01.z - p00.z);
      const shade = Math.max(0.55, Math.min(1.28, 0.92 + (dzR * 0.015 - dzA * 0.012)));
      quads.push({ p00, p01, p11, p10, depth, avgT, shade });
    }
  }
  quads.sort((a, b) => b.depth - a.depth);

  for (const q of quads) {
    ctx.fillStyle = sampleColor(q.avgT, q.shade);
    ctx.beginPath();
    ctx.moveTo(q.p00.x, q.p00.y);
    ctx.lineTo(q.p01.x, q.p01.y);
    ctx.lineTo(q.p11.x, q.p11.y);
    ctx.lineTo(q.p10.x, q.p10.y);
    ctx.closePath();
    ctx.fill();
  }

  document.getElementById('viewInfo').textContent = `Zoom ${(zoom*100).toFixed(0)}% | Pitch ${(rotX*57.3).toFixed(0)}°`;
}

function drawRadial() {
  const c = document.getElementById('cRadial');
  const ctx = c.getContext('2d');
  const w = c.width, h = c.height;
  ctx.clearRect(0, 0, w, h);
  const padL = 55, padR = 25, padT = 18, padB = 28;
  const pw = w - padL - padR, ph = h - padT - padB;
  const feVals = SCAN.rings.map(r => r.fe_pp);
  const teVals = SCAN.rings.map(r => r.te_pp);
  const mx = Math.max(...feVals, ...teVals, 1000) * 1.12;

  ctx.strokeStyle = '#19222d'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = padT + ph * i / 4;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillStyle = '#8b949e'; ctx.font = '10px Consolas'; ctx.textAlign = 'right';
    ctx.fillText(Math.round(mx * (1 - i / 4)), padL - 6, y + 3);
  }

  function plot(vals, color, fillAlpha) {
    ctx.beginPath();
    vals.forEach((v, i) => {
      const x = padL + pw * i / Math.max(1, vals.length - 1);
      const y = padT + ph * (1 - v / mx);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color; ctx.lineWidth = 2.2; ctx.stroke();
    ctx.lineTo(padL + pw, padT + ph);
    ctx.lineTo(padL, padT + ph);
    ctx.closePath();
    ctx.fillStyle = fillAlpha; ctx.fill();
  }
  plot(feVals, '#00e5ff', 'rgba(0,229,255,0.08)');
  plot(teVals, '#ffb74d', 'rgba(255,183,77,0.06)');

  // Highlight read-error rings
  SCAN.rings.forEach((r, i) => {
    if (!r.read_ok) {
      const x = padL + pw * i / Math.max(1, SCAN.rings.length - 1);
      const y = padT + ph * (1 - r.fe_pp / mx);
      ctx.fillStyle = '#ff4d4f';
      ctx.beginPath(); ctx.arc(x, y, 5, 0, Math.PI * 2); ctx.fill();
    }
  });

  ctx.fillStyle = '#8b949e'; ctx.font = '10px Consolas'; ctx.textAlign = 'center';
  for (let i = 0; i < SCAN.rings.length; i += Math.max(1, Math.floor(SCAN.rings.length / 9))) {
    const x = padL + pw * i / Math.max(1, SCAN.rings.length - 1);
    ctx.fillText(SCAN.rings[i].radius_mm + 'mm', x, h - 8);
  }
}

function renderAll() {
  updateColorbar();
  recomputeSmoothed();
  drawPolar();
  draw3D();
  drawRadial();
}

function onParam() {
  smoothRadius = parseInt(document.getElementById('rngSmooth').value, 10);
  zScale = parseFloat(document.getElementById('rngZ').value);
  document.getElementById('valSmooth').textContent = smoothRadius;
  document.getElementById('valZ').textContent = zScale.toFixed(1) + 'x';
  renderAll();
}

function setMode(m) {
  mode = m;
  document.getElementById('btnFE').className = m === 'fe' ? 'active' : '';
  document.getElementById('btnTE').className = m === 'te' ? 'active' : '';
  renderAll();
}

function toggleSpin() {
  autoSpin = !autoSpin;
  const b = document.getElementById('btnSpin');
  b.textContent = '自动旋转: ' + (autoSpin ? '开' : '关');
  b.className = autoSpin ? 'active' : '';
}

function resetView() {
  rotZ = 0.5; rotX = 0.85; zoom = 1.0;
  draw3D();
}

// 3D Orbit + Wheel Zoom
const c3 = document.getElementById('c3d');
c3.addEventListener('mousedown', e => { dragging = true; autoSpin = false; document.getElementById('btnSpin').textContent = '自动旋转: 关'; document.getElementById('btnSpin').className = ''; lastX = e.clientX; lastY = e.clientY; });
window.addEventListener('mouseup', () => dragging = false);
window.addEventListener('mousemove', e => {
  if (!dragging) return;
  rotZ += (e.clientX - lastX) * 0.008;
  rotX = Math.max(0.18, Math.min(1.48, rotX + (e.clientY - lastY) * 0.008));
  lastX = e.clientX; lastY = e.clientY;
  draw3D();
});
c3.addEventListener('wheel', e => {
  e.preventDefault();
  zoom = Math.max(0.55, Math.min(2.2, zoom * (e.deltaY < 0 ? 1.08 : 0.92)));
  draw3D();
}, { passive: false });

// Polar Hover Probe
const cp = document.getElementById('cPolar');
const tip = document.getElementById('tooltip');
cp.addEventListener('mousemove', e => {
  const rect = cp.getBoundingClientRect();
  const sx = (e.clientX - rect.left) * (cp.width / rect.width);
  const sy = (e.clientY - rect.top) * (cp.height / rect.height);
  const dx = sx - cp.width / 2, dy = sy - cp.height / 2;
  const dist = Math.hypot(dx, dy);
  const R_in = 92, R_out = 258;
  if (dist < R_in || dist > R_out) { tip.style.display = 'none'; return; }
  const ri = Math.min(SCAN.rings.length - 1, Math.max(0, Math.floor((dist - R_in) / (R_out - R_in) * SCAN.rings.length)));
  let ang = Math.atan2(dy, dx); if (ang < 0) ang += Math.PI * 2;
  const ki = Math.min(127, Math.floor(ang / (Math.PI * 2) * 128));
  const ring = SCAN.rings[ri];
  const val = Math.round(smoothedData[ri][ki]);
  tip.style.display = 'block';
  tip.style.left = Math.min(rect.width - 170, (e.clientX - rect.left) + 14) + 'px';
  tip.style.top = Math.max(36, (e.clientY - rect.top) - 10) + 'px';
  tip.innerHTML = `<b>Ring ${ri+1}/${SCAN.rings.length}</b> (r=${ring.radius_mm}mm)<br>` +
    `LBA: ${ring.lba} | MSF: ${ring.msf}<br>` +
    `${mode.toUpperCase()}: <b>${val} LSB</b> (${ring.read_ok ? 'OK' : '<span style="color:#ff4d4f">READ ERR</span>'})`;
});
cp.addEventListener('mouseleave', () => tip.style.display = 'none');

function anim() {
  if (autoSpin && !dragging) {
    rotZ += 0.008;
    draw3D();
  }
  requestAnimationFrame(anim);
}

renderAll();
requestAnimationFrame(anim);
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description="AD-7260S High-Precision 3D Optical Disc Profilometer v2")
    ap.add_argument("--drive", default="E")
    ap.add_argument("--rings", type=int, default=48, help="Number of concentric radial rings to scan")
    ap.add_argument("--no-open", action="store_true", help="Do not auto-open browser")
    args = ap.parse_args()

    scan = scan_disc(drive=args.drive, rings=args.rings)
    json_path = os.path.join(OUT_DIR, "disc_3d_scan.json")
    html_path = os.path.join(OUT_DIR, "disc_3d_profilometer.html")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(scan, f, indent=2)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(HTML_TEMPLATE.replace("__SCAN_JSON__", json.dumps(scan)))
    print(f"\nSaved High-Precision 3D Data: {json_path}")
    print(f"Saved Interactive 3D Shaded Viewer: {html_path}")
    if not args.no_open:
        webbrowser.open("file:///" + html_path.replace("\\", "/"))


if __name__ == "__main__":
    main()
