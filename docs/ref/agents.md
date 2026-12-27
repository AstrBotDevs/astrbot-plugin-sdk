# 智能体

`self.context.agent` 提供两种运行方式，都需要 `agent.run`。要沿用当前聊天的配置和历史，向会话智能体提交一轮输入。要给任务单独设置指令和工具，创建从空历史开始的独立智能体。

会话智能体默认把结果交给插件处理。传入 `send_to_user=True` 后由 Host 发送回复，插件无需重复发送。提交后可用 [`AgentRun`](run.md) 跟踪进度。

::: astrbot_plugin.services.contracts.AgentService
