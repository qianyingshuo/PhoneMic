# 图片上传与时序粘贴功能拆分实施总览 (Image Upload and Paste Specs)

本文档归档了“图片上传与时序粘贴”大特性的分阶段实施规范。为保证高质量交付与遵循 TDD 测试驱动开发规范，整个需求已拆分为以下三个由浅入深、步步可验证的独立子阶段规范文档：

---

## 阶段列表与实施路径

| 阶段 | 规范文档 | 核心定位与目标 | 核心验收方式 |
| :--- | :--- | :--- | :--- |
| **阶段一** | [01-pc-engine-and-protocol.md](01-pc-engine-and-protocol.md) | **PC 端协议基座与剪贴板时序引擎**<br>- 实现分块事务管理器 (`BatchTransactionManager`)<br>- 前台纯文本窗口安全拦截 (`is_foreground_window_text_only`)<br>- 系统剪贴板图片注入与按序粘贴 (`flash_insert_image`)<br>- Linux/无 GUI 跨平台 Mock 打桩 | - `uv run pytest tests/` 全绿<br>- 运行独立验证脚本向 PC 推送图文：记事本被拦截弹 HUD 告警，富文本窗口正常贴图 |
| **阶段二** | [02-mobile-ui-and-e2e-mvp.md](02-mobile-ui-and-e2e-mvp.md) | **手机端界面布局升级与端到端通路打通**<br>- 手机底栏重构为两行式（100% 全宽文本框）<br>- 移除自动发送倒计时，按键设置移入抽屉<br>- 手机 Canvas 无损转 PNG<br>- 手机端分块发包与端到端图文上屏闭环<br>- 拦截告警提示与草稿完整保留 | - 手机端 Web 界面视口适配验收<br>- 真机/浏览器选图发送端到端联调<br>- 记事本拦截下草稿内容未被清空 |
| **阶段三** | [03-advanced-ux-and-resilience.md](03-advanced-ux-and-resilience.md) | **交互细节打磨、事务容错与性能优化**<br>- 图文草稿卡片流（80x80 缩略图、替换/删除）<br>- 缩略图 Lightbox 放大预览<br>- HUD 实时占位符预览 (`[图片1]`)<br>- 弱网丢包自动重发 (NACK 3次重试)<br>- 原图内存释放与历史记录轻量化持久化<br>- 中英文 i18n 多语言完备 | - 复杂混排操作与 Lightbox 手势交互验收<br>- 丢包模拟与自动重试上屏验证<br>- 长时间使用内存平稳无泄露 |

---

## 依赖关系与推进流程
```mermaid
flowchart TD
    Phase1["阶段一: PC 端协议基座与剪贴板时序引擎\n(01-pc-engine-and-protocol.md)"]
    Phase2["阶段二: 手机端布局升级与端到端 MVP\n(02-mobile-ui-and-e2e-mvp.md)"]
    Phase3["阶段三: 交互细节、容错与性能优化\n(03-advanced-ux-and-resilience.md)"]

    Phase1 -->|PC服务与协议就绪| Phase2
    Phase2 -->|端到端通路打通| Phase3
```
