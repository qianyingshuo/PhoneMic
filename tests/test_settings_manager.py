"""
SettingsManager 单元测试（适配精准信号 setting_changed）
运行方式: pytest tests/test_settings_manager.py -v
"""

import json
import logging
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QStandardPaths

from phonemic.utils import paths
from phonemic.utils.settings_manager import SettingsManager


@pytest.fixture(scope="session")
def qapp():
    """提供 QCoreApplication 实例（信号机制需要）"""
    app = QCoreApplication.instance()
    if app is None:
        app = QCoreApplication([])
    yield app


@pytest.fixture
def mock_config_path(tmp_path):
    """临时替换 QStandardPaths 返回的配置目录"""
    mock_app_config = tmp_path / "PhoneMic/config"
    mock_app_config.mkdir(parents=True, exist_ok=True)

    def fake_writable_location():
        return Path(tmp_path)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(paths, "_get_local_app_data", fake_writable_location)
        yield mock_app_config
    return tmp_path


@pytest.fixture
def reset_singleton():
    """重置 SettingsManager 单例状态"""
    SettingsManager._instance = None
    # 清除可能残留的 _initialized 实例属性（不影响新实例）
    yield
    SettingsManager._instance = None


def test_singleton(reset_singleton):
    """测试单例模式"""
    sm1 = SettingsManager.instance()
    sm2 = SettingsManager.instance()
    assert sm1 is sm2


def test_load_default_config_when_file_missing(mock_config_path, reset_singleton, monkeypatch):
    """配置文件不存在时，自动创建默认配置"""
    monkeypatch.setattr("phonemic.utils.system_lang.detect_system_language", lambda: "zh_CN")
    sm = SettingsManager.instance()
    config_file = mock_config_path / "settings.json"
    assert config_file.exists()

    assert sm.get("hud_timeout_sec") == 5
    assert sm.get("hud_font_size") == 14
    assert sm.get("hud_escape_enabled") is True
    assert sm.get("mobile_max_records") == 10
    assert sm.get("language") == "zh_CN"

    with open(config_file, "r", encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["hud_timeout_sec"] == 5


def test_set_and_save(mock_config_path, reset_singleton):
    """修改配置后自动保存并发射精准信号"""
    sm = SettingsManager.instance()
    received_key = None
    received_value = None

    def on_changed(key, value):
        nonlocal received_key, received_value
        received_key = key
        received_value = value

    sm.setting_changed.connect(on_changed)

    sm.set("hud_timeout_sec", 10)
    sm.set("hud_font_size", "system")

    assert sm.get("hud_timeout_sec") == 10
    assert sm.get("hud_font_size") == "system"

    # 验证文件内容已更新
    config_file = mock_config_path / "settings.json"
    with open(config_file, "r", encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["hud_timeout_sec"] == 10
    assert saved["hud_font_size"] == "system"

    # 验证信号发射（只验证最后一次，简化测试）
    assert received_key == "hud_font_size"
    assert received_value == "system"


def test_set_same_value_no_save(mock_config_path, reset_singleton):
    """设置相同值时不应保存文件也不发射信号"""
    sm = SettingsManager.instance()
    config_file = mock_config_path / "settings.json"
    original_mtime = config_file.stat().st_mtime

    call_count = 0

    def on_changed(key, value):
        nonlocal call_count
        call_count += 1

    sm.setting_changed.connect(on_changed)

    # 设置与当前值相同的值
    sm.set("hud_timeout_sec", 5)
    time.sleep(0.01)
    new_mtime = config_file.stat().st_mtime
    assert new_mtime == original_mtime
    assert call_count == 0


def test_load_merges_new_default_keys(mock_config_path, reset_singleton):
    """旧配置文件缺少新增字段时，加载时自动合并默认值"""
    old_config = {
        "hud_timeout_sec": 3,
        "hud_font_size": 18,
        "mobile_max_records": 20,
        "language": "en-US"
    }
    config_file = mock_config_path / "settings.json"
    with open(config_file, "w", encoding="utf-8") as f:
        json.dump(old_config, f)

    sm = SettingsManager.instance()
    # 缺失的 hud_escape_enabled 应被填充为默认值 True
    assert sm.get("hud_escape_enabled") is True
    assert sm.get("hud_timeout_sec") == 3
    assert sm.get("hud_font_size") == 18
    assert sm.get("mobile_max_records") == 20
    assert sm.get("language") == "en-US"


def test_load_corrupted_json_resets_to_default(mock_config_path, reset_singleton):
    """配置文件损坏（非法 JSON）时，重置为默认配置并覆盖原文件"""
    config_file = mock_config_path / "settings.json"
    with open(config_file, "w", encoding="utf-8") as f:
        f.write("this is not json{")

    sm = SettingsManager.instance()
    assert sm.get("hud_timeout_sec") == 5  # 默认值

    with open(config_file, "r", encoding="utf-8") as f:
        content = json.load(f)
    assert content["hud_timeout_sec"] == 5


def test_hud_font_size_type_validation(mock_config_path, reset_singleton):
    """类型校验：hud_font_size 只接受 int 或 "system" """
    invalid_config = {
        "hud_timeout_sec": 5,
        "hud_font_size": "14px",
        "hud_escape_enabled": True,
        "mobile_max_records": 10,
        "language": "zh-CN"
    }
    config_file = mock_config_path / "settings.json"
    with open(config_file, "w", encoding="utf-8") as f:
        json.dump(invalid_config, f)

    sm = SettingsManager.instance()
    # 非法值应被重置为默认 int 14
    assert sm.get("hud_font_size") == 14

    # 测试合法值 "system"
    sm.set("hud_font_size", "system")
    assert sm.get("hud_font_size") == "system"


def test_get_all_returns_copy(mock_config_path, reset_singleton):
    """get_all() 返回字典副本，修改返回的字典不影响内部状态"""
    sm = SettingsManager.instance()
    all_config = sm.get_all()
    all_config["hud_timeout_sec"] = 999
    assert sm.get("hud_timeout_sec") == 5


def test_connect_changed_convenience_method(mock_config_path, reset_singleton):
    """connect_changed 便捷方法：为特定 key 绑定回调，自动过滤"""
    sm = SettingsManager.instance()
    timeout_received = None
    font_received = None

    def on_timeout(value):
        nonlocal timeout_received
        timeout_received = value

    def on_font(value):
        nonlocal font_received
        font_received = value

    sm.connect_changed("hud_timeout_sec", on_timeout)
    sm.connect_changed("hud_font_size", on_font)

    sm.set("hud_timeout_sec", 8)
    assert timeout_received == 8
    assert font_received is None  # 不应触发

    sm.set("hud_font_size", 16)
    assert font_received == 16


def test_setting_changed_signal_emits_key_and_value(mock_config_path, reset_singleton, qapp):
    """setting_changed 信号携带 (key, new_value)"""
    sm = SettingsManager.instance()
    received = []

    def handler(key, value):
        received.append((key, value))

    sm.setting_changed.connect(handler)
    sm.set("mobile_max_records", 15)
    sm.set("language", "en-US")

    assert len(received) == 2
    assert received[0] == ("mobile_max_records", 15)
    assert received[1] == ("language", "en-US")


def test_hud_preview_enabled_default_and_legacy_merge(mock_config_path, reset_singleton):
    """新配置与缺少该键的旧配置均默认启用 hud_preview_enabled (True)"""
    sm = SettingsManager.instance()
    assert sm.get("hud_preview_enabled") is True

    config_file = mock_config_path / "settings.json"
    with open(config_file, "r", encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["hud_preview_enabled"] is True

    # 模拟旧版 settings.json 缺少 hud_preview_enabled 字段
    SettingsManager._instance = None
    legacy_config = {
        "hud_timeout_sec": 3,
        "hud_font_size": 16,
        "mobile_max_records": 10,
        "language": "zh_CN",
    }
    with open(config_file, "w", encoding="utf-8") as f:
        json.dump(legacy_config, f)

    sm_legacy = SettingsManager.instance()
    assert sm_legacy.get("hud_preview_enabled") is True


@pytest.mark.parametrize("bad_value", ["false", None, 0, 1, []])
def test_hud_preview_enabled_strict_bool_validation(mock_config_path, reset_singleton, caplog, bad_value):
    """非布尔类型脏值应回退为默认 True 并记录 WARNING 日志；合法 False 应正常保留"""
    config_file = mock_config_path / "settings.json"
    with open(config_file, "w", encoding="utf-8") as f:
        json.dump({"hud_preview_enabled": bad_value}, f)

    with caplog.at_level(logging.WARNING):
        sm = SettingsManager.instance()

    assert sm.get("hud_preview_enabled") is True
    assert any(
        record.levelno == logging.WARNING and "hud_preview_enabled" in record.getMessage()
        for record in caplog.records
    )

    # 合法布尔值 False 应可正常写入、持久化并在重载后保持 False
    sm.set("hud_preview_enabled", False)
    assert sm.get("hud_preview_enabled") is False
    with open(config_file, "r", encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["hud_preview_enabled"] is False

    SettingsManager._instance = None
    sm_reloaded = SettingsManager.instance()
    assert sm_reloaded.get("hud_preview_enabled") is False


def test_connect_changed_returns_idempotent_unsubscribe(mock_config_path, reset_singleton):
    """connect_changed 应返回可幂等调用的解绑函数，解绑后不再收到变更通知"""
    sm = SettingsManager.instance()
    received = []

    unsubscribe = sm.connect_changed("hud_preview_enabled", received.append)
    assert callable(unsubscribe)

    sm.set("hud_preview_enabled", False)
    assert received == [False]

    unsubscribe()
    unsubscribe()  # 重复调用不应报错

    sm.set("hud_preview_enabled", True)
    assert received == [False]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])