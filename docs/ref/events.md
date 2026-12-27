# 消息事件

[消息处理器](on.md)通过 `event: MessageEvent` 接收当前消息。用 `event.umo` 定位会话，用 `event.message.chain` 读取[消息段和附件](components.md)。用 `from astrbot_plugin import MessageEvent` 导入事件类型。

用 `return` 或 `yield` 提交回复结果无需额外权限。要在处理结束前立即回复，调用 `await event.reply(...)`，需要 `message.send`。

::: astrbot_plugin.MessageEvent
