"""Persisting composition settings across sessions.

Three things are stored, all under the same QSettings-backed store:
- The last-used settings, auto-restored the next time the app starts.
- Named, savable/loadable profiles the user creates explicitly.
- The last folder used by the Open and Save dialogs (one per dialog).

Everything is JSON-encoded into plain string values rather than relying on
QSettings' own QVariant marshaling for nested structures, so behavior is
identical regardless of the platform-native backend QSettings picks.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from PySide6.QtCore import QSettings

from pdf2up.engine import CompositionSettings, CropMargins, OffsetXY, PageNumberPlacement, PageNumberSettings

ORG_NAME = "pdf2up"
APP_NAME = "PDF Compositor"

_LAST_USED_KEY = "last_used_settings"
_PROFILES_KEY = "profiles"
_PROFILE_ORDER_KEY = "profile_order"
_LAST_DIR_KEY_PREFIX = "last_dir/"  # + "open" / "save"


def settings_to_dict(settings: CompositionSettings) -> dict:
    return dataclasses.asdict(settings)


def settings_from_dict(data: dict) -> CompositionSettings:
    data = dict(data)
    for offset_key in ("unified_offset", "odd_offset", "even_offset"):
        if offset_key in data and isinstance(data[offset_key], dict):
            data[offset_key] = OffsetXY(**data[offset_key])
    for crop_key in ("unified_crop", "odd_crop", "even_crop"):
        if crop_key in data and isinstance(data[crop_key], dict):
            data[crop_key] = CropMargins(**data[crop_key])
    if isinstance(data.get("page_numbers"), dict):
        pn = dict(data["page_numbers"])
        for placement_key in ("unified", "odd", "even"):
            if isinstance(pn.get(placement_key), dict):
                pn[placement_key] = PageNumberPlacement(**pn[placement_key])
        data["page_numbers"] = PageNumberSettings(**pn)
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

    # ---- last-used dialog folders -----------------------------------------

    def last_dir(self, action: str) -> str:
        """The folder the `action` ("open"/"save") dialog last used, or ""
        if none was recorded or it no longer exists."""
        path = str(self._qsettings.value(_LAST_DIR_KEY_PREFIX + action, "") or "")
        return path if path and Path(path).is_dir() else ""

    def save_last_dir(self, action: str, folder: str) -> None:
        self._qsettings.setValue(_LAST_DIR_KEY_PREFIX + action, folder)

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

    def _load_order(self) -> list[str]:
        raw = self._qsettings.value(_PROFILE_ORDER_KEY, "")
        if not raw:
            return []
        try:
            order = json.loads(raw)
        except (ValueError, TypeError):
            return []
        return order if isinstance(order, list) else []

    def _save_order(self, order: list[str]) -> None:
        self._qsettings.setValue(_PROFILE_ORDER_KEY, json.dumps(order))

    def list_profile_names(self) -> list[str]:
        """Display order: whatever `reorder_profiles` last set (falling back
        to save-order for names it never covered), alphabetical for the
        rest -- so profiles saved before any reordering ever happened keep
        the old, predictable alphabetical order."""
        profiles = self._load_profiles()
        order = [name for name in self._load_order() if name in profiles]
        missing = sorted(name for name in profiles if name not in order)
        return order + missing

    def save_profile(self, name: str, settings: CompositionSettings) -> None:
        profiles = self._load_profiles()
        is_new = name not in profiles
        profiles[name] = settings_to_dict(settings)
        self._save_profiles(profiles)
        if is_new:
            order = self._load_order()
            order.append(name)
            self._save_order(order)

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
            self._save_order([n for n in self._load_order() if n != name])

    def reorder_profiles(self, names: list[str]) -> None:
        """Persists a new display order for the Manage... dialog's
        drag-reordering -- cosmetic only, doesn't touch any profile's
        stored settings. Names not in `names` (there shouldn't be any)
        are dropped rather than silently kept at their old position."""
        profiles = self._load_profiles()
        self._save_order([name for name in names if name in profiles])
