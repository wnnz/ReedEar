"""Tests for zh_CN / en_US translation catalog parity and live callback notifications."""

from __future__ import annotations

import re

from reedear.i18n.manager import I18nManager

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)(?:[^}]*)\}")


def test_locale_key_and_placeholder_parity() -> None:
    mgr = I18nManager()
    assert "zh_CN" in mgr.available_locales
    assert "en_US" in mgr.available_locales

    zh = mgr.get_catalog("zh_CN")
    en = mgr.get_catalog("en_US")
    assert set(zh.keys()) == set(en.keys()), (
        f"Mismatched i18n keys: zh-en={set(zh) - set(en)}, en-zh={set(en) - set(zh)}"
    )

    for key, zh_val in zh.items():
        en_val = en[key]
        assert zh_val.strip(), f"Empty zh_CN value for {key}"
        assert en_val.strip(), f"Empty en_US value for {key}"
        zh_vars = set(_PLACEHOLDER_RE.findall(zh_val))
        en_vars = set(_PLACEHOLDER_RE.findall(en_val))
        assert zh_vars == en_vars, f"Placeholder mismatch on {key}: {zh_vars} vs {en_vars}"


def test_live_locale_switching_callbacks() -> None:
    mgr = I18nManager(default_locale="zh_CN")
    observed: list[str] = []
    unsub = mgr.subscribe(lambda loc: observed.append(loc))

    assert "听簧" in mgr.tr("app.name")
    mgr.set_locale("en_US")
    assert observed == ["en_US"]
    assert mgr.tr("nav.studio") == "Score Studio"

    unsub()
    mgr.set_locale("zh_CN")
    assert observed == ["en_US"]
