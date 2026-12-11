# -*- coding: utf-8 -*-
"""
视觉无损压缩 — 一个按钮 + 一个格式选择
核心：用 VMAF 自动搜索「视觉无差」前提下的最大 CRF，再整片编码一次。
"""
import os
import sys
import json
import glob
import time
import shutil
import tempfile
import subprocess
import threading

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "视觉无损压缩"
VMAF_TARGET = 95.0
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# ---------------------------------------------------------------- ffmpeg 定位

def _candidates():
    here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    return [
        os.path.join(here, "bin"),
        os.path.join(here, "ffmpeg"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "VisualLossless", "bin"),
        os.path.join(os.environ.get("APPDATA", ""), "VisualLossless", "bin"),
    ]


def find_tools():
    for d in _candidates():
        f = os.path.join(d, "ffmpeg.exe")
        p = os.path.join(d, "ffprobe.exe")
        if os.path.exists(f) and os.path.exists(p):
            return f, p
    f = shutil.which("ffmpeg")
    p = shutil.which("ffprobe")
    if f and p:
        return f, p
    for f in glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "ffmpeg.exe"), recursive=True):
        p = os.path.join(os.path.dirname(f), "ffprobe.exe")
        if os.path.exists(p):
            return f, p
    return None, None


FFMPEG, FFPROBE = find_tools()

# ---------------------------------------------------------------- 格式定义

FORMATS_ALL = {
    "AE 兼容 (H.264)": dict(ext="mp4", vcodec="libx264", preset="slow", acodec="aac", abr="192k",
                           crf=[18, 21, 24, 27, 30, 33], label="剪辑软件专用", ae=True),
    "MP4 (H.264)": dict(ext="mp4", vcodec="libx264", preset="slow", acodec="aac", abr="128k",
                        crf=[18, 21, 24, 27, 30, 33], label="兼容性最好"),
    "MP4 (H.265)": dict(ext="mp4", vcodec="libx265", preset="slow", acodec="aac", abr="128k",
                        crf=[20, 23, 26, 29, 32, 35], label="体积再小 ~30%"),
    "MKV (H.265)": dict(ext="mkv", vcodec="libx265", preset="slow", acodec="aac", abr="128k",
                        crf=[20, 23, 26, 29, 32, 35], label="多音轨/字幕"),
    "WebM (AV1)": dict(ext="webm", vcodec="libsvtav1", preset="6", acodec="libopus", abr="96k",
                       crf=[26, 32, 38, 44, 50], label="体积最小、编码最慢"),
    "M4A (仅音频)": dict(ext="m4a", vcodec=None, preset="", acodec="aac", abr="192k",
                        crf=[], label="只保留音轨"),
    "MP3 (仅音频)": dict(ext="mp3", vcodec=None, preset="", acodec="libmp3lame", abr="320k",
                        crf=[], label="转成 MP3"),
    "原样转封装": dict(ext="mkv", vcodec="copy", preset="", acodec="copy", abr="",
                     crf=[], label="不改画质，只换壳"),
}


def _detect_formats():
    """只列出当前 ffmpeg 真正支持的编码器，避免分享到别人电脑后点了报错"""
    if FFMPEG is None:
        return dict(FORMATS_ALL)
    try:
        out = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace",
                             creationflags=CREATE_NO_WINDOW).stdout
    except Exception:
        return dict(FORMATS_ALL)
    res = {}
    for k, v in FORMATS_ALL.items():
        c, a = v["vcodec"], v["acodec"]
        if c not in (None, "copy") and c not in out:
            continue
        if a not in ("", "copy") and a not in out:
            continue
        res[k] = v
    return res or dict(FORMATS_ALL)


FORMATS = _detect_formats()
DEFAULT_FORMAT = "MP4 (H.264)"


# ---------------------------------------------------------------- 工具函数

def probe(path):
    cmd = [FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError("无法读取文件信息：\n" + (r.stderr or "")[-800:])
    return json.loads(r.stdout)


def pick_streams(info):
    v = None
    for s in info.get("streams", []):
        if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic"):
            v = s
            break
    a = None
    for s in info.get("streams", []):
        if s.get("codec_type") == "audio":
            a = s
            break
    return v, a


def fps_of(stream):
    try:
        num, den = stream.get("r_frame_rate", "0/1").split("/")
        return float(num) / float(den) if float(den) else 0.0
    except Exception:
        return 0.0


COMMON_FPS = [23.976, 24.0, 25.0, 29.97, 30.0, 48.0, 50.0, 59.94, 60.0]


def snap_fps(f):
    """把源帧率吸附到常见标准帧率；偏离太远就保留原值。
    剪辑软件（AE/PR）对 24.87 这种怪帧率的 VFR 素材兼容性很差。"""
    if not f or f <= 0:
        return 30.0
    best = min(COMMON_FPS, key=lambda x: abs(x - f))
    return best if abs(best - f) <= 1.0 else round(f, 3)



def duration_of(info, vstream):
    for src in (info.get("format", {}).get("duration"), (vstream or {}).get("duration")):
        try:
            d = float(src)
            if d > 0:
                return d
        except Exception:
            pass
    return 0.0


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024.0


def run(cmd, quiet=True, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=CREATE_NO_WINDOW, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "")[-1200:])
    return r.stdout


def run_progress(cmd, total_seconds, on_progress):
    """执行 ffmpeg 并解析 -progress 输出，回调 0~1"""
    full = cmd + ["-progress", "pipe:1", "-nostats", "-nostdin"]
    proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace",
                            creationflags=CREATE_NO_WINDOW)
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("out_time_us="):
            try:
                t = int(line.split("=", 1)[1]) / 1_000_000.0
                if total_seconds > 0:
                    on_progress(min(0.999, t / total_seconds))
            except ValueError:
                pass
    err = proc.stderr.read()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(err[-1200:])
    on_progress(1.0)


# ---------------------------------------------------------------- 核心算法

class Compressor:
    def __init__(self, log):
        self.log = log

    # --- 编码参数
    @staticmethod
    def video_args(fmt, crf, preset):
        c = fmt["vcodec"]
        if c == "libx264":
            a = ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
            if fmt.get("ae"):
                # 剪辑软件兼容：8bit 4:2:0 + High profile + 标准色彩标记
                a += ["-profile:v", "high", "-tag:v", "avc1",
                      "-colorspace", "bt709", "-color_primaries", "bt709",
                      "-color_trc", "bt709", "-color_range", "tv"]
            return a
        if c == "libx265":
            return ["-c:v", "libx265", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                    "-x265-params", "log-level=error", "-tag:v", "hvc1"]
        if c == "libsvtav1":
            return ["-c:v", "libsvtav1", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
        return []

    def audio_args(self, fmt, astream):
        if fmt["acodec"] == "copy":
            return ["-c:a", "copy"] if astream else ["-an"]
        if not astream:
            return ["-an"]
        return ["-c:a", fmt["acodec"], "-b:a", fmt["abr"]]

    # --- VMAF
    def make_ref(self, src, ss, dur, out, vstream):
        args = [FFMPEG, "-y", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{dur:.3f}", "-i", src,
                "-map", f"0:{vstream['index']}", "-an", "-sn",
                "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", out]
        run(args)

    def encode_clip(self, src, ss, dur, fmt, crf, out, vstream, preset):
        args = [FFMPEG, "-y", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{dur:.3f}", "-i", src,
                "-map", f"0:{vstream['index']}", "-an", "-sn"]
        args += self.video_args(fmt, crf, preset)
        args += [out]
        run(args)

    def vmaf(self, ref, dist, workdir, fps=30.0):
        logp = os.path.join(workdir, "vmaf.json")
        if os.path.exists(logp):
            os.remove(logp)
        fr = max(1.0, float(fps or 30.0))
        # 统一帧率与时间戳基准，避免不同容器导致逐帧比对错位
        norm = f"fps={fr:.6f},settb=1/1000,setpts=N*1000/{fr:.6f}/TB"
        flt = (
            f"[0:v]scale=1280:-2:flags=bicubic,format=yuv420p,{norm}[d];"
            f"[1:v]scale=1280:-2:flags=bicubic,format=yuv420p,{norm}[r];"
            "[d][r]libvmaf=log_fmt=json:log_path=vmaf.json"
            ":model=version=vmaf_v0.6.1:n_threads=4"
        )
        args = [FFMPEG, "-y", "-v", "error", "-i", dist, "-i", ref, "-lavfi", flt, "-f", "null", "-"]
        run(args, cwd=workdir)
        with open(logp, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return float(data["pooled_metrics"]["vmaf"]["mean"])

    # --- 搜索最佳 CRF
    def search_crf(self, src, info, fmt, vstream, dur, workdir, progress=lambda p, m: None):
        candidates = fmt["crf"]
        # 采样点：10s 以内整段，否则取 2 段
        seg_len = min(4.0, dur) if dur <= 10 else 4.0
        if dur <= 1.0:
            raise RuntimeError("视频太短，无法分析")
        if dur <= seg_len + 1:
            segs = [(0.0, dur)]
        else:
            segs = [(dur * 0.25, seg_len), (dur * 0.72, seg_len)]

        total_steps = len(candidates) * len(segs) + 4
        step = 0

        results = {}
        src_fps = fps_of(vstream) or 30.0
        for si, (ss, sl) in enumerate(segs):
            ref = os.path.join(workdir, f"ref{si}.mp4")
            self.make_ref(src, ss, sl, ref, vstream)
            step += 1
            for crf in candidates:
                out = os.path.join(workdir, f"s{si}_{crf}.mp4")
                search_preset = "8" if fmt["vcodec"] == "libsvtav1" else "medium"
                self.encode_clip(src, ss, sl, fmt, crf, out, vstream, search_preset)
                score = self.vmaf(ref, out, workdir, src_fps)
                results.setdefault(crf, []).append(score)
                try:
                    os.remove(out)
                except OSError:
                    pass
                step += 1
                self.log(f"  CRF {crf} → VMAF {score:.2f}")
                progress(step / total_steps * 0.9, f"质量测试中… CRF {crf} · VMAF {score:.2f}")
            try:
                os.remove(ref)
            except OSError:
                pass

        # 取所有采样点的最低分，选满足阈值的最高 CRF
        best = None
        for crf in sorted(candidates):
            if min(results[crf]) >= VMAF_TARGET:
                best = (crf, min(results[crf]))
        if best is None:
            return candidates[0], min(results[candidates[0]])
        return best

    # --- 整片编码
    def final_encode(self, src, info, fmt, crf, vstream, astream, out, dur, progress):
        args = [FFMPEG, "-y", "-v", "error", "-i", src,
                "-map", f"0:{vstream['index']}"]
        if astream:
            args += ["-map", f"0:{astream['index']}?"]
        if fmt["ext"] == "mkv":
            args += ["-map", "0:s?", "-c:s", "copy"]
        args += self.video_args(fmt, crf, fmt["preset"])
        if fmt.get("ae"):
            # 恒定帧率：VFR 素材是 AE 无法预览的主要原因之一
            args += ["-fps_mode", "cfr", "-r", f"{snap_fps(fps_of(vstream)):g}"]
        args += self.audio_args(fmt, astream)
        if fmt.get("ae"):
            args += ["-ar", "48000"]
        args += ["-map_metadata", "0"]
        if fmt["ext"] == "mp4":
            args += ["-movflags", "+faststart"]
        args += [out]
        run_progress(args, dur, progress)

    def remux(self, src, fmt, vstream, astream, out, dur, progress=None):
        args = [FFMPEG, "-y", "-v", "error", "-i", src, "-map", f"0:{vstream['index']}"]
        if astream:
            args += ["-map", f"0:{astream['index']}?"]
        if fmt["ext"] == "mkv":
            args += ["-map", "0:s?", "-c:s", "copy"]
        args += ["-c", "copy", "-map_metadata", "0"]
        if fmt["ext"] == "mp4":
            args += ["-movflags", "+faststart"]
        args += [out]
        if progress:
            run_progress(args, dur, progress)
        else:
            run(args)

    def audio_only(self, src, fmt, out, dur, progress):
        args = [FFMPEG, "-y", "-v", "error", "-i", src, "-vn", "-sn", "-dn",
                "-map", "0:a:0", "-c:a", fmt["acodec"], "-b:a", fmt["abr"]]
        if fmt["acodec"] == "libmp3lame":
            args += ["-id3v2_version", "3"]
        args += ["-map_metadata", "0", out]
        run_progress(args, dur, progress)

    # --- 总调度
    def process(self, src, fmt_key, progress=lambda p, m: None):
        fmt = FORMATS[fmt_key]
        info = probe(src)
        vstream, astream = pick_streams(info)
        auto_audio = False
        if not vstream and astream and fmt["vcodec"] is not None:
            # 纯音频文件（比如 bilibili 的 m4s 音轨）却选了视频格式：自动按 MP3 处理
            alt = FORMATS.get("MP3 (仅音频)") or FORMATS.get("M4A (仅音频)")
            if alt:
                fmt = alt
                auto_audio = True
        audio_fmt = fmt["vcodec"] is None
        if audio_fmt:
            if not astream:
                raise RuntimeError("这个文件里没有音频流")
        elif not vstream:
            raise RuntimeError("这个文件里没有视频流")
        dur = duration_of(info, vstream or astream)
        if dur <= 0 and not audio_fmt:
            raise RuntimeError("无法获取视频时长")

        if vstream:
            w = int(vstream.get("width") or 0)
            h = int(vstream.get("height") or 0)
            fps = fps_of(vstream) or 30.0
            src_codec = vstream.get("codec_name", "")
            self.log(f"源：{w}x{h} {fps:.2f}fps · {src_codec} · {human(os.path.getsize(src))} · {dur:.1f}s")
        else:
            w = h = 0
            fps = 0.0
            src_codec = ""
            self.log(f"源：音频 {astream.get('codec_name', '')} · "
                     f"{astream.get('channels', '')}ch · {human(os.path.getsize(src))} · {dur:.1f}s")

        stem, _ = os.path.splitext(src)
        out = f"{stem}_压缩.{fmt['ext']}"
        i = 2
        while os.path.exists(out):
            out = f"{stem}_压缩({i}).{fmt['ext']}"
            i += 1

        workdir = tempfile.mkdtemp(prefix="vlc_")
        t0 = time.time()
        try:
            # 1) 只保留音频
            if audio_fmt:
                ao_msg = "转换音频格式…" if fmt["acodec"] == "libmp3lame" else "提取音轨…"
                progress(0.05, ao_msg)
                self.audio_only(src, fmt, out, dur, lambda p: progress(0.05 + p * 0.9, ao_msg))
                res = self._finish(src, out, None, t0,
                                   "MP3" if fmt["acodec"] == "libmp3lame" else "仅音频")
                if auto_audio:
                    res["note"] = (f"源文件里没有画面，已自动按音频处理并输出为 "
                                   f"{fmt['ext'].upper()}")
                return res

            # 2) 直接转封装
            if fmt["vcodec"] == "copy":
                progress(0.1, "转换封装…")
                self.remux(src, fmt, vstream, astream, out, dur,
                           lambda p: progress(0.1 + p * 0.85, "转换封装…"))
                return self._finish(src, out, None, t0, "转封装")

            # 3) 源已足够高效 → 跳过重编码
            bitrate = float(info.get("format", {}).get("bit_rate") or 0)
            bpp = bitrate / (w * h * fps) if w and h and fps else 1.0
            if not fmt.get("ae") and src_codec in ("hevc", "av1") and 0 < bpp < 0.045:
                self.log("源编码已足够高效，改为仅转换封装")
                progress(0.15, "源已接近最优，仅转换封装…")
                self.remux(src, fmt, vstream, astream, out, dur,
                           lambda p: progress(0.15 + p * 0.8, "源已接近最优，仅转换封装…"))
                res = self._finish(src, out, None, t0, "源已接近最优 · 仅转封装")
                res["note"] = "源文件编码效率已很高，重编码只会变大，已保持原画质仅更换封装"
                return res

            # 4) 搜索视觉无损 CRF
            progress(0.02, "分析画面…")
            self.log("开始搜索视觉无损点…")
            crf, score = self.search_crf(src, info, fmt, vstream, dur, workdir,
                                         lambda p, m: progress(0.02 + p * 0.43, m))

            # 5) 整片编码
            self.log(f"选定 CRF {crf}（VMAF {score:.2f}），开始整片编码")
            progress(0.45, f"整片编码中… CRF {crf}")
            self.final_encode(src, info, fmt, crf, vstream, astream, out, dur,
                              lambda p: progress(0.45 + p * 0.55, f"整片编码中… CRF {crf}"))

            # 6) 兜底：比原文件大就退回转封装（AE 兼容模式必须重编码，否则仍是 AV1/HEVC）
            if not fmt.get("ae") and os.path.getsize(out) >= os.path.getsize(src):
                self.log("压缩结果反而更大，改为仅转封装")
                os.remove(out)
                self.remux(src, fmt, vstream, astream, out, dur,
                           lambda p: progress(0.9 + p * 0.1, "结果偏大，改为仅转封装…"))
                res = self._finish(src, out, None, t0, "已是最优 · 仅转封装")
                res["note"] = "重编码无法更小，已保持原画质仅更换封装"
                return res

            res = self._finish(src, out, score, t0, f"CRF {crf}")
            if fmt.get("ae") and res["new"] > res["old"]:
                res["note"] = ("AE 兼容模式优先保证剪辑软件能读（恒定帧率 + 8bit H.264），"
                               "源文件本来就是高压缩率编码，所以体积会变大，属正常现象")
            return res
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _finish(self, src, out, score, t0, method):
        old = os.path.getsize(src)
        new = os.path.getsize(out)
        return dict(output=out, old=old, new=new, ratio=(1 - new / old) * 100 if old else 0,
                    vmaf=score, method=method, seconds=time.time() - t0,
                    note=None)


# ---------------------------------------------------------------- 界面

BG = "#ffffff"
FG = "#111111"
LINE = "#1f1f1f"
FONT = "Microsoft YaHei UI"


def rounded(canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def show_dialog(parent, title, headline, details="", path=None):
    """自绘对话框，避免打包后原生消息框渲染异常"""
    S = parent.winfo_fpixels("1i") / 96.0

    def px(v):
        return int(round(v * S))

    def fs(pt):
        return -int(round(pt * 4 / 3 * S))

    d = tk.Toplevel(parent)
    d.title(title)
    d.configure(bg=BG)
    d.resizable(False, False)
    d.transient(parent)
    d.grab_set()

    tk.Label(d, text=headline, bg=BG, fg=FG, font=(FONT, fs(15)),
             anchor="w", justify="left").pack(fill="x", padx=px(28), pady=(px(24), px(6)))
    if details:
        tk.Label(d, text=details, bg=BG, fg="#555555", font=(FONT, fs(11)),
                 anchor="w", justify="left", wraplength=px(520)).pack(fill="x", padx=px(28))

    btns = tk.Frame(d, bg=BG)
    btns.pack(fill="x", padx=px(28), pady=px(20))

    def mk(text, cmd):
        return tk.Button(btns, text=text, command=cmd, font=(FONT, fs(11)), bg=BG, fg=FG,
                         relief="solid", bd=1, padx=px(16), pady=px(7), cursor="hand2",
                         activebackground="#eeeeee", highlightthickness=0)

    if path:
        mk("打开文件位置", lambda: (subprocess.Popen(["explorer", "/select,", path]), d.destroy())
           ).pack(side="right", padx=(px(8), 0))
    mk("关闭", d.destroy).pack(side="right")

    d.update_idletasks()
    w, h = d.winfo_reqwidth(), d.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
    d.geometry(f"+{max(0, x)}+{max(0, y)}")
    d.bind("<Escape>", lambda e: d.destroy())
    d.focus_set()
    d.wait_window()


class App:
    def __init__(self, root, initial=None):
        self.root = root
        self.busy = False
        root.title(APP_NAME)
        root.configure(bg=BG)
        root.resizable(False, False)

        # 按系统 DPI 等比缩放，保证在 100%~300% 缩放下布局一致
        self.S = root.winfo_fpixels("1i") / 96.0
        S = self.S
        def px(v):
            return int(round(v * S))
        def fs(pt):
            return -int(round(pt * 4 / 3 * S))  # 用像素字号，避免 Tk 再放大一次

        w, h = px(1000), px(470)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2 - px(20)}")

        root.option_add("*TCombobox*Listbox.font", (FONT, fs(14)))

        self.cv = tk.Canvas(root, width=w, height=h, bg=BG, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        # 大按钮
        self.btn = rounded(self.cv, px(90), px(150), px(500), px(300), px(26),
                           fill=BG, outline=LINE, width=px(3), tags="btn")
        self.btn_text = self.cv.create_text(px(295), px(225), text=APP_NAME,
                                            font=(FONT, fs(30)), fill=FG, tags="btn")
        self.cv.tag_bind("btn", "<Button-1>", lambda e: self.choose())
        self.cv.tag_bind("btn", "<Enter>", lambda e: self.cv.itemconfig(self.btn, fill="#f4f4f4"))
        self.cv.tag_bind("btn", "<Leave>", lambda e: self.cv.itemconfig(self.btn, fill=BG))

        # 格式
        self.cv.create_text(px(585), px(226), text="格式：", font=(FONT, fs(18)), fill=FG, anchor="e")
        self.fmt_var = tk.StringVar(value=DEFAULT_FORMAT)
        self.fmt_box = rounded(self.cv, px(600), px(200), px(880), px(252), px(12),
                               fill=BG, outline=LINE, width=px(2), tags="fmt")
        self.fmt_text = self.cv.create_text(px(620), px(226), text=self.fmt_var.get(),
                                            font=(FONT, fs(15)), fill=FG, anchor="w", tags="fmt")
        self.fmt_arrow = self.cv.create_text(px(856), px(226), text="▾",
                                             font=(FONT, fs(13)), fill=FG, tags="fmt")
        self.cv.tag_bind("fmt", "<Button-1>", lambda e: self.open_menu())
        self.cv.tag_bind("fmt", "<Enter>", lambda e: (self.cv.itemconfig(self.fmt_box, fill="#f4f4f4"),
                                                      self.cv.config(cursor="hand2")))
        self.cv.tag_bind("fmt", "<Leave>", lambda e: (self.cv.itemconfig(self.fmt_box, fill=BG),
                                                      self.cv.config(cursor="")))
        self.menu = tk.Menu(self.root, tearoff=0, font=(FONT, fs(12)), bg=BG, fg=FG,
                            activebackground="#eeeeee", activeforeground=FG, bd=1)
        for name in FORMATS:
            self.menu.add_command(label=name, command=lambda n=name: self.set_format(n))

        # 状态 + 百分比
        self.status = self.cv.create_text(px(500), px(348), text="", font=(FONT, fs(12)), fill="#666666")
        self.bar_x0, self.bar_x1, self.bar_y = px(240), px(760), px(380)
        self.cv.create_line(self.bar_x0, self.bar_y, self.bar_x1, self.bar_y,
                            width=px(8), fill="#ededed", capstyle="round")
        self.bar_fill = self.cv.create_line(self.bar_x0, self.bar_y, self.bar_x0, self.bar_y,
                                            width=px(8), fill="#2b2b2b", capstyle="round",
                                            state="hidden")
        self.pct_text = self.cv.create_text(px(500), px(406), text="", font=(FONT, fs(15), "bold"), fill=FG)

        self.cv.create_text(px(500), px(435), text="选择格式后点击按钮，自动检测并压缩到视觉无损下的最小体积",
                            font=(FONT, fs(10)), fill="#9a9a9a")
        self.set_status("就绪")
        if initial:
            self.root.after(400, lambda: self.start(list(initial), self.fmt_var.get()))

    def set_format(self, name):
        self.fmt_var.set(name)
        self.cv.itemconfig(self.fmt_text, text=name)

    def open_menu(self):
        if self.busy:
            return
        try:
            self.menu.tk_popup(self.root.winfo_rootx() + int(self.S * 600),
                               self.root.winfo_rooty() + int(self.S * 252))
        finally:
            self.menu.grab_release()

    def set_status(self, text, pct=None):
        self.cv.itemconfig(self.status, text=text)
        if pct is None:
            self.cv.itemconfig(self.pct_text, text="")
            self.cv.itemconfig(self.bar_fill, state="hidden")
        else:
            p = max(0.0, min(1.0, pct))
            x = self.bar_x0 + (self.bar_x1 - self.bar_x0) * p
            self.cv.coords(self.bar_fill, self.bar_x0, self.bar_y, x, self.bar_y)
            self.cv.itemconfig(self.bar_fill, state="normal" if p > 0.002 else "hidden")
            self.cv.itemconfig(self.pct_text, text=f"{p * 100:.0f}%")
        self.root.update_idletasks()

    def choose(self):
        if self.busy:
            return
        files = filedialog.askopenfilenames(
            title="选择视频或音频文件",
            filetypes=[("视频 / 音频",
                        "*.mp4 *.mkv *.mov *.avi *.wmv *.flv *.webm *.ts *.m4v *.mpg *.mpeg "
                        "*.m4s *.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.wma *.amr"),
                       ("所有文件", "*.*")])
        if files:
            self.start(list(files), self.fmt_var.get())

    def start(self, files, fmt):
        if self.busy or not files:
            return
        self.busy = True
        self.root.after(0, lambda: self.set_status("准备中…", 0.0))
        threading.Thread(target=self.worker, args=(files, fmt), daemon=True).start()

    def worker(self, files, fmt):
        results, errors = [], []
        for idx, f in enumerate(files):
            tag = f"[{idx + 1}/{len(files)}] " if len(files) > 1 else ""
            try:
                comp = Compressor(lambda s: None)
                res = comp.process(f, fmt, lambda p, m, t=tag: self.ui_progress(t + m, p))
                results.append(res)
            except Exception as e:
                errors.append(f"{os.path.basename(f)}: {e}")
        self.root.after(0, lambda: self.done(results, errors))

    def ui_progress(self, msg, p):
        self.root.after(0, lambda: self.set_status(msg, p))

    def done(self, results, errors):
        self.busy = False
        self.set_status("完成", 1.0)
        if errors:
            show_dialog(self.root, "出错了", "处理失败", "\n".join(errors)[:1200])
        if not results:
            return
        if len(results) == 1:
            r = results[0]
            head = (f"-{r['ratio']:.1f}%" if r["ratio"] >= 0 else f"+{-r['ratio']:.1f}%")
            headline = f"{human(r['old'])} → {human(r['new'])}   （{head}）"
            parts = [f"处理方式：{r['method']}"]
            if r["vmaf"]:
                parts.append(f"视觉评分 VMAF：{r['vmaf']:.2f}（≥95 为视觉无损）")
            parts.append(f"耗时：{r['seconds']:.0f} 秒")
            parts.append(f"输出：{r['output']}")
            if r.get("note"):
                parts.append(f"\n注意：{r['note']}")
            show_dialog(self.root, "压缩完成", headline, "\n".join(parts), path=r["output"])
        else:
            total_old = sum(r["old"] for r in results)
            total_new = sum(r["new"] for r in results)
            headline = f"共 {len(results)} 个文件：{human(total_old)} → {human(total_new)}"
            details = "\n".join(f"{os.path.basename(r['output'])}   "
                                f"{'-' if r['ratio'] >= 0 else '+'}{abs(r['ratio']):.0f}%"
                                for r in results)
            show_dialog(self.root, "压缩完成", headline, details, path=results[0]["output"])


def cli(argv):
    if len(argv) < 2:
        print("用法: app.py <文件> [格式]")
        print("格式: " + " | ".join(FORMATS.keys()))
        return 1
    src = argv[0]
    fmt = argv[1] if len(argv) > 1 else DEFAULT_FORMAT
    comp = Compressor(lambda s: print(s))
    r = comp.process(src, fmt, lambda p, m: print(f"\r{m} {p * 100:5.1f}%", end="", flush=True))
    print()
    print(json.dumps({k: (v if k != "output" else v) for k, v in r.items()}, ensure_ascii=False, indent=2))
    return 0


def main():
    if "--formats" in sys.argv:
        try:
            with open(os.path.join(os.path.dirname(sys.executable), "formats.txt"),
                      "w", encoding="utf-8") as fh:
                fh.write("\n".join(FORMATS))
        except Exception:
            pass
        return
    if FFMPEG is None:
        root = tk.Tk()
        root.withdraw()
        show_dialog(root, "缺少组件", "找不到 ffmpeg 组件",
                    "请把压缩包里的 bin 文件夹（含 ffmpeg.exe / ffprobe.exe）\n"
                    "放回程序所在目录，然后重新打开。")
        return
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-") and sys.stdout is not None:
        sys.exit(cli(sys.argv[1:]))
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    root = tk.Tk()
    App(root, initial=files or None)
    root.mainloop()


if __name__ == "__main__":
    main()
