# gui/hud.py
import logging
import sys
from PySide6.QtCore import Qt, QTimer, Signal, QObject
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QApplication, QSizePolicy
from PySide6.QtGui import QCursor, QGuiApplication, QFont, QFontDatabase

from phonemic.utils.settings_manager import SettingsManager

logger = logging.getLogger(__name__)


class HudSignals(QObject):
    preview_text = Signal(str)


class HudWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.sm = SettingsManager.instance()

        # ----- 窗口属性 -----
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

        # ----- 标签样式（不再内嵌 font-size，由 setFont 控制）-----
        self.label = QLabel(self)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(400)
        self.label.setMinimumWidth(50)
        self.label.setStyleSheet("""
            QLabel {
                color: white;
                background-color: rgba(0, 0, 0, 180);
                border-radius: 12px;
                padding: 12px 16px;
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            }
        """)
        self.label.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Minimum
        )

        # ----- 布局 -----
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)
        self.setLayout(layout)

        # ----- 定时器（超时值从配置读取）-----
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

        # 加载初始配置并应用
        self.preview_enabled: bool = True
        self._display_mode: str = "idle"
        self._unsubscribers = []
        self._load_initial_config()
        self._setup_hot_reload()
        self.destroyed.connect(self._cleanup_subscriptions)

        self.hide()  # 初始隐藏

    def hide(self):
        self._display_mode = "idle"
        super().hide()

    def _cleanup_subscriptions(self, *_args):
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()

    def _load_initial_config(self):
        """加载初始配置：实时预览开关、超时时间、字体"""
        raw_enabled = self.sm.get("hud_preview_enabled", True)
        self.preview_enabled = raw_enabled if isinstance(raw_enabled, bool) else True

        timeout_sec = self.sm.get("hud_timeout_sec", 5)
        self.timeout_ms = timeout_sec * 1000

        font_val = self.sm.get("hud_font_size", 14)
        self._apply_font(font_val)
        logger.info(
            "HUD_CONFIG_LOADED preview_enabled=%s timeout_sec=%s font_size=%s",
            self.preview_enabled,
            timeout_sec,
            font_val,
        )

    def _setup_hot_reload(self):
        """连接配置变更信号，实现热重载"""
        self._unsubscribers = [
            self.sm.connect_changed("hud_preview_enabled", self._update_preview_enabled),
            self.sm.connect_changed("hud_timeout_sec", self._update_timeout),
            self.sm.connect_changed("hud_font_size", self._update_font),
        ]

    def _update_preview_enabled(self, enabled: bool):
        """热重载：更新实时预览开关状态"""
        new_enabled = enabled if isinstance(enabled, bool) else True
        hid_active_preview = False
        self.preview_enabled = new_enabled

        if not self.preview_enabled and self._display_mode in ("idle", "preview"):
            hid_active_preview = self.isVisible() and self._display_mode == "preview"
            self.timer.stop()
            self.label.clear()
            if self.isVisible():
                self.hide()

        logger.info(
            "HUD_PREVIEW_ENABLED_CHANGED enabled=%s hid_active_preview=%s",
            self.preview_enabled,
            hid_active_preview,
        )

    def _update_timeout(self, seconds: int):
        """热重载：更新超时时间（秒）"""
        self.timeout_ms = seconds * 1000
        # 如果当前定时器正在运行，动态修改剩余时间（可选，简单处理：重启定时器）
        if self.timer.isActive():
            # 重启定时器会使计时从头开始，更符合预期
            self.timer.start(self.timeout_ms)

    def _apply_font(self, font_value):
        """根据配置值创建并应用字体到 label"""
        font = QFont()
        if font_value == "system":
            # 获取系统默认字体大小
            sys_font = QFontDatabase.systemFont(QFontDatabase.GeneralFont)
            point_size = sys_font.pointSize()
            if point_size <= 0:
                point_size = QApplication.font().pointSize()
            if point_size <= 0:
                point_size = 14
            font.setPointSize(point_size)
        elif isinstance(font_value, int):
            font.setPointSize(font_value)
        else:
            # 兼容字符串数字
            try:
                font.setPointSize(int(font_value))
            except:
                font.setPointSize(14)
        # 保留原有字体族（从样式表获取）
        font.setFamily("Microsoft YaHei, Segoe UI, sans-serif")
        self.label.setFont(font)

        # 如果当前窗口可见，需要重新计算尺寸以适应新字体（不重入 on_preview_text）
        if self.isVisible():
            current_text = self.label.text()
            if current_text:
                self._resize_to_text(current_text)
                self._reposition()

    def _update_font(self, font_value):
        """热重载：更新字体大小"""
        self._apply_font(font_value)

    def _resize_to_text(self, text: str):
        """根据当前字体与样式表计算窗口尺寸"""
        left_right_padding = 32   # 16+16
        top_bottom_padding = 24   # 12+12

        font_metrics = self.label.fontMetrics()
        max_width = 400
        rect = font_metrics.boundingRect(
            0, 0, max_width - left_right_padding, 0,
            Qt.TextWordWrap, text
        )
        text_width = rect.width()
        text_height = rect.height()

        label_width = min(text_width + left_right_padding, max_width)
        label_height = text_height + top_bottom_padding

        self.label.setFixedSize(label_width, label_height)
        self.resize(label_width, label_height)

    def on_preview_text(self, text: str):
        if not self.preview_enabled:
            logger.debug("HUD_PREVIEW_SKIPPED reason=preview_disabled")
            return

        if text == "":
            self.timer.stop()
            self.label.clear()
            self.hide()
            return

        self._display_mode = "preview"
        self.label.setText(text)
        self._resize_to_text(text)

        self._reposition()
        self.show()
        self.timer.start(self.timeout_ms)  # 使用动态超时值

    def _reposition(self):
        """将窗口置于鼠标光标所在屏幕的底部中央（距离底部20px）"""
        cursor_pos = QCursor.pos()
        screen = QGuiApplication.screenAt(cursor_pos)
        if screen is None:
            screen = self.screen()
            if screen is None:
                screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry()
        x = available.x() + (available.width() - self.width()) // 2
        y = available.y() + available.height() - self.height() - 20
        self.move(x, y)

    def showEvent(self, event):
        """每次显示时重新定位（以防屏幕变更）"""
        self._reposition()
        super().showEvent(event)


# 全局信号单例
_hud_signals = None

def get_hud_signals() -> HudSignals:
    global _hud_signals
    if _hud_signals is None:
        _hud_signals = HudSignals()
    return _hud_signals


# 独立测试入口
if __name__ == "__main__":
    app = QApplication(sys.argv)
    hud = HudWindow()
    signals = get_hud_signals()
    signals.preview_text.connect(hud.on_preview_text)

    from PySide6.QtCore import QTimer
    test_messages = [
        "Hello",
        "Hello World",
        "这是一段较长的中文测试文本，用来验证自动换行和宽度限制功能。",
        "",
        "最后一条"
    ]
    idx = 0
    def send():
        if idx < len(test_messages):
            msg = test_messages[idx]
            print(f"发送: '{msg}'")
            signals.preview_text.emit(msg)
            idx += 1
            QTimer.singleShot(2000, send)
        else:
            print("测试结束")
    QTimer.singleShot(1000, send)

    sys.exit(app.exec())