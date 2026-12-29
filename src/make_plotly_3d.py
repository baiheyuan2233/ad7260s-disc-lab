"""
Generate a publication-grade WebGL 3D Optical Profilometer viewer using Plotly.js
from existing disc_3d_scan.json (zero re-scan needed).
"""
import json
import os
import webbrowser

OUT_DIR = r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research"
JSON_PATH = os.path.join(OUT_DIR, "disc_3d_scan.json")
HTML_PATH = os.path.join(OUT_DIR, "disc_3d_profilometer_plotly.html")

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>AD-7260S 科研级 WebGL 3D 光学轮廓仪 (Plotly)</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #0b0e14; color: #e6edf3; font-family: "Segoe UI", system-ui, sans-serif; }
  header { padding: 12px 22px; background: #121720; border-bottom: 1px solid #232c3b; display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
  header h1 { margin: 0; font-size: 16px; color: #58a6ff; }
  .meta { font-family: Consolas, monospace; font-size: 12px; color: #8b949e; }
  .bar { padding: 10px 22px; background: #0e131b; border-bottom: 1px solid #1d2533; display: flex; align-items: center; gap: 14px; flex-wrap: wrap; font-size: 13px; }
  button, select { background: #1c2330; color: #e6edf3; border: 1px solid #303b4d; border-radius: 6px; padding: 5px 12px; cursor: pointer; font-size: 12px; }
  button.active { background: #1f6feb; border-color: #388bfd; color: #fff; }
  input[type=range] { accent-color: #388bfd; width: 100px; vertical-align: middle; }
  .grid { display: grid; grid-template-columns: 1.35fr 1fr; gap: 14px; padding: 14px 20px; }
  .card { background: #111620; border: 1px solid #1f2837; border-radius: 10px; padding: 10px; }
  .full { grid-column: 1 / -1; }
  #plot3d { width: 100%; height: 580px; }
  #plotPolar { width: 100%; height: 580px; }
  #plotRadial { width: 100%; height: 240px; }
</style>
</head>
<body>
<header>
  <h1>AD-7260S 科研级 WebGL 3D 光学轮廓仪 (Plotly.js)</h1>
  <span class="meta" id="meta"></span>
</header>
<div class="bar">
  <button id="bFE" class="active" onclick="setMode('fe')">聚焦误差 FE (轴向翘曲/高度)</button>
  <button id="bTE" onclick="setMode('te')">循迹误差 TE (径向偏心)</button>
  <span>配色:
    <select id="cmap" onchange="render()">
      <option value="Inferno" selected>Inferno</option>
      <option value="Viridis">Viridis</option>
      <option value="Portland">Portland</option>
      <option value="Electric">Electric</option>
      <option value="Jet">Jet</option>
    </select>
  </span>
  <span>高斯平滑: <input type="range" id="smooth" min="0" max="10" value="4" oninput="render()"> <b id="smoothVal">4</b></span>
  <span>等高线投影: <input type="checkbox" id="chkContour" checked onchange="render()"></span>
</div>

<div class="grid">
  <div class="card"><div id="plot3d"></div></div>
  <div class="card"><div id="plotPolar"></div></div>
  <div class="card full"><div id="plotRadial"></div></div>
</div>

<script>
const SCAN = __SCAN_JSON__;
let mode = 'fe';
document.getElementById('meta').textContent =
  `Drive ${SCAN.drive}: | ${SCAN.rings.length} 圈 × 128 点 | max_lba=${SCAN.max_lba} | Temp=${SCAN.temp_c}°C | ${SCAN.timestamp}`;

function setMode(m) {
  mode = m;
  document.getElementById('bFE').className = m === 'fe' ? 'active' : '';
  document.getElementById('bTE').className = m === 'te' ? 'active' : '';
  render();
}

function smoothGrid(rings, r) {
  const nr = rings.length;
  const rows = rings.map(ring => {
    const src = ring[mode];
    const n = src.length;
    if (r === 0) return src.slice();
    const sigma = Math.max(0.9, r * 0.6);
    const w = []; let ws = 0;
    for (let k = -r; k <= r; k++) { const v = Math.exp(-k*k/(2*sigma*sigma)); w.push(v); ws += v; }
    return src.map((_, i) => {
      let acc = 0;
      for (let k = -r; k <= r; k++) acc += src[(i + k + n) % n] * w[k + r];
      return acc / ws;
    });
  });
  if (r < 2) return rows;
  return rows.map((row, ri) => {
    const p = rows[Math.max(0, ri - 1)], q = rows[Math.min(nr - 1, ri + 1)];
    return row.map((v, k) => 0.25 * p[k] + 0.5 * v + 0.25 * q[k]);
  });
}

function render() {
  const sm = parseInt(document.getElementById('smooth').value, 10);
  document.getElementById('smoothVal').textContent = sm;
  const cmap = document.getElementById('cmap').value;
  const showContour = document.getElementById('chkContour').checked;
  const grid = smoothGrid(SCAN.rings, sm);

  const X = [], Y = [], Z = [];
  const pX = [], pY = [], pZ = [];
  for (let ri = 0; ri < SCAN.rings.length; ri++) {
    const rad = SCAN.rings[ri].radius_mm;
    const row = grid[ri];
    const xr = [], yr = [], zr = [];
    // Close the 360-degree seam (0..128)
    for (let k = 0; k <= 128; k++) {
      const idx = k % 128;
      const th = (idx / 128) * Math.PI * 2;
      const x = rad * Math.cos(th);
      const y = rad * Math.sin(th);
      xr.push(x); yr.push(y); zr.push(row[idx]);
      if (k < 128) { pX.push(x); pY.push(y); pZ.push(row[idx]); }
    }
    X.push(xr); Y.push(yr); Z.push(zr);
  }

  const zTitle = mode === 'fe' ? 'Focus Error (LSB)' : 'Tracking Error (LSB)';
  const surfaceTrace = {
    type: 'surface',
    x: X, y: Y, z: Z,
    colorscale: cmap,
    lighting: { ambient: 0.55, diffuse: 0.85, specular: 0.45, roughness: 0.35, fresnel: 0.2 },
    lightposition: { x: 100, y: 120, z: 200 },
    contours: {
      z: { show: showContour, usecolormap: true, highlightcolor: '#ffffff', project: { z: showContour } }
    },
    colorbar: { title: zTitle, thickness: 14, len: 0.78, tickfont: { color: '#9ca3af' }, titlefont: { color: '#c9d1d9' } }
  };

  Plotly.react('plot3d', [surfaceTrace], {
    title: { text: `WebGL 3D 表面形貌 (${mode.toUpperCase()})`, font: { color: '#e6edf3', size: 14 } },
    paper_bgcolor: '#111620', plot_bgcolor: '#111620',
    margin: { l: 0, r: 0, t: 38, b: 0 },
    scene: {
      xaxis: { title: 'X (mm)', color: '#8b949e', gridcolor: '#232c3b', zerolinecolor: '#303b4d', backgroundcolor: '#0b0e14', showbackground: true },
      yaxis: { title: 'Y (mm)', color: '#8b949e', gridcolor: '#232c3b', zerolinecolor: '#303b4d', backgroundcolor: '#0b0e14', showbackground: true },
      zaxis: { title: zTitle, color: '#8b949e', gridcolor: '#232c3b', zerolinecolor: '#303b4d', backgroundcolor: '#0b0e14', showbackground: true },
      aspectratio: { x: 1, y: 1, z: 0.42 },
      camera: { eye: { x: 1.45, y: 1.45, z: 0.95 } }
    }
  }, { responsive: true });

  // 2D Top-Down High-Res Scatter/Heatmap Projection
  const polarTrace = {
    type: 'scattergl',
    mode: 'markers',
    x: pX, y: pY,
    marker: { size: 5.5, color: pZ, colorscale: cmap, showscale: true, colorbar: { thickness: 12, tickfont: { color: '#9ca3af' } } },
    hovertemplate: 'X=%{x:.1f}mm, Y=%{y:.1f}mm<br>Val=%{marker.color:.0f} LSB<extra></extra>'
  };
  Plotly.react('plotPolar', [polarTrace], {
    title: { text: `2D 俯视热力分布 (${mode.toUpperCase()})`, font: { color: '#e6edf3', size: 14 } },
    paper_bgcolor: '#111620', plot_bgcolor: '#0b0e14',
    margin: { l: 48, r: 16, t: 38, b: 42 },
    xaxis: { title: 'X (mm)', color: '#8b949e', gridcolor: '#1d2533', scaleanchor: 'y', scaleratio: 1 },
    yaxis: { title: 'Y (mm)', color: '#8b949e', gridcolor: '#1d2533' }
  }, { responsive: true });

  // Radial Profile
  const rVals = SCAN.rings.map(r => r.radius_mm);
  Plotly.react('plotRadial', [
    { x: rVals, y: SCAN.rings.map(r => r.fe_pp), name: 'FE Peak-to-Peak (轴向)', type: 'scatter', mode: 'lines+markers', line: { color: '#00e5ff', width: 2 }, marker: { size: 4 } },
    { x: rVals, y: SCAN.rings.map(r => r.te_pp), name: 'TE Peak-to-Peak (径向)', type: 'scatter', mode: 'lines+markers', line: { color: '#ffb74d', width: 2 }, marker: { size: 4 } }
  ], {
    title: { text: '径向波动剖面 (r=25mm 内圈 → r=58mm 外圈)', font: { color: '#e6edf3', size: 13 } },
    paper_bgcolor: '#111620', plot_bgcolor: '#0b0e14',
    margin: { l: 55, r: 20, t: 34, b: 36 },
    legend: { font: { color: '#c9d1d9' }, orientation: 'h', y: 1.15 },
    xaxis: { title: '半径 Radius (mm)', color: '#8b949e', gridcolor: '#1d2533' },
    yaxis: { title: 'ADC PP (LSB)', color: '#8b949e', gridcolor: '#1d2533' }
  }, { responsive: true });
}

render();
</script>
</body>
</html>
"""

with open(JSON_PATH, "r", encoding="utf-8") as f:
    scan = json.load(f)
with open(HTML_PATH, "w", encoding="utf-8") as f:
    f.write(HTML.replace("__SCAN_JSON__", json.dumps(scan)))
print("Generated Plotly WebGL 3D Viewer:", HTML_PATH)
webbrowser.open("file:///" + HTML_PATH.replace("\\", "/"))
