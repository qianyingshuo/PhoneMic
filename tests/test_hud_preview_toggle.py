"""
HudWindow 实时预览开关单元测试
运行方式: QT_QPA_PLATFORM=offscreen uv run pytest tests/test_hud_preview_toggle.py -v
"""

import logging
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from phonemic.gui.hud import HudWindow
from phonemic.utils import paths
from phonemic.utils.settings_manager import SettingsManager


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "_get_local_app_data", lambda: Path(tmp_path))
    SettingsManager._instance = None
    sm = SettingsManager.instance()
    yield sm
    SettingsManager._instance = None


def test_hud_short_circuits_preview_when_disabled_at_startup(qapp, qtbot, isolated_settings):
    """启动时若 hud_preview_enabled 为 False，收到预览文本应直接短路，不显示窗口且不启动定时器"""
    isolated_settings.set("hud_preview_enabled", False)

    hud = HudWindow()
    qtbot.addWidget(hud)

    hud.on_preview_text("实时预览文本")

    assert hud.isVisible() is False
    assert hud.timer.isActive() is False
    assert hud.label.text() == ""


def test_hud_hides_and_clears_immediately_on_hot_reload_disable(qapp, qtbot, isolated_settings, caplog):
    """预览窗正在显示时关闭开关，应立即停止定时器、隐藏窗口、清空文本并记录 INFO 状态变更日志"""
    hud = HudWindow()
    qtbot.addWidget(hud)

    hud.on_preview_text("正在输入的长文本")
    assert hud.isVisible() is True
    assert hud.timer.isActive() is True
    assert hud.label.text() == "正在输入的长文本"

    with caplog.at_level(logging.INFO):
        isolated_settings.set("hud_preview_enabled", False)

    assert hud.isVisible() is False
    assert hud.timer.isActive() is False
    assert hud.label.text() == ""
    assert any(
        record.levelno == logging.INFO and "HUD_PREVIEW_ENABLED_CHANGED" in record.getMessage()
        for record in caplog.records
    )


def test_hud_re_enable_stays_hidden_until_new_preview(qapp, qtbot, isolated_settings):
    """关闭后重新开启开关时不得闪现历史文本，仅在收到新预览消息后重新显示"""
    hud = HudWindow()
    qtbot.addWidget(hud)

    hud.on_preview_text("旧文本")
    assert hud.isVisible() is True

    isolated_settings.set("hud_preview_enabled", False)
    isolated_settings.set("hud_preview_enabled", True)

    assert hud.isVisible() is False
    assert hud.label.text() == ""

    hud.on_preview_text("新文本")
    assert hud.isVisible() is True
    assert hud.label.text() == "新文本"
