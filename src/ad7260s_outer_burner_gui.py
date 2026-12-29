"""
AD-7260S 封盘光盘外圈刻图工具 (Desktop GUI)
支持免刷机通过 V850ES 1字节 RAM 热改，向已封盘 CD-R 外圈空白区刻录 Mode1 (.iso) 或 Raw Audio (.wav/.bin) 图案镜像。
"""
import json
import os
import struct
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ad7260s_ctl import AD7260S

DEFAULT_ISO = r"D:\AI_Workspace\Codex\2026-11-17\https-github-com-jiafeimiao-k-cat\outputs\Batch-5CD-20261126\Corrected-Candidate\map-data-101584.iso"
EP = 0x82A0


def find_wav_data_chunk(path):
    fsize = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = f.read(12)
        if len(hdr) == 12 and hdr[:4] == b"RIFF" and hdr[8:12] == b"WAVE":
            while True:
                ch = f.read(8)
                if len(ch) < 8:
                    raise ValueError("WAV 文件缺少 data 块")
                cid, csz = ch[:4], struct.unpack("<I", ch[4:8])[0]
                if cid == b"data":
                    return f.tell(), min(csz, fsize - f.tell())
                f.seek(csz + (csz & 1), os.SEEK_CUR)
    return 0, fsize


class OuterBurnerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("AD-7260S 封盘光盘外圈刻图工具")
        self.root.geometry("680x540")
        self.root.resizable(False, False)

        self.is_burning = False
        self.cancel_flag = False

        self.drive_var = tk.StringVar(value="E")
        self.iso_var = tk.StringVar(value=DEFAULT_ISO if os.path.exists(DEFAULT_ISO) else "")
        self.mode_var = tk.StringVar(value="mode1")
        self.lba_var = tk.StringVar(value="101584")
        self.speed_var = tk.StringVar(value="16")
        self.sim_var = tk.BooleanVar(value=False)
        self.eject_var = tk.BooleanVar(value=True)

        self._build_ui()
        self.root.after(200, self.probe_disc)

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        # 1. Drive & Disc Status
        frm_drv = ttk.LabelFrame(self.root, text="1. 光驱与盘片状态", padding=8)
        frm_drv.pack(fill="x", **pad)

        row1 = ttk.Frame(frm_drv)
        row1.pack(fill="x")
        ttk.Label(row1, text="光驱盘符:").pack(side="left")
        ttk.Entry(row1, textvariable=self.drive_var, width=5).pack(side="left", padx=(4, 10))
        ttk.Button(row1, text="检测光驱 / 盘片", command=self.probe_disc).pack(side="left", padx=4)
        ttk.Button(row1, text="弹出托盘", command=lambda: self._tray(True)).pack(side="left", padx=4)
        ttk.Button(row1, text="合上托盘", command=lambda: self._tray(False)).pack(side="left", padx=4)

        self.status_lbl = ttk.Label(frm_drv, text="等待检测...", foreground="#1f4e79")
        self.status_lbl.pack(fill="x", pady=(6, 0))

        # 2. Image & Parameters
        frm_cfg = ttk.LabelFrame(self.root, text="2. 镜像与刻录参数", padding=8)
        frm_cfg.pack(fill="x", **pad)

        row_file = ttk.Frame(frm_cfg)
        row_file.pack(fill="x", pady=3)
        ttk.Label(row_file, text="镜像文件:").pack(side="left")
        ttk.Entry(row_file, textvariable=self.iso_var, width=58).pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(row_file, text="浏览...", command=self.browse_file).pack(side="left")

        row_opt = ttk.Frame(frm_cfg)
        row_opt.pack(fill="x", pady=5)
        ttk.Label(row_opt, text="扇区格式:").pack(side="left")
        ttk.Combobox(row_opt, textvariable=self.mode_var, values=["mode1", "audio2352"], width=10, state="readonly").pack(side="left", padx=(4, 14))

        ttk.Label(row_opt, text="目标起始 LBA:").pack(side="left")
        ttk.Entry(row_opt, textvariable=self.lba_var, width=10).pack(side="left", padx=(4, 14))

        ttk.Label(row_opt, text="刻录速度:").pack(side="left")
        ttk.Combobox(row_opt, textvariable=self.speed_var, values=["8", "16", "24"], width=5, state="readonly").pack(side="left", padx=(4, 4))
        ttk.Label(row_opt, text="x").pack(side="left")

        row_chk = ttk.Frame(frm_cfg)
        row_chk.pack(fill="x", pady=3)
        ttk.Checkbutton(row_chk, text="仅模拟测试 (TestWrite=1，不开刻录激光)", variable=self.sim_var).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(row_chk, text="刻完自动弹出托盘", variable=self.eject_var).pack(side="left")

        # 3. Action Buttons & Progress
        frm_act = ttk.Frame(self.root)
        frm_act.pack(fill="x", padx=10, pady=4)
        self.btn_start = ttk.Button(frm_act, text="开始刻录外圈图案", command=self.start_burn)
        self.btn_start.pack(side="left", ipadx=12, ipady=4)
        self.btn_stop = ttk.Button(frm_act, text="中止", command=self.request_cancel, state="disabled")
        self.btn_stop.pack(side="left", padx=8, ipadx=8, ipady=4)

        self.prog_lbl = ttk.Label(frm_act, text="0%")
        self.prog_lbl.pack(side="right")

        self.progress = ttk.Progressbar(self.root, mode="determinate", maximum=100)
        self.progress.pack(fill="x", padx=10, pady=(2, 6))

        # 4. Log Box
        frm_log = ttk.LabelFrame(self.root, text="运行日志", padding=6)
        frm_log.pack(fill="both", expand=True, **pad)
        self.log_txt = tk.Text(frm_log, height=13, state="disabled", font=("Consolas", 9))
        self.log_txt.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(frm_log, command=self.log_txt.yview)
        sb.pack(side="right", fill="y")
        self.log_txt.config(yscrollcommand=sb.set)

    def log(self, msg):
        def _append():
            self.log_txt.config(state="normal")
            self.log_txt.insert("end", f"[{time.strftime('%H:%M:%S')}] {msg}\n")
            self.log_txt.see("end")
            self.log_txt.config(state="disabled")
        self.root.after(0, _append)

    def browse_file(self):
        p = filedialog.askopenfilename(
            title="选择外圈图案镜像 (.iso / .wav / .bin)",
            filetypes=[("光盘镜像/音轨", "*.iso *.wav *.bin"), ("所有文件", "*.*")]
        )
        if not p:
            return
        self.iso_var.set(p)
        ext = os.path.splitext(p)[1].lower()
        if ext in (".wav", ".bin"):
            self.mode_var.set("audio2352")
        else:
            self.mode_var.set("mode1")
        # Auto-load companion .image.json if present
        meta_p = os.path.splitext(p)[0] + ".image.json"
        if os.path.exists(meta_p):
            try:
                meta = json.load(open(meta_p, "r", encoding="utf-8"))
                if "start_lba" in meta:
                    self.lba_var.set(str(meta["start_lba"]))
                if meta.get("sector_layout") == "mode1":
                    self.mode_var.set("mode1")
                self.log(f"已自动加载伴随参数: start_lba={meta.get('start_lba')}, layout={meta.get('sector_layout')}")
            except Exception as e:
                self.log(f"读取伴随 JSON 失败: {e}")

    def _tray(self, eject):
        if self.is_burning:
            return
        def _job():
            try:
                with AD7260S(self.drive_var.get().strip()) as drv:
                    drv.scsi([0x1B, 0, 0, 0, 0x02 if eject else 0x03, 0], timeout=20)
                self.log("托盘已弹出" if eject else "托盘已合上")
                if not eject:
                    time.sleep(2)
                    self.probe_disc()
            except Exception as e:
                self.log(f"托盘操作失败: {e}")
        threading.Thread(target=_job, daemon=True).start()

    def probe_disc(self):
        if self.is_burning:
            return
        def _job():
            try:
                with AD7260S(self.drive_var.get().strip()) as drv:
                    st, _, inq = drv.inquiry()
                    model = inq[8:36].decode("ascii", "replace").strip() if st == 0 else "未知"
                    stt, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                    if stt != 0:
                        msg = f"光驱: {model} | 未就绪 / 无盘 (sense={sense})"
                        self.root.after(0, lambda: self.status_lbl.config(text=msg, foreground="#b04000"))
                        self.log(msg)
                        return

                    # Read TOC Lead-out + ATIP max + RAM ep+0x5D7
                    leadout = 0
                    st_toc, _, toc = drv.scsi([0x43, 0, 0, 0, 0, 0, 0, 0x01, 0x00, 0], data_in_len=256)
                    if st_toc == 0:
                        tlen = struct.unpack(">H", toc[:2])[0] + 2
                        for off in range(4, min(tlen, len(toc)) - 7, 8):
                            if toc[off + 2] == 0xAA:
                                leadout = struct.unpack(">I", toc[off + 4:off + 8])[0]

                    max_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x524, 4))[0]
                    d5d7 = drv.read_sfr8(EP + 0x5D7)
                    dstat = (d5d7 & 7) >> 1
                    stat_str = {0: "空盘", 1: "未封盘", 2: "已封盘(COMPLETE)"}.get(dstat, str(dstat))
                    msg = f"{model} | {stat_str} | Lead-out: {leadout} | 外圈上限: {max_lba} | 可用外圈约 {(max_lba - leadout - 7000) if max_lba > leadout else 0} 扇区"
                    self.root.after(0, lambda: self.status_lbl.config(text=msg, foreground="#0b6b2b"))
                    self.log(msg)
            except Exception as e:
                msg = f"检测失败: {e}"
                self.root.after(0, lambda: self.status_lbl.config(text=msg, foreground="#c00000"))
                self.log(msg)
        threading.Thread(target=_job, daemon=True).start()

    def request_cancel(self):
        self.cancel_flag = True
        self.log("已请求中止，等待当前块完成并安全关闭激光...")

    def start_burn(self):
        if self.is_burning:
            return
        iso_path = self.iso_var.get().strip()
        if not iso_path or not os.path.exists(iso_path):
            messagebox.showerror("错误", "请先选择有效的镜像文件！")
            return
        try:
            start_lba = int(self.lba_var.get().strip())
            speed = int(self.speed_var.get().strip())
        except ValueError:
            messagebox.showerror("错误", "起始 LBA 或速度格式不正确！")
            return

        is_sim = self.sim_var.get()
        mode = self.mode_var.get()
        if not is_sim:
            ok = messagebox.askyesno(
                "确认正式刻录",
                f"即将在光驱 {self.drive_var.get()}: 上开启正式刻录激光！\n\n"
                f"镜像: {os.path.basename(iso_path)}\n"
                f"格式: {mode} | 起始 LBA: {start_lba} | 速度: {speed}x\n\n"
                f"确认已放入目标 CD-R 光盘并开始？"
            )
            if not ok:
                return

        self.is_burning = True
        self.cancel_flag = False
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.progress["value"] = 0
        self.prog_lbl.config(text="0%")

        threading.Thread(target=self._burn_worker, args=(iso_path, mode, start_lba, speed, is_sim), daemon=True).start()

    def _burn_worker(self, iso_path, mode, start_lba, speed, is_sim):
        t0 = time.time()
        try:
            sec_sz = 2048 if mode == "mode1" else 2352
            chunk_sec = 28 if mode == "mode1" else 26
            data_off, data_sz = (0, os.path.getsize(iso_path)) if mode == "mode1" else find_wav_data_chunk(iso_path)
            total_sec = data_sz // sec_sz

            self.log(f"准备刻录: {os.path.basename(iso_path)} ({total_sec} 扇区, {mode}, {speed}x, {'模拟' if is_sim else '正式'})")

            with AD7260S(self.drive_var.get().strip()) as drv:
                # Close tray & wait ready
                drv.scsi([0x1B, 0, 0, 0, 0x03, 0], timeout=20)
                for _ in range(30):
                    st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                    if st == 0:
                        break
                    time.sleep(0.5)
                if st != 0:
                    raise RuntimeError(f"光驱未就绪: st={st} sense={sense}")

                # Check drive is AD-7260S 1.61
                _, _, inq = drv.inquiry()
                model_str = inq[8:36].decode("ascii", "replace")
                if "AD-7260S" not in model_str:
                    raise RuntimeError(f"当前光驱不是 AD-7260S（检测到: {model_str.strip()}），已安全中止！")

                # Set write speed
                spd_kbs = int(speed * 176.4)
                drv.scsi([0xBB, 0, 0xFF, 0xFF, (spd_kbs >> 8) & 0xFF, spd_kbs & 0xFF, 0, 0, 0, 0, 0, 0])

                # Mode Select(10) Page 0x05
                st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
                page = bytearray(mp[8:])
                page[0] &= 0x3F
                page[2] = 0x40 | (0x10 if is_sim else 0x00) | 0x01  # BUFE=1, TestWrite, TAO=1
                page[3] = 0x04 if mode == "mode1" else 0x00         # Data vs Audio
                page[4] = 0x08 if mode == "mode1" else 0x00         # Mode1/2048 vs Raw Audio/2352
                page[8] = 0x00
                ms_data = bytes(8) + bytes(page)
                st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data) >> 8) & 0xFF, len(ms_data) & 0xFF, 0], data_out=ms_data)
                if st2 != 0:
                    raise RuntimeError(f"MODE SELECT 失败: st={st2} sense={sense2}")

                # 1-byte V850ES RAM Empty bypass
                orig_5d7 = drv.read_sfr8(EP + 0x5D7)
                drv.write_sfr8(EP + 0x5D7, orig_5d7 & ~0x06)
                self.log(f"已应用 V850ES RAM 封盘绕过 (ep+0x5D7: 0x{orig_5d7:02X} -> 0x{orig_5d7 & ~0x06:02X})")

                try:
                    cmd_start = start_lba - 150
                    with open(iso_path, "rb") as f:
                        f.seek(data_off)
                        first_cnt = 16
                        buf0 = f.read(first_cnt * sec_sz)
                        cdb0 = [0x2A, 0, (cmd_start >> 24) & 0xFF, (cmd_start >> 16) & 0xFF,
                                (cmd_start >> 8) & 0xFF, cmd_start & 0xFF, 0, 0, first_cnt, 0]
                        stw, sensew, _ = drv.scsi(cdb0, data_out=buf0, timeout=30)
                        if stw != 0:
                            raise RuntimeError(f"首包写入失败: st={stw} sense={sensew}")

                        cur_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x808, 4))[0]
                        self.log(f"激光写入已启动！首包落点对齐 LBA {start_lba}，下一 LBA={cur_lba}")
                        written = first_cnt

                        while written < total_sec and not self.cancel_flag:
                            cnt = min(chunk_sec, total_sec - written)
                            buf = f.read(cnt * sec_sz)
                            if len(buf) < cnt * sec_sz:
                                break
                            cdb = [0x2A, 0, (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF,
                                   (cur_lba >> 8) & 0xFF, cur_lba & 0xFF, 0, 0, cnt, 0]
                            stw, sensew, _ = drv.scsi(cdb, data_out=buf, timeout=30)
                            if stw != 0:
                                raise RuntimeError(f"写入错误 @ LBA {cur_lba}: st={stw} sense={sensew}")
                            cur_lba += cnt
                            written += cnt
                            pct = written * 100.0 / total_sec
                            self.root.after(0, lambda p=pct: (self.progress.configure(value=p), self.prog_lbl.configure(text=f"{p:.1f}%")))

                    self.log("正在同步缓存并安全关闭激光 (SYNCHRONIZE CACHE)...")
                    sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=60)
                    self.log(f"SYNC CACHE 完成: st={sts} sense={senses} (总耗时 {time.time()-t0:.1f}s)")
                    for _ in range(30):
                        stt, _, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                        if stt == 0:
                            break
                        time.sleep(0.5)
                finally:
                    drv.write_sfr8(EP + 0x5D7, orig_5d7)
                    self.log("已恢复光驱原始 RAM 状态")

                if self.eject_var.get() and not is_sim:
                    drv.scsi([0x1B, 0, 0, 0, 0x02, 0])
                    self.log("托盘已自动弹出！")

            if not self.cancel_flag:
                self.root.after(0, lambda: messagebox.showinfo("完成", f"{'模拟测试' if is_sim else '外圈图案刻录'}成功完成！\n总耗时: {time.time()-t0:.1f} 秒"))
        except Exception as e:
            self.log(f"异常: {e}")
            self.root.after(0, lambda err=str(e): messagebox.showerror("刻录失败", err))
        finally:
            self.is_burning = False
            self.root.after(0, lambda: (self.btn_start.config(state="normal"), self.btn_stop.config(state="disabled")))


if __name__ == "__main__":
    root = tk.Tk()
    OuterBurnerApp(root)
    root.mainloop()
