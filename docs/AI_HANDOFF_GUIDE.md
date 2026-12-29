# AD-7260S 已封盘 CD-R 外圈标定与刻图 —— AI 自动化交接手册

本文档面向接手本任务的 AI Agent，汇总了已完成硬件逆向并**真机实测验收通过**的整套技术栈，可直接按以下 SOP 完成「盘片体检 → 几何标定 → 生成 Mode1 图案镜像 → 模拟对齐 → 免刷机绕过封盘刻录外圈」。

---

## 一、核心硬件与底层机制（已逆向实证，无需重复研究）

- **目标光驱**：`SONY DVD RW AD-7260S`（固件 `1.61`，`NEC MC-10045` / 32位 V850ES 内核，USB-SATA 接 `E:`）
- **免刷机绕过封盘（`COMPLETE`）原理**：
  - 原厂固件内置厂商指令 **`0xCE sub=5`**（`0x0008BF04`），可直接在线读写 V850ES 内部 RAM `0x03FF0000 + addr16`。
  - 运行时 `ep` 基址已实锤为 **`0x03FF82A0`**；CD-R 封盘状态字节位于 **`ep + 0x5D7`**（`0x03FF8877`，bit `[2:1] == 2` 表示 `COMPLETE`）。
  - 刻录前仅需临时将 `ep + 0x5D7` 的 bit `[2:1]` 清零（`orig & ~0x06`），即可通过 TAO 模式正规初始化 OPC 与写入引擎；刻完 `SYNCHRONIZE CACHE (0x35)` 后恢复原值。**全程不刷写 Flash，零变砖风险。**
- **0 扇区精确对齐公式（极关键！）**：
  - TAO 模式首包 `WRITE(10)` 会自动插入 **150 扇区预间隙（Pregap）**。
  - 若目标镜像的第 0 扇区要求精确落在物理 `TARGET_START_LBA`（例如 `101584`），首包 `WRITE(10)` 必须发在 **`TARGET_START_LBA - 150`**（`101434`），写完 16 扇区后 `ep + 0x808` 恰好等于 `TARGET_START_LBA + 16`（`101600`），实现 0 扇区误差！
  - 同目录的 `ad7260s_cli.py` 已内置全部上述逻辑与安全校验。

---

## 二、本机已有标定工具与实测黄金参数

本机已有完整的几何测量与 Mode1 图案编码工程，路径：
`<CALIBRATION_WORKSPACE>\`

- **已验收通过的 Philips 700MB CD-R（ATIP `97:26:66`，`359,846` 扇区）16x 黄金参数**：
  - 编码模式：**`mode1`（2048 字节/扇区，带逆加扰 + 逆 CIRC）**
  - 纹理字节：**`dark = "0D"`, `light = "AA"`**
  - 实测几何：`u = 91045.29151619508`, `v = 5.419938135820725`, `bit_nm = 277.66208524226`
  - 已验证成品镜像：`<CALIBRATION_WORKSPACE>\outputs\Batch-5CD-20261126\Corrected-Candidate\map-data-101584.iso`（`start_lba = 101584`, `241,416` 扇区，已在已封盘 CD-R 上 16x 实刻清晰通过！）
- **若是全新不同批次/品牌盘片**：
  - 参考 `<CALIBRATION_WORKSPACE>\CONTEXT.md` 中的几何标定脚本（`measure_data_session_repeat.py`）先用同批次盘标定 `u / v / bit_nm`，再用同套 Mode1 编码器生成从 `recommended_outer_start_lba` 开始的 `.iso`。
  - **切记**：不要用 2008 年老版 `cdimage` 的 Audio 调色板 `{0x10, 0x21, 0x28, 0xAA}` 刻银绿 CD-R，对比度极弱；务必使用 **Mode1/2048 (`0D` vs `AA`)** 编码！

---

## 三、AI 标准执行 SOP（严格按顺序）

### Step 1：只读体检（必须先执行）
```powershell
python "src\ad7260s_cli.py" probe --drive E
```
检查返回 JSON：
- 确认 `is_ad7260s == true` 且 `ready == true`；
- 记录 `leadout_lba`、`atip_leadin_msf`、`atip_max_lba` 和 `recommended_outer_start_lba`（必须保证 `start_lba >= leadout_lba + 7500`，避开原封盘 6750 扇区 Lead-out！）。

### Step 2：准备 / 生成精确对应 `start_lba` 的 Mode1 `.iso`
- 若使用同批次 `97:26:66` 飞利浦盘且图案为既有复古地图，直接复用 `map-data-101584.iso`（`--start-lba 101584`）。
- 若换新图片或新起始 `start_lba`，调用 `<CALIBRATION_WORKSPACE>\` 中的 Mode1 编码器，以 `start_lba` 为起点生成新的 `mode1` `.iso`（并核对总扇区数 `start_lba + file_sectors <= atip_max_lba - 3000`）。

### Step 3：强制模拟对齐验证（零伤盘）
```powershell
python "src\ad7260s_cli.py" burn --input "<ISO路径>" --drive E --mode mode1 --start-lba 101584 --speed 16 --test
```
必须看到：
- `First WRITE(10): ... st=0 ... next_lba=<start_lba + 16> (expected <start_lba + 16>)`
- `SYNC CACHE: st=0`
若有任何报错，**严禁进入 Step 4**！

### Step 4：正式外圈刻录（需向用户确认已放好目标盘）
```powershell
python "src\ad7260s_cli.py" burn --input "<ISO路径>" --drive E --mode mode1 --start-lba 101584 --speed 16
```
- 16x 刻录约 24 万扇区耗时约 **3.5 分钟**，刻完自动 `SYNCHRONIZE CACHE` 关激光、恢复 RAM 状态并弹出托盘。
- 完成后提示用户取出光盘在斜光下拍照验收。

---

## 四、安全红线（AI 严禁违背）
1. **禁止刷写光驱固件**：本方案完全基于 RAM 热改，无需 `necflash -flash`。
2. **禁止跳过 Step 3 模拟验证**：每次换盘或换镜像前必须先 `--test` 确认 0 扇区对齐。
3. **激光安全**：若用户拆壳调试，提醒切勿直视激光头物镜。
