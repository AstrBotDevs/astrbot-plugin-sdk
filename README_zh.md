![astrbot-plugin-sdk](./docs/assets/banner.webp)

<p align="center">
  <strong>拓展 <a href="https://github.com/AstrBotDevs/AstrBot">AstrBot</a> 的能力边界。</strong>
</p>

<p align="center">
  <a href="#快速上手">快速上手</a> &nbsp;·&nbsp;
  <a href="https://astrbotdevs.github.io/astrbot-plugin-sdk/">开发文档</a> &nbsp;·&nbsp;
  <a href="./examples/hello">Hello 示例</a> &nbsp;·&nbsp;
  <a href="https://astrbotdevs.github.io/astrbot-plugin-sdk/ref/">API 参考</a> &nbsp;·&nbsp;
  <a href="./docs/plugin-api-v1.md#从旧版迁移">迁移指南</a> &nbsp;·&nbsp;
  <a href="./README.md">English</a>
</p>

> [!NOTE]
> AstrBot 插件 SDK 目前处于技术预览阶段。我们正在努力提升 SDK 的稳定性。
>
> 我们计划推出统一的命令行工具 `astr`，让插件开发更快捷。届时，你可以用它从模板自动生成插件代码，也可以在 `develop` 模式下运行和测试插件，无需启动 AstrBot Core。

## 快速上手

你需要 **Python 3.12+** 和[支持 SDK Bridge 的 AstrBot][setup]。
同一个插件既可以在本机运行，也可以从另一台机器连接到 AstrBot。

在 AstrBot 安装目录下新建 `data/plugins/astrbot_plugin_hello/`，放入以下两个文件。

在 **`main.py`** 中注册 `/hello` 指令，回复时带上发送者的昵称。

```python
from astrbot_plugin import MessageEvent, Star, on


class HelloPlugin(Star):
    @on.command("hello")
    async def hello(self, event: MessageEvent):
        yield event.plain_result(f"Hello, {event.message.sender.name}!")
```

在 **`metadata.yaml`** 中指定插件入口，让 AstrBot 从 `main.py` 加载 `HelloPlugin`。

```yaml
schema_version: 2
name: astrbot_plugin_hello
desc: Greet the sender
author: AstrBot
version: 1.0.0
runtime:
  api: sdk
  entrypoint: main:HelloPlugin
```

在 AstrBot WebUI 中重载插件，或重启 AstrBot。打开 WebChat，发送 `/hello`。
如果你的昵称是 Moon，就会收到 `Hello, Moon!`。

想在 WebUI 里修改问候语？[Hello 示例][hello] 在 [`config.schema.json`][config] 中定义了问候语选项，再通过 `self.config` 读取配置。

## 扩展插件功能

指令处理器用 `return` 或 `yield` 回复消息时，无需额外权限。
如果要用 `await event.reply(...)` 立即发送消息，就需要申请 `message.send`。
请在 [`metadata.yaml`][metadata] 中声明插件需要的额外[权限][caps]。

下表中的 `ctx` 是 `self.context` 的简写。

| 功能 | Python API | 所需权限 |
| --- | --- | --- |
| [匹配普通消息][messages] | `@on.message(regex=...)` | `message.receive` |
| [等待用户回复][sessions] | `ctx.sessions.wait()` | `message.wait` |
| [读写插件数据][storage] | `ctx.storage.get()`、`ctx.storage.set()` | `storage.kv`（默认授予） |
| [生成回复或流式输出][chat] | `ctx.models.chat()` | `models.chat` |
| [为智能体注册工具][tools] | `@on.tool(...)` | `llm.tool.register` |
| [查看模型请求][hooks] | `@hooks.llm_request()` | `llm.observe` |
| [运行一轮对话或创建独立智能体][agents] | `ctx.agent.run_turn()`、`ctx.agent.create()` | `agent.run` |

## 开发与部署

**编辑器配置**　激活 Python 虚拟环境，在 SDK 仓库根目录运行 `python -m pip install -e .`。
在编辑器中选中该环境的解释器即可获得代码补全。可以参考[带类型标注的示例][types]编写处理器，
也可以根据[服务接口][contracts]模拟 AstrBot，在[本地测试服务调用][fake]。

**本地运行**　AstrBot 会为每个本地 Runner 创建虚拟环境，默认安装与 Core 所用版本相同的 `astrbot-plugin-sdk`。
请在 `pyproject.toml` 的 `[project]` 下用 `dependencies` [声明插件依赖][deps]。
只有当该列表缺失或为空时，AstrBot 才会读取 `requirements.txt`。

**共享 Runner**　[兼容的插件][groups]可以共享进程、Python 环境和事件循环，各自的授权保持独立。
请只运行可信来源的插件。开发时也要单独测试插件，避免漏掉依赖。

**远程运行**　在自己管理的环境中启动 [WebSocket Runner][ws] 即可，无需修改插件代码。
技术预览期间，[RPC v1][rpc] 的帧格式可能变化，请同步升级 Host 和 Runner。

参与 SDK 开发，请参阅[贡献者指南](./README.md#sdk-development)。

<sub>横幅中的 Seio 形象参考了失效药片绘制的 [AstrBot Seio 表情包](https://github.com/AstrBotDevs/astrbot-seio-stickers)。</sub>

[setup]: ./docs/testing-guide.md
[hello]: ./examples/hello
[config]: ./docs/plugin-api-v1.md#插件配置
[caps]: ./docs/capabilities-v1.md
[metadata]: ./docs/metadata-v2.md#capabilities
[messages]: ./docs/plugin-api-v1.md#message-handler
[sessions]: ./docs/capabilities-v1.md#消息-1
[storage]: ./docs/plugin-api-v1.md#插件-kv-存储
[chat]: ./docs/capabilities-v1.md#模型调用
[tools]: ./docs/plugin-api-v1.md#tool-handler
[hooks]: ./docs/plugin-api-v1.md#读取和修改-llm-请求
[agents]: ./docs/plugin-api-v1.md#独立-agent
[types]: ./tests/typing/plugin.py
[contracts]: ./src/astrbot_plugin/services/contracts.py
[fake]: ./docs/capabilities-v1.md#在本地测试服务调用
[deps]: ./docs/metadata-v2.md#选择-sdk-包版本
[groups]: ./docs/plugin-runtime-model.md#本地-runner-分组
[ws]: ./docs/transport-websocket.md#runner-cli
[rpc]: ./docs/protocol-v1.md#版本兼容性
