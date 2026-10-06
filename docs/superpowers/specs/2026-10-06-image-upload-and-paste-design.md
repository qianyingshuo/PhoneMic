# 2026-10-06-image-upload-and-paste-design

## 1. 背景与目标
在用户使用 PhoneMic 进行手机端向电脑输入的过程中，除语音与文字输入外，经常需要在电脑当前光标处即时插入手机中的图片（例如相册照片、现实拍照或截图）。
以往用户需要借助第三方传输工具（如微信文件传输助手、网盘），经历“发送 -> 电脑端下载/另存 -> 复制 -> 粘贴”的繁琐流程。

本设计旨在为 PhoneMic 增加**图片上传与粘贴功能**，实现“图文混排、所见即所得排版、事务分包校验、电脑端按序自动上屏”的完整闭环：
1. **手机端极简美观排版**：
   - 底部两行式操作布局：第一行放置 `[ ☰ 侧边栏 ]`、`[ 🖼️ 插入图片 ]`、`[ 🗑️ 清空 ]` 与 `[ 发送 ]` 按钮；最底边放置 **100% 完整全宽**的文字输入框，保证语音与文字输入空间不受挤压。
   - 图文草稿自上而下自然流式排布，插入图片时独占一行：**固定尺寸缩略图靠右显示**，缩略图左侧并排提供 `[ 🔁 替换 ]` 和 `[ ❌ 删除 ]` 两个快捷按钮。
   - 原有追加按键映射下拉列表等配置完全收纳到左侧抽屉（Drawer）中，由底栏最左侧 `☰` 按钮呼出。
2. **手机端格式标准化（无损保真）**：
   - 手机浏览器利用原生硬件解码将任意相册/拍照/剪贴板格式（包括 HEIC、WebP、BMP 等）统一无损转换为**标准 PNG 格式**，100% 杜绝有损压缩对画质的劣化，同时在侧边栏抽屉中保留可控的自动压缩开关。
3. **轻量实时预览**：
   - 手机编辑时，PC 端 HUD 悬浮窗实时显示文本与 `[图片1]`、`[图片2]` 占位符，不占用网络传输大图。
4. **WebSocket 事务分包与自动重发机制**：
   - 手机端发包时采用分块事务协议（`batch_start` -> `batch_chunk` 列表 -> `batch_commit`）。
   - PC 端必须校验收齐所有分块且数据无误后才执行粘贴；若有丢失，PC 端发送 `batch_nack` 请求补发，手机端 JavaScript 自动静默重发（最多重发 3 次）。
5. **PC 端时序粘贴流水线**：
   - PC 端按顺序执行：文本调用 `flash_insert` 粘贴 -> 微延时 -> 图片写入操作系统剪贴板并模拟 `Ctrl+V` -> 微延时 -> 执行最终追加按键（如回车）。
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
    User->>Mobile: 点击[🖼️]选图、拍照 或 长按粘贴图片
    Mobile->>Mobile: 原生硬解转为无损 PNG，显示右侧固定缩略图与左侧[🔁][❌]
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
        Mobile->>Mobile: 清空草稿区，震动提示成功
        Server->>Engine: 交付完整有序队列
    else 偶发丢包 (局域网抖动)
        Server->>Mobile: 返回 batch_nack (附带 missing_indices)
        Mobile->>Server: 自动补发缺失分块 (最多 3 次)
    end

    Note over Engine: 3. 时序粘贴执行
    loop 按序执行
        opt 当前块为文本
            Engine->>Engine: flash_insert(text) 复制并模拟 Ctrl+V
            Engine->>Engine: 等待安全间隔 50ms
        end
        opt 当前块为图片
            Engine->>Engine: flash_insert_image(png_bytes) 写入剪贴板并模拟 Ctrl+V
            Engine->>Engine: 等待安全间隔 150ms (供宿主应用读图)
        end
    end
    opt 配置了追加按键
        Engine->>Engine: send_keys(key_sequence) 触发回车/Tab等
    end
    Engine->>HUD: hide() 隐藏悬浮窗
```

---

## 3. 详细设计与代码修改点

### 3.1 手机端界面布局升级 (`phonemic/resources/mobile.html`) [MODIFY]
- **移除底部快捷栏 (`#shortcut-bar`)**：将追加按键映射下拉列表 (`#key-mapping-select`) 彻底移至左侧抽屉 (`#drawer`) 内。
- **重构底栏为两行式设计**：
  - **第一行 (`#toolbar-row`)**：
    - 最左侧：`#btn-menu-drawer`（`☰` 菜单按钮，点击展开侧边栏抽屉）。
    - 紧随其后：`#btn-insert-image`（`🖼️ 插入图片` 按钮，关联隐藏的 `<input type="file" accept="image/*" multiple>`）。
    - 弹性空白分隔区。
    - 最右侧：`#btn-clear`（`🗑️ 清空` 按钮）和 `#btn-send`（`发送` 按钮）。
  - **第二行 (`#input-row`)**：
    - **100% 全宽的流式输入/编辑容器**，无左右按钮挤压，适配手机输入法与语音输入。
- **图片卡片组件与左右布局**：
  - 图片插入后在流式编辑容器中独占一行：
    - **右侧**：固定大小缩略图容器（`80px × 80px`，`object-fit: cover`，圆角微阴影）。
    - **左侧**：并排的操作按钮组：`[ 🔁 替换 ]`（重新唤起文件选择器替换当前图片）和 `[ ❌ 删除 ]`（直接移除该图片卡片）。

### 3.2 手机端图片转码与草稿管理 (`phonemic/resources/mobile.html`) [MODIFY]
- **无损 PNG 转换**：
  - 监听选图与 `paste` 事件，获取 File/Blob。
  - 使用离屏 `Image` 与 `Canvas` 渲染，调用 `canvas.toBlob(callback, 'image/png')` 导出完全无损的 PNG 数据。
  - 侧边栏抽屉中提供“自动压缩大图”开关选项（默认关闭，保持原图无损高保真；开启后在 Canvas 限制最大边长为 2560px）。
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
  - 负责维护当前活跃批次会话、分块槽位字典及超时清理机制（防止半成品批次长期驻留内存）。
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

### 3.5 PC 端图片剪贴板注入与时序粘贴执行器 (`phonemic/gui/keyboard.py`, `phonemic/PhoneMic.py`) [MODIFY]
- **系统图片剪贴板操作封装 (`phonemic/gui/keyboard.py`)**：
  - 新增 `flash_insert_image(image_bytes: bytes) -> None`：
    - 保存当前系统剪贴板文本/内容。
    - 将 PNG 字节流解码为系统位图，通过剪贴板接口注入（在 Windows 原生使用 PySide6 `QGuiApplication.clipboard().setImage(...)` 或 Windows 专有 API）。
    - 模拟触发 `pyautogui.hotkey('ctrl', 'v')`。
    - 恢复先前剪贴板内容。
  - 提供跨平台抽象垫片（Shim）：在无头/Linux 测试环境中通过打桩（Mock）运行，不依赖真实 GUI 显示服务器。
- **主流程调度 (`phonemic/PhoneMic.py`)**：
  - 在 `on_backend_event` 中增加对 `send_batch` 事件的响应处理：
    - 按 `index` 严格升序遍历 `chunks`。
    - 遇到文本块执行 `flash_insert(content)` 并延时 50ms。
    - 遇到图片块执行 `flash_insert_image(image_data)` 并延时 150ms。
    - 全部块粘贴完毕后，若配置了追加按键且合法，执行 `send_keys(key_sequence)`。
    - 执行完毕后隐藏 HUD 悬浮窗。

### 3.6 悬浮窗 HUD 预览适配 (`phonemic/gui/hud.py`) [MODIFY]
- HUD 窗口继续接收原有的 `preview` 文本信号，由于手机端已自动将图片映射为 `[图片1]`、`[图片2]` 等占位符，HUD 无需做侵入式修改即可自然呈现占位信息，保持极高响应速度。

---

## 4. 异常处理与重试机制
1. **网络偶发丢包**：
   - PC 端核验缺失时发 `batch_nack`，手机端 JavaScript 根据 `missing` 列表自动从内存暂存区提取缺失块补发，最大重试次数 3 次。若 3 次均超时未收到 `batch_ack`，在手机界面弹出友好提示并保留草稿内容，防止用户输入丢失。
2. **图片数据损坏防崩溃**：
   - PC 端解码 Base64/PNG 字节流时包裹 `try...except`，若图片解析失败，跳过该图片并在日志输出警告，同时可通过现有的 WebSocket 警告通道向手机端提示，避免主进程崩溃。
3. **安全粘贴间隔保护**：
   - 图文交替连续粘贴时，设置微小安全保护间隔（文本 50ms，图片 150ms），确保接收方窗口（如微信、Word）有充分的时间完成图元加载，防止后一块文字冲刷掉前一块图片。

---

## 5. 跨平台打桩与单元测试设计 (TDD 规范)
遵循项目规约中的 **TDD 铁律** 与 **平台差异抽象可打桩设计**：
1. **测试用例先行 (RED 阶段)**：
   - 编写 `tests/test_batch_transaction.py`：测试 `BatchTransactionManager` 的完整批次组装、缺包识别、重发补发以及超时丢弃。
   - 编写 `tests/test_image_clipboard.py`：在打桩环境中测试 `flash_insert_image` 的异常处理与恢复逻辑。
   - 编写 `tests/test_send_batch_pipeline.py`：测试图文混合序列的时序调度器，验证文本、图片和最终追加按键按预定先后次序被准确调用。
2. **Linux 无 GUI 环境全绿保证**：
   - 对 `pyautogui`、系统剪贴板以及原生 Windows API 进行全接口 Mock 打桩，保证所有测试在 Linux 容器环境下直接 `pytest` 100% 通过。

---

## 6. 国际化支持 (i18n)
在 `phonemic/resources/locales/*.json` 中添加相关本地化键值：
- `mobile.insert_image`: "插入图片"
- `mobile.replace_image`: "替换"
- `mobile.delete_image`: "删除"
- `mobile.compression_setting`: "自动压缩大图"
- `mobile.send_failed_retry`: "图片发送失败，请重试"
