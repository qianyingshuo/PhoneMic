# 阶段三规范：交互细节打磨、事务容错与性能优化 (Advanced UX, Resilience & Optimization)

> **所属整体特性**：图片上传与时序粘贴 (Image Upload and Paste)  
> **上级设计总览**：[2026-10-06-image-upload-and-paste-design.md](../2026-10-06-image-upload-and-paste-design.md)  
> **前置依赖**：[01-pc-engine-and-protocol.md](01-pc-engine-and-protocol.md)（阶段一 PC 基座）、[02-mobile-ui-and-e2e-mvp.md](02-mobile-ui-and-e2e-mvp.md)（阶段二 手机两行布局与端到端闭环）  
> **阶段定位**：高级图文混排交互、容错重试机制与设备性能稳定性保障

---

## 1. 目标与交付范围

在前两个阶段已打通基础端到端发送的基础上，本阶段全面补齐人机交互深度细节、弱网传输鲁棒性以及客户端资源生命周期管理，达到生产级交付水准：

1. **图文草稿卡片流与精细化操作**：
   - 支持多图与文本自由混排，已选图片以独立卡片呈现；
   - **卡片布局**：右侧固定 `80px × 80px` 高清缩略图（`object-fit: cover`）；左侧并排紧贴 `[ 🔁 替换 ]`（重新选图覆盖当前卡片）与 `[ ❌ 删除 ]`（直接移除该卡片）；
   - 选图返回时严格保持软键盘收起，避免键盘弹起造成页面突兀跳动或遮挡新插入的卡片。
2. **缩略图点击放大预览 (Lightbox)**：
   - 点击 80×80 缩略图，弹出全屏轻量遮罩大图预览，支持用户高清核对图片细节；
   - 点击遮罩任意区域即刻平滑关闭预览层。
3. **HUD 实时图文占位符联动**：
   - 手机端在编辑文字或增删图片时，向 WebSocket 实时推送 `preview` 信号；
   - 自动将图片卡片依次序列化为 `[图片1]`、`[图片2]`，PC 端悬浮窗实时显示图文结构。
4. **弱网丢包自动补发机制 (NACK Retry)**：
   - PC 端核验批次若发现分块缺失，返回 `{"type": "batch_nack", "batch_id": "...", "missing": [1, 2]}`；
   - 手机端 JavaScript 自动根据 `missing` 列表从内存暂存区提取缺失块静默补发，最多重试 3 次；
   - 3 次重发仍失败或超时则向用户提示并完整保留草稿。
5. **客户端内存释放与历史记录轻量化**：
   - 收到 `batch_ack` 发送成功确认后，立即执行 `URL.revokeObjectURL()`，彻底从 JS 引擎中销毁大图 Blob 内存；
   - 历史记录持久化至本地 LocalStorage 时，仅存储低清微缩图（DataURL），彻底杜绝手机长时间使用导致内存泄漏、页面发热与奔溃；
   - 抽屉栏中提供“自动压缩大图”可选开关（默认关闭保持原图无损高保真；开启后在 Canvas 限制最大边长为 2560px）。
6. **多语言国际化完备性 (i18n)**：
   - 在 `phonemic/resources/locales/` 中补齐所有新增文案（替换、删除、放大预览、纯文本窗口告警、压缩设置等）。

---

## 2. 详细设计与关键实现

### 2.1 图片卡片组件与排版样式
```html
<div class="draft-image-card">
  <!-- 左侧操作按钮组 -->
  <div class="card-actions">
    <button class="btn-action btn-replace" data-id="...">🔁 替换</button>
    <button class="btn-action btn-delete" data-id="...">❌ 删除</button>
  </div>
  <!-- 右侧固定 80x80 缩略图 -->
  <div class="card-thumb-wrapper" data-id="...">
    <img class="card-thumb" src="..." alt="预览缩略图" />
  </div>
</div>
```

### 2.2 Lightbox 放大预览弹层
```javascript
function openLightbox(fullImageUrl) {
    const overlay = document.getElementById('lightbox-overlay');
    const img = document.getElementById('lightbox-img');
    img.src = fullImageUrl;
    overlay.classList.add('active');
    overlay.onclick = () => {
        overlay.classList.remove('active');
        img.src = '';
    };
}
```

### 2.3 丢包自动补发逻辑 (NACK Retry 状态机)
```javascript
let activeBatch = null; // { batchId, chunks, retryCount: 0 }

function handleWebSocketMessage(msg) {
    if (msg.type === 'batch_nack' && activeBatch && activeBatch.batchId === msg.batch_id) {
        if (activeBatch.retryCount < 3) {
            activeBatch.retryCount++;
            console.warn(`收到 NACK，重试补发缺失分块 (第 ${activeBatch.retryCount} 次)`, msg.missing);
            msg.missing.forEach(missingIndex => {
                const chunk = activeBatch.chunks[missingIndex];
                if (chunk) {
                    ws.send(JSON.stringify({
                        type: 'batch_chunk',
                        batch_id: activeBatch.batchId,
                        index: missingIndex,
                        ...chunk
                    }));
                }
            });
            // 重新提交 commit
            ws.send(JSON.stringify({ type: 'batch_commit', batch_id: activeBatch.batchId }));
        } else {
            showToast("图片发送失败，网络不稳定，请检查后重试");
        }
    } else if (msg.type === 'batch_ack' && activeBatch && activeBatch.batchId === msg.batch_id) {
        cleanupBatchMemory(activeBatch);
        activeBatch = null;
        showToast("发送成功");
    }
}
```

### 2.4 内存销毁与历史记录轻量化
```javascript
function cleanupBatchMemory(batch) {
    // 释放所有已引用的 ObjectURL
    batch.blobUrls?.forEach(url => URL.revokeObjectURL(url));
    
    // 生成极小缩略图存入历史记录 (例如 60x60 低清缩略)
    const historyEntry = {
        text: batch.text,
        timestamp: Date.now(),
        thumbs: batch.miniThumbnails // 极小 dataURL
    };
    saveHistory(historyEntry);
}
```

---

## 3. 测试与验证策略

1. **多图混排与边界编辑测试**：
   - 插入 3 张以上图片，测试逐一替换某张图片、删除中间某张图片，检查索引与数据是否错乱；
   - 测试超大原图（>10MB）转换及开启“自动压缩大图”开关时的分辨率限制。
2. **Lightbox 预览手势与视觉回归**：
   - 真机测试点击缩略图瞬间全屏放大，图片无拉伸变形，点击任意非图片区域及图片均能平滑关闭。
3. **丢包容错与重试注入测试**：
   - 在开发调试模式下人为丢弃 1 个分块触发 PC 端 `batch_nack`，验证手机端自动静默重试并在第 2 次补发后顺利获得 `batch_ack`；
   - 验证超过 3 次重发失败后弹出提示且草稿不丢。
4. **内存与稳定性压测**：
   - 连续进行 20 次高清图片发送，使用 Chrome DevTools 监控 JS Heap 堆内存，确认 `URL.revokeObjectURL()` 生效，内存曲线平稳回落，无渐进式泄露。

---

## 4. 验收标准与验证方式

### 4.1 高级交互验收 (Gate 1)
- **草稿卡片流**：插入图片后右侧清晰呈现 80×80 缩略图，左侧 `[ 🔁 替换 ]` 和 `[ ❌ 删除 ]` 功能完备，点击响应灵敏；
- **放大核对 (Lightbox)**：点击缩略图能立即全屏居中放大，核对细节后轻触屏幕即可关闭；
- **防跳动**：每次拍照或选图返回，页面视图不发生异常跳动，软键盘保持收起。

### 4.2 丢包重试与 HUD 联动验收 (Gate 2)
- **HUD 实时预览**：在手机输入文本并选图时，PC 悬浮窗实时显示 `[图片1]`、`[图片2]`；
- **弱网重发**：模拟局域网抖动丢包，PC 端能成功收到重发补包并正确上屏，无需用户手动重新干预。

### 4.3 性能与稳定性验收 (Gate 3)
- 长时间使用与多批次图片发送后，手机端页面依然流畅不掉帧，历史记录存储体积极小，本地缓存不膨胀。
- 中英文双语环境切换，所有新按钮、弹窗与提示文案均有对应翻译，无硬编码中文残留。
