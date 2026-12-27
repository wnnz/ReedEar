"""Zero-Qt live internationalization manager using weak callback subscriptions."""

from __future__ import annotations

import json
import weakref
from collections.abc import Callable
from pathlib import Path

LocaleCallback = Callable[[str], None]


class I18nManager:
    """Manages runtime translation lookup and live locale switch notifications."""

    def __init__(self, default_locale: str = "zh_CN") -> None:
        self._locales_dir = Path(__file__).resolve().parent / "locales"
        self._catalogs: dict[str, dict[str, str]] = {}
        self._locale = default_locale
        self._subscribers: list[weakref.ref[object] | LocaleCallback] = []
        self._load_all()

    def _load_all(self) -> None:
        for json_file in sorted(self._locales_dir.glob("*.json")):
            data = json.loads(json_file.read_text(encoding="utf-8"))
            self._catalogs[json_file.stem] = {str(k): str(v) for k, v in data.items()}

    @property
    def locale(self) -> str:
        return self._locale

    @property
    def available_locales(self) -> list[str]:
        return sorted(self._catalogs.keys())

    def get_catalog(self, locale: str) -> dict[str, str]:
        return dict(self._catalogs.get(locale, {}))

    def set_locale(self, locale: str) -> None:
        if locale not in self._catalogs or locale == self._locale:
            return
        self._locale = locale
        self._notify()

    def tr(self, key: str, /, **kwargs: object) -> str:
        catalog = self._catalogs.get(self._locale) or self._catalogs.get("zh_CN", {})
        fallback = self._catalogs.get("en_US", {})
        template = catalog.get(key) or fallback.get(key) or key
        if kwargs:
            try:
                return template.format(**kwargs)
            except (KeyError, ValueError):
                return template
        return template

    def subscribe(self, callback: LocaleCallback) -> Callable[[], None]:
        """Subscribe a function or bound method via WeakMethod to prevent UI leaks."""
        ref: weakref.ref[object] | LocaleCallback
        if hasattr(callback, "__self__") and callback.__self__ is not None:
            ref = weakref.WeakMethod(callback)  # type: ignore[arg-type]
        else:
            ref = callback
        self._subscribers.append(ref)

        def unsubscribe() -> None:
            if ref in self._subscribers:
                self._subscribers.remove(ref)

        return unsubscribe

    def _notify(self) -> None:
        alive: list[weakref.ref[object] | LocaleCallback] = []
        for entry in list(self._subscribers):
            if isinstance(entry, weakref.WeakMethod):
                fn = entry()
                if fn is not None:
                    alive.append(entry)
                    fn(self._locale)
            else:
                alive.append(entry)
                entry(self._locale)  # type: ignore[operator]
        self._subscribers = alive


i18n = I18nManager()
tr = i18n.tr
