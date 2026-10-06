# 项目环境初始化指南与智能体规约规范 (Project Init Guide & Agent Conventions)

> **[AI Agent 必读]** 
> 本文档是项目环境初始化的最高纲领。当本文档被拷贝至新项目根目录时，当前执行的智能体（Agent）必须优先阅读本文档，并依据本文档所载之步骤，自动完成项目基础环境的配置（包括注入 UOP 日志基建模块、配置项目宪章以及设定 `AGENTS.md` 的 TDD 行为红线）。

---

## 1. 统一全链路追踪协议 (Unified Observability Protocol - UOP)

**版本**: 1.0  
**适用对象**: AI 辅助编程助手 (LLM / Agent)  
**目标**: 建立跨技术栈（Chrome Extension, Node.js, Python, Web）的统一 Trace ID (req_id / trace_id) 实施标准，以实现高信噪比的日志记录和 AI 自动化调试。

### 1.1 核心公理 (Core Axioms)

在编写任何涉及异步、跨进程、跨网络或复杂状态流转的代码时，必须遵循以下公理：

1. **无 ID 不执行 (No ID, No Execution)**: 任何业务逻辑的入口（用户交互、API 请求、定时任务、生命周期钩子）必须在第一行生成一个唯一的 `req_id` (或 `trace_id`)。
2. **死不丢弃 (Never Drop)**: `req_id` 必须像“接力棒”一样，通过函数参数、消息载体、HTTP Header 或上下文存储（Context Store）传递给下游。
3. **全量携带 (Log Everything)**: **每一行**日志输出（尤其是 Error 和 Warn）必须包含 `req_id`。
4. **结构化优先 (JSON First)**: 日志必须优先采用 JSON 格式，以便于机器解析。

### 1.2 ID 格式规范 (ID Specification)

为了兼顾人类可读性和唯一性，`req_id` 采用以下格式：

`{scope}_{timestamp_short}_{random_suffix}`

* **scope**: 业务域前缀 (e.g., `chat`, `auth`, `cron`, `init`, `conn`)
* **timestamp**: 时间戳后4位 (可选，用于粗略排序)
* **random**: 6-8位随机字符

**示例**: `chat_a1b2c3d4`, `cron_9x8y7z`, `conn_b5f2_9a10`

### 1.3 技术栈实施细则 (Implementation by Stack)

#### 1.3.1 Chrome Extension (MV3)
Chrome 插件是典型的消息驱动架构，ID 必须在 `sendMessage` 的 Payload 中透传。
* **生成端 (Content Script / Popup)**:
  ```typescript
  // src/utils/id.ts
  export const newId = (prefix = 'req') => `${prefix}_${crypto.randomUUID().slice(0, 8)}`;
  
  // src/content.ts
  const reqId = newId('click');
  logger.info({ req_id: reqId, msg: "User clicked button" });
  chrome.runtime.sendMessage({ type: 'CMD_Analyze', req_id: reqId, data: ... });
  ```
* **接收端 (Background / Service Worker)**:
  * **严禁**在接收端重新生成 ID。
  * 必须在 `try-catch` 中捕获错误，并将 `req_id` 带回给发送端。
  ```typescript
  // src/background.ts
  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    const { req_id } = msg;
    logger.info({ req_id, msg: "Received command", type: msg.type });
  
    processData(req_id, msg.data)
      .then(res => sendResponse({ status: 'ok', req_id, data: res }))
      .catch(err => {
        logger.error({ req_id, msg: "Processing failed", error: err.message });
        sendResponse({ status: 'error', req_id, error: err.message });
      });
    return true; // Async keep-alive
  });
  ```

#### 1.3.2 Node.js / TypeScript (Backend)
在服务端，避免将 `req_id` 作为参数层层传递（Parameter Drilling），应使用 `AsyncLocalStorage` 实现上下文隔离。
* **中间件/入口**:
  ```typescript
  import { AsyncLocalStorage } from 'async_hooks';
  const traceContext = new AsyncLocalStorage<string>();
  
  // Express/Koa Middleware
  app.use((req, res, next) => {
    const reqId = req.headers['x-trace-id'] || `http_${crypto.randomUUID().slice(0,8)}`;
    res.setHeader('x-trace-id', reqId);
    
    // 在回调链中存储 ID
    traceContext.run(reqId, () => {
      logger.info({ req_id: reqId, msg: "Request incoming" });
      next();
    });
  });
  ```
* **业务逻辑 (无需传参)**:
  ```typescript
  function doBusinessLogic() {
    const reqId = traceContext.getStore(); // 自动获取当前请求的 ID
    logger.info({ req_id: reqId, msg: "Processing logic..." });
  }
  ```

#### 1.3.3 Python (FastAPI / Scripts)
使用 `contextvars` 进行线程/协程安全的 ID 存储。
* **配置**:
  ```python
  import contextvars
  import uuid
  from structlog import get_logger
  
  req_id_ctx = contextvars.ContextVar("req_id", default="N/A")
  
  # 配置 structlog 自动读取 contextvar
  def add_req_id(logger, method_name, event_dict):
      event_dict["req_id"] = req_id_ctx.get()
      return event_dict
  ```
* **使用**:
  ```python
  @app.middleware("http")
  async def add_process_time_header(request: Request, call_next):
      req_id = request.headers.get("X-Trace-ID", f"req_{str(uuid.uuid4())[:8]}")
      token = req_id_ctx.set(req_id) # 设置上下文
      
      response = await call_next(request)
      
      req_id_ctx.reset(token) # 清理
      return response
  ```

#### 1.3.4 Frontend (React / Vue)
前端主要负责生成 ID 并通过 HTTP Headers 传递给后端。
* **API 封装 (Axios/Fetch)**:
  ```typescript
  // api.ts
  axios.interceptors.request.use(config => {
    // 如果当前上下文（如 Redux/Context）中有业务 ID，则使用；否则生成新的
    const traceId = currentContext.traceId || generateTraceId();
    config.headers['X-Trace-ID'] = traceId;
    logger.info({ req_id: traceId, msg: "API Request", url: config.url });
    return config;
  });
  ```

### 1.4 日志输出标准 (Logging Standard)

LLM 在生成日志代码时，必须遵循以下 JSON Schema：

```json
{
  "timestamp": "ISO8601 String",
  "level": "INFO | WARN | ERROR | DEBUG",
  "req_id": "String (Required)",
  "module": "String (Optional, e.g., 'AuthService')",
  "event": "String (Short description, e.g., 'USER_LOGIN')",
  "data": "Object (Payload, keep it concise)",
  "error": "Object (Stack trace, only for errors)"
}
```

---

## 2. UOP 协议在 Python/项目中的具体基建落地

虽然通过 `contextvars` 能够隐式流转 ID，但为了保证接口的兼容性、多进程传递以及无摩擦的调试插桩，我们制定了以下基建模板与传参规范。

### 2.1 隐式自感知 + 显式预留设计哲学
* **按需打印**：非必要不输出低价值冗余日志。
* **接口预留**：所有业务边界函数和核心处理函数的参数列表末尾，必须预留接收 Trace ID 的参数（如 `trace_id: Optional[str] = None`）。
* **自动绑定**：函数入口处首行强制使用 `with UOPTrace.use_id(...)` 绑定当前层级上下文。这样即使平时不写日志，在调试时随时在内部添加一行 `logger.info("...")`，也能自动溯源至调用链的最顶端。

### 2.2 UOP 追踪模块基建模板 (Python 版)
在项目初始化阶段，智能体必须在公共工具目录（如 `utils/uop_trace.py`）生成并导出以下基建组件：

```python
"""
UOP (Unified Operation Protocol) Trace & Structured Logger Infrastructure.
[New Project Base Infrastructure - Auto Generated]
"""

import contextvars
import logging
import json
import time
from typing import Optional, Generator
from contextlib import contextmanager

# 栈式 Trace ID 上下文变量，以点号 "." 分隔层级，如 "conn_192.168.1.10.msg_42.cmd_press_enter"
_trace_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("uop_trace_id", default="")

class UOPTrace:
    @staticmethod
    def get_current_id() -> str:
        """获取当前协程/线程上下文中的追踪 ID"""
        return _trace_id_ctx.get()

    @staticmethod
    @contextmanager
    def use_id(scope: str, sub_id: str) -> Generator[str, None, None]:
        """
        开启或向当前追踪链中追加一个层级上下文。
        例如，当前 Trace ID 为 "conn_A"，执行 with use_id("cmd", "B") 后，
        上下文 Trace ID 将变为 "conn_A.cmd_B"。离开 with 作用域后自动回滚。
        """
        current = _trace_id_ctx.get()
        token = None
        new_id = ""
        try:
            # 格式化 ID，防止特殊字符或多余的点号破坏层级结构
            safe_sub_id = str(sub_id).replace(".", "_").replace(" ", "_").strip()
            if current:
                new_id = f"{current}.{scope}_{safe_sub_id}"
            else:
                new_id = f"{scope}_{safe_sub_id}"
            token = _trace_id_ctx.set(new_id)
            yield new_id
        finally:
            if token is not None:
                _trace_id_ctx.reset(token)

class UOPLogger:
    """
    UOP 结构化日志输出记录器。
    采用 JSON 格式输出，便于 AI 助手与自动化审计系统高效过滤及分析。
    """
    def __init__(self, name: str):
        self.logger = logging.getLogger(name)

    def _log_uop(self, level: int, msg: str, extra: Optional[dict] = None, exc_info = None):
        trace_id = UOPTrace.get_current_id()
        log_payload = {
            "timestamp": time.time(),
            "uop_trace_id": trace_id,
            "message": msg,
            "data": extra or {}
        }
        if exc_info:
            import traceback
            log_payload["error"] = "".join(
                traceback.format_exception(*exc_info) if isinstance(exc_info, tuple) else traceback.format_exc()
            )
        # 以结构化 JSON 字符串打印
        self.logger.log(level, json.dumps(log_payload, ensure_ascii=False))

    def info(self, msg: str, extra: Optional[dict] = None):
        self._log_uop(logging.INFO, msg, extra)

    def error(self, msg: str, extra: Optional[dict] = None, exc_info=None):
        self._log_uop(logging.ERROR, msg, extra, exc_info)

    def warning(self, msg: str, extra: Optional[dict] = None):
        self._log_uop(logging.WARNING, msg, extra)

    def debug(self, msg: str, extra: Optional[dict] = None):
        self._log_uop(logging.DEBUG, msg, extra)
```

### 2.3 函数签名与传参规范
```python
# 1. 核心业务/底层组件的函数定义：末尾必须声明 Optional 接收参数以支持 UOP
async def process_user_action(action_name: str, payload: dict, trace_id: Optional[str] = None):
    # 2. 函数入口首行：使用 uop_trace 绑定当前层级上下文
    with UOPTrace.use_id("action", action_name):
        # 3. 核心业务处理逻辑（此时不需要塞满 debug 日志）
        # ...
        
        # 4. 按需插桩：当需要调试某 Bug 时，随时加入以下一行，即可自动带上 "action_xxx" 的 Trace 链
        logger.info("ACTION_PROCESSED_SUCCESSFULLY", {"user": payload.get("user_id")})
```

---

## 3. Superpower 与 Spec-Kit 相结合的 TDD 双轨工作流

在实施阶段，必须将 **Spec-Kit 的任务调度（tasks.md）** 和 **Superpower 的 TDD 技能（RED-GREEN-REFACTOR 循环）** 进行咬合。

### 3.1 `tasks.md` 双轨拆分标准
使用 `/speckit-tasks` 生成任务列表时，智能体**必须**以“测试轨 (RED)”与“实现轨 (GREEN)”成对拆分任务，严禁单独发布没有任何测试约束的实现任务：

```markdown
- [ ] T001 [US1] 编写 [某模块/功能] 的单元测试用例，断言期望行为，并使其运行失败 (RED)
- [ ] T002 [US1] 编写 [某模块/功能] 的极简实现代码，使其能够成功跑通上述测试 (GREEN)
- [ ] T003 [US1] 重构 [某模块/功能] 的代码设计，并确保在全绿状态下通过回归验证 (REFACTOR)
```

### 3.2 TDD 循环的智能体执行动作与 Commit 规范
当触发 `/speckit-implement` 进行编码时，智能体必须强制加载 `test-driven-development` 技能，并遵循以下严格循环：

```mermaid
graph TD
    Tasks[读取 tasks.md 中的任务] --> RunRED[1. 编写 Failing 测试]
    RunRED --> TestFail{验证测试是否失败?}
    TestFail -- 否 --> RedWarning[警告: 没报错则无有效测试, 需重写测试]
    TestFail -- 是 --> CommitRED[2. 提交本地 Git Commit: [RED] xxx]
    CommitRED --> RunGREEN[3. 编写极简实现代码]
    RunGREEN --> TestPass{验证测试是否全绿?}
    TestPass -- 否 --> FixRefactor[修复生产代码使其通过]
    TestPass -- 是 --> CommitGREEN[4. 提交本地 Git Commit: [GREEN] xxx]
    CommitGREEN --> RunREFACTOR[5. 重构与回归验证]
    RunREFACTOR --> TestClean{重构后测试是否保持全绿?}
    TestClean -- 否 --> FixRefactor[修复重构引入的断裂]
    TestClean -- 是 --> CommitREFACTOR[6. 提交本地 Git Commit: [REFACTOR] xxx]
    CommitREFACTOR --> NextTask[进入下一个双轨任务]
```

#### Git 提交日志格式要求：
* **RED 阶段**：`git commit -m "test: [RED] [任务ID] 编写xxx的失败测试，断言行为xxx"`
* **GREEN 阶段**：`git commit -m "feat: [GREEN] [任务ID] 实现xxx核心逻辑以使测试全绿跑通"`
* **REFACTOR 阶段**：`git commit -m "refactor: [REFACTOR] [任务ID] 优化xxx结构，消除冗余，保持全绿"`

---

## 4. 推荐的配置段落模板

项目环境初始化时，智能体应自动将以下配置段落追加或修改至相应的配置文件中。

### 4.1 追加至 `AGENTS.md` (智能体执行红线规则)
在项目根目录的 `AGENTS.md` 文件末尾，必须追加以下最强执行红线：

```markdown
# 智能体 TDD 研发铁律与行为红线

> [!IMPORTANT]
> 智能体在未通过单元测试的 RED 验证前，**绝对禁止**直接编写任何生产代码。

1. **无失败测试，则无生产代码**：在编写/修改任何功能代码或修复 Bug 前，必须先有且仅有一个失败的测试用例。若 Git 提交历史中没有对应的 Failing 测试（[RED] 提交）记录，该段生产代码被视为违规，必须撤销重做。
2. **微循环提交**：必须严格遵循 `[RED] 编写失败测试 -> [GREEN] 写极简代码使其通过 -> [REFACTOR] 重构并保持全绿` 的微循环，在每一个节点提交对应的本地 Git Commit。
3. **UOP 协议穿透**：定义新函数或组件方法时，必须在参数末尾预留 Trace ID 参数（如 `trace_id`）。任何逻辑入口函数（如 API 请求、消息队列消费）首行必须调用 `UOPTrace.use_id` 绑定追踪上下文。
```

### 4.2 追加至 `.specify/memory/constitution.md` (项目宪法)
在项目宪章文件的相关章节中，必须追加或替换为以下段落：

```markdown
## 统一全链路追踪协议 (UOP 协议)

1. **无 ID 不执行 (No ID, No Execution)**：任何外部请求、WebSocket 连接、命令执行入口必须首先进入一个追踪层级并生成或绑定 `req_id`。
2. **死不丢弃 (Never Drop)**：`req_id` 必须通过函数参数、消息载体、HTTP Header 或上下文存储（Context Store）流转至下游。
3. **上下文自感知 (Contextvars / AsyncLocalStorage)**：禁止在代码中手动层层传递 trace_id，内部函数通过 UOP 追踪模块隐式自动获取。但核心函数的签名必须在末尾预留支持传入 `trace_id` 的参数以备不时之需。
4. **结构化审计 (Structured JSON)**：所有 UOP 日志均输出为合法 JSON 字符串，便于智能体及运维链路过滤。
```

---

## 5. 给 LLM 的系统指令 (System Prompt for LLM)

**（请在初始化项目环境时，将以下内容追加写入项目全局配置或 `.superpowers` 配置，作为主/子智能体上下文加载的强约束）**

```markdown
You are an expert Full-Stack Architect adhering to the "Unified Observability Protocol" and "TDD workflow".

When writing code (JS, TS, Python), you MUST:

1.  **Trace ID Implementation**:
    -   Identify the entry point of any logic (API handler, button click, background task).
    -   Generate or extract a `req_id` (Trace ID) at the very beginning.
    -   Pass this `req_id` to ALL subsequent function calls, either via arguments or Context/ThreadLocal mechanisms.

2.  **Logging Strategy**:
    -   NEVER use `console.log` or print with plain text strings for business logic.
    -   ALWAYS use a structured logger (e.g., `logger.info({ req_id, ... })`).
    -   Ensure EVERY log entry contains the `req_id`.
    -   When catching errors, log the `req_id`, the error message, and the stack trace.

3.  **Cross-Boundary Communication**:
    -   If sending an HTTP request, add `X-Trace-ID` header.
    -   If sending a Chrome Extension message, add `req_id` to the payload.
    -   If sending a WebSocket message, include `req_id` in the JSON packet.

4.  **Debugging Analysis**:
    -   When I provide logs, assume I will provide a specific `req_id`.
    -   Filter the logs by this ID to reconstruct the timeline.
    -   Ignore logs that do not match the target `req_id` to reduce noise.

Your goal is to create code that is "Debuggable by Design" and passes tests in a strict TDD manner.
```

---

## 6. 项目环境初始化自检与执行步骤

当智能体拷入本文档开始初始化项目时，必须按照以下步骤自动操作：

1. **检查与生成 UOP 日志基底**：
   * 检查项目是否已存在 `utils/uop_trace.py` 目录及文件，若无，则依据本文档 **第 2.2 节** 的 Python 模板自动生成该模块。
2. **自动注入 `AGENTS.md`**：
   * 读取项目根目录的 `AGENTS.md`。若未包含“智能体 TDD 研发铁律与行为红线”，则将 **第 4.1 节** 的配置块安全追加至文件尾部。
3. **自动注入 `constitution.md`**：
   * 检查 `.specify/memory/constitution.md` 是否存在（若 Spec-Kit 已初始化，则必然存在）。
   * 将 **第 4.2 节** 的配置段落追加或合并至该文件中。
4. **验证基建可用性**：
   * 编写一个临时自检测试用例 `tests/test_uop_base.py`，模拟带 `trace_id` 的多级调用，验证 `contextvars` 是否能够正常追踪以及日志格式是否符合结构化 JSON。
   * 运行测试，确保全绿通过后，将自检用例和新生成的 UOP 基建模块进行本地 Git 提交。
