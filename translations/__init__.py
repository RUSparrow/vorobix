"""Translations of the interface texts, one file per language.

Each file has T = {"English text": "translation"}. A missing text falls back to English.
Placeholders like {n} or {name} must stay as they are.
After a change, run tools/android_strings.py to update the Android app too.
"""
from . import de, es, fr, id, it, ja, ko, pl, pt, ru, tr, uk, zh

TRANSLATIONS = {m.__name__.rsplit(".", 1)[1]: m.T for m in (ru, uk, es, pt, fr, de, it, pl, tr, id, zh, ja, ko)}
