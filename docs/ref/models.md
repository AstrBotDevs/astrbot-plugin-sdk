# 模型调用

通过 `self.context.models` 使用 Host 配置的模型。查询提供商所需的 `models.inspect` 默认授予，推理需要按[模型任务](../capabilities-v1.md#模型与-agent)申请权限。

普通聊天和流式聊天都需要 `models.chat`。聊天结果中的工具调用由插件处理。需要自动执行工具时，可使用[智能体](agents.md)。

::: astrbot_plugin.services.contracts.ModelService

::: astrbot_plugin.llm.ChatResponse

::: astrbot_plugin.llm.ChatChunk
