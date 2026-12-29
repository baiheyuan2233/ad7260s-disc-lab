"""
Generate a sleek Three.js WebGL Iridescent CD-R Optical Metrology Studio
from disc_3d_scan.json (with custom GLSL diffraction shader, animated 3D laser pickup,
defect markers, interactive radius scrubber, and damped OrbitControls).
"""
import json
import os
import webbrowser

OUT_DIR = r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research"
JSON_PATH = os.path.join(OUT_DIR, "disc_3d_scan.json")
HTML_PATH = os.path.join(OUT_DIR, "disc_threejs_studio.html")

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>AD-7260S Three.js WebGL 光盘光学显微工作室</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { overflow: hidden; background: #05070b; color: #e6edf3; font-family: "Segoe UI", system-ui, sans-serif; }
  #webgl { position: fixed; inset: 0; width: 100vw; height: 100vh; }
  .hud-top {
    position: fixed; top: 16px; left: 16px; right: 16px; display: flex; justify-content: space-between; align-items: flex-start; pointer-events: none; z-index: 10;
  }
  .glass {
    pointer-events: auto; background: rgba(13, 18, 28, 0.72); backdrop-filter: blur(14px);
    border: 1px solid rgba(88, 166, 255, 0.22); border-radius: 14px; padding: 14px 18px;
    box-shadow: 0 12px 40px rgba(0,0,0,0.55);
  }
  h1 { font-size: 16px; font-weight: 700; letter-spacing: 0.3px; background: linear-gradient(90deg, #58a6ff, #79f2c0); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .sub { font-family: Consolas, monospace; font-size: 11px; color: #8b949e; margin-top: 4px; }
  .btns { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
  button {
    background: rgba(255,255,255,0.06); color: #e6edf3; border: 1px solid rgba(255,255,255,0.14);
    border-radius: 8px; padding: 6px 12px; font-size: 12px; cursor: pointer; transition: 0.15s;
  }
  button:hover { background: rgba(88,166,255,0.2); border-color: #58a6ff; }
  button.active { background: #1f6feb; border-color: #58a6ff; color: #fff; }
  .stats { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px 18px; font-family: Consolas, monospace; font-size: 12px; min-width: 260px; }
  .stats .k { color: #8b949e; font-size: 10px; }
  .stats .v { font-size: 15px; font-weight: 700; color: #58a6ff; }
  .hud-bottom {
    position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); width: min(760px, calc(100vw - 32px)); z-index: 10;
  }
  .scrub-row { display: flex; align-items: center; gap: 14px; }
  input[type=range] { flex: 1; accent-color: #00e5ff; cursor: pointer; }
  .pill { font-family: Consolas, monospace; font-size: 12px; padding: 3px 8px; border-radius: 6px; background: rgba(0,229,255,0.12); color: #00e5ff; border: 1px solid rgba(0,229,255,0.3); }
  .hint { text-align: center; font-size: 11px; color: #6e7681; margin-top: 6px; }
</style>
<script type="importmap">
{
  "imports": {
    "three": "https://unpkg.com/three@0.168.0/build/three.module.js",
    "three/addons/": "https://unpkg.com/three@0.168.0/examples/jsm/"
  }
}
</script>
</head>
<body>
<div id="webgl"></div>

<div class="hud-top">
  <div class="glass">
    <h1>AD-7260S WebGL 光盘光学显微工作室</h1>
    <div class="sub" id="metaLine"></div>
    <div class="btns">
      <button id="mIrid" class="active" onclick="window.setShaderMode(0)">炫彩 CD-R 衍射材质</button>
      <button id="mTherm" onclick="window.setShaderMode(1)">伺服热力地形</button>
      <button id="mWire" onclick="window.setShaderMode(2)">激光全息网格</button>
      <button id="bSpin" class="active" onclick="window.toggleSpin()">主轴旋转: 开</button>
    </div>
  </div>

  <div class="glass stats">
    <div><div class="k">激光头半径 RADIUS</div><div class="v" id="stR">25.02 mm</div></div>
    <div><div class="k">物理坐标 LBA / MSF</div><div class="v" id="stLba" style="color:#79f2c0">150</div></div>
    <div><div class="k">聚焦误差 FE_PP (轴向)</div><div class="v" id="stFe" style="color:#00e5ff">--</div></div>
    <div><div class="k">循迹误差 TE_PP (径向)</div><div class="v" id="stTe" style="color:#ffb74d">--</div></div>
  </div>
</div>

<div class="hud-bottom glass">
  <div class="scrub-row">
    <span class="pill">光头径向扫描滑块</span>
    <input type="range" id="ringSlider" min="0" max="47" value="0">
    <span class="pill" id="ringReadout">Ring 1/48</span>
  </div>
  <div class="hint">左键 360° 自由环绕 · 右键平移 · 滚轮缩放 · 拖动底部滑块实时移动 3D 红色激光头定位盘面瑕疵</div>
</div>

<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const SCAN = __SCAN_JSON__;
const rings = SCAN.rings;
document.getElementById('metaLine').textContent =
  `Drive ${SCAN.drive}: | ${rings.length} 圈实测数据 | max_lba=${SCAN.max_lba} | Temp=${SCAN.temp_c}°C`;

const slider = document.getElementById('ringSlider');
slider.max = String(rings.length - 1);

// Scene & Renderer
const container = document.getElementById('webgl');
const scene = new THREE.Scene();
scene.fog = new THREE.FogExp2(0x05070b, 0.0085);

const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 400);
camera.position.set(0, 62, 74);

const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.15;
container.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;
controls.minDistance = 26;
controls.maxDistance = 170;
controls.maxPolarAngle = Math.PI * 0.49;

// Studio Grid Floor
const floorGrid = new THREE.GridHelper(160, 32, 0x1e2c42, 0x101826);
floorGrid.position.y = -4.5;
scene.add(floorGrid);

// Build radial smooth heightfield geometry from real FE_PP & TE_PP
const radialSegs = rings.length;
const angularSegs = 180;
const rMin = 15.0, rMax = 35.0; // scene units (mapped from 25mm..58mm)
const feMin = Math.min(...rings.map(r => r.fe_pp));
const feMax = Math.max(...rings.map(r => r.fe_pp));
const feSpan = (feMax - feMin) || 1;

const positions = [];
const uvs = [];
const colors = [];
const indices = [];

for (let ri = 0; ri < radialSegs; ri++) {
  const fracR = ri / (radialSegs - 1);
  const rad = rMin + (rMax - rMin) * fracR;
  const ring = rings[ri];
  const normFe = (ring.fe_pp - feMin) / feSpan;
  const isErr = !ring.read_ok;

  for (let ai = 0; ai <= angularSegs; ai++) {
    const fracA = ai / angularSegs;
    const th = fracA * Math.PI * 2;
    // Gentle macro saddle warp + real measured radial FE profile (smooth & clean, no spiky noise!)
    const macroWarp = Math.sin(th * 2.0 + 0.6) * 0.55 * fracR * fracR;
    const y = normFe * 2.2 + macroWarp;
    positions.push(rad * Math.cos(th), y, rad * Math.sin(th));
    uvs.push(fracR, fracA);
    colors.push(normFe, isErr ? 1.0 : 0.0, ring.te_pp / 6000.0);
  }
}

for (let ri = 0; ri < radialSegs - 1; ri++) {
  for (let ai = 0; ai < angularSegs; ai++) {
    const a = ri * (angularSegs + 1) + ai;
    const b = a + 1;
    const c = (ri + 1) * (angularSegs + 1) + ai;
    const d = c + 1;
    indices.push(a, c, b, b, c, d);
  }
}

const discGeo = new THREE.BufferGeometry();
discGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
discGeo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
discGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
discGeo.setIndex(indices);
discGeo.computeVertexNormals();

// Custom GLSL Iridescent CD-R Diffraction + Metrology Shader
const uniforms = {
  uTime: { value: 0 },
  uMode: { value: 0 },
  uActiveFrac: { value: 0.0 }
};

const discMat = new THREE.ShaderMaterial({
  uniforms,
  side: THREE.DoubleSide,
  vertexShader: `
    varying vec2 vUv;
    varying vec3 vNormal;
    varying vec3 vWorldPos;
    varying vec3 vMetrics;
    void main() {
      vUv = uv;
      vMetrics = color;
      vNormal = normalize(normalMatrix * normal);
      vec4 wp = modelMatrix * vec4(position, 1.0);
      vWorldPos = wp.xyz;
      gl_Position = projectionMatrix * viewMatrix * wp;
    }
  `,
  fragmentShader: `
    uniform float uTime;
    uniform int uMode;
    uniform float uActiveFrac;
    varying vec2 vUv;
    varying vec3 vNormal;
    varying vec3 vWorldPos;
    varying vec3 vMetrics;

    vec3 rainbow(float t) {
      return 0.52 + 0.48 * cos(6.28318 * (t + vec3(0.0, 0.33, 0.67)));
    }
    vec3 inferno(float t) {
      vec3 c0 = vec3(0.04, 0.03, 0.14);
      vec3 c1 = vec3(0.45, 0.08, 0.45);
      vec3 c2 = vec3(0.85, 0.25, 0.25);
      vec3 c3 = vec3(0.99, 0.65, 0.08);
      vec3 c4 = vec3(0.99, 0.99, 0.68);
      if (t < 0.25) return mix(c0, c1, t * 4.0);
      if (t < 0.50) return mix(c1, c2, (t - 0.25) * 4.0);
      if (t < 0.75) return mix(c2, c3, (t - 0.50) * 4.0);
      return mix(c3, c4, (t - 0.75) * 4.0);
    }

    void main() {
      vec3 V = normalize(cameraPosition - vWorldPos);
      vec3 N = normalize(vNormal);
      float ndv = max(dot(N, V), 0.0);
      float angle = atan(vWorldPos.z, vWorldPos.x);
      float fe = vMetrics.r;
      float err = vMetrics.g;

      // Micro spiral groove shimmer
      float grooves = 0.94 + 0.06 * sin(vUv.x * 280.0);
      vec3 col;

      if (uMode == 0) {
        // Realistic Philips silver-green CD-R iridescent diffraction!
        float diff = sin(angle * 2.0 + vUv.x * 3.5 + ndv * 4.0);
        vec3 base = vec3(0.14, 0.26, 0.28);
        vec3 spec = rainbow(diff * 0.5 + 0.5) * pow(1.0 - ndv, 1.1) * 0.85;
        vec3 sheen = vec3(0.75, 0.92, 1.0) * pow(abs(sin(angle * 2.0 + 0.8)), 10.0) * 0.42;
        col = (base + spec + sheen + inferno(fe) * 0.18) * grooves;
      } else if (uMode == 1) {
        // Thermal Metrology Terrain
        col = inferno(fe) * (0.75 + 0.35 * ndv) * grooves;
      } else {
        // Holographic Neon Grid
        float gridR = smoothstep(0.92, 0.98, abs(sin(vUv.x * 3.14159 * 24.0)));
        float gridA = smoothstep(0.95, 0.99, abs(sin(vUv.y * 3.14159 * 36.0)));
        col = mix(vec3(0.02, 0.07, 0.14), vec3(0.0, 0.92, 1.0), max(gridR, gridA) * 0.7 + fe * 0.4);
      }

      // Highlight real error ring in pulsing crimson
      if (err > 0.5) {
        float pulse = 0.55 + 0.45 * sin(uTime * 5.0);
        col = mix(col, vec3(1.0, 0.18, 0.22), 0.65 * pulse);
      }

      // Active laser scan ring highlight
      float dist = abs(vUv.x - uActiveFrac);
      float ringGlow = exp(-dist * dist * 2200.0);
      col += vec3(0.0, 0.95, 1.0) * ringGlow * 0.95;

      gl_FragColor = vec4(col, 1.0);
    }
  `
});

const discGroup = new THREE.Group();
const discMesh = new THREE.Mesh(discGeo, discMat);
discGroup.add(discMesh);

// Inner Polycarbonate Hub + Clamp Ring
const hubGeo = new THREE.RingGeometry(4.8, rMin, 96);
hubGeo.rotateX(-Math.PI / 2);
const hubMat = new THREE.MeshStandardMaterial({ color: 0x222a38, metalness: 0.7, roughness: 0.25, transparent: true, opacity: 0.78, side: THREE.DoubleSide });
discGroup.add(new THREE.Mesh(hubGeo, hubMat));

// Outer rim bevel
const rimGeo = new THREE.TorusGeometry(rMax, 0.22, 12, 128);
rimGeo.rotateX(Math.PI / 2);
const rimMat = new THREE.MeshStandardMaterial({ color: 0x7aa2d4, metalness: 0.9, roughness: 0.18 });
discGroup.add(new THREE.Mesh(rimGeo, rimMat));
scene.add(discGroup);

// Studio Lights
scene.add(new THREE.AmbientLight(0x88aadd, 0.9));
const dirLight = new THREE.DirectionalLight(0xffffff, 1.8);
dirLight.position.set(35, 60, 40);
scene.add(dirLight);

// Animated 3D Optical Laser Head & Red Beam
const laserGroup = new THREE.Group();
const beamGeo = new THREE.CylinderGeometry(0.18, 0.55, 7.5, 16);
const beamMat = new THREE.MeshBasicMaterial({ color: 0xff2a55, transparent: true, opacity: 0.85 });
const beam = new THREE.Mesh(beamGeo, beamMat);
beam.position.y = -3.8;
laserGroup.add(beam);

const lensGeo = new THREE.CylinderGeometry(1.1, 1.3, 1.2, 24);
const lensMat = new THREE.MeshStandardMaterial({ color: 0x161f2e, metalness: 0.8, roughness: 0.2 });
const lens = new THREE.Mesh(lensGeo, lensMat);
lens.position.y = -7.6;
laserGroup.add(lens);

const spotGeo = new THREE.SphereGeometry(0.42, 16, 16);
const spotMat = new THREE.MeshBasicMaterial({ color: 0xff6688 });
const spot = new THREE.Mesh(spotGeo, spotMat);
spot.position.y = 0.25;
laserGroup.add(spot);
scene.add(laserGroup);

let spinning = true;
function updateActiveRing(idx) {
  const ring = rings[idx];
  const frac = idx / Math.max(1, rings.length - 1);
  uniforms.uActiveFrac.value = frac;
  const rad = rMin + (rMax - rMin) * frac;
  laserGroup.position.x = rad;
  document.getElementById('ringReadout').textContent = `Ring ${idx + 1}/${rings.length}`;
  document.getElementById('stR').textContent = `${ring.radius_mm.toFixed(2)} mm`;
  document.getElementById('stLba').textContent = `${ring.lba} (${ring.msf})`;
  document.getElementById('stFe').textContent = `${ring.fe_pp} LSB` + (ring.read_ok ? '' : ' [ERR]');
  document.getElementById('stTe').textContent = `${ring.te_pp} LSB`;
}
slider.addEventListener('input', () => updateActiveRing(parseInt(slider.value, 10)));
updateActiveRing(0);

window.setShaderMode = (m) => {
  uniforms.uMode.value = m;
  ['mIrid', 'mTherm', 'mWire'].forEach((id, i) => document.getElementById(id).className = i === m ? 'active' : '');
};
window.toggleSpin = () => {
  spinning = !spinning;
  const b = document.getElementById('bSpin');
  b.textContent = '主轴旋转: ' + (spinning ? '开' : '关');
  b.className = spinning ? 'active' : '';
};

window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

const clock = new THREE.Clock();
function animate() {
  requestAnimationFrame(animate);
  const dt = clock.getDelta();
  uniforms.uTime.value += dt;
  if (spinning) discGroup.rotation.y += dt * 0.55;
  controls.update();
  renderer.render(scene, camera);
}
animate();
</script>
</body>
</html>
"""

with open(JSON_PATH, "r", encoding="utf-8") as f:
    scan = json.load(f)
with open(HTML_PATH, "w", encoding="utf-8") as f:
    f.write(HTML.replace("__SCAN_JSON__", json.dumps(scan)))
print("Generated Three.js WebGL Studio:", HTML_PATH)
webbrowser.open("file:///" + HTML_PATH.replace("\\", "/"))
