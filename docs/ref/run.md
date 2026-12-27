# 智能体运行

通过 [`self.context.agent`](agents.md) 创建独立智能体时会得到一个 `Agent` 对象。向独立智能体或会话智能体提交一轮输入后，用返回的 `AgentRun` 跟踪和控制本轮运行，需要 `agent.run`。

只关心最终回复时，用 `await run.result()`。需要逐步显示输出时，异步遍历 `run.events()`。独立智能体可用 `async with` 管理，用完后自动关闭。

::: astrbot_plugin.agents.Agent

::: astrbot_plugin.agents.AgentRun

::: astrbot_plugin.agents.chain_from_content
