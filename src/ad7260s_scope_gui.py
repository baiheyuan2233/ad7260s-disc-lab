"""
Sony Optiarc AD-7260S (MC-10045) Real-Time HTML5 Optical Servo Oscilloscope
Zero external dependencies (Python stdlib http.server + ctypes SCSI pass-through).
Auto-opens http://127.0.0.1:8765 in your default browser.
"""
import json
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ad7260s_laser_lab import AD7260SLab

DRIVE_LETTER = "E"
PORT = 8765
SCSI_LOCK = threading.Lock()
TICK = 0
LAST_TEMP = None

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>AD-7260S 实时光头伺服示波器</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #0b0f14; color: #e6edf3; font-family: "Segoe UI", system-ui, sans-serif; }
  header { display: flex; align-items: center; gap: 12px; padding: 12px 18px; background: #161b22; border-bottom: 1px solid #30363d; flex-wrap: wrap; }
  header h1 { font-size: 16px; margin: 0 10px 0 0; color: #58a6ff; font-weight: 600; }
  button { background: #21262d; color: #f0f6fc; border: 1px solid #30363d; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }
  button:hover { background: #30363d; }
  button.primary { background: #1f6feb; border-color: #388bfd; }
  button.primary:hover { background: #388bfd; }
  #status { margin-left: auto; font-family: Consolas, monospace; font-size: 13px; color: #3fb950; }
  .hud { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10px; padding: 12px 18px 6px; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 8px 12px; }
  .card .k { font-size: 11px; color: #8b949e; }
  .card .v { font-family: Consolas, monospace; font-size: 17px; font-weight: 700; margin-top: 2px; }
  .panes { padding: 8px 18px 18px; display: flex; flex-direction: column; gap: 12px; }
  .pane { background: #0d1117; border: 1px solid #30363d; border-radius: 8px; padding: 8px 12px 10px; }
  .pane-hdr { display: flex; justify-content: space-between; font-family: Consolas, monospace; font-size: 12px; margin-bottom: 6px; }
  canvas { width: 100%; height: 220px; display: block; background: #070a0e; border-radius: 4px; }
</style>
</head>
<body>
<header>
  <h1>AD-7260S MC-10045 实时光头示波器</h1>
  <button id="btnPause" onclick="togglePause()">暂停采样</button>
  <button class="primary" onclick="doSeek(0)">寻道 内圈 (LBA 0)</button>
  <button class="primary" onclick="doSeek(80000)">寻道 中圈 (80k)</button>
  <button class="primary" onclick="doSeek(160000)">寻道 外圈 (160k)</button>
  <span id="status">连接中...</span>
</header>

<div class="hud">
  <div class="card"><div class="k">光头位置 MSF (BCD)</div><div class="v" id="h_msf" style="color:#58a6ff">--</div></div>
  <div class="card"><div class="k">光驱内部温度</div><div class="v" id="h_temp" style="color:#f78166">--</div></div>
  <div class="card"><div class="k">激光写功率 DAC</div><div class="v" id="h_wdac" style="color:#d2a8ff">--</div></div>
  <div class="card"><div class="k">主轴电机 FG</div><div class="v" id="h_fg" style="color:#3fb950">--</div></div>
  <div class="card"><div class="k">CH0 聚焦误差 PP</div><div class="v" id="h_fe" style="color:#00e5ff">--</div></div>
  <div class="card"><div class="k">CH1 循迹误差 PP</div><div class="v" id="h_te" style="color:#ffb74d">--</div></div>
</div>

<div class="panes">
  <div class="pane">
    <div class="pane-hdr">
      <span style="color:#00e5ff;font-weight:700">CH0: Focus Error 聚焦误差 (MC-10045 ADC 0x80)</span>
      <span id="s_ch0" style="color:#8b949e">--</span>
    </div>
    <canvas id="c0" width="1100" height="220"></canvas>
  </div>
  <div class="pane">
    <div class="pane-hdr">
      <span style="color:#ffb74d;font-weight:700">CH1: Tracking Error 循迹误差 (MC-10045 ADC 0x81)</span>
      <span id="s_ch1" style="color:#8b949e">--</span>
    </div>
    <canvas id="c1" width="1100" height="220"></canvas>
  </div>
</div>

<script>
let paused = false;
function togglePause() {
  paused = !paused;
  document.getElementById('btnPause').textContent = paused ? '恢复采样' : '暂停采样';
  document.getElementById('status').textContent = paused ? '❚❚ 已暂停' : '● 实时采集中';
}
async function doSeek(lba) {
  await fetch('/api/seek?lba=' + lba);
}
function drawWave(canvasId, samples, color) {
  const c = document.getElementById(canvasId);
  const ctx = c.getContext('2d');
  const w = c.width, h = c.height;
  ctx.clearRect(0, 0, w, h);

  // Grid
  ctx.strokeStyle = '#161d26';
  ctx.lineWidth = 1;
  for (let i = 1; i < 8; i++) {
    const x = Math.round(w * i / 8) + 0.5;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
  }
  for (let j = 1; j < 4; j++) {
    const y = Math.round(h * j / 4) + 0.5;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
  }
  // Zero line
  ctx.strokeStyle = '#30363d';
  ctx.setLineDash([5, 5]);
  ctx.beginPath(); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();
  ctx.setLineDash([]);

  if (!samples || samples.length < 2) return;
  let mn = Math.min(...samples), mx = Math.max(...samples);
  const scale = Math.max(3500, Math.max(Math.abs(mn), Math.abs(mx)) * 1.15);

  ctx.strokeStyle = color;
  ctx.shadowColor = color;
  ctx.shadowBlur = 6;
  ctx.lineWidth = 2;
  ctx.beginPath();
  for (let i = 0; i < samples.length; i++) {
    const x = (i / (samples.length - 1)) * w;
    const y = h / 2 - (samples[i] / scale) * (h * 0.44);
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.shadowBlur = 0;
}

async function poll() {
  if (!paused) {
    try {
      const r = await fetch('/api/sample');
      const d = await r.json();
      if (d.error) {
        document.getElementById('status').textContent = '错误: ' + d.error;
        document.getElementById('status').style.color = '#f85149';
      } else {
        document.getElementById('status').textContent = '● 实时采集中 (Drive ' + d.drive + ':)';
        document.getElementById('status').style.color = '#3fb950';
        document.getElementById('h_msf').textContent = d.msf;
        document.getElementById('h_temp').textContent = d.temp !== null ? (d.temp + ' °C') : '--';
        document.getElementById('h_wdac').textContent = '0x' + d.wdac.toString(16).toUpperCase().padStart(2,'0') + ' (' + d.wdac + ')';
        document.getElementById('h_fg').textContent = d.fg ? ('0x' + d.fg.toString(16).toUpperCase()) : '锁定/待机';
        const mn0 = Math.min(...d.ch0), mx0 = Math.max(...d.ch0);
        const mn1 = Math.min(...d.ch1), mx1 = Math.max(...d.ch1);
        document.getElementById('h_fe').textContent = (mx0 - mn0) + ' LSB';
        document.getElementById('h_te').textContent = (mx1 - mn1) + ' LSB';
        document.getElementById('s_ch0').textContent = `min=${mn0}  max=${mx0}  pp=${mx0-mn0}`;
        document.getElementById('s_ch1').textContent = `min=${mn1}  max=${mx1}  pp=${mx1-mn1}`;
        drawWave('c0', d.ch0, '#00e5ff');
        drawWave('c1', d.ch1, '#ffb74d');
      }
    } catch (e) {
      document.getElementById('status').textContent = '连接断开: ' + e;
      document.getElementById('status').style.color = '#f85149';
    }
  }
  setTimeout(poll, 80);
}
poll();
</script>
</body>
</html>
"""


class ScopeHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, code=200):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        global TICK, LAST_TEMP
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if parsed.path == "/api/seek":
            qs = urllib.parse.parse_qs(parsed.query)
            lba = int(qs.get("lba", ["0"])[0])
            with SCSI_LOCK:
                try:
                    with AD7260SLab(DRIVE_LETTER) as drv:
                        drv.scsi([0x2B, 0, (lba >> 24) & 0xFF, (lba >> 16) & 0xFF, (lba >> 8) & 0xFF, lba & 0xFF, 0, 0, 0, 0])
                    self._send_json({"ok": True, "lba": lba})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, 500)
            return

        if parsed.path == "/api/sample":
            with SCSI_LOCK:
                try:
                    with AD7260SLab(DRIVE_LETTER) as drv:
                        if TICK % 15 == 0:
                            drv.scsi([0x28, 0, 0, 0, 0x03, 0xE8, 0, 0, 1, 0], data_in_len=2048)
                        ch0 = drv.capture_adc_scope(0)
                        ch1 = drv.capture_adc_scope(1)
                        msf_f = drv.read_sfr8(0x404C)
                        msf_s = drv.read_sfr8(0x404D)
                        msf_m = drv.read_sfr8(0x404E)
                        fg = (drv.read_sfr8(0x43CD) << 8) | drv.read_sfr8(0x43CC)
                        wdac = drv.read_sfr8(0x4E46)
                        if TICK % 5 == 0 or LAST_TEMP is None:
                            try:
                                LAST_TEMP = drv.read_telemetry()[10]
                            except Exception:
                                pass
                        TICK += 1
                    self._send_json({
                        "drive": DRIVE_LETTER,
                        "ch0": ch0,
                        "ch1": ch1,
                        "msf": f"{msf_m:02X}:{msf_s:02X}:{msf_f:02X}",
                        "fg": fg,
                        "wdac": wdac,
                        "temp": LAST_TEMP,
                    })
                except Exception as e:
                    self._send_json({"error": str(e)})
            return

        self.send_response(404)
        self.end_headers()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), ScopeHandler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"AD-7260S Live Oscilloscope running at {url} (Drive {DRIVE_LETTER}:)")
    print("Close this window or press Ctrl+C to stop.")
    threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
