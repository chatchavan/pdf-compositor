"""Persisting composition settings across sessions.

Two things are stored, both under the same QSettings-backed store:
- The last-used settings, auto-restored the next time the app starts.
- Named, savable/loadable profiles the user creates explicitly.

Everything is JSON-encoded into plain string values rather than relying on
QSettings' own QVariant marshaling for nested structures, so behavior is
identical regardless of the platform-native backend QSettings picks.
"""

from __future__ import annotations

import dataclasses
import json

from PySide6.QtCore import QSettings

from pdf2up.engine import CompositionSettings, OffsetXY

ORG_NAME = "pdf2up"
APP_NAME = "PDF Compositor"

_LAST_USED_KEY = "last_used_settings"
_PROFILES_KEY = "profiles"


def settings_to_dict(settings: CompositionSettings) -> dict:
    return dataclasses.asdict(settings)


def settings_from_dict(data: dict) -> CompositionSettings:
    data = dict(data)
    for offset_key in ("unified_offset", "odd_offset", "even_offset"):
        if offset_key in data and isinstance(data[offset_key], dict):
            data[offset_key] = OffsetXY(**data[offset_key])
    return CompositionSettings(**data)


class SettingsStore:
    """Pass a custom `qsettings` (e.g. an ini-file-backed instance) in
    tests to avoid touching the real per-user preferences."""

    def __init__(self, qsettings: QSettings | None = None) -> None:
        self._qsettings = qsettings if qsettings is not None else QSettings(ORG_NAME, APP_NAME)

    # ---- last-used ------------------------------------------------------

    def load_last_used(self) -> CompositionSettings | None:
        raw = self._qsettings.value(_LAST_USED_KEY, "")
        if not raw:
            return None
        try:
            return settings_from_dict(json.loads(raw))
        except (ValueError, TypeError, KeyError):
            return None

    def save_last_used(self, settings: CompositionSettings) -> None:
        self._qsettings.setValue(_LAST_USED_KEY, json.dumps(settings_to_dict(settings)))

    # ---- named profiles --------------------------------------------------

    def _load_profiles(self) -> dict[str, dict]:
        raw = self._qsettings.value(_PROFILES_KEY, "")
        if not raw:
            return {}
        try:
            profiles = json.loads(raw)
        except (ValueError, TypeError):
            return {}
        return profiles if isinstance(profiles, dict) else {}

    def _save_profiles(self, profiles: dict[str, dict]) -> None:
        self._qsettings.setValue(_PROFILES_KEY, json.dumps(profiles))

    def list_profile_names(self) -> list[str]:
        return sorted(self._load_profiles().keys())

    def save_profile(self, name: str, settings: CompositionSettings) -> None:
        profiles = self._load_profiles()
        profiles[name] = settings_to_dict(settings)
        self._save_profiles(profiles)

    def load_profile(self, name: str) -> CompositionSettings | None:
        data = self._load_profiles().get(name)
        if data is None:
            return None
        try:
            return settings_from_dict(data)
        except (ValueError, TypeError, KeyError):
            return None

    def delete_profile(self, name: str) -> None:
        profiles = self._load_profiles()
        if profiles.pop(name, None) is not None:
            self._save_profiles(profiles)
