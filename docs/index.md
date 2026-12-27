# 快速上手

![AstrBot Plugin SDK](assets/banner.webp)

用 Python 写一个 AstrBot 插件。收到 `/hello` 时，它会读取发送者的昵称，回复一条问候。

[查阅 API 参考](ref/index.md){ .md-button .md-button--primary }
[从旧版迁移](plugin-api-v1.md#从旧版迁移){ .md-button }

## 准备环境

SDK 目前处于技术预览阶段。请使用 **Python 3.12 或更高版本** 和[支持 SDK Bridge 的 AstrBot 测试环境](testing-guide.md)。

## 创建插件

在 AstrBot 安装目录下新建 `data/plugins/astrbot_plugin_hello/`，将下面两个文件放在这个目录里。

=== "main.py"

    用 `@on.command("hello")` 注册指令，处理器用 `yield` 返回文本回复。

    ```python
    from astrbot_plugin import MessageEvent, Star, on


    class HelloPlugin(Star):
        @on.command("hello")
        async def hello(self, event: MessageEvent):
            yield event.plain_result(f"Hello, {event.message.sender.name}!")
    ```

=== "metadata.yaml"

    `entrypoint` 指定插件入口。`main:HelloPlugin` 对应 `main.py` 里的 `HelloPlugin` 类。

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

## 试运行

在 AstrBot WebUI 中重载插件，或重启 AstrBot。在 WebChat 发送 `/hello`。如果你的昵称是 Moon，就会收到 `Hello, Moon!`。

## 扩展插件

- [处理消息和指令](ref/on.md) · 匹配普通消息，解析指令参数，或注册工具。
- [调用模型](ref/models.md) · 生成完整回复，或逐块读取流式输出。
- [创建智能体](ref/agents.md) · 为独立智能体设置指令和专用工具。
- [管理对话](ref/conversations.md) · 查询当前对话 ID，读取或更新对话记录。

调用服务前，请检查[所需权限](capabilities-v1.md)，并在 [`metadata.yaml`](metadata-v2.md#capabilities) 中声明。

---

<small>横幅中的 Seio 形象参考了失效药片绘制的 [AstrBot Seio 表情包](https://github.com/AstrBotDevs/astrbot-seio-stickers)。</small>
