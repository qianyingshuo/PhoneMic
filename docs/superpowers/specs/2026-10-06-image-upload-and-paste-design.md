# 2026-10-06-image-upload-and-paste-design

> [!TIP]
> **需求拆分实施说明**：为了便于增量交付与 TDD 测试驱动开发，本需求已拆分为 3 个独立的阶段规范文件，详情请见目录 [2026-10-06-image-upload-and-paste-design/](2026-10-06-image-upload-and-paste-design/)：
> - **阶段一**：[01-pc-engine-and-protocol.md](2026-10-06-image-upload-and-paste-design/01-pc-engine-and-protocol.md)（PC 端协议基座与剪贴板时序引擎）
> - **阶段二**：[02-mobile-ui-and-e2e-mvp.md](2026-10-06-image-upload-and-paste-design/02-mobile-ui-and-e2e-mvp.md)（手机端界面布局升级与端到端通路打通）
> - **阶段三**：[03-advanced-ux-and-resilience.md](2026-10-06-image-upload-and-paste-design/03-advanced-ux-and-resilience.md)（交互细节打磨、事务容错与性能优化）

## 1. 背景与目标
在用户使用 PhoneMic 进行手机端向电脑输入的过程中，除语音与文字输入外，经常需要在电脑当前光标处即时插入手机中的图片（例如相册照片、现实拍照或截图）。
以往用户需要借助第三方传输工具（如微信文件传输助手、网盘），经历“发送 -> 电脑端下载/另存 -> 复制 -> 粘贴”的繁琐流程。

本设计旨在为 PhoneMic 增加**图片上传与时序粘贴功能**，实现“图文混排、所见即所得排版、事务分包校验、电脑端按序自动上屏”的完整闭环：
1. **手机端极简美观排版与人机工程学**：
   - 底部两行式操作布局：
     - 第一行（工具栏）：最左侧为 `[ ☰ 侧边栏 ]`（展开抽屉管理追加映射等），旁边为 `[ 🖼️ 插入图片 ]`（支持相册多选/拍照/长按粘贴），右侧为 `[ 🗑️ 清空 ]` 和 `[ 发送 ]` 按钮。
     - 第二行（最底边）：**100% 完整全宽**的文字输入框，保证语音与文字输入空间不受挤压，且天然兼容第三方输入法（如百度/搜狗/微信键盘自带的剪贴板与长文本功能）。
   - 图文草稿自上而下自然流式排布，插入图片时独占一行：**固定 80×80 缩略图靠右显示**，缩略图左侧并排提供 `[ 🔁 替换 ]` 和 `[ ❌ 删除 ]` 快捷按钮。
   - **缩略图点击放大预览 (Lightbox)**：点击缩略图直接弹出全屏轻量遮罩放大预览图片，方便用户核对图片内容，点击遮罩任意处关闭。
   - 彻底移除原有的“自动上屏（Auto Send）倒计时模式”，统一采用“手机端手动核对完毕后主动点击发送”的交互，防止半成品语音与图片被意外误发送。
2. **手机端格式标准化与轻量化管理**：
   - 手机浏览器利用原生 Canvas 硬件解码将各类相册格式（包括 iOS HEIC、WebP、BMP 等）统一无损转换为**标准 PNG 格式**，100% 杜绝有损压缩对画质的破坏；侧边栏抽屉中提供可选的“自动压缩大图”开关。
   - 发送完成后，立即从 JavaScript 内存中彻底注销释放原始大图 Blob，历史记录气泡中仅保留低清小缩略图持久化至本地缓存，杜绝手机内存溢出与发热卡顿。
   - 选图返回网页时保持软键盘收起，避免键盘弹起造成页面剧烈跳动和遮挡新插入的图片卡片。
3. **轻量实时预览**：
   - 手机编辑时，PC 端 HUD 悬浮窗实时显示文本与 `[图片1]`、`[图片2]` 占位符，不占用网络传输大图。
4. **WebSocket 事务分包与自动重发机制**：
   - 手机端发包时采用分块事务协议（`batch_start` -> `batch_chunk` 列表 -> `batch_commit`），支持多图无张数硬限制的稳定批量传输。
   - PC 端必须校验收齐所有分块且数据无误后才执行粘贴；若有丢失，PC 端发送 `batch_nack` 请求补发，手机端 JavaScript 自动静默重发（最多重发 3 次）。
5. **PC 端纯文本窗口智能拦截与时序粘贴执行**：
   - **纯文本窗口拦截与双端警告**：若电脑当前活动窗口为纯文本应用（如记事本 `notepad.exe`、命令行终端 `cmd.exe` / `powershell.exe` 等无法接收图片的程序），直接终止整体粘贴流程，在 PC 预览悬浮窗弹出醒目警告，并通过 WebSocket 向手机端推送告警，手机端完整保留草稿内容，防止残缺上屏。
   - **多图连序粘贴间隔保护**：若前台窗口合法，按顺序执行：文本调用 `flash_insert` 粘贴 -> 安全延时 50ms -> 图片写入操作系统剪贴板并模拟 `Ctrl+V` -> 安全延时 150~200ms（防止多图连续粘贴时被后图覆盖冲刷） -> 执行最终追加按键（如回车）。
   - 提供跨平台抽象层，在 Linux / 无 GUI 自动化测试环境下可干净打桩（Mock），保持 TDD 规范全绿。

---

## 2. 系统架构与交互时序图

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户
    participant Mobile as 手机端 (mobile.html)
    participant Server as PC 服务端 (api.py)
    participant HUD as PC 预览悬浮窗 (hud.py)
    participant Engine as PC 粘贴引擎 (keyboard.py / PhoneMic.py)

    Note over User,Mobile: 1. 编辑与排版阶段
    User->>Mobile: 语音/打字录入文本
    User->>Mobile: 点击[🖼️]选图、拍照 或 长按粘贴图片 (支持多选)
    Mobile->>Mobile: 转为无损 PNG，渲染右侧缩略图与左侧[🔁][❌]
    User->>Mobile: 点击缩略图 -> 弹出 Lightbox 放大预览并确认
    Mobile->>HUD: 发送 preview (文本 + "[图片n]" 占位符)
    HUD-->>User: 桌面悬浮窗实时显示预览

    Note over User,Mobile: 2. 发送与事务校验阶段
    User->>Mobile: 点击[发送]
    Mobile->>Server: 发送 batch_start (batch_id, total_chunks, key_mapping)
    loop 分块推送
        Mobile->>Server: 发送 batch_chunk (index, type[text/image], data)
    end
    Mobile->>Server: 发送 batch_commit (提交批次)

    alt 校验完全通过 (0 到 n-1 分块齐全)
        Server->>Mobile: 返回 batch_ack
        Mobile->>Mobile: 释放原图大 Blob 内存，草稿移入历史记录 (存低清缩略图)
    else 偶发丢包 (局域网抖动)
        Server->>Mobile: 返回 batch_nack (附带 missing_indices)
        Mobile->>Server: 自动静默补发缺失分块 (最多 3 次)
    end

    Note over Engine: 3. 目标窗口检测与时序粘贴
    Server->>Engine: 请求执行批次 (包含图片块)
    alt 前台窗口为纯文本应用 (如 Notepad/CMD)
        Engine->>HUD: 弹出黄色警告框: 不支持图片粘贴，已取消
        Engine->>Server: 触发 warning 回调
        Server->>Mobile: 推送 warning 消息 (手机震动提示，草稿完整保留)
    else 前台窗口支持富文本/图片 (如微信/QQ/Word/浏览器)
        loop 按序执行分块
            opt 当前块为文本
                Engine->>Engine: flash_insert(text) 复制并模拟 Ctrl+V
                Engine->>Engine: 等待安全间隔 50ms
            end
            opt 当前块为图片
                Engine->>Engine: flash_insert_image(png_bytes) 写入系统剪贴板并模拟 Ctrl+V
                Engine->>Engine: 等待安全保护间隔 150~200ms (防止后图冲刷前图)
            end
        end
        opt 配置了追加按键 (如 Enter、Tab)
            Engine->>Engine: send_keys(key_sequence) 触发回车/Tab等
        end
        Engine->>HUD: hide() 隐藏悬浮窗
    end
```

---

## 3. 详细设计与代码修改点

### 3.1 手机端界面布局升级 (`phonemic/resources/mobile.html`) [MODIFY]
- **移除底部快捷栏 (`#shortcut-bar`) 与自动发送开关 (`#mode-toggle`)**：
  - 彻底去除自动发送倒计时与模式切换开关，默认且仅保留手动点击发送。
  - 追加按键映射下拉列表完全移至左侧抽屉 (`#drawer`) 内。
- **重构底栏为两行式设计**：
  - **第一行 (`#toolbar-row`)**：
    - 最左侧：`#btn-menu-drawer`（`☰` 菜单按钮，点击滑出侧边栏抽屉）。
    - 紧随其后：`#btn-insert-image`（`🖼️ 插入图片` 按钮，关联隐藏的 `<input type="file" accept="image/*" multiple>`）。
    - 弹性空白分隔区。
    - 最右侧：`#btn-clear`（`🗑️ 清空` 按钮）和 `#btn-send`（`发送` 按钮）。
  - **第二行 (`#input-row`)**：
    - **100% 全宽文本输入框**，无左右按钮挤压，适配手机输入法与语音输入，天然兼容第三方输入法自带的剪贴板与长文本功能。
- **图片卡片组件与交互**：
  - 图片插入后在流式编辑容器中独占一行：
    - **右侧**：固定大小缩略图（`80px × 80px`，`object-fit: cover`，带圆角与点击手势），**点击缩略图直接弹出 Lightbox 弹层放大预览**。
    - **左侧**：并排的操作按钮组：`[ 🔁 替换 ]`（重新唤起文件选择器替换当前图片）和 `[ ❌ 删除 ]`（直接移除该图片卡片）。不设上下移按钮。
- **选图焦点管理**：选图或拍照完成后返回网页，软键盘保持收起状态（不自动 focus），避免界面跳动和遮挡新插入的图片卡片。

### 3.2 手机端图片转码、草稿与历史记录管理 (`phonemic/resources/mobile.html`) [MODIFY]
- **无损 PNG 转换**：
  - 监听选图（支持一次性多选）与 `paste` 事件，获取 File/Blob。
  - 使用离屏 Canvas 渲染并调用 `canvas.toBlob(..., 'image/png')` 导出完全无损的标准 PNG。
  - 抽屉栏中提供“自动压缩大图”开关选项（默认关闭，保持原图无损高保真；开启后在 Canvas 限制最大边长为 2560px）。
- **内存优化与历史记录缓存**：
  - 收到 PC 端的 `batch_ack` 发送成功确认后，立即调用 `URL.revokeObjectURL()` 彻底销毁原始大图 Blob 内存。
  - 历史记录气泡中仅存储压缩后的小缩略图 DataURL 到 LocalStorage，杜绝长期使用内存膨胀。
- **实时占位符预览生成**：
  - 遍历当前草稿流，文字原样提取，图片块依次格式化为 `[图片1]`、`[图片2]`。
  - 通过现有 WebSocket 通道实时发送 `{"type": "preview", "text": "..."}`。

### 3.3 WebSocket 传输协议规范
- **`batch_start`**：
  ```json
  {
    "type": "batch_start",
    "batch_id": "b_1710001",
    "total_chunks": 3,
    "key_mapping_id": "enter",
    "key_sequence": "enter"
  }
  ```
- **`batch_chunk`**：
  ```json
  {
    "type": "batch_chunk",
    "batch_id": "b_1710001",
    "index": 0,
    "kind": "text",
    "content": "文字内容"
  }
  ```
  ```json
  {
    "type": "batch_chunk",
    "batch_id": "b_1710001",
    "index": 1,
    "kind": "image",
    "mime": "image/png",
    "data": "data:image/png;base64,...",
    "size": 154200
  }
  ```
- **`batch_commit`**：
  ```json
  {
    "type": "batch_commit",
    "batch_id": "b_1710001"
  }
  ```
- **PC 回复确认包**：
  - 成功：`{"type": "batch_ack", "batch_id": "b_1710001"}`
  - 丢失补发：`{"type": "batch_nack", "batch_id": "b_1710001", "missing": [1]}`

### 3.4 PC 端后端服务与批次事务接收器 (`phonemic/server/api.py`) [MODIFY]
- 新增 `BatchTransactionManager` 类：
  - 负责维护当前活跃批次会话、分块槽位字典及超时清理机制。
  - 在接收到 `batch_commit` 时，严格核对 `len(chunks) == total_chunks` 且各分块有效性。
  - 校验通过后发射统一 `send_batch` 事件给主进程 `EventBridge`：
    ```python
    payload = {
        "batch_id": batch_id,
        "chunks": sorted_chunks,
        "key_mapping_id": key_mapping_id,
        "key_sequence": key_sequence
    }
    self.bridge.emit("send_batch", payload)
    ```

### 3.5 PC 端前台窗口检测与时序粘贴执行器 (`phonemic/gui/keyboard.py`, `phonemic/PhoneMic.py`) [MODIFY]
- **前台窗口纯文本检测 (`phonemic/gui/keyboard.py`)**：
  - 新增 `is_foreground_window_text_only() -> bool`：
    - 在 Windows 下通过 `win32gui.GetForegroundWindow()` 获取窗口类名及进程名称；
    - 检测黑名单（如 `ConsoleWindowClass`、`cmd.exe`、`powershell.exe`、`WindowsTerminal.exe`、`notepad.exe` 等已知纯文本窗口）；
    - 若当前批次包含图片，且前台属于纯文本黑名单，返回 `True` 触发安全拦截。
- **系统图片剪贴板操作封装 (`phonemic/gui/keyboard.py`)**：
  - 新增 `flash_insert_image(image_bytes: bytes) -> None`：
    - 保存当前系统剪贴板文本/内容；
    - 将 PNG 字节流注入系统剪贴板（Windows 原生注入 CF_DIB 位图或使用 PySide6 `QGuiApplication.clipboard().setImage`）；
    - 模拟触发 `pyautogui.hotkey('ctrl', 'v')`；
    - 恢复先前剪贴板内容。
  - 提供跨平台抽象垫片（Shim）：在无头/Linux 测试环境中通过打桩（Mock）运行，不依赖真实 GUI 显示服务器。
- **主流程调度 (`phonemic/PhoneMic.py`)**：
  - 拦截处理：如果包含图片且 `is_foreground_window_text_only()` 为真：
    - 调用 HUD 弹出警告；
    - 调用 `send_warning_notification("当前电脑活动窗口为纯文本应用，不支持粘贴图片，已取消操作")`；
    - 终止执行，不进行文字与图片的破损粘贴。
  - 正常执行处理：
    - 按 `index` 严格升序遍历 `chunks`；
    - 遇到文本块执行 `flash_insert(content)` 并延时 50ms；
    - 遇到图片块执行 `flash_insert_image(image_data)` 并延时 150~200ms（保障多图连续粘贴不被覆盖）；
    - 全部块粘贴完毕后，若配置了追加按键且合法，执行 `send_keys(key_sequence)`；
    - 执行完毕后隐藏 HUD 悬浮窗。

### 3.6 悬浮窗 HUD 预览与告警适配 (`phonemic/gui/hud.py`) [MODIFY]
- HUD 窗口接收原有 `preview` 文本信号，自动显示 `[图片1]`、`[图片2]` 占位符。
- 新增 `show_warning(message: str, timeout: int = 3000)` 方法，支持以醒目警告样式（黄底黑字或红底白字）向用户展示拦截提示。

---

## 4. 异常处理与重试机制
1. **网络偶发丢包**：
   - PC 端核验缺失时发 `batch_nack`，手机端 JavaScript 自动根据 `missing` 列表从内存暂存区提取缺失块补发，最大重试次数 3 次。若 3 次均超时未收到 `batch_ack`，在手机界面弹出友好提示并保留草稿内容。
2. **纯文本窗口拦截与草稿保留**：
   - 当 PC 端因目标窗口不支持图片而拒绝粘贴时，手机端收到警告后保留草稿，不进行清空，等待用户切换至支持图文的窗口后可再次一键发送。
3. **安全粘贴间隔保护**：
   - 多图连续粘贴时，设置 150~200ms 安全保护间隔，确保接收方窗口（如微信、Word、QQ）有充分的时间完成图元落盘。

---

## 5. 跨平台打桩与单元测试设计 (TDD 规范)
遵循项目规约中的 **TDD 铁律** 与 **平台差异抽象可打桩设计**：
1. **测试用例先行 (RED 阶段)**：
   - 编写 `tests/test_batch_transaction.py`：测试 `BatchTransactionManager` 的完整批次组装、缺包识别、重发补发以及超时丢弃。
   - 编写 `tests/test_foreground_window_guard.py`：测试纯文本窗口检测黑名单与拦截逻辑。
   - 编写 `tests/test_image_clipboard.py`：在打桩环境中测试 `flash_insert_image` 的异常处理与恢复逻辑。
   - 编写 `tests/test_send_batch_pipeline.py`：测试图文混合序列的时序调度器与连续多图保护延时。
2. **Linux 无 GUI 环境全绿保证**：
   - 对 `pyautogui`、`win32gui`、系统剪贴板进行全接口 Mock 打桩，保证所有测试在 Linux 容器环境下直接 `pytest` 100% 通过。

---

## 6. 国际化支持 (i18n)
在 `phonemic/resources/locales/*.json` 中添加相关本地化键值：
- `mobile.insert_image`: "插入图片"
- `mobile.replace_image`: "替换"
- `mobile.delete_image`: "删除"
- `mobile.compression_setting`: "自动压缩大图"
- `mobile.send_failed_retry`: "图片发送失败，请重试"
- `mobile.window_not_supported`: "当前电脑活动窗口为纯文本应用，不支持粘贴图片"
- `hud.window_not_supported`: "⚠️ 当前活动窗口为纯文本应用 (记事本/终端)，不支持粘贴图片，已取消操作"
