# 模型请求 · LLMRequest

在模块顶部写 `from astrbot_plugin import MessageEvent, Star, hooks`。在 `Star` 子类的 [`@hooks.llm_request()` 方法](hooks.md)中，用 `request: hooks.LLMRequest` 接收本次请求。需要会话信息时，在它前面加上 `event: MessageEvent | None`。

读取请求需要 `llm.observe`，修改还需要 `llm.modify`。读取历史、获取系统提示词和修改请求的操作只在本次钩子执行期间有效。钩子正常返回后，Host 才会应用修改。

::: astrbot_plugin.hooks.LLMRequest
