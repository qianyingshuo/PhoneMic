"""
SettingsDialog 单元测试
运行: pytest tests/test_settings_dialog.py -v
"""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from phonemic.gui.settings_dialog import SettingsDialog
from phonemic.utils import paths
from phonemic.utils.i18n import I18n
from phonemic.utils.settings_manager import SettingsManager

@pytest.fixture(autouse=True)
def suppress_message_box(monkeypatch):
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.information", lambda *args, **kwargs: None)
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *args, **kwargs: None)
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.critical", lambda *args, **kwargs: None)

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def mock_config_path(tmp_path):
    """临时替换配置目录"""
    mock_app_config = tmp_path / "PhoneMic"
    mock_app_config.mkdir()

    def mock_writable_location(location):
        if location == QStandardPaths.AppConfigLocation:
            return str(tmp_path)
        return QStandardPaths.writableLocation(location)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(QStandardPaths, "writableLocation", mock_writable_location)
        mp.setattr(paths, "_get_local_app_data", lambda: Path(tmp_path))
        yield mock_app_config


@pytest.fixture
def reset_singleton():
    SettingsManager._instance = None
    yield
    SettingsManager._instance = None


@pytest.fixture
def settings_manager(mock_config_path, reset_singleton):
    sm = SettingsManager.instance()
    sm.set("hud_timeout_sec", 5)
    sm.set("hud_font_size", 14)
    sm.set("hud_escape_enabled", True)
    sm.set("mobile_max_records", 10)
    sm.set("language", "zh_CN")
    return sm
@pytest.fixture
def mock_languages(monkeypatch):
    monkeypatch.setattr(
        "phonemic.utils.i18n.get_available_languages",
        lambda: [("en_US", "English (en_US)"), ("zh_CN", "简体中文 (zh_CN)")]
    )

def test_language_combo_populated(qtbot, mock_languages, settings_manager):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    # 假设 dialog 中有一个 lang_combo
    assert dialog.lang_combo.count() == 2
    assert dialog.lang_combo.itemData(0) == "en_US"
    assert dialog.lang_combo.itemText(0) == "English (en_US)"

def test_language_combo_empty(mocker, qtbot, settings_manager):
    mocker.patch("phonemic.utils.i18n.get_available_languages", return_value=[])
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    assert dialog.lang_combo.count() == 0

def test_dialog_loads_current_settings(qtbot, settings_manager, mock_languages):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    assert dialog.timeout_spin.value() == 5
    assert dialog.font_combo.currentText() == "14"
    assert dialog.max_records_spin.value() == 10
    assert dialog.lang_combo.currentText() == "简体中文 (zh_CN)"

    dialog.close()


def test_dialog_saves_settings_on_accept(qtbot, settings_manager):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    dialog.timeout_spin.setValue(10)
    dialog.max_records_spin.setValue(20)

    # 直接调用 accept 触发保存
    dialog.accept()

    assert settings_manager.get("hud_timeout_sec") == 10
    assert settings_manager.get("mobile_max_records") == 20

    assert not dialog.isVisible()


def test_dialog_cancel_does_not_save(qtbot, settings_manager):
    original_timeout = settings_manager.get("hud_timeout_sec")
    original_font = settings_manager.get("hud_font_size")
    original_records = settings_manager.get("mobile_max_records")
    original_lang = settings_manager.get("language")

    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    dialog.timeout_spin.setValue(99)
    dialog.set_combo_index(dialog.font_combo, 20);
    dialog.max_records_spin.setValue(30)
    dialog.set_combo_index(dialog.lang_combo, "en_US");

    # 直接调用 reject 取消
    dialog.reject()

    assert settings_manager.get("hud_timeout_sec") == original_timeout
    assert settings_manager.get("hud_font_size") == original_font
    assert settings_manager.get("mobile_max_records") == original_records
    assert settings_manager.get("language") == original_lang

    assert not dialog.isVisible()


def test_font_size_conversion(qtbot, settings_manager):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    dialog.set_combo_index(dialog.font_combo, 18);
    dialog._save_settings()
    assert settings_manager.get("hud_font_size") == 18

    dialog.set_combo_index(dialog.font_combo, "system");
    dialog._save_settings()
    assert settings_manager.get("hud_font_size") == "system"

    dialog.close()


def test_language_conversion(qtbot, settings_manager, mock_languages):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    dialog.set_combo_index(dialog.lang_combo, "en_US");
    dialog._save_settings()
    assert settings_manager.get("language") == "en_US"

    dialog.set_combo_index(dialog.lang_combo, "zh_CN");
    dialog._save_settings()
    assert settings_manager.get("language") == "zh_CN"

    dialog.close()


def test_dialog_respects_existing_system_font_setting(qtbot, settings_manager):
    settings_manager.set("hud_font_size", "system")
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    assert dialog.font_combo.currentData() == "system"
    dialog.close()


def test_dialog_respects_existing_int_font_setting(qtbot, settings_manager):
    settings_manager.set("hud_font_size", 20)
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    assert dialog.font_combo.currentText() == "20"
    dialog.close()


def test_all_locales_contain_hud_preview_keys():
    """四套语言文件必须全部定义实时预览开关相关翻译键且为非空字符串"""
    locales_dir = Path(paths.get_res_path("locales"))
    required_paths = [
        ("tray", "menu_hud_preview"),
        ("settings", "hud_preview_enabled"),
        ("settings", "hud_preview_enabled_tooltip"),
    ]
    for filename in ("zh_CN.json", "en_US.json", "zh_HK.json", "zh_TW.json"):
        with open(locales_dir / filename, "r", encoding="utf-8") as f:
            data = json.load(f)
        for section, key in required_paths:
            value = data.get(section, {}).get(key)
            assert isinstance(value, str) and value.strip(), f"{filename} 缺少有效键 {section}.{key}"


def test_hud_preview_checkbox_disables_controls_and_labels_while_preserving_values(qtbot, settings_manager):
    """取消勾选实时预览时应同步置灰超时/字号控件及其左侧标签，且保存后保留原有数值"""
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    assert dialog.hud_preview_checkbox.isChecked() is True
    assert dialog.timeout_spin.isEnabled() is True
    assert dialog.font_combo.isEnabled() is True

    dialog.hud_preview_checkbox.setChecked(False)

    assert dialog.timeout_spin.isEnabled() is False
    assert dialog.font_combo.isEnabled() is False
    assert dialog.hud_form_layout.labelForField(dialog.timeout_spin).isEnabled() is False
    assert dialog.hud_form_layout.labelForField(dialog.font_combo).isEnabled() is False

    dialog.accept()

    assert settings_manager.get("hud_preview_enabled") is False
    assert settings_manager.get("hud_timeout_sec") == 5
    assert settings_manager.get("hud_font_size") == 14


def test_dialog_dirty_save_does_not_overwrite_concurrent_tray_toggle(qtbot, settings_manager):
    """设置弹窗打开期间若托盘切换了实时预览开关，仅修改其他项点击确定时不得覆盖托盘新状态"""
    assert settings_manager.get("hud_preview_enabled") is True

    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    assert dialog.hud_preview_checkbox.isChecked() is True

    # 模拟弹窗打开期间用户通过托盘右键关闭实时预览
    settings_manager.set("hud_preview_enabled", False)

    # 用户在弹窗内只修改最大记录条数并点确定
    dialog.max_records_spin.setValue(25)
    dialog.accept()

    assert settings_manager.get("mobile_max_records") == 25
    assert settings_manager.get("hud_preview_enabled") is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])