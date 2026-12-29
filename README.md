# ad7260s-disc-lab

<p>
  <img src="https://img.shields.io/badge/Hardware-SONY%20AD--7260S%20(V850ES)-16181D?style=flat-square" alt="AD-7260S" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-16181D?style=flat-square&logo=python&logoColor=EAE5DC" alt="Python" />
  <img src="https://img.shields.io/badge/Mode-Mode1%202048%20Laser%20Art-16181D?style=flat-square" alt="Mode1 Laser Art" />
</p>

针对 **SONY / NEC Optiarc AD-7260S** 光驱（NEC MC-10045 / V850ES 内核）的硬件协议研究、光头伺服遥测示波、3D 盘面扫描与 **已封盘 CD-R 免刷机外圈刻图（Mode1/2048）** Python 工具集。

---

## 借鉴与参考来源（Inspiration & Attribution）

- **CD 表面可见图案刻录原理与几何参考**：灵感与早期轨道几何思路参考 [`arduinocelentano/cdimage`](https://github.com/arduinocelentano/cdimage)（Qt6 重构版）及其致谢的 [unDEFER `cdpaint`](http://undefer.narod.ru/cdpaint/index.html) 与 Instructables *Burning visible images onto CD-Rs with data*。
- **Mode1 几何标定工程对比**：不同于传统 Audio CD 调色板方案，本工具集采用高对比度 **Mode1/2048（`0x0D` vs `0xAA`，带逆加扰与逆 CIRC）** 编码路线，并记录了 ATIP 97:26:66 飞利浦盘片的实测黄金几何参数。
- 仓库仅包含自研 Python 控制/可视化脚本与操作手册，不包含任何光驱固件二进制（`.bin`）或第三方闭源刷机工具（`.exe`）。

---

## 核心功能模块（`src/`）

1. **已封盘 CD-R 外圈刻图 CLI（`src/ad7260s_cli.py`, `docs/AI_HANDOFF_GUIDE.md`）**
   - 利用原厂 RAM 在线读写厂商指令 `0xCE sub=5` 临时清除运行期封盘状态位并在刻录完成后恢复，全程**零 Flash 刷写、零变砖风险**；
   - 内置 TAO 150 扇区预间隙精确补偿公式（`TARGET_START_LBA - 150`），实现 0 扇区外圈对齐，强制 `--test` 模拟对齐校验。
2. **GUI 与实验工具链**
   - `ad7260s_outer_burner_gui.py`：外圈刻图图形化操作界面
   - `ad7260s_3d_profilometer.py` / `make_plotly_3d.py` / `make_threejs_studio.py`：3D 盘面轮廓扫描与可视化
   - `ad7260s_scope_gui.py` / `exp5_live_oscilloscope.py`：实时光头伺服遥测示波器
   - `ad7260s_varirec_engraver.py` / `ad7260s_laser_lab.py`：激光功率 / VariRec 参数实验台
   - `ad7260s_ctl.py`：底层 SCSI / 厂商指令控制库

---

## 安全边界与使用前必读

- **严禁刷写固件**：所有封盘外圈操作均基于 RAM 热态调整，不要对研究光驱执行刷写操作。
- **强制模拟校验**：刻录前务必先带 `--test` 执行 TAO 对齐模拟，核对 `First WRITE(10)` 与 `SYNC CACHE` 状态正常后再执行正式刻录。
- 完整操作步骤与物理参数请阅读 [docs/AI_HANDOFF_GUIDE.md](docs/AI_HANDOFF_GUIDE.md)。
