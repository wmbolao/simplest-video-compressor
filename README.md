# 最简单的视频压缩器

> 一个按钮，一个格式选择，剩下的交给 VMAF。

![主界面](screenshots/main.png)

把录屏、素材、下载的视频压到「肉眼看不出差别」的最小体积。

不做固定档位，不猜参数：程序先用 **VMAF 客观画质评分** 试压十几轮，找到视觉无损
（VMAF ≥ 95）前提下最大的 CRF，再整片编码一次。画质好不好，用数字说话。

## 实测效果

一段 12.7 分钟的 ProRes 422 10bit 1080p 素材：

| | 原始 | 压缩后 |
|---|---|---|
| 大小 | **12,602 MB** | **221.5 MB**（-98.2%，小 57 倍） |
| 编码 | ProRes 422 Standard | H.264 High |
| 码率 | 136.7 Mbps | 2.30 Mbps |
| 帧数 | 22,933 | 22,933（一帧不少） |
| 全片 VMAF | — | 平均 **94.16**，最低 89.93（仅 1 帧低于 90） |

> 搜索阶段只抽 2 段各 4 秒，所以整片得分会有约 ±1 分的误差。
> 本例为 94.16，仍属于「并排截图看不出区别」的范围。阈值可在源码顶部
> `VMAF_TARGET` 调整，调到 96 会更保险，代价是体积增加约 10~25%。

## 功能

- **一键压缩** — 点按钮选文件，或把视频直接拖到 exe 图标上
- **真的视觉无损** — VMAF ≥ 95 的量化标准，而不是「看起来还行」
- **进度可见** — 阶段文字 + 百分比进度条
- **剪辑友好** — 内置 AE 兼容模式，输出恒定帧率 8bit H.264，可直接导入 AE / PR
- **音频转换** — 任意视频/音频转 MP3，支持 bilibili 的 `.m4s` 音轨
- **智能兜底** — 压完比原来大就只转封装；源本身已经很省就跳过重编码
- **纯本地** — 不联网、不上传、无广告、无安装、无运行库

![压缩中](screenshots/progress.png)

## 支持的格式

| 格式 | 容器 | 编码 | 适用场景 |
|---|---|---|---|
| AE 兼容 (H.264) | mp4 | H.264 High 8bit | 导入 AE / PR 剪辑（恒定帧率 + bt709） |
| MP4 (H.264) | mp4 | H.264 High | 通用，兼容性最好（默认） |
| MP4 (H.265) | mp4 | H.265 | 同画质再小约 30%，老设备可能不认 |
| MKV (H.265) | mkv | H.265 | 需要保留多音轨 / 字幕 |
| WebM (AV1) | webm | AV1 | 体积最小、编码最慢（需要带 libsvtav1 的 ffmpeg） |
| M4A (仅音频) | m4a | AAC 192k | 只保留音轨 |
| MP3 (仅音频) | mp3 | MP3 320k CBR | 转成通用音频格式，可处理 `.m4s` |
| 原样转封装 | mkv | 复制 | 不改画质，只换容器，秒完成 |

输出文件保存在源文件旁边，命名为 `原名_压缩.mp4`；重名时自动加 `(2)`、`(3)`，不会覆盖任何文件。

## 快速开始

### 方式一：下载整合包（Windows，推荐）

到 [Releases](https://github.com/wmbolao/simplest-video-compressor/releases/latest) 下载
`simplest-video-compressor-v1.0.0-win64.zip`（约 173 MB），解压后直接双击
`VisualLosslessCompress.exe` 即可 —— **已内置 ffmpeg，不用再单独下载任何东西**。

```
simplest-video-compressor-v1.0.0-win64\
├─ VisualLosslessCompress.exe
├─ bin\
│  ├─ ffmpeg.exe      # FFmpeg 9.0.2 full build（含 AV1 / VMAF / MP3）
│  └─ ffprobe.exe
├─ README.txt         # 三步上手
├─ README.md          # 完整说明
└─ licenses\          # FFmpeg 的 GPLv3 许可与来源说明
```

- 整合包内置的是 gyan.dev 的 FFmpeg 9.0.2 **full** build 原版，所以 H.264 / H.265 / AV1 / MP3 全部格式可用
- `bin` 文件夹必须和 exe 放在一起，不能只把 exe 单独拿走
- 首次运行如果出现「Windows 已保护你的电脑」，点「更多信息 → 仍要运行」——程序没有购买代码签名证书，属于正常提示
- 程序优先使用 exe 同目录的 `bin\ffmpeg.exe`；删掉 `bin` 也会自动回退到系统 PATH / winget 安装的 ffmpeg

### 方式二：只下载 exe（自己配 ffmpeg）

1. 从 [Releases](https://github.com/wmbolao/simplest-video-compressor/releases/latest) 下载 `VisualLosslessCompress.exe`（即「视觉无损压缩」，下载后可自行改名）
2. 从 [ffmpeg 官网构建](https://www.gyan.dev/ffmpeg/builds/) 下载 `ffmpeg-release-essentials.zip`（想用 AV1 需下载 **full** 版），
   解压出 `ffmpeg.exe` 和 `ffprobe.exe`，放进程序旁边的 `bin` 文件夹：

```
VisualLosslessCompress.exe
bin\
├─ ffmpeg.exe
└─ ffprobe.exe
```

3. 双击 `VisualLosslessCompress.exe`

### 方式三：从源码运行

需要 Python 3.10+（自带 tkinter）和 ffmpeg：

```bash
git clone https://github.com/wmbolao/simplest-video-compressor.git
cd simplest-video-compressor

# 把 ffmpeg.exe / ffprobe.exe 放进 ./bin
# 或者装进 PATH：winget install Gyan.FFmpeg

python app.py
```

也可以直接命令行调用：

```bash
python app.py "D:\video.mov" "MP4 (H.264)"
python app.py "D:\audio.m4s" "MP3 (仅音频)"
```

## 自己打包

```powershell
pip install pyinstaller
.\build.ps1
# 输出：dist\视觉无损压缩.exe
```

`build.ps1` 的内容就是：

```powershell
python -m PyInstaller --noconfirm --onefile --windowed `
  --name "视觉无损压缩" --icon logo.ico `
  --distpath dist --workpath build --specpath . app.py
```

## 工作原理

```
probe ──► 采样 2 段(4s) ──► CRF 阶梯试压 ──► VMAF 比对 ──► 选最高合格 CRF ──► 整片编码
            25% / 72%         12 次左右          逐帧打分        VMAF ≥ 95
```

1. **探测**：用 ffprobe 读取分辨率、帧率、时长、音视频流
2. **采样**：取 25% 和 72% 两个时间点各 4 秒（10 秒以内的片子整段处理）
3. **试压**：按编码器预设的 CRF 阶梯逐个编码，每档都算 VMAF
   - x264：18 / 21 / 24 / 27 / 30 / 33
   - x265：20 / 23 / 26 / 29 / 32 / 35
   - AV1：26 / 32 / 38 / 44 / 50
4. **选择**：取所有采样段的最低分，选「最低分仍 ≥ 95」的最高 CRF
5. **整片编码**：用选中的 CRF 编一次，音频转 AAC 128k（AE 模式 192k）
6. **兜底**：
   - 结果比源文件大 → 删除结果，改为无损转封装
   - 源是 HEVC/AV1 且码率已经很低（bpp < 0.045）→ 直接转封装，不再重编码
   - AE 兼容模式例外：必须重编码，否则 AV1/HEVC 仍然无法导入剪辑软件

### 一个踩过的坑：VMAF 的时间基

VMAF 是按帧比对的，如果参考片和测试片的容器不同（比如 mp4 vs mkv），
时间基不一样会导致帧错位，分数会从 99 掉到 73。

本项目在比对前统一做了归一化：

```
fps=<源帧率>,settb=1/1000,setpts=N*1000/<源帧率>/TB
```

两边都用同一套时间戳基准，逐帧严格对齐。

## 常见问题

**Q: 为什么 AE / PR 里看不到某些文件？**

AE 2022 及更早版本不支持 AV1，WebM/VP9 也不支持；HEVC 需要 Windows 的
「HEVC 视频扩展」。用本工具的 **「AE 兼容 (H.264)」** 格式重新转一遍即可：
它强制 H.264 8bit 4:2:0、恒定帧率（自动吸附 25/30/60）、bt709 色彩标记。

注意 m4s 这类文件本身通常是「纯音频」或「纯视频」的 DASH 分片，不是完整视频。

**Q: 为什么压完反而变大了？**

程序会自动检测并退回「仅转封装」，不会让文件变大。
但 **AE 兼容模式** 例外：源文件如果是压到极限的 AV1，转成 H.264 必然变大，
此时以保证剪辑软件能读为优先，弹窗会提示。

**Q: 支持 HDR / 杜比视界吗？**

不支持。HDR 素材会被当作普通 SDR 处理，颜色会发灰。专业用途请保留原片。

**Q: 10bit 4:2:2 的素材会怎样？**

输出统一为 8bit 4:2:0，普通观看无影响；如果要做抠像或二次调色，请保留原始文件。

**Q: 多音轨、字幕呢？**

默认取第一条音轨。MKV 格式会把字幕流原样复制过去，其他格式不带字幕。

**Q: 杀毒软件报毒？**

PyInstaller 单文件打包的程序偶尔会被误报。源码完全公开，可自行用
`build.ps1` 构建。

## 已知限制

- 仅支持 Windows（UI 依赖 Win32 的 DPI 处理，但核心逻辑是跨平台的）
- 进度条 0~45% 是质量搜索阶段，速度比后面慢
- 搜索只抽样 2 段，长视频的个别镜头可能比目标低 1~2 分
- AV1 编码很慢，10 分钟 1080p 可能需要半小时以上
- 不支持 HDR / 10bit 输出 / 多音轨选择

## 项目结构

```
simplest-video-compressor/
├─ app.py            # 全部逻辑：UI + 探测 + VMAF 搜索 + 编码
├─ logo.ico          # 图标
├─ build.ps1         # 一键打包
├─ requirements.txt  # 仅打包需要 pyinstaller，运行时零依赖
├─ screenshots/
└─ LICENSE
```

单文件 700 行左右，没有第三方 Python 依赖，所有视频处理都调用 ffmpeg。

## 许可证

- 本程序代码以 [MIT](LICENSE) 协议开源。
- **源码仓库不包含 ffmpeg 二进制**。Release 里的整合包附带了
  [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) 提供的 **FFmpeg 9.0.2 full build**
  原版二进制（未做任何修改），该构建启用了 `--enable-gpl --enable-version3`，按
  **GPLv3** 发布。许可全文和来源说明放在整合包的 `licenses\` 目录中。
- 单独下载的 `VisualLosslessCompress.exe` 不含 ffmpeg。如果你自行分发 ffmpeg，
  请遵守 [FFmpeg 的许可条款](https://ffmpeg.org/legal.html)。
