import logging
from typing import Any, Optional
from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QAction
from PySide6.QtCore import QObject, Slot, Qt, QSignalBlocker
from phonemic.gui.dashboard import Dashboard
from phonemic.gui.settings_dialog import SettingsDialog
from phonemic.gui.commands_dialog import CommandsDialog
from phonemic.utils.i18n import I18n
from phonemic.utils.settings_manager import SettingsManager

logger = logging.getLogger(__name__)

class SystemTray(QObject):
    def __init__(self, dashboard: Dashboard, icon_path: str, settings_manager: Optional[SettingsManager] = None):
        super().__init__()
        self.dashboard = dashboard
        self.icon_path = icon_path
        self.connected = False
        self.tray_icon = None
        self.tray_menu: Optional[QMenu] = None
        self.hud_preview_action: Optional[QAction] = None
        self.i18n = I18n.instance()
        self.sm = settings_manager if settings_manager is not None else SettingsManager.instance()
        self._create_tray()
        self._unsubscribe_hud_preview = self.sm.connect_changed(
            "hud_preview_enabled",
            self._on_hud_preview_setting_changed,
        )
        self.destroyed.connect(lambda *_: self._unsubscribe_hud_preview())

    def _create_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            logger.warning(self.i18n.tr("tray.tray_unavailable"))
            return

        # 加载基础图标
        base_icon = QIcon(self.icon_path)
        if base_icon.isNull():
            logger.warning(self.i18n.tr("tray.icon_load_failed", path=self.icon_path))
            base_icon = QIcon.fromTheme("computer")

        self.tray_icon = QSystemTrayIcon(base_icon)
        self.tray_icon.setToolTip(self.i18n.tr("tray.tooltip_disconnected"))

        self.tray_menu = self._create_tray_menu()
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.show()

        # 初始化连接状态图标
        self.update_connection_status(False)
        # 连接激活信号（左键单击、右键单击等）
        self.tray_icon.activated.connect(self._on_tray_activated)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason):
        """处理托盘图标的点击事件"""
        if reason == QSystemTrayIcon.Trigger:   # 左键单击
            self.toggle_main_window()

    def toggle_main_window(self):
        """切换主界面的显示/隐藏"""
        if self.dashboard.isVisible():
            self.dashboard.hide()
        else:
            self.dashboard.show()
            self.dashboard.raise_()
            self.dashboard.activateWindow()

    def show_main_window(self):
        if self.dashboard.isHidden():
            self.dashboard.show()
            self.dashboard.raise_()
            self.dashboard.activateWindow()

    def _create_status_icon(self, connected: bool) -> QIcon:
        """根据连接状态生成带圆点的图标"""
        base_pixmap = QPixmap(self.icon_path)
        if base_pixmap.isNull():
            # 使用内置图标尺寸
            base_pixmap = QPixmap(64, 64)
            base_pixmap.fill(Qt.transparent)
        # 缩放到 64x64
        base_pixmap = base_pixmap.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pixmap = base_pixmap.copy()  # 副本
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        # 绘制圆点
        dot_radius = 15
        dot_x = pixmap.width() - dot_radius - 2
        dot_y = pixmap.height() - dot_radius - 2
        color = QColor(0, 255, 0) if connected else QColor(255, 0, 0)
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(dot_x, dot_y, dot_radius, dot_radius)
        painter.end()
        return QIcon(pixmap)

    @Slot(bool)
    def update_connection_status(self, connected: bool):
        self.connected = connected
        if self.tray_icon is None:
            return
        icon = self._create_status_icon(connected)
        self.tray_icon.setIcon(icon)
        if connected:
            tooltip = self.i18n.tr("tray.tooltip_connected")
        else:
            tooltip = self.i18n.tr("tray.tooltip_disconnected")
        self.tray_icon.setToolTip(tooltip)

    def _open_settings(self):
        # 修复 parent 问题，使用 self.dashboard 作为父窗口
        dialog = SettingsDialog(self.dashboard)
        dialog.exec()
    def _open_commands_dialog(self):
        dlg = CommandsDialog(self)
        dlg.exec_()

    def quit_application(self):
        if self.dashboard:
            self.dashboard._force_quit = True
        QApplication.quit()

    def _on_tray_hud_preview_triggered(self, checked: bool) -> None:
        logger.info("TRAY_HUD_PREVIEW_TOGGLED enabled=%s", bool(checked))
        self.sm.set("hud_preview_enabled", bool(checked))

    def _on_hud_preview_setting_changed(self, enabled: Any) -> None:
        if self.hud_preview_action is None:
            return
        normalized = enabled if isinstance(enabled, bool) else True
        if self.hud_preview_action.isChecked() != normalized:
            with QSignalBlocker(self.hud_preview_action):
                self.hud_preview_action.setChecked(normalized)

    def _create_tray_menu(self):
        menu = QMenu(self.dashboard)
        menu.addAction(self.i18n.tr("tray.menu_show")).triggered.connect(self.show_main_window)
        menu.addSeparator()
        self.hud_preview_action = menu.addAction(self.i18n.tr("tray.menu_hud_preview"))
        self.hud_preview_action.setCheckable(True)
        raw_enabled = self.sm.get("hud_preview_enabled", True)
        self.hud_preview_action.setChecked(raw_enabled if isinstance(raw_enabled, bool) else True)
        self.hud_preview_action.triggered.connect(self._on_tray_hud_preview_triggered)
        menu.addSeparator()
        menu.addAction(self.i18n.tr("tray.menu_settings")).triggered.connect(self._open_settings)
        menu.addAction(self.i18n.tr("dashboard.menu_command")).triggered.connect(self._open_commands_dialog)
        menu.addSeparator()
        menu.addAction(self.i18n.tr("tray.menu_about")).triggered.connect(self.dashboard.show_about)
        menu.addAction(self.i18n.tr("tray.menu_quit")).triggered.connect(self.quit_application)
        return menu