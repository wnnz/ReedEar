"""Unified App* UI component library (the exclusive widget source for UI pages/components)."""

from reedear.ui.widgets.buttons import (
    AppButton,
    AppPrimaryButton,
    AppToggleButton,
    AppToolButton,
)
from reedear.ui.widgets.containers import AppCard, AppScrollArea, AppSettingRow
from reedear.ui.widgets.feedback import AppFileDialog, AppProgressBar, AppToast
from reedear.ui.widgets.inputs import (
    AppDoubleSpinBox,
    AppLineEdit,
    AppSelect,
    AppSlider,
    AppSpinBox,
    AppSwitch,
)
from reedear.ui.widgets.typography import (
    AppBodyLabel,
    AppCaptionLabel,
    AppSectionLabel,
    AppTitleLabel,
)

__all__ = [
    "AppBodyLabel",
    "AppButton",
    "AppCaptionLabel",
    "AppCard",
    "AppDoubleSpinBox",
    "AppFileDialog",
    "AppLineEdit",
    "AppPrimaryButton",
    "AppProgressBar",
    "AppScrollArea",
    "AppSectionLabel",
    "AppSelect",
    "AppSettingRow",
    "AppSlider",
    "AppSpinBox",
    "AppSwitch",
    "AppTitleLabel",
    "AppToast",
    "AppToggleButton",
    "AppToolButton",
]
