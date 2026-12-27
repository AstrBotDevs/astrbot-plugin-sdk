# 等待回复

在[消息处理器](on.md)中用 `async with self.context.sessions.wait(event)` 等待后续消息，需要 `message.wait`。默认按会话匹配。在群聊中只接受发起人的回复时，传入 `SenderSessionFilter()`。

超时会抛出 `TimeoutError`。用 `session.ask(...)` 主动发送问题时，还需要 [`message.send`](messages.md)。

::: astrbot_plugin.services.contracts.SessionService

::: astrbot_plugin.services.SessionWait

::: astrbot_plugin.services.SessionFilter

::: astrbot_plugin.services.DefaultSessionFilter

::: astrbot_plugin.services.SenderSessionFilter
