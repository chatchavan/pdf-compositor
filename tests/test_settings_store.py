import json

import pytest
from PySide6.QtCore import QSettings

from pdf2up.engine import CompositionSettings, CropMargins, OffsetXY, PageNumberPlacement, PageNumberSettings
from pdf2up.settings_store import SettingsStore, settings_from_dict, settings_to_dict


@pytest.fixture()
def store(tmp_path) -> SettingsStore:
    # An ini-file-backed QSettings so tests never touch real user prefs.
    qsettings = QSettings(str(tmp_path / "test_settings.ini"), QSettings.Format.IniFormat)
    return SettingsStore(qsettings)


def test_load_last_used_is_none_when_nothing_saved(store: SettingsStore):
    assert store.load_last_used() is None


def test_save_and_load_last_used_roundtrips(store: SettingsStore):
    settings = CompositionSettings(
        sheet_size="A3",
        orientation="portrait",
        mode="4up",
        zoom=0.42,
        gap_cm=1.5,
        offset_mode="odd_even",
        unified_offset=OffsetXY(x_cm=1.0, y_cm=2.0),
        odd_offset=OffsetXY(x_cm=-1.0),
        even_offset=OffsetXY(y_cm=3.0),
        crop_mode="odd_even",
        unified_crop=CropMargins(left_cm=0.5, bottom_cm=1.0),
        odd_crop=CropMargins(top_cm=2.0),
        even_crop=CropMargins(right_cm=3.0),
    )
    store.save_last_used(settings)
    loaded = store.load_last_used()
    assert loaded == settings


def test_list_profile_names_empty_initially(store: SettingsStore):
    assert store.list_profile_names() == []


def test_save_list_load_profile_roundtrips(store: SettingsStore):
    settings = CompositionSettings(sheet_size="A3", mode="4up", zoom=0.5)
    store.save_profile("Booklet A3", settings)

    assert store.list_profile_names() == ["Booklet A3"]
    loaded = store.load_profile("Booklet A3")
    assert loaded == settings


def test_load_profile_returns_none_for_unknown_name(store: SettingsStore):
    assert store.load_profile("nope") is None


def test_multiple_profiles_are_independent(store: SettingsStore):
    a = CompositionSettings(zoom=0.3)
    b = CompositionSettings(zoom=0.9)
    store.save_profile("A", a)
    store.save_profile("B", b)

    assert store.list_profile_names() == ["A", "B"]
    assert store.load_profile("A").zoom == 0.3
    assert store.load_profile("B").zoom == 0.9


def test_saving_profile_with_same_name_overwrites(store: SettingsStore):
    store.save_profile("X", CompositionSettings(zoom=0.3))
    store.save_profile("X", CompositionSettings(zoom=0.7))
    assert store.list_profile_names() == ["X"]
    assert store.load_profile("X").zoom == 0.7


def test_delete_profile_removes_it(store: SettingsStore):
    store.save_profile("Temp", CompositionSettings())
    assert store.list_profile_names() == ["Temp"]
    store.delete_profile("Temp")
    assert store.list_profile_names() == []
    assert store.load_profile("Temp") is None


def test_delete_unknown_profile_is_a_no_op(store: SettingsStore):
    store.save_profile("Keep", CompositionSettings())
    store.delete_profile("does-not-exist")
    assert store.list_profile_names() == ["Keep"]


def test_profiles_and_last_used_are_independent(store: SettingsStore):
    store.save_last_used(CompositionSettings(zoom=0.6))
    store.save_profile("P", CompositionSettings(zoom=0.9))
    assert store.load_last_used().zoom == 0.6
    assert store.load_profile("P").zoom == 0.9


def test_reorder_profiles_changes_display_order(store: SettingsStore):
    store.save_profile("A", CompositionSettings())
    store.save_profile("B", CompositionSettings())
    store.save_profile("C", CompositionSettings())
    assert store.list_profile_names() == ["A", "B", "C"]

    store.reorder_profiles(["C", "A", "B"])
    assert store.list_profile_names() == ["C", "A", "B"]


def test_reorder_profiles_ignores_unknown_names(store: SettingsStore):
    store.save_profile("A", CompositionSettings())
    store.save_profile("B", CompositionSettings())
    store.reorder_profiles(["B", "A", "ghost"])
    assert store.list_profile_names() == ["B", "A"]


def test_new_profile_after_reorder_is_appended_at_the_end(store: SettingsStore):
    store.save_profile("A", CompositionSettings())
    store.save_profile("B", CompositionSettings())
    store.reorder_profiles(["B", "A"])
    store.save_profile("C", CompositionSettings())
    assert store.list_profile_names() == ["B", "A", "C"]


def test_deleting_a_profile_removes_it_from_the_order(store: SettingsStore):
    store.save_profile("A", CompositionSettings())
    store.save_profile("B", CompositionSettings())
    store.reorder_profiles(["B", "A"])
    store.delete_profile("B")
    assert store.list_profile_names() == ["A"]


def test_store_persists_across_instances_sharing_the_same_backing_file(tmp_path):
    path = str(tmp_path / "shared.ini")
    store1 = SettingsStore(QSettings(path, QSettings.Format.IniFormat))
    store1.save_profile("Persisted", CompositionSettings(zoom=0.33))

    store2 = SettingsStore(QSettings(path, QSettings.Format.IniFormat))
    assert store2.list_profile_names() == ["Persisted"]
    assert store2.load_profile("Persisted").zoom == 0.33


def test_settings_saved_before_crop_existed_still_load(store: SettingsStore):
    old = {"sheet_size": "A3", "zoom": 0.5, "unified_offset": {"x_cm": 1.0, "y_cm": 0.0}}
    store._qsettings.setValue("last_used_settings", json.dumps(old))
    loaded = store.load_last_used()
    assert loaded is not None
    assert loaded.sheet_size == "A3"
    assert loaded.unified_crop == CropMargins()


def test_page_number_settings_roundtrip(store: SettingsStore):
    settings = CompositionSettings(
        page_numbers=PageNumberSettings(
            enabled=True,
            start_number=3,
            first_item=2,
            template="{n} / {total}",
            font_size_pt=12.5,
            white_box=True,
            placement_mode="odd_even",
            unified=PageNumberPlacement("top_left", 1.0, 2.0),
            odd=PageNumberPlacement("bottom_left", -3.0, 4.0),
            even=PageNumberPlacement("top_right", 5.0, -6.0),
        )
    )
    store.save_profile("Numbered", settings)
    loaded = store.load_profile("Numbered")
    assert loaded == settings
    assert isinstance(loaded.page_numbers.odd, PageNumberPlacement)
    assert settings_from_dict(json.loads(json.dumps(settings_to_dict(settings)))) == settings


def test_legacy_dict_without_page_numbers_loads_defaults():
    data = settings_to_dict(CompositionSettings(zoom=0.4))
    del data["page_numbers"]
    loaded = settings_from_dict(data)
    assert loaded.zoom == 0.4
    assert loaded.page_numbers == PageNumberSettings()
    assert loaded.page_numbers.enabled is False


def test_last_dir_is_remembered_per_action(store: SettingsStore, tmp_path):
    assert store.last_dir("open") == ""
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    store.save_last_dir("open", str(tmp_path / "in"))
    store.save_last_dir("save", str(tmp_path / "out"))
    assert store.last_dir("open") == str(tmp_path / "in")
    assert store.last_dir("save") == str(tmp_path / "out")


def test_last_dir_ignores_a_folder_that_no_longer_exists(store: SettingsStore, tmp_path):
    store.save_last_dir("open", str(tmp_path / "gone"))
    assert store.last_dir("open") == ""


def test_four_up_order_roundtrips_and_defaults_for_old_data(store: SettingsStore):
    store.save_last_used(CompositionSettings(mode="4up", four_up_order="columns_ltr"))
    assert store.load_last_used().four_up_order == "columns_ltr"
    old = settings_to_dict(CompositionSettings())
    del old["four_up_order"]  # saved before the option existed
    assert settings_from_dict(old).four_up_order == "rows_ltr"
