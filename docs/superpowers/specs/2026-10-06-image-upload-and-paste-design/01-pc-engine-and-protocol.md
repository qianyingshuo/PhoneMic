# 阶段一规范：PC 端协议基座与剪贴板时序引擎 (PC Engine & Protocol)

> **所属整体特性**：图片上传与时序粘贴 (Image Upload and Paste)  
> **上级设计总览**：[2026-10-06-image-upload-and-paste-design.md](../2026-10-06-image-upload-and-paste-design.md)  
> **阶段定位**：基础设施与核心粘贴引擎（不侵入手机端复杂 UI，先筑牢 PC 端数据接收、安全拦截、剪贴板注入与按键模拟基座）

---

## 1. 目标与交付范围

本阶段专注于 PC 端的核心处理能力，打通“分块协议接收 -> 窗口类型探测 -> 图片剪贴板注入 -> 按序模拟粘贴”的底层链路，确保具备完整的单元测试覆盖和跨平台打桩支持：

1. **WebSocket 分块事务接收器 (`BatchTransactionManager`)**：
   - 支持 `batch_start`、`batch_chunk`、`batch_commit` 协议会话；
   - 具备分块槽位完整性核验、超时清理机制与 `batch_ack` / `batch_nack` 响应生成；
   - 校验成功后向主进程抛出 `send_batch` 统一事件。
2. **PC 前台窗口纯文本安全拦截与双端警告**：
   - 探测当前前台活动窗口是否为已知纯文本应用（如记事本 `notepad.exe`、命令行终端等）；
   - 命中纯文本黑名单时安全拦截：终止粘贴流程，通过 HUD 弹窗警告，并通过 WebSocket 向发送端回传 warning 消息。
3. **系统剪贴板图片注入与模拟粘贴 (`flash_insert_image`)**：
   - 支持将 PNG 字节流注入系统剪贴板；
   - 模拟 `Ctrl+V` 完成粘贴；
   - 具备剪贴板先前内容备份与安全恢复机制；
   - 提供跨平台抽象垫片（Linux / 无 GUI 自动化测试环境打桩支持）。
4. **图文混合时序调度器与安全间隔**：
   - 严格按分块顺序遍历：文本执行 `flash_insert`（延时 50ms），图片执行 `flash_insert_image`（安全延时 150~200ms 防止后图覆盖前图）；
   - 块遍历完毕后，按需触发配置的追加按键序列（如 Enter、Tab）。
5. **HUD 悬浮窗警告扩展**：
   - HUD 增加 `show_warning` 接口，支持展示醒目的黄色拦截提示。
6. **阶段独立验证工具**：
   - 编写开发辅助脚本 `scripts/verify_batch_paste.py`，用于直接向 PC 端服务推送图文批次，脱离手机端独立验证 PC 表现。

---

## 2. 协议与核心接口定义

### 2.1 WebSocket 分块协议格式
```json
// 1. batch_start
{
  "type": "batch_start",
  "batch_id": "b_1710001",
  "total_chunks": 3,
  "key_mapping_id": "enter",
  "key_sequence": "enter"
}

// 2. batch_chunk (文本)
{
  "type": "batch_chunk",
  "batch_id": "b_1710001",
  "index": 0,
  "kind": "text",
  "content": "这是一段文字"
}

// 3. batch_chunk (图片)
{
  "type": "batch_chunk",
  "batch_id": "b_1710001",
  "index": 1,
  "kind": "image",
  "mime": "image/png",
  "data": "data:image/png;base64,iVBORw0KGgo...",
  "size": 154200
}

// 4. batch_commit
{
  "type": "batch_commit",
  "batch_id": "b_1710001"
}

// 5. PC 服务端回复 (ACK / NACK)
// 成功全部就绪:
{ "type": "batch_ack", "batch_id": "b_1710001" }

// 存在丢包:
{ "type": "batch_nack", "batch_id": "b_1710001", "missing": [1] }

// 拦截或异常告警:
{ "type": "warning", "message": "当前电脑活动窗口为纯文本应用，不支持粘贴图片，已取消操作" }
```

### 2.2 Python 核心接口设计

#### 1. `BatchTransactionManager` (`phonemic/server/api.py`)
```python
class BatchSession:
    batch_id: str
    total_chunks: int
    key_mapping_id: str
    key_sequence: str
    chunks: dict[int, dict]  # index -> chunk_dict
    created_at: float

class BatchTransactionManager:
    def __init__(self, timeout_seconds: float = 10.0):
        self.sessions: dict[str, BatchSession] = {}
        self.timeout = timeout_seconds

    def handle_start(self, data: dict) -> None: ...
    def handle_chunk(self, data: dict) -> None: ...
    def handle_commit(self, batch_id: str) -> tuple[bool, list[int], dict | None]:
        """
        返回 (is_valid, missing_indices, complete_payload)
        """
        ...
    def cleanup_expired(self) -> None: ...
```

#### 2. 前台窗口拦截与剪贴板 (`phonemic/gui/keyboard.py`)
```python
def is_foreground_window_text_only() -> bool:
    """
    检查当前前台活动窗口是否为纯文本程序（黑名单：cmd.exe, powershell.exe,
    WindowsTerminal.exe, notepad.exe, ConsoleWindowClass 等）。
    在 Linux / 测试环境下自动回退为打桩逻辑（默认 False 或读取环境变量）。
    """
    ...

def flash_insert_image(image_bytes: bytes) -> None:
    """
    备份系统当前剪贴板 -> 将 PNG 字节流注入剪贴板 -> 模拟 Ctrl+V -> 恢复剪贴板。
    针对 Linux / 无 GUI 环境提供 Mock 垫片，不产生 RuntimeError。
    """
    ...
```

#### 3. 悬浮窗 HUD 提示扩展 (`phonemic/gui/hud.py`)
```python
def show_warning(self, message: str, timeout: int = 3000) -> None:
    """
    以黄色/警告高亮样式展示拦截提示文本，并在指定时间后自动隐藏或复原。
    """
    ...
```

---

## 3. 测试策略与 TDD 计划 (RED -> GREEN -> REFACTOR)

遵循项目规约中的 TDD 铁律，必须先编写失败的测试用例并提交，方可编写生产代码。

1. **分块事务管理器测试 (`tests/test_batch_transaction.py`)**：
   - 正常流程：完整接收分块并 commit -> 校验成功，返回排序后的完整块序列；
   - 丢包流程：缺失分块时 commit -> 校验失败，正确返回 missing 列表；
   - 超时清理：长时间未 commit 的过期会话被自动清除；
   - 异常数据容错：处理重复 index、未知 batch_id 等边界。
2. **纯文本窗口拦截测试 (`tests/test_foreground_window_guard.py`)**：
   - 打桩模拟 `notepad.exe` / `cmd.exe` -> 返回 `True`；
   - 打桩模拟 `WeChat.exe` / `WINWORD.EXE` / `chrome.exe` -> 返回 `False`；
   - 非 Windows / Linux 无环境时的兼容垫片行为。
3. **剪贴板注入测试 (`tests/test_image_clipboard.py`)**：
   - 验证剪贴板内容写入、还原逻辑与异常处理（包含无效图片字节时的容错）。
4. **时序调度流水线测试 (`tests/test_send_batch_pipeline.py`)**：
   - 测试包含纯文本、多张图片以及追加按键时的执行顺序；
   - 测试处于纯文本窗口时，整批被拦截、触发警告且不执行任何键鼠粘贴。

---

## 4. 验收标准与验证方式

### 4.1 自动化验收 (Gate 1)
- 在 Linux 终端执行 `uv run pytest tests/`，所有新增与已有测试用例 **100% 全绿通过**。

### 4.2 本地真机/手动运行验收 (Gate 2)
1. 启动 PhoneMic PC 端：`uv run python -m phonemic.PhoneMic`。
2. 运行验证脚本 `uv run python scripts/verify_batch_paste.py`：
   - **用例 A（安全拦截）**：光标置于“记事本 (notepad.exe)”或“命令提示符 (CMD)”中，执行脚本 -> **PC 桌面 HUD 弹出黄色醒目警告，屏幕不发生任何错误乱码粘贴，脚本终端收到 warning 通知**。
   - **用例 B（正常粘贴）**：光标置于微信聊天输入框、Word 或支持粘贴图片的网页输入框中，执行脚本 -> **文字与测试图片按顺序自动粘贴上屏，并触发追加按键**。
