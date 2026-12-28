# AGENTS.md — ReedEar (听簧) AI & Contributor Engineering Rules

All AI coding agents and human contributors MUST strictly follow these architectural and code-hygiene rules when modifying this repository. Automated tests in `tests/test_code_hygiene.py` and `tests/test_i18n_parity.py` enforce these constraints on every test run.

## 1. File & Function Size Limits (No God Files)

- **Max 300 lines per Python file**: Every `.py` file under `src/reedear/` MUST contain **<= 300 lines** (including docstrings and blank lines; target 100–240 lines). If a file approaches 260 lines, split cohesive responsibilities into a dedicated submodule before adding new code.
- **Max 60 lines per function/method**: Every `def` / `async def` in `src/reedear/` MUST be **<= 60 lines** (`end_lineno - lineno + 1 <= 60`). Break complex pipelines into small, well-named helper functions.

## 2. Strict Layering & Dependency Direction

Dependencies MUST flow strictly top-down with zero circular or upward imports:

1. `reedear.models` / `reedear.config` / `reedear.i18n` — Pure Python data structures, configuration, and translation dictionaries. **MUST NOT** import `PySide6`, `qfluentwidgets`, or `torch`.
2. `reedear.theory` — Pure music theory, rhythm quantization, key/modulation detection, Skyline melody extraction, and harmonica range/octave adaptation. **MUST NOT** import `PySide6`, `qfluentwidgets`, or `torch`.
3. `reedear.audio` & `reedear.engines` — Audio decoding, Free-Reed / SoundFont synthesis, playback, MIDI import, and pluggable AI transcription engines. **MUST NOT** import `PySide6` or `qfluentwidgets` (report progress via plain Python `Callable[[float, str], None]` callbacks).
4. `reedear.ui` — Native zero-WebView desktop presentation (`PySide6` + `PySide6-Fluent-Widgets` + `PyQtGraph`).

## 3. Mandatory `App*` UI Component Wrapper Layer

- **No raw native interactive widgets in business UI**: Files under `src/reedear/ui/pages/` and `src/reedear/ui/components/` **MUST NOT** directly import interactive or text widgets from `PySide6.QtWidgets` (forbidden: `QPushButton`, `QToolButton`, `QLabel`, `QComboBox`, `QCheckBox`, `QRadioButton`, `QSlider`, `QLineEdit`, `QTextEdit`, `QSpinBox`, `QDoubleSpinBox`, `QProgressBar`, `QGroupBox`, `QMessageBox`, `QDialog`, `QScrollArea`).
- Only pure layout primitives (`QWidget`, `QVBoxLayout`, `QHBoxLayout`, `QGridLayout`, `QSplitter`, `QSizePolicy`, `QSpacerItem`, `QFrame`) may be imported from `PySide6.QtWidgets` in pages/components.
- All interactive and typographic controls MUST come from `reedear.ui.widgets` (`AppButton`, `AppPrimaryButton`, `AppToolButton`, `AppToggleButton`, `AppSelect`, `AppSlider`, `AppSwitch`, `AppSpinBox`, `AppLineEdit`, `AppTitleLabel`, `AppSectionLabel`, `AppBodyLabel`, `AppCaptionLabel`, `AppCard`, `AppSettingCard`, `AppScrollArea`, `AppToast`, `AppDialog`).

## 4. Theme & Internationalization (i18n) Discipline

- **Live i18n (`zh_CN` & `en_US`)**: Never hardcode user-facing UI strings in `ui/pages/` or `ui/components/`. Bind controls via `text_key="namespace.key"` on `App*` widgets or look up strings dynamically via `i18n.tr("namespace.key")` inside a language-refresh handler. Every key added to `locales/zh_CN.json` MUST exist in `locales/en_US.json` (and vice versa).
- **Theme Tokens & Print Isolation**: Never scatter hardcoded hex color `setStyleSheet(...)` calls in pages or components. Read screen colors exclusively from `ThemeManager` (`CanvasPalette` / `ThemeTokens`) so Light, Dark, and System Auto modes switch cleanly without visual artifacts. Score exports (`PDF` / `SVG` / `PNG`) MUST default to `PRINT_PALETTE` (crisp white paper background, dark ink) regardless of whether the desktop UI is in Dark Mode.

## 5. Pure Digital Jianpu Specification

- Render clean, publication-grade **Pure Digital Jianpu (纯数字简谱)**:
  - Centered title & subtitle (`选调 X`), top-left `1=X`, stacked fractional time signature (`4/4`, `3/4`, `6/8`), and `♩=BPM`.
  - Grid-aligned **4 measures per row** with vertically aligned barlines `|`.
  - Bold digits `0–7`, sustain dashes `-`, intra-beat continuous horizontal underline beams (`8th` / `16th` / `32nd`), low-octave dots placed **below** the lowest underline beam, high-octave dots **above** the digit, augmentation dots `·`, flat-top rounded tie brackets with muted continuation digits, and optional lyrics row.
  - **Do NOT render blow/draw hole tablature rows (`2B / 3D` / `+5 / -5`)**; harmonica presets (`12/14/16-hole chromatic`, `24-hole tremolo`, `10-hole diatonic`) drive **range validation, phrase-level octave folding, and movable-do / fixed-C transposition**.

## 6. Windows + PyTorch + Qt Runtime Safety

- In `src/reedear/main.py`, preload `torch` (when installed) **before** importing `PySide6` to prevent Windows DLL search-order collisions (`c10.dll`).
- Install `PySide6-Fluent-Widgets` exclusively (never `PyQt-Fluent-Widgets` or `PyQt6-Fluent-Widgets`).
- Never Commit model weights (`.pt`, `.ckpt`, `.onnx`, `.safetensors`) or `.sf2` binaries to Git.
