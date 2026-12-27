# 第一阶段 Capability 与 PluginContext

状态：草案。

本文定义新版插件第一阶段可申请的 capability，以及 `PluginContext`（下文简称 `ctx`）公开的接口边界。

## 市场使用情况

统计使用 2026-05-30 抓取的插件市场数据。

本次复核跳过了插件仓库中的测试目录，解析到 1180 个插件、8503 个 Python 文件。统计按插件去重，数字用于判断覆盖面，不作为 API 兼容承诺。

| 旧接口或行为 | 使用插件数 |
| --- | ---: |
| 插件数据目录 | 330 |
| 主动发送消息 | 256 |
| 平台原生 action | 168 |
| 读取 AstrBot 全局配置 | 159 |
| 直接调用 Provider `text_chat` | 158 |
| 获取当前 Provider | 140 |
| 按 ID 获取 Provider | 100 |
| `llm_generate` | 73 |
| HTML 渲染 | 66 |
| 插件 KV | 50 |
| 注册 LLM Tool | 165 |
| session waiter | 50 |
| conversation manager | 71 |
| persona manager | 32 |
| 注册 Web API | 20 |
| cron manager | 8 |
| 获取插件列表或元数据 | 28 |

事件和 Pipeline 扩展同样是主要用法：

| 注册方式 | 使用插件数 |
| --- | ---: |
| `command` | 763 |
| `event_message_type` | 339 |
| `permission_type` | 185 |
| `llm_tool` | 165 |
| `on_llm_request` | 133 |
| `on_decorating_result` | 95 |
| `on_llm_response` | 89 |
| `regex` | 74 |
| `session_waiter` | 50 |
| `after_message_sent` | 43 |

## Capability 规则

Host 按 capability 授权。多个 Python 方法可以共用一项权限。

- `metadata.yaml` 声明插件必需和可选的 capability。
- `storage.kv`、`assets.transfer`、`session.locale` 和 `models.inspect` 默认授予。其他权限需在清单中声明并获得 Host 授权。
- 当前 Core 自动授予本地插件声明的已知基础权限。外部 Runner 还需在 [Host 连接配置](./transport-websocket.md#host-wiring-core) 中列出所需的非默认权限。
- Host 在注册 handler 和调用服务时检查授权。修改授权配置后，请重新加载调用方插件。仅修改配置文件不会更新运行中的授权，也不会取消已有流和任务。
- SDK 中的本地检查只用于提前报错，不能代替 Host 鉴权。
- [`plugin.reload`](#host-扩展) 单独校验目标许可列表。当前 Core 不按清单中的 `scope` 限制消息来源、发送目标或 Web 路径。具体示例见[权限声明](./metadata-v2.md#capabilities)。

Host 将插件身份绑定到逻辑连接。权限检查仅覆盖 Host 提供的接口。
[同组插件](./plugin-runtime-model.md#本地-runner-分组)共享进程，文件和网络访问由部署环境控制。

## 默认可用接口

以下接口默认可用，无需在 `metadata.yaml` 中显式声明。

| 接口 | 语义 |
| --- | --- |
| `ctx.plugin` | 当前插件的 ID、名称、版本和运行模式 |
| `ctx.astrbot_version` | Host 报告的 AstrBot 版本，未提供时为 `None` |
| `ctx.config` | 当前插件自己的类型化配置 |
| `ctx.logger` | 带插件身份的日志 |
| `ctx.capabilities` | 当前插件初始化时获得的只读授权快照 |
| `ctx.models.current_provider`、`ctx.models.list_providers` | 查询当前或可用的模型提供商及其公开元数据 |
| `await ctx.get_locale(umo=None)` | 查询会话的回复语言，后台省略 UMO 时使用默认配置 |
| `ctx.data_dir`、`ctx.storage.data_dir` | 同一个 `Path`。本地插件由 Core 按安装目录分配，外部 Runner 自行管理 |
| `ctx.storage.get/set/delete/has/clear` | 读写、检查和清空当前插件的 KV 数据 |
| `ctx.storage.keys/iter_items/count` | 列出当前插件的键名、按键名升序遍历键值对和查询条目数量 |
| `ctx.assets.upload/retain/download/temporary/release` | 传输附件、在 Host 留存副本、指定保存时间或主动释放 |
| `lifecycle.*` | 当前插件的加载、配置更新和卸载 |
| `on.command` | 处理用户明确调用的插件命令 |
| `event.plain_result`、`event.image_result`、`event.chain_result` | 为当前消息事件构造回复 Result |
| `yield` | 把控制权交给后续 Pipeline |

KV 数据和主动上传的附件按插件隔离。Host 限制单个附件大小和每个插件的附件总量，KV 存储暂未设置插件级容量配额。入站附件由 Host 按事件共享。

插件数据目录是 Runner 本地路径。SDK 在序列化消息时把本地图片、文件、音频和视频转换为 `AssetRef`。

通过 `return` 或 `yield` 提交 `MessageResult` 或 `MessageLike` 由 Core 流水线处理，无需 `message.send`。

## 第一阶段 Capability

### 消息

| Capability | 允许的行为 |
| --- | --- |
| `message.send` | 通过 `await event.reply(...)` 即时回复当前事件，或通过 `ctx.messages.send` 向指定 UMO 主动发送消息 |
| `message.receive` | 注册 `on.message` handler，接收未明确调用插件的普通平台消息 |
| `message.wait` | 认领一个会话的后续消息并拦截管线；多轮问答/向导的线性等待 |
| `message.observe` | 只读观察消息发送 Pipeline，例如发送完成事件 |
| `message.modify` | 在发送前修改消息结果 |

`message.receive` 覆盖通用消息 handler、正则匹配和消息类型匹配。Host 必须先执行可序列化的 handler filter，再把匹配的事件发送给 Runner。Filter 会收窄插件实际收到的事件，但不能代替 capability 授权。

用户明确调用的 command 不需要 `message.receive`。需要持续处理某个 UMO 的插件应保存自己的会话状态，并使用受 `message.receive` 约束的 `on.message` handler。

### 模型与 Agent

| Capability | 允许的行为 |
| --- | --- |
| `agent.run` | 调用会话 Agent 或创建独立 Agent，读取并控制自己提交的 turn |
| `models.inspect` | 默认授予。查询当前或可用的模型提供商及其公开元数据 |
| `models.chat` | 调用聊天模型，获取完整回复或流式输出 |
| `models.decision` | 调用判断模型批量提问、选择选项或做是非判断 |
| `models.embed` | 调用 Embedding Provider |
| `models.rerank` | 调用重排模型并返回原文档索引和相关度 |
| `models.transcribe` | 调用 STT Provider |
| `models.synthesize` | 调用 TTS Provider |
| `llm.tool.register` | 向 AstrBot Agent 注册当前插件提供的 Tool |
| `skill.provide` | 允许 Host 读取插件随附的 [Skill 目录](./protocol-v1.md#插件资源)，供 Agent 使用 |
| `llm.observe` | 只读观察模型请求、流式输出、完整响应、Agent 和 Tool 调用 |
| `llm.modify` | 修改模型请求、模型响应或工具返回结果 |

`ctx.models.chat()` 的普通调用和流式调用均需 `models.chat` 权限，用 `provider_id` 指定聊天 Provider。

`ctx.agent.create()` 和 `ctx.agent.run_turn()` 都使用 `agent.run`。
独立 Agent 可直接使用插件传入的私有工具，无需 `llm.tool.register`。
按名称选用工具时，Host 只允许当前插件已注册且启用的工具。工具回调仍受插件自身的授权约束。

注册 LLM 或消息 hook 需要相应的 `.observe`，修改数据还需要 `.modify`。
例如，只声明 `llm.modify` 就注册 `@hooks.llm_request()` 会导致加载失败。
要修改 LLM 请求，请在 `metadata.yaml` 中同时声明两项权限。

```yaml
capabilities:
  required:
    - id: llm.observe
    - id: llm.modify
```

可写 hook 使用 Runner 本地 DTO，SDK 把记录到的写操作转换为类型化修改请求，由 Host 校验授权后应用。`hooks.llm_chunk()` 的 `ChatChunk` 和 `hooks.before_tool_call()` 的 `ToolCall` 始终只读，即使插件拥有 `llm.modify` 也无法改写流式输出或待执行的工具参数。

### AstrBot 数据

| Capability | 允许的行为 |
| --- | --- |
| `session.locale` | 默认授予。查询当前会话或默认配置的 bot 回复语言 |
| `conversation.read` | 读取指定 UMO 的对话和消息上下文 |
| `conversation.write` | 创建、切换、更新和删除对话，追加消息和插件事件，从已保存的位置创建分支 |
| `persona.read` | 读取 Persona 列表、指定 Persona 和 UMO 当前生效的 Persona |

`conversation.write` 不隐含 `conversation.read`。需要读后写的插件必须同时声明两项。

第一阶段不提供 Persona 写入。

### Host 扩展

| Capability | 允许的行为 |
| --- | --- |
| `render.image` | 使用 Host 的 HTML 或文本转图片服务 |
| `web.route` | 在当前插件的路由命名空间下注册 HTTP handler |
| `plugin.inspect` | 读取已安装插件的公开元数据 |
| `plugin.reload` | 仅重载 Host 明确授权的目标插件，默认拒绝 |
| `service.provide` | 启动期间发布本插件的异步服务 |
| `service.call` | 查询、获取、订阅并调用已发布服务 |

`web.route` 只能注册到 Host 分配的插件前缀，不能覆盖 AstrBot 或其他插件的路由。

`plugin.inspect` 只返回 `PluginInfo`，不返回插件实例、模块、配置或运行时对象。

`plugin.reload` 建议放在 `metadata.yaml` 的 `capabilities.optional` 中（`- id: plugin.reload`）。
外部 Runner 还需在 Host 的连接配置中授予该权限。两种 Runner 都需要管理员在
`data/config/sdk_bridge_grants.json` 指定调用者的完整 ID、安装目录名（外部连接用安装名）和目标 ID：

```json
{
  "acme/maintenance": {
    "installation": "astrbot_plugin_maintenance",
    "plugin.reload": ["acme/search"]
  }
}
```

重新加载调用方后生效。`ok, error = await ctx.plugins.reload("acme/search")` 只会定位一个已启动的非内置插件。
不支持通配符、自重载、首次安装或全量重载。越权调用抛出 `CapabilityDenied`；版本或依赖不满足时返回 `(False, error)`。
这是 Bridge 的接口授权；本机子进程仍受操作系统文件权限约束。

## PluginContext

Runner 为每个插件创建 [`PluginContext`](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/src/astrbot_plugin/context.py) 并注入服务。在 `Star[ConfigT]` 子类中，`self.context` 的类型是 `PluginContext[ConfigT]`。`self.config` 和 `self.logger` 分别指向 `self.context.config` 和 `self.context.logger`。下文的 `ctx` 指 `self.context`。

这些服务的公开接口是 Python 的 `Protocol`。在编辑器里可以从 `ctx.models.chat` 等方法跳转到[服务协议定义](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/src/astrbot_plugin/services/contracts.py)，查看参数、返回类型和重载。需要给辅助函数标注类型时，从 `astrbot_plugin.services.contracts` 导入对应的协议。

| 属性 | 服务协议 | 常用操作 |
| --- | --- | --- |
| `ctx.storage` | `PluginStorage` | 读写插件 KV，按键遍历数据 |
| `ctx.assets` | `AssetService` | 上传、留存、下载、临时使用和释放附件 |
| `ctx.messages` | `MessageService` | 向指定会话发送消息 |
| `ctx.sessions` | `SessionService` | 等待同一会话的后续消息 |
| `ctx.models` | `ModelService` | 查询模型、聊天、向量化、重排和语音处理 |
| `ctx.models.decision` | `DecisionService` | 批量提问、单题选择和是非判断 |
| `ctx.tools` | `ToolService` | 动态注册和注销工具 |
| `ctx.agent` | `AgentService` | 创建独立 Agent 或向会话 Agent 提交一轮输入 |
| `ctx.conversations` | `ConversationService` | 读取和管理对话与历史 |
| `ctx.personas` | `PersonaService` | 读取人格和查询会话当前使用的人格 |
| `ctx.t2i` | `RenderService` | 把 HTML 或文本渲染为图片 |
| `ctx.web` | `WebService` | 注册 HTTP 路由 |
| `ctx.plugins` | `PluginRegistryService` | 查询插件信息，重载获授权的插件 |
| `ctx.service` | `PluginServiceRegistry` | 发布和调用插件之间的异步服务 |

这些属性始终存在。使用可选功能前，可以用 `ctx.capabilities.has("models.chat")` 检查权限。
`ctx.capabilities.get("models.chat")` 返回含 `id` 和 `scope` 的授权记录，缺少授权时默认返回 `None`。
调用未授权的服务会抛出 `CapabilityDenied`。

### 在本地测试服务调用

如果函数只负责发送消息，就把 `ctx.messages` 传给它。测试时可以传入实现了相同接口的对象，无需继承 SDK 的类，也无需启动 Host。类型检查器会核对方法名、参数和返回类型。

```python
from astrbot_plugin import UMO
from astrbot_plugin.messages import MessageLike
from astrbot_plugin.services import SendReceipt
from astrbot_plugin.services.contracts import MessageService


async def notify(messages: MessageService, target: UMO) -> str:
    receipt = await messages.send(target, "处理完成")
    return receipt.message_id


class FakeMessages:
    def __init__(self) -> None:
        self.sent: list[tuple[UMO, MessageLike]] = []

    async def send(self, umo: UMO, content: MessageLike) -> SendReceipt:
        self.sent.append((umo, content))
        return SendReceipt(message_id="local-1")
```

在插件里调用 `await notify(ctx.messages, event.umo)`。在异步测试中使用同一个函数。

```python
from astrbot_plugin.events import MessageType


async def test_notify() -> None:
    target = UMO("demo", MessageType.PRIVATE, "42")
    messages = FakeMessages()
    assert await notify(messages, target) == "local-1"
    assert messages.sent == [(target, "处理完成")]
```

### Storage 与资产

`ctx.storage` 的 `get`、`set`、`delete`、`has`、`clear`、`keys` 和 `count` 都需要 `await`。`iter_items()` 返回异步迭代器，按键名升序分批读取。只处理部分数据时可以提前结束循环。

```python
from astrbot_plugin.services.contracts import PluginStorage


async def first_key(storage: PluginStorage) -> str | None:
    async for key, _ in storage.iter_items():
        return key
    return None
```

`await ctx.assets.upload(source)` 接受本地 `Path` 或 `bytes`，返回 `AssetRef`。`await ctx.assets.download(ref)` 返回 Runner 上的文件路径，使用完毕后由调用方删除本地副本。

`AssetRef` 可以通过 stdio 或 WebSocket 传输。SDK 在序列化 Result 或主动消息时自动上传本地文件和 bytes，协议中只传 `AssetRef`，不传 Runner 本地路径。

`await ctx.assets.retain(ref)` 在 Host 上为当前插件保存一份副本，返回新的 `AssetRef`。来源可以是当前事件的附件或本插件已有的资产。原引用的有效期不变。

`upload()` 和 `retain()` 默认持久保存，需提前释放时调用 `await ctx.assets.release(ref)`。指定 `lifetime="event"` 仅用于当前事件，`"temporary"` 保存一小时，正值 `datetime.timedelta` 可指定其他时长。

只在发送时使用的附件可以用 `async with assets.temporary(...)` 管理。示例在作用域内等待发送完成，退出时 SDK 会主动释放引用。异常退出时，临时引用最多保留一小时。详见[资产生命周期](./plugin-api-v1.md#资产生命周期)。

```python
from astrbot_plugin import UMO
from astrbot_plugin.message_components import File
from astrbot_plugin.services.contracts import AssetService, MessageService


async def send_report(
    assets: AssetService, messages: MessageService, target: UMO, report: bytes
) -> None:
    async with assets.temporary(report, filename="report.txt") as asset:
        await messages.send(target, File(asset, filename="report.txt"))
```

### 消息

`receipt = await ctx.messages.send(umo, content)` 向指定会话主动发送消息，需要 `message.send` 权限。
目标 [`UMO`](./plugin-api-v1.md#umo) 包含平台实例 ID、消息类型和会话 ID。Host 找不到目标平台时会抛出 `NotFound`。
发送成功后返回 `SendReceipt`。当前 Core 返回的 `receipt.message_id` 为空字符串，请勿依赖它定位已发送的消息。

回复[当前消息事件](./plugin-api-v1.md#回复消息)时，可以用 `return event.plain_result("收到")` 将结果交给流水线。需要立即发送时使用 `await event.reply("收到")`，这要求有 `message.send` 权限和有效的当前事件引用。只有提交给流水线的结果可以用 `Propagation.STOP` 停止传播。

`event.platform.id` 标识平台适配器实例，`event.platform.type` 表示适配器类型。平台客户端和原生操作留在 Host 端。注册 `on.message` 时请使用[可序列化的消息过滤条件](./plugin-api-v1.md#message-handler)，Host 无法执行插件进程中的 Python 过滤函数。

多轮问答使用 `ctx.sessions.wait()`，需要 `message.wait` 权限。下面的 `ask()` 会先主动发送问题，再等待回答，因此还需要 `message.send` 权限。若只需等待下一条消息，可用 `await session.next()`。

```python
from astrbot_plugin import MessageEvent, SenderSessionFilter
from astrbot_plugin.services.contracts import SessionService


async def ask_name(sessions: SessionService, event: MessageEvent) -> str:
    async with sessions.wait(event, filter=SenderSessionFilter()) as session:
        reply = await session.ask("怎么称呼你？", timeout=30)
        return reply.get_message_str()
```

Host 可以直接匹配两种内置过滤器。`DefaultSessionFilter` 按 UMO 匹配，`SenderSessionFilter` 还要求发送者与发起等待时相同。自定义 `SessionFilter` 和内置过滤器的子类仍由 Runner 计算会话键。

Host 向等待方成功投递消息后才停止传播。若等待已结束，迟到的消息继续走正常流水线。`next()` 逐轮重置 Host 侧计时，超时抛出 `TimeoutError`。退出 `async with` 即释放会话认领。

### 模型调用

`await ctx.models.chat(input)` 返回完整的 `ChatResponse`。传入 `streaming=True` 时，先 `await` 获取异步生成器，再用 `async for` 读取 `ChatChunk`。如果可能提前退出循环，用 `aclosing` 及时关闭生成器。

`input` 接受字符串、单个 `Message`，或混合两者的元组。`messages` 是历史消息元组，类型来自 `astrbot_plugin.conversations.Message`。SDK 将 `input` 追加在历史之后，非空字符串会转换成用户消息。两种模式均可传 `system_prompt` 和 `provider_id`，省略 Provider ID 时，Host 根据可选的 `umo` 选择当前聊天 Provider。

`tools` 只接受本插件已注册且启用的工具名。以下示例假定插件已注册 [`get_weather`](./plugin-api-v1.md#tool-handler)。

```python
from contextlib import aclosing

from astrbot_plugin.services.contracts import ModelService


async def answer(models: ModelService, question: str) -> str:
    response = await models.chat(question)
    return response.content


async def stream_weather(models: ModelService, question: str) -> None:
    stream = await models.chat(question, streaming=True, tools=("get_weather",))
    async with aclosing(stream):
        async for chunk in stream:
            if chunk.delta:
                print(chunk.delta, end="", flush=True)
            for call in chunk.tool_calls:
                print(call.name, call.arguments)
```

`chat()` 将模型请求的工具调用交给插件处理，不会自动执行。普通调用从 `ChatResponse.tool_calls` 读取。流式调用若有工具请求，最后会单独收到一个只含工具调用的分片，`ChatChunk.tool_calls` 提供完整参数，无需拼接 JSON。两者均为 `tuple[ChatToolCall, ...]`，每项含调用 ID、工具名、参数及可选的 Provider 附加数据。插件可以自行执行工具，再通过后续请求的 `messages` 传入助手的工具调用和对应结果。

Host 立即转发首段，后续按 [`batching` 档位](./plugin-api-v1.md#观察模型流式输出)合并相邻的正文或推理增量，默认 `"moderate"`。请分别累加 `delta` 和 `reasoning_delta`，不要依赖分片边界。

`await ctx.models.current_provider(ProviderKind.CHAT)` 返回当前聊天模型的 `ProviderInfo`，未选中实例时返回 `None`。`await ctx.models.list_providers(ProviderKind.CHAT)` 返回 `list[ProviderInfo]`。两项操作都使用默认授予的 `models.inspect`。从 `astrbot_plugin.llm` 导入 `ProviderKind`。
Host 从本地配置、模型元数据缓存和 Embedding Provider 的 `get_dim()` 读取以下信息。
查询不会调用模型，也不会传递密钥、请求头或完整配置。仅有 `models.inspect` 的插件无权发起推理、观察模型请求或读取聊天历史。

| 字段 | 含义 |
| --- | --- |
| `id`、`kind`、`model`、`provider_type` | 实例 ID、能力类型、实例使用的模型名和适配器类型 |
| `modalities: tuple[str, ...]` | 聊天模型声明的能力，如 `image` 和 `tool_use`。空元组表示未声明，不能据此判定不支持 |
| <code>dimension: int &#124; None</code> | Embedding 输出向量维度。未知或不适用时为 `None` |
| <code>max_context_tokens: int &#124; None</code> | 聊天模型显式配置的上下文上限，未设置时读取本地模型缓存 |
| <code>max_output_tokens: int &#124; None</code> | 本地模型缓存记录的输出上限。两个上限均可能为 `None`，不代表本次请求的预算 |

`current_provider` 查询会话配置选中的实例。在 `hooks.llm_request` 内读取 `request.provider_id` 可以知道这一轮实际选中的实例，
包括显式模型提供商选择和图片请求改道。

`llm.observe` 允许读取当前输入、按需获取系统提示词和历史消息。下载其中的媒体文件还需 `assets.transfer`。
`llm.modify` 允许调用 [LLMRequest 的修改方法](./plugin-api-v1.md#读取和修改-llm-请求) 切换提供商和模型、替换用户提示词、追加用户内容和历史消息，以及设置或移除本插件的[系统指令段](./plugin-api-v1.md#声明系统指令段)。插件不能覆盖完整系统提示词、其他插件的指令段或已有历史。

不提供 `get_using_provider()` 或 `get_provider_by_id()` 形式的 Provider 代理。SDK 接口直接表达操作。

#### 其他模型调用

| 调用示例 | 返回值 | 所需权限 |
| --- | --- | --- |
| `await ctx.models.embed(("春天", "夏天"))` | `EmbeddingResponse`，按输入顺序返回向量 | `models.embed` |
| `await ctx.models.rerank("天气", ["晴天", "新闻"], top_n=1)` | `list[RerankResult]`，含原文档索引和相关度 | `models.rerank` |
| `await ctx.models.transcribe(audio)` | `Transcript`，输入为 `AssetRef` 或公网 URL | `models.transcribe` |
| `await ctx.models.synthesize("你好")` | 音频的 `AssetRef` | `models.synthesize` |
| `await ctx.models.decision.ask(questions, state=text)` | `Mapping[str, DecisionAnswer]`，按题目 ID 返回判断结果 | `models.decision` |
| `await ctx.models.decision.choose("话题", ["天气", "新闻"], state=text)` | `DecisionChoiceAnswer`，包含各选项的概率 | `models.decision` |
| `await ctx.models.decision.yes_no("用户是否在提问？", state=text)` | `bool` | `models.decision` |

模型调用的结果类型见 [`astrbot_plugin.llm`](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/src/astrbot_plugin/llm.py)，判断模型的问答类型见 [`astrbot_plugin.decision`](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/src/astrbot_plugin/decision.py)。

### Agent

`await ctx.agent.create()` 创建归当前插件所有的[独立 Agent](./plugin-api-v1.md#独立-agent)，可指定模型、系统指令、私有工具和是否持久化。独立 Agent 没有聊天来源或投递目标，插件自行处理输出。

`ctx.agent.run_turn()` 使用当前会话配置的 Agent，需要 `agent.run`。方法返回 `AgentRun` 句柄，可以异步迭代 `run.events()`、等待 `run.result()` 或调用 `await run.cancel()`。默认由插件处理输出。需要 Core 自动发送回复时，显式传入 `send_to_user=True`。

```python
from astrbot_plugin import MessageEvent
from astrbot_plugin.agents import PlainInput, TurnResult
from astrbot_plugin.services.contracts import AgentService


async def summarize(agent: AgentService, event: MessageEvent) -> TurnResult:
    run = await agent.run_turn(
        input_message=[PlainInput("请概括这段对话")],
        source_event=event,
    )
    return await run.result()
```

### Conversation

`ctx.conversations` 沿用 AstrBot Core 的插件接口。消息处理器可用
`str(event.umo)` 取得 Core 格式的字符串 UMO。下表中的方法均需 `await`。

| 方法 | 返回值 |
|---|---|
| `get_current_conversation_id(unified_msg_origin)` | 当前对话 ID 或 `None` |
| `get_conversation(unified_msg_origin, conversation_id, create_if_not_exists=False)` | `Conversation` 或 `None` |
| `get_conversations(unified_msg_origin=None, platform_id=None, *, include_history=False)` | `list[Conversation]`，默认只含元数据 |
| `get_events(cid, *, event_type=None, limit=20, before=None, after=None, unified_msg_origin=None)` | `ConversationEventPage`，按序号分页读取对话事件 |
| `new_conversation(unified_msg_origin, platform_id=None, content=None, title=None, persona_id=None)` | 选中新对话，返回 ID |
| `switch_conversation(unified_msg_origin, conversation_id)` | `None` |
| `update_conversation(unified_msg_origin, conversation_id=None, history=None, title=None, persona_id=None, token_usage=None, *, expected_revision=None)` | `None` |
| `delete_conversation(unified_msg_origin, conversation_id=None)` | `None` |
| `add_message_pair(cid, user_message, assistant_message)` | `None` |
| `append_message(content, *, cid, message_id=None)` | 消息 ID |
| `append_plugin_event(event_type, data, *, cid, event_id=None)` | 事件 ID |
| `fork_conversation(unified_msg_origin, source_event_id)` | 新对话 ID |

`get_conversations()` 和 `get_events()` 需要 `conversation.read` 权限。
在消息处理器里默认查询当前会话，后台调用时需显式传入 `unified_msg_origin`。
列表中的 `Conversation.history` 默认为 `None`。如果插件依赖旧版列表中的完整历史，
请改用 `get_conversations(include_history=True)`。它和 `get_conversation()`
都以 JSON 字符串返回 `history`，空历史为 `"[]"`。

`Conversation` 通过 `cid` 返回 ID，时间戳为整数秒。写入历史时使用 Core 格式的消息字典。
图片和音频使用 HTTP(S) URL、对应媒体类型的 data URL 或已上传的 `AssetRef`。
指定 `create_if_not_exists=True` 且实际创建对话时，
插件还须声明 `conversation.write`。在处理器里按 `cid` 追加时，Host
会核对对话属于当前会话。插件事件由 Host 按插件划分命名空间。

#### 分页读取对话事件

`get_events(cid)` 默认返回最近一页事件。`page.events` 在每一页内按 `seq` 从小到大排列。
每页最多返回 `limit` 条（1 到 100，默认 20）。单页还受字节数限制，请用 `page.has_more`
判断能否继续翻页。没有下一页时，`page.next_cursor` 为 `None`。

| 读取方向 | 首次调用 | 继续翻页 |
|---|---|---|
| 从最新事件向前查 | `get_events(cid)` | `before=page.next_cursor`，取序号小于当前页最小序号的事件 |
| 从最早事件向后读 | `get_events(cid, after=0)` | `after=page.next_cursor`，取序号大于当前页最大序号的事件 |

两种游标互斥，均不包含指定序号。翻页时保持 `cid` 和 `event_type` 不变。
要增量读取后续事件，保存已处理的最大 `seq`，下次把它作为 `after` 传入。

`event_type` 按完整类型名匹配，省略时读取所有可见事件。

| 类型 | 内容 |
|---|---|
| `message.appended` | 追加的消息，过滤临时消息和临时内容段 |
| `conversation.created`、`conversation.updated` | 对话创建或更新 |
| `turn.started`、`turn.finished` | 一轮对话开始或结束 |
| `context.rebased` | 上下文重建的元数据，不包含快照内容 |
| `plugin.<name>` | 当前插件用 `append_plugin_event(name, ...)` 写入的事件 |

系统提示词事件和其他插件的自定义事件不可见。可见事件的序号可能不连续。
类型名未知、游标无效或 `limit` 超出范围时抛出 `InvalidRequest`。
找不到对话或对话不属于指定会话时抛出 `NotFound`。

### Persona

`ctx.personas` 需要 `persona.read` 权限。用 `await ctx.personas.get_all_personas()` 列出已保存的人格，或用 `await ctx.personas.get_persona(persona_id)` 按 ID 查询。要获取当前会话生效的人格，请传入消息事件的会话地址和平台类型。

```python
from astrbot_plugin import MessageEvent
from astrbot_plugin.services.contracts import PersonaService


async def persona_name(personas: PersonaService, event: MessageEvent) -> str | None:
    _, selected, _ = await personas.resolve_selected_persona(
        umo=event.umo, platform_name=event.platform.type
    )
    return selected["name"] if selected is not None else None
```

`Persona` 和 `Personality` 位于 `astrbot_plugin.personas`。前两个方法返回已保存的
人格快照，可用 `persona.system_prompt` 读取提示词。按 ID 查询不存在的人格会抛出
`ValueError`。对于 `tools` 和 `skills`，`None` 表示全部可用，`[]` 表示全部禁用。

`resolve_selected_persona` 使用 Core 的会话配置选择人格。在处理器中查询当前
UMO 时，它会使用本条消息的配置快照。返回值依次为人格 ID、人格字典和是否使用
WebChat 专用默认提示词。字典只包含公开字段，可能为 `None`。

### HTML 和文本转图片

使用 `await ctx.t2i.html(template, data)` 渲染 HTML 模板，或用
`await ctx.t2i.text(text)` 渲染文本。两者都返回 `AssetRef`，所需 capability 为
`render.image`。

用 `options=` 传入 [`RenderOptions` 或 `TextRenderOptions`](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/src/astrbot_plugin/render.py) 自定义渲染参数。

### Web 路由

使用 `ctx.web.route(path, methods=("GET",), description="")` 装饰处理函数，需要 `web.route` 权限。Runner 会在握手时上报已注册的路由。处理函数接收 SDK 的 `WebRequest`，路径中的 `<name>` 会作为同名关键字参数传入。

```python
from astrbot_plugin.services.contracts import WebService
from astrbot_plugin.web import WebRequest, WebResponse


def register_routes(web: WebService) -> None:
    @web.route("/items/<item_id>")
    async def get_item(request: WebRequest, item_id: str) -> WebResponse:
        page = request.query.get("page", 1, type=int)
        return WebResponse.json({"id": item_id, "page": page})
```

在插件初始化时调用 `register_routes(ctx.web)`。若 `web.route` 是可选权限，只在 `ctx.capabilities.has("web.route")` 为真时注册。完整的路由注册、请求体和流式响应示例见 [Web 路由测试](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/tests/test_web.py)。

### Tool

动态注册工具需要 `llm.tool.register` 权限。传入带类型标注的异步处理函数，SDK 会提取工具名、描述和参数定义。也可以传入 `Tool` 实例，或同时提供 `ToolDefinition` 和异步处理函数。

```python
from astrbot_plugin.services.contracts import ToolService
from astrbot_plugin.tools import ToolRef


async def greet(name: str) -> str:
    """向指定用户问好。"""
    return f"你好，{name}！"


async def register_greeting(tools: ToolService) -> ToolRef:
    return await tools.register(greet)
```

用 `ref = await register_greeting(ctx.tools)` 保存工具引用。不再需要该工具时，用 `await ctx.tools.unregister(ref)` 注销。插件只能管理自己注册的工具。

### 插件元数据和跨插件服务

使用 `plugin.inspect` 权限可以通过 `await ctx.plugins.list()` 列出插件，或通过 `await ctx.plugins.get(plugin_id)` 查询单个插件。后者返回 `PluginInfo` 或 `None`。重载需要单独的 [`plugin.reload` 授权](#host-扩展)。

`ctx.service` 用于[跨插件服务](./plugin-api-v1.md#插件服务)。启动期间调用 `ctx.service.provide((Contract, implementation))` 发布服务，或调用 `ctx.service.attach(component)` 订阅服务变化。使用方可通过 `await ctx.service.probe(plugin_id, service_id)` 查询可用性，再用 `await ctx.service.require(plugin_id, service_id)` 获取服务句柄。

## Handler Namespace

新版 SDK 把插件交互分为四类：

| Namespace | 职责 |
| --- | --- |
| `on.*` | 声明什么外部输入会调用插件 |
| `hooks.*` | 挂入 AstrBot 内部 Pipeline |
| `lifecycle.*` | 处理当前插件自身的生命周期 |
| `ctx.*` | 主动调用 Host 服务 |

每种 lifecycle 一个插件只能注册一个 handler。它们只处理当前插件，不需要 capability。

`on.command` 和 `on.message` 是不同授权语义。command 由用户明确调用，默认可用；`on.message` 观察普通平台消息，需要 `message.receive`。

正则表达式是 message filter，不是独立事件类型。新版接口使用 `on.message(regex=...)`。

`hooks.*` 使用独立的 SDK namespace，但不创建同名 capability。hook 是接入机制，实际权限由它观察或修改的 Pipeline 资源决定。

## Handler 注册与 Capability

不是所有能力都通过 `ctx` 调用。Runner 在注册 handler 时也要检查 capability。

| Handler | Capability |
| --- | --- |
| `on.command` | 默认可用 |
| `on.message`、regex、消息类型 handler | `message.receive` |
| `on.tool` | `llm.tool.register` |
| `hooks.llm_request/llm_response/after_tool_call` | 注册需 `llm.observe`，修改需 `llm.modify` |
| `hooks.llm_chunk/before_tool_call` | `llm.observe`（只读） |
| `hooks.agent_start/agent_end/waiting_llm_request/plugin_error` | `llm.observe` |
| `hooks.before_message_send` | `message.observe`；修改需 `message.modify` |
| `hooks.after_message_send` | `message.observe` |
| `hooks.plugin_loaded/plugin_unloaded` | `plugin.inspect` |
| Web route | `web.route` |
| `lifecycle.startup/config_changed/shutdown` | 默认可用 |

`permission_type`、平台类型和消息类型等声明是 handler filter，用于继续收窄触发范围，不是独立 capability。

## 旧接口到新接口

| 旧接口 | 新接口 |
| --- | --- |
| `context.send_message` | `ctx.messages.send` |
| `event.unified_msg_origin`、`event.session` | `event.umo` |
| `await event.send(...)` | `await event.reply(...)` |
| `session_waiter` | SDK 使用 `ctx.sessions.wait()` |
| `filter.regex`、`filter.event_message_type` | `on.message` 的可序列化 filter |
| LLM、Agent、Tool 和消息 Pipeline hook | `hooks.*` |
| `get_using_provider`、`get_provider_by_id` | `ctx.models.current_provider`、`ctx.models.list_providers` |
| `provider.text_chat`、`context.llm_generate` | `await ctx.models.chat(...)` |
| `provider.text_chat_stream` | `await ctx.models.chat(..., streaming=True)` |
| `context.decision.ask` | `await ctx.models.decision.ask(...)` |
| `context.tool_loop_agent` | `ctx.agent.create()` 后调用 `agent.run_turn()` |
| `conversation_manager` | `ctx.conversations` |
| `persona_manager` | `ctx.personas` |
| `event.bot.api.call_action` | 无对应 SDK 接口 |
| `html_render`、`text_to_image` | `ctx.t2i.html`、`ctx.t2i.text` |
| `put_kv_data`、`get_kv_data`、`delete_kv_data` | `ctx.storage.set/get/delete` |
| `StarTools.get_data_dir` | `ctx.storage.data_dir` |
| `register_web_api` | `@ctx.web.route(...)` |
| `cron_manager` | 无对应 SDK 接口 |
| `get_all_stars`、`get_registered_star` | `ctx.plugins.list/get` |
| `context.get_config()` | 不提供原始映射；改用对应的类型化服务 |

## 第一阶段不提供

以下接口没有对应的 SDK 服务：

- AstrBot 全局配置对象；
- Provider、ProviderManager 和全局 ToolManager；
- Platform、PlatformManager 和平台 client；
- 平台适配器原生 action；
- AstrBot 数据库和 ORM 对象；
- Event Queue；
- 插件实例和 Star registry；
- Persona 创建、修改和删除；
- 平台消息历史库的直接读写；
- Knowledge Base 管理；
- Provider 和 Platform Adapter 注册；
- 其他插件的启用、停用和卸载。

后续阶段应根据明确用例增加类型化服务，不恢复 Manager 透传。

## 协议约束

- stdio 和 WebSocket 提供同一套公开语义。
- 所有参数、返回值和异常都有稳定的协议类型。
- RPC 支持 deadline、取消和流式背压。
- 本地文件通过 `AssetRef` 传输。
- callback 在协议中表示为 Runner 注册的 handler ID。
- Host 拒绝授权时返回 `CAPABILITY_DENIED`。用错误码判断失败原因，不要从错误消息中解析权限 ID。
