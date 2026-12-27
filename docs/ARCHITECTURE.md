# 听簧 (ReedEar) 架构说明文档

## 1. 分层解耦原则

`ReedEar` 严格遵循单向分层依赖（由 `tests/test_code_hygiene.py` 通过 AST 静态扫描强制守护）：

1. **`reedear.models` / `reedear.config` / `reedear.i18n`**
   - 纯 Python 数据类与配置管理，零 `PySide6`、零 `torch` 依赖。
   - `ScoreDocument` 使用 **`1 四分音符 = 12 Ticks`** 整数网格作为标准简谱中间表示（IR），同时无误差覆盖十六分音符（`3 ticks`）、八分音符（`6 ticks`）、附点八分（`9 ticks`）、附点四分（`18 ticks`）与八分三连音（`4 ticks`）。
2. **`reedear.theory`**
   - `quantizer.py`：过滤微碎杂音、吸收 `< 90ms` 的人声起音滑音（腔音），并将跨小节或跨拍不规则时值（如 2.5 拍 `30 ticks`）自动规范拆解为标准中国数字简谱组合（如 `24 ticks [X -]` + 延音线 + `6 ticks [淡化 X_]`）。
   - `key_detector.py`：Krumhansl-Kessler 时长加权主调识别、8 小节滑动窗口分段转调检测，以及 `首调简谱 ↔ 1=C 固定调简谱` 无损重映射。
   - `melody_skyline.py`：基于 Viterbi 动态规划的多音钢琴右手旋律线抽取器（压制句尾高八度弱力度风铃装饰琶音），并支持小提琴主奏与钢琴前奏/间奏的自动乐句接力。
   - `harmonica_range.py`：覆盖 12/14/16 孔半音阶、24 孔复音、10 孔口琴的音域诊断与按乐句整句八度智能折返。
3. **`reedear.audio` & `reedear.engines`**
   - `audio/`：支持常见音频与视频（`FFmpeg` / `soundfile`）解码；内置纯 NumPy 自由簧物理泛音波表合成器（免外部 C 动态库开箱发声，同时兼容 `pyfluidsynth` `.sf2` 音色）；`DualTrackPlayer` 提供采样级原曲与口琴谱双轨混音和倍速播放。
   - `engines/`：统一实现 `BaseTranscriber` 接口的三大可选引擎（`LiteOnnxEngine`、`VocalPopEngine`、`AnimeBgmEngine`）、零 AI 多轨 `midi_importer.py` 以及支持 `hf-mirror.com` 镜像回退的 `ModelManager`。
4. **`reedear.ui`**
   - `widgets/`：基于 `PySide6-Fluent-Widgets` 的 `App*` 统一语义组件层，内置 `i18n.subscribe` 免重启语言热切换与深浅色主题同步。业务页面禁止直接引用原生 `QtWidgets` 交互控件。
   - `canvas/` & `exporter.py`：设备无关的每行 4 小节对齐简谱几何排版引擎，屏幕交互 `QGraphicsView` 与 `QPdfWriter`（A4 矢量 PDF）、`QSvgGenerator`（SVG）、高清 PNG 共享同一套 `QPainter` 渲染代码，导出时强制采用白底黑字 `PRINT_PALETTE`。
