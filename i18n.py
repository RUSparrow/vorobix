"""Interface languages.

Every text in the code is written in English and wrapped in tr("..."). tr() looks it up in
translations.py for the chosen language and falls back to English when there is no translation.

The language is picked from the system on first start ("auto") and can be changed in
Settings -> Interface -> Language (takes effect after a restart).

To add a language: add it to LANGUAGES and add a block to translations.py.
"""
import os
import sys

from translations import TRANSLATIONS

# (code, name shown in the language list)
LANGUAGES = [
    ("en", "English"),
    ("ru", "Русский"),
    ("uk", "Українська"),
    ("es", "Español"),
    ("pt", "Português"),
    ("fr", "Français"),
    ("de", "Deutsch"),
    ("it", "Italiano"),
    ("pl", "Polski"),
    ("tr", "Türkçe"),
    ("id", "Bahasa Indonesia"),
    ("zh", "中文 (简体)"),
    ("ja", "日本語"),
    ("ko", "한국어"),
]
CODES = {code for code, _ in LANGUAGES}

_table: dict = {}
_current = "en"


def _normalize(tag) -> str:
    """'ru_RU', 'pt-BR', 'zh_Hans_CN' -> 'ru', 'pt', 'zh'. Returns '' when the language is not supported."""
    code = str(tag or "").replace("-", "_").split("_")[0].split(".")[0].lower()
    return code if code in CODES else ""


def system_language() -> str:
    """The system's interface language, if we support it; otherwise English."""
    tags = []
    qt = sys.modules.get("PySide6.QtCore")   # only when Qt is already loaded (the installer has no Qt)
    if qt is not None:
        tags += list(qt.QLocale.system().uiLanguages())
    if sys.platform == "win32":
        try:
            import ctypes
            import locale
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            tags.append(locale.windows_locale.get(lcid, ""))
        except Exception:
            pass
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        tags += os.environ.get(var, "").split(":")
    for t in tags:
        code = _normalize(t)
        if code:
            return code
    return "en"


def set_language(code="auto") -> str:
    """'auto' or a code from LANGUAGES. Returns the language actually used."""
    global _table, _current
    code = _normalize(code) if code and code != "auto" else system_language()
    _current = code or "en"
    _table = TRANSLATIONS.get(_current, {})
    return _current


def current() -> str:
    return _current


def tr(text: str, **values) -> str:
    """Translated text. Named values fill {placeholders}: tr("Volume {v}%", v=80)."""
    s = _table.get(text) or text
    return s.format(**values) if values else s
