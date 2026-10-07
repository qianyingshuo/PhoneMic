# 阶段二规范：手机端界面布局升级与端到端通路打通 (Mobile UI Baseline & End-to-End MVP)

> **所属整体特性**：图片上传与时序粘贴 (Image Upload and Paste)  
> **上级设计总览**：[2026-10-06-image-upload-and-paste-design.md](../2026-10-06-image-upload-and-paste-design.md)  
> **前置依赖**：[01-pc-engine-and-protocol.md](01-pc-engine-and-protocol.md)（阶段一 PC 端分块接收与时序粘贴基座）  
> **阶段定位**：人机工程学界面重构与最小可行产品 (MVP) 端到端闭环

---

## 1. 目标与交付范围

本阶段专注于手机端 Web 界面的人机工程学重构，彻底解决以往输入区域受挤压的问题，并将手机端发送能力接入阶段一已就绪的 PC 端分块协议，达成端到端可用的首个交付版本：

1. **手机端两行式底部操作布局重构 (`phonemic/resources/mobile.html`)**：
   - **移除历史冗余元素**：彻底废弃底部快捷栏 (`#shortcut-bar`) 与自动发送倒计时 (`#mode-toggle`)，模式固定为“核对后主动点击发送”；将追加按键下拉框移入左侧滑出式抽屉 (`#drawer`)。
   - **第一行（工具栏）**：最左侧为 `[ ☰ ]` 抽屉菜单按钮，紧随其后为 `[ 🖼️ 插入图片 ]` 按钮；右侧提供 `[ 🗑️ 清空 ]` 与 `[ 发送 ]` 按钮。
   - **第二行（最底边）**：**100% 完整全宽的文本输入框**，无任何侧边按钮挤占，天然兼容手机第三方输入法（剪贴板、语音长文本输入）。
2. **基础选图与 Canvas 标准无损转码**：
   - 点击 `[ 🖼️ 插入图片 ]` 唤起手机系统相册或拍照；
   - 选取后利用浏览器离屏 Canvas 硬件解码，转为标准的无损 PNG Blob，保障画质不劣化；
   - 选图返回页面时主动保持软键盘收起，避免键盘闪烁与页面剧烈抖动。
3. **客户端 WebSocket 事务分块发送实现**：
   - 点击 `[ 发送 ]` 时，按顺序打包当前文本与选中的图片，生成 `batch_start` -> `batch_chunk` 序列 -> `batch_commit` 发送至 PC；
   - 处理 PC 回复：
     - **收到 `batch_ack`**：重置输入框与当前选图，提示发送成功；
     - **收到 `warning`（纯文本窗口拦截）**：弹出 Toast 警告提示（如“当前电脑活动窗口为纯文本应用，不支持粘贴图片”），**完整保留当前草稿内容**，防止用户心智受挫与内容丢失。
4. **端到端联调打通**：
   - 手机端与 PC 端真正建立连接，实现手机拍/选图并在电脑光标处直接上屏。

---

## 2. 界面与交互设计规范

### 2.1 布局结构示意 (`mobile.html`)
```text
+-------------------------------------------------------------+
|  PhoneMic 状态顶栏 (连接状态 / IP / 主机名)                  |
+-------------------------------------------------------------+
|                                                             |
|  内容滚动展示区 / 草稿流预览                                |
|  - 已选图片简易缩略图预览 (MVP阶段基础展示)                  |
|                                                             |
+-------------------------------------------------------------+
| 工具栏行 (#toolbar-row):                                    |
| [ ☰ 菜单 ]  [ 🖼️ 选图 ]              [ 🗑️ 清空 ]  [ 发送 ]  |
+-------------------------------------------------------------+
| 输入框行 (#input-row):                                      |
| [ 100% 全宽多行自适应文本输入框                           ] |
+-------------------------------------------------------------+
```

### 2.2 抽屉组件调整 (`#drawer`)
- 原在底部快捷栏的“追加按键”（如 Enter、Tab、None 等）下拉选择器迁移至抽屉中，并持久化到本地 localStorage；
- 发送批次时，由抽屉中选中的当前追加按键附带在 `batch_start` 的 `key_sequence` 中。

### 2.3 核心 JavaScript 逻辑流
```javascript
// 1. 选图与无损 PNG 转换
function handleFileSelect(files) {
    // 选图后收起软键盘
    document.activeElement?.blur();
    
    for (const file of files) {
        const img = new Image();
        img.onload = () => {
            const canvas = document.createElement('canvas');
            canvas.width = img.naturalWidth;
            canvas.height = img.naturalHeight;
            const ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0);
            canvas.toBlob((blob) => {
                // 保存 PNG Blob 到待发送列表
                addSelectedImage(blob);
            }, 'image/png');
        };
        img.src = URL.createObjectURL(file);
    }
}

// 2. 发送事务批次
async function sendDraftBatch() {
    const text = inputElem.value.trim();
    const images = getSelectedImages();
    if (!text && images.length === 0) return;

    const batchId = 'b_' + Date.now();
    const chunks = [];
    if (text) {
        chunks.push({ kind: 'text', content: text });
    }
    for (const imgBlob of images) {
        const base64 = await blobToBase64(imgBlob);
        chunks.push({ kind: 'image', mime: 'image/png', data: base64, size: imgBlob.size });
    }

    // 发送 batch_start
    ws.send(JSON.stringify({
        type: 'batch_start',
        batch_id: batchId,
        total_chunks: chunks.length,
        key_sequence: getCurrentKeySequence()
    }));

    // 逐块发送 batch_chunk
    chunks.forEach((chunk, index) => {
        ws.send(JSON.stringify({
            type: 'batch_chunk',
            batch_id: batchId,
            index: index,
            ...chunk
        }));
    });

    // 提交 batch_commit
    ws.send(JSON.stringify({ type: 'batch_commit', batch_id: batchId }));
}
```

---

## 3. 测试与验证策略

1. **移动端 Web 响应式与兼容性测试**：
   - 验证在常见移动端视口（如 iPhone 375px/390px/430px、Android 360px/412px）下，两行式布局无截断、无横向滚动条；
   - 验证呼出第三方软键盘（微信键盘/百度输入法）时，底栏不出现位移混乱，全宽输入框保持可用。
2. **端到端回归测试 (集成验证)**：
   - 纯文本发送链路：验证原有单文本发送不受影响；
   - 单图/图文发送链路：验证分块正常接收并在 PC 端 Word 或微信中完成粘贴；
   - 纯文本拦截与草稿保护：验证在记事本环境下，手机端收到 warning 提示且草稿未丢失。

---

## 4. 验收标准与验证方式

### 4.1 界面排版验收 (Gate 1)
- 手机浏览器访问 `http://<PC-IP>:<Port>`：
  - 页面底部呈现清晰的两行布局，输入框独占底行 100% 宽度；
  - 侧边栏抽屉能够顺畅滑出，追加按键设置项在抽屉内操作生效；
  - 页面无原有“倒计时”及自动发送切换按钮。

### 4.2 端到端功能验收 (Gate 2)
1. **成功用例（富文本应用）**：
   - PC 激活微信输入框或 Word；
   - 手机端输入一段文字并点击 `[ 🖼️ 插入图片 ]` 选取一张照片，点击 `[ 发送 ]`；
   - **验收结果**：PC 端依次稳定粘贴出文字和清晰图片，并执行配置的追加按键（如回车换行）；手机端清空草稿并提示“发送成功”。
2. **拦截用例（纯文本应用与草稿保护）**：
   - PC 激活记事本 (`notepad.exe`)；
   - 手机端输入一段重要文字并附加图片，点击 `[ 发送 ]`；
   - **验收结果**：PC 端 HUD 警告且不粘贴；手机端弹出告警提示“当前电脑活动窗口为纯文本应用，不支持粘贴图片”，**手机输入框内的文字与已选图片 100% 完整保留**，不会被清空。
