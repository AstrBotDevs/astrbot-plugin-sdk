# API 参考

这里的签名、字段说明和示例直接来自 [SDK 源码](https://github.com/AstrBotDevs/astrbot-plugin-sdk/tree/main/src/astrbot_plugin)。在插件方法中，`ctx` 表示 `self.context`，`event` 表示收到的消息事件。

## 插件基础

| 入口 | 用途 |
| --- | --- |
| [`PluginContext`](context.md) | 查看插件可用的服务、配置和日志接口 |
| [`MessageEvent`](events.md) | 获取发送者、会话地址和消息内容，构造回复 |
| [`MessageChain`](components.md) | 读取或组合文本、图片和文件等消息段 |
| [`ctx.capabilities`](capabilities.md) | 检查当前插件已获授的权限 |

## 事件注册

| 入口 | 用途 |
| --- | --- |
| [`@on`](on.md) | 注册指令、消息处理器和工具 |
| [`@hooks`](hooks.md) | 在模型调用、工具执行等阶段处理事件 |
| [`hooks.LLMRequest`](request.md) | 读取或修改发给模型的请求 |
| [`@lifecycle`](lifecycle.md) | 在插件启动和关闭时管理资源 |

## 消息与数据

| 入口 | 用途 |
| --- | --- |
| [`ctx.messages`](messages.md) | 主动向指定会话发送消息 |
| [`ctx.sessions`](sessions.md) | 等待符合条件的后续消息 |
| [`ctx.assets`](assets.md) | 上传和下载附件 |
| [`ctx.storage`](storage.md) | 读写插件的键值数据 |

## 模型与智能体

| 入口 | 用途 |
| --- | --- |
| [`ctx.models`](models.md) | 查询模型提供商、生成回复和处理流式输出 |
| [`ctx.models.decision`](decisions.md) | 让模型按指定结构给出判断 |
| [`ctx.tools`](tools.md) | 在运行时注册或注销工具 |
| [`ctx.agent`](agents.md) | 在当前会话运行一轮对话，或创建带专用工具的独立智能体 |
| [`Agent` 和 `AgentRun`](run.md) | 管理独立智能体，跟踪运行事件和获取结果 |
| [`ctx.conversations`](conversations.md) | 查询当前对话 ID、维护历史和创建分支 |
| [`ctx.personas`](personas.md) | 查询人格与会话设置 |

## 扩展服务

| 入口 | 用途 |
| --- | --- |
| [`ctx.t2i`](render.md) | 将文本或 HTML 模板渲染为图片 |
| [`ctx.web`](web.md) | 注册 Web 路由 |
| [`WebRequest`](http.md) | 读取 HTTP 请求并构造响应 |
| [`ctx.plugins`](plugins.md) | 查询已安装插件的公开信息 |
| [`ctx.service`](service.md) | 发布服务和调用其他插件的服务 |
