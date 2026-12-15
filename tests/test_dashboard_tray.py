#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主窗口与托盘联动逻辑单元测试
运行命令: poetry run pytest tests/test_dashboard_tray.py -v
"""

from pathlib import Path
from unittest.mock import MagicMock
import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QWindowStateChangeEvent
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from phonemic.gui.dashboard import Dashboard
from phonemic.gui.tray import SystemTray
from phonemic.utils import paths
from phonemic.utils.settings_manager import SettingsManager


@pytest.fixture(autouse=True)
def suppress_message_box(monkeypatch):
    """遮蔽弹窗防止阻塞测试线程"""
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.information", lambda *args, **kwargs: None)
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *args, **kwargs: None)
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.critical", lambda *args, **kwargs: None)


@pytest.fixture(scope="session")
def qapp():
    """复用或初始化 QApplication 实例"""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def test_minimize_hide(qapp, qtbot):
    """测试主窗口最小化后彻底隐藏并重置状态标志"""
    dashboard = Dashboard("127.0.0.1", 12000)
    qtbot.addWidget(dashboard)
    dashboard.show()

    # 模拟物理最小化状态并分发状态改变事件以触发 changeEvent
    dashboard.setWindowState(Qt.WindowMinimized)
    event = QWindowStateChangeEvent(Qt.WindowNoState)
    QApplication.sendEvent(dashboard, event)

    # 期待的结果是：窗口已隐藏，且其 windowState 回到 Normal
    assert dashboard.isHidden() is True
    assert dashboard.windowState() == Qt.WindowNoState


def test_close_intercept_to_hide(qapp, qtbot):
    """测试主窗口关闭动作被拦截并转换为隐藏至托盘"""
    dashboard = Dashboard("127.0.0.1", 12000)
    qtbot.addWidget(dashboard)
    dashboard.show()

    # 模拟用户点击 (X) 发送 close 请求
    closed = dashboard.close()

    # 未修改前，close() 会返回 True（窗口正常关闭被接受）
    # 我们希望拦截后，close() 返回 False (即事件被 ignore)，但窗口进入隐藏状态
    assert closed is False
    assert dashboard.isHidden() is True
    assert not getattr(dashboard, "_force_quit", False)


def test_tray_force_quit(qapp, qtbot, monkeypatch):
    """测试托盘右键退出能够置为强制退出并安全终止程序"""
    # Mock QApplication.quit 以防测试直接终止 pytest 进程
    mock_quit = MagicMock()
    monkeypatch.setattr(QApplication, "quit", mock_quit)

    dashboard = Dashboard("127.0.0.1", 12000)
    qtbot.addWidget(dashboard)
    dashboard.show()

    tray = SystemTray(dashboard, "")
    
    # 未修改前，tray.quit_application 并不存在，调用必报错报错
    tray.quit_application()

    assert getattr(dashboard, "_force_quit", False) is True
    mock_quit.assert_called_once()

    # 在 _force_quit = True 的情况下，调用 close() 应被接受，返回 True
    closed = dashboard.close()
    assert closed is True


@pytest.fixture
def tray_settings_manager(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "_get_local_app_data", lambda: Path(tmp_path))
    SettingsManager._instance = None
    sm = SettingsManager.instance()
    yield sm
    SettingsManager._instance = None


def test_tray_hud_preview_action_bidirectional_sync(qapp, qtbot, monkeypatch, tray_settings_manager):
    """托盘右键菜单应持有实时预览勾选动作，且与 SettingsManager 双向同步且无信号回环"""
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    monkeypatch.setattr(QSystemTrayIcon, "show", lambda self: None)

    dashboard = Dashboard("127.0.0.1", 12000)
    qtbot.addWidget(dashboard)

    tray = SystemTray(dashboard, "", settings_manager=tray_settings_manager)

    assert tray.tray_menu is not None
    assert tray.hud_preview_action is not None
    assert tray.hud_preview_action.isCheckable() is True
    assert tray.hud_preview_action.isChecked() is True

    emissions = []
    tray_settings_manager.setting_changed.connect(lambda k, v: emissions.append((k, v)))

    # 用户点击托盘菜单切换为关闭
    tray.hud_preview_action.trigger()
    assert tray.hud_preview_action.isChecked() is False
    assert tray_settings_manager.get("hud_preview_enabled") is False
    assert emissions == [("hud_preview_enabled", False)]

    # 外部（如设置对话框）切回开启，托盘勾选状态应同步且不产生二次回写
    tray_settings_manager.set("hud_preview_enabled", True)
    assert tray.hud_preview_action.isChecked() is True
    assert emissions == [("hud_preview_enabled", False), ("hud_preview_enabled", True)]


def test_tray_unavailable_handles_hud_preview_change_safely(qapp, qtbot, monkeypatch, tray_settings_manager):
    """系统托盘不可用时，配置变更回调应安全空操作而不抛出异常"""
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: False)

    dashboard = Dashboard("127.0.0.1", 12000)
    qtbot.addWidget(dashboard)

    tray = SystemTray(dashboard, "", settings_manager=tray_settings_manager)

    assert tray.tray_menu is None
    assert tray.hud_preview_action is None

    # 外部修改配置不应抛出 AttributeError
    tray_settings_manager.set("hud_preview_enabled", False)
    assert tray_settings_manager.get("hud_preview_enabled") is False
