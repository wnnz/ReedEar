"""AST static code-hygiene tests enforcing AGENTS.md rules across src/reedear."""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "reedear"

MAX_FILE_LINES = 300
MAX_FUNC_LINES = 60

FORBIDDEN_QTWIDGETS_IN_PAGES = {
    "QPushButton",
    "QToolButton",
    "QLabel",
    "QComboBox",
    "QCheckBox",
    "QRadioButton",
    "QSlider",
    "QLineEdit",
    "QTextEdit",
    "QSpinBox",
    "QDoubleSpinBox",
    "QProgressBar",
    "QGroupBox",
    "QMessageBox",
    "QDialog",
    "QScrollArea",
}


def _all_python_files() -> list[Path]:
    return sorted(SRC_ROOT.rglob("*.py"))


def test_no_file_exceeds_300_lines() -> None:
    violations: list[str] = []
    for path in _all_python_files():
        line_count = len(path.read_text(encoding="utf-8").splitlines())
        if line_count > MAX_FILE_LINES:
            rel = path.relative_to(SRC_ROOT)
            violations.append(f"{rel}: {line_count} lines (limit {MAX_FILE_LINES})")
    assert not violations, "Files exceeding AGENTS.md 300-line limit:\n" + "\n".join(violations)


def test_no_function_exceeds_60_lines() -> None:
    violations: list[str] = []
    for path in _all_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno:
                span = node.end_lineno - node.lineno + 1
                if span > MAX_FUNC_LINES:
                    rel = path.relative_to(SRC_ROOT)
                    violations.append(f"{rel}:{node.name} is {span} lines (limit {MAX_FUNC_LINES})")
    assert not violations, "Functions exceeding AGENTS.md 60-line limit:\n" + "\n".join(violations)


def test_non_ui_layers_do_not_import_qt() -> None:
    non_ui_dirs = ("models", "theory", "audio", "engines", "i18n")
    violations: list[str] = []
    for sub in non_ui_dirs:
        for path in (SRC_ROOT / sub).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith(("PySide6", "qfluentwidgets")):
                            violations.append(f"{path.relative_to(SRC_ROOT)} imports {alias.name}")
                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and node.module.startswith(("PySide6", "qfluentwidgets"))
                ):
                    violations.append(f"{path.relative_to(SRC_ROOT)} imports from {node.module}")
    assert not violations, "Non-UI modules must not depend on Qt:\n" + "\n".join(violations)


def test_pages_and_components_only_use_app_widgets() -> None:
    ui_business_dirs = (SRC_ROOT / "ui" / "pages", SRC_ROOT / "ui" / "components")
    violations: list[str] = []
    for folder in ui_business_dirs:
        for path in folder.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "PySide6.QtWidgets":
                    for alias in node.names:
                        if alias.name in FORBIDDEN_QTWIDGETS_IN_PAGES:
                            violations.append(
                                f"{path.relative_to(SRC_ROOT)} imports raw {alias.name} instead of App*"
                            )
                if isinstance(node, ast.Attribute) and node.attr == "setStyleSheet":
                    violations.append(f"{path.relative_to(SRC_ROOT)} calls inline setStyleSheet")
    assert not violations, "AGENTS.md UI wrapper violations:\n" + "\n".join(violations)


def test_main_preloads_torch_before_pyside6() -> None:
    main_src = (SRC_ROOT / "main.py").read_text(encoding="utf-8")
    torch_pos = main_src.find("import torch")
    pyside_pos = main_src.find("from PySide6")
    assert 0 <= torch_pos < pyside_pos, "main.py must preload torch before importing PySide6"
