# 听簧 (ReedEar)

**听簧 (`ReedEar`)** 是一款零 WebView、纯本地离线运行的开源桌面音频转口琴**纯数字简谱**制谱与实战跟练工作台。

将音频（`MP3 / WAV / FLAC / M4A / OGG`）、视频（`MP4 / MKV`）或现成 `MIDI` 文件拖入工作台，即可通过**三套可自由切换的本地 AI 转录引擎**提取主旋律，自动生成排版工整的现代出版级**纯数字简谱**（每行 4 小节垂直对齐、Gourlay 时值比例间距、拍内连写减时线、高低音点、三连音顶弧、中途转调标记、终止双竖线、平顶圆角延音线与歌词行），并针对 **半音阶口琴（12/14/16 孔）**、**24 孔复音口琴** 与 **10 孔口琴** 进行智能音域检测与整句八度折算。

---

## 核心特性

- **三套可选本地 AI 转录引擎 + 零 AI MIDI 秒转 + 长音频分块可取消**：
  1. **模型 1 · 极速轻量引擎 (`lite_onnx`)**：Spotify `Basic Pitch ONNX` + 内置免下载单音基频通道，开箱即用。
  2. **模型 2 · 华语流行人声专精 (`vocal_pop`)**：`BS-RoFormer / UVR MDX-Net` 人声分离 + `RMVPE / torchfcpe` 音高提取 + `<90ms` 中文起音滑音平滑 + 前间奏器乐自动填补 + 可选 `faster-whisper` / `.lrc` 歌词对齐。
  3. **模型 3 · 动漫 BGM 琴弦专精 (`anime_bgm`)**：`HTDemucs 6-Stem` 小提琴与钢琴分轨自动接力 + 钢琴多音高精转录 + **Viterbi Skyline 右手最高音旋律剥离**（自动抑制高音弱装饰风铃琶音）。
  4. **自由速度（Rubato）逐拍对齐与弱起小节保留**：针对钢琴独奏/小提琴柔板的渐慢或自由速度按检测拍点动态非线性量化，自动保留弱起拾音拍并分段识别副歌中途转调（`转 1=X`）。
  5. **AI 模型中心**：支持 `hf-mirror.com` 国内加速镜像 / `huggingface.co` 官方源一键下载、HTTP `Range` 断点续传、`SHA256` 校验、本地权重导入与实时硬件加速状态徽章。
- **出版级纯数字简谱排版与全格式导出**：
  - 纯数字简谱渲染（无繁杂吹吸孔位行），内置 **3 首多曲风示范曲谱**（抒情慢板、流行带词副歌转调、动漫 `3/4` 三拍子三连音）一键体验；
  - 支持半音阶口琴**可选推键提示标记（`▸`）**——无论处于 `首调 (1=原调)` 还是 `固定调 (1=C)`，自动标出 C 调半音阶口琴物理黑键推杆音；
  - 一键导出 **A4 矢量 PDF / 矢量 SVG / 300-DPI 高清 PNG / MIDI / MusicXML 4.0 (`.musicxml`)**（可直接拖入 MuseScore / Finale / Dorico）。
- **顺手的谱面快捷键编辑与批量灌词**：
  - 完整支持键盘流修谱、批量粘贴中英文歌词或载入 `.lrc` 时间轴歌词（自动跳过休止符 `0` 与延音续音）、双击谱面页眉直接改曲名/署名、无限步 `Ctrl+Z / Ctrl+Y` 撤销重做以及自动草稿崩溃保护。
- **口琴实战跟练闭环**：
  - **相位声码器变速不变调（`0.5x – 1.5x`）**：慢放跟吹快节奏十六分音符跑句时，原曲与口琴合成音高保持原调不变；
  - **AB 小节框选循环 + 内置木鱼节拍器**：框选任意难点小节按 `L` 开启无限循环跟练，配合独立原曲/口琴谱双轨混音滑块与重音节拍器。
- **零 WebView 原生 Fluent 体验**：
  - 基于 `PySide6` + `PySide6-Fluent-Widgets`，支持 **浅色纸张 / 深色护眼 / 跟随系统** 主题与 **简体中文 / English** 免重启实时热切换。

---

## 谱面常用快捷键

| 快捷键 / 手势 | 功能说明 |
| :--- | :--- |
| `← / →`（加 `Shift` 连续多选） | 逐音符左右移动游标并试听，未播放时自动同步播放起点 |
| `1 – 7` | 直接将选中音符改为对应简谱音级 `1–7`（保持当前八度） |
| `0 / Delete / Backspace` | 将选中音符设为空拍休止符 `0` |
| `↑ / ↓`、`Shift + ↑ / ↓` | 升降 1 个半音 / 整体升降 1 个八度（12 半音） |
| `S` 或 `[` | 将音符时值二等分拆为两拍（自动连写八分/十六分下划底梁） |
| `M` 或 `]` | 与小节内后一个音符合并时值（严格保持小节拍数守恒） |
| `T` | 切换当前音符与后一音符之间的延音线 |
| `L` | 对当前选中/框选的小节开启或关闭 **AB 区间循环跟练** |
| `Space` | 随时播放 / 暂停双轨音频 |
| `双击谱面页眉` | 内联弹窗修改曲谱主标题与右上角制谱署名 |
| `Ctrl + Z / Ctrl + Y`、`Ctrl + 滚轮` | 无限步撤销重做 / 无级矢量缩放谱面 |

---

## 快速开始

### 1. 环境准备（推荐 `uv` + Python 3.12）

```bash
git clone https://github.com/wnnz/ReedEar.git
cd ReedEar

# 基础桌面工作台（无需独立显卡即可运行轻量引擎、MIDI 秒转、简谱编辑、变速跟练与 PDF/SVG/PNG/MIDI/MusicXML 导出）
uv sync

# （推荐 RTX 显卡用户）安装高阶 AI 分轨与音高/歌词模型支持
# Windows + NVIDIA RTX 4060 用户可先安装 CUDA 12 版 PyTorch：
# uv pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
uv sync --extra ai
```

### 2. 启动桌面工作台

```bash
uv run reedear
```

### 3. 一键打包 Windows 免安装独立桌面版 (`.exe`)

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1
# 产物位于 dist/ReedEar/ReedEar.exe 与 dist/ReedEar-Windows-x64.zip
```

### 4. 运行静态检查与自动化测试套件

```bash
uv run --extra dev ruff check src tests
QT_QPA_PLATFORM=offscreen uv run --extra dev pytest -v
```

---

## 工程规范与架构文档

- 工程红线与 AI 协作规范（单文件 `<= 300` 行、单函数 `<= 60` 行、`App*` 组件封装禁裸用原生控件、分层单向依赖、i18n 与主题色板隔离）：请参阅 [AGENTS.md](./AGENTS.md)。
- 内部模块分层与算法说明：请参阅 [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)。

## 开源协议

本项目基于 [GNU General Public License v3.0 (GPL-3.0)](./LICENSE) 开源发布。模型权重遵循各自上游开源许可，不随本代码仓库分发。
