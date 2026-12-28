"""Unified App* typography labels adapting automatically to Fluent Light/Dark themes and i18n."""

from __future__ import annotations

from PySide6.QtWidgets import QSizePolicy, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, StrongBodyLabel, SubtitleLabel

from reedear.i18n import i18n


class _I18nLabelMixin:
    """Shared binding logic for localized Fluent label subclasses."""

    def _init_i18n_label(self, text_key: str, raw_text: str, fmt_kwargs: dict[str, object]) -> None:
        self._text_key = text_key
        self._raw_text = raw_text
        self._fmt_kwargs = dict(fmt_kwargs)
        self._unsub = i18n.subscribe(self._refresh_i18n)
        self._refresh_i18n(i18n.locale)

    def set_text_key(self, text_key: str, **fmt_kwargs: object) -> None:
        self._text_key = text_key
        self._raw_text = ""
        self._fmt_kwargs = dict(fmt_kwargs)
        self._refresh_i18n(i18n.locale)

    def set_raw_text(self, raw_text: str) -> None:
        self._text_key = ""
        self._raw_text = raw_text
        self.setText(raw_text)  # type: ignore[attr-defined]

    def _refresh_i18n(self, _locale: str) -> None:
        if self._text_key:
            self.setText(i18n.tr(self._text_key, **self._fmt_kwargs))  # type: ignore[attr-defined]
        elif self._raw_text:
            self.setText(self._raw_text)  # type: ignore[attr-defined]


class AppTitleLabel(SubtitleLabel, _I18nLabelMixin):
    """Page-level title label."""

    def __init__(
        self,
        text_key: str = "",
        raw_text: str = "",
        parent: QWidget | None = None,
        **fmt_kwargs: object,
    ) -> None:
        super().__init__(parent=parent)
        self._init_i18n_label(text_key, raw_text, fmt_kwargs)


class AppSectionLabel(StrongBodyLabel, _I18nLabelMixin):
    """Card or section bold heading label."""

    def __init__(
        self,
        text_key: str = "",
        raw_text: str = "",
        parent: QWidget | None = None,
        **fmt_kwargs: object,
    ) -> None:
        super().__init__(parent=parent)
        self._init_i18n_label(text_key, raw_text, fmt_kwargs)


class AppBodyLabel(BodyLabel, _I18nLabelMixin):
    """Standard theme-aware body text label."""

    def __init__(
        self,
        text_key: str = "",
        raw_text: str = "",
        parent: QWidget | None = None,
        **fmt_kwargs: object,
    ) -> None:
        super().__init__(parent=parent)
        self._init_i18n_label(text_key, raw_text, fmt_kwargs)


class AppCaptionLabel(CaptionLabel, _I18nLabelMixin):
    """Secondary muted caption label supporting flexible horizontal shrinking when requested."""

    def __init__(
        self,
        text_key: str = "",
        raw_text: str = "",
        parent: QWidget | None = None,
        word_wrap: bool = True,
        shrinkable: bool = False,
        **fmt_kwargs: object,
    ) -> None:
        super().__init__(parent=parent)
        self.setWordWrap(word_wrap)
        if shrinkable:
            self.setMinimumWidth(40)
            self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        elif word_wrap:
            self.setMinimumWidth(120)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._init_i18n_label(text_key, raw_text, fmt_kwargs)
