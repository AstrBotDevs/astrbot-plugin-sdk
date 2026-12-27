# 对话管理

`self.context.conversations` 管理同一[消息会话](../plugin-api-v1.md#umo)下的多段对话。`str(event.umo)` 指定会话，`cid` 指定一段对话。当前会话尚未选中对话时，查询当前对话 ID 会返回 `None`。

读取需要 `conversation.read`，写入需要 `conversation.write`。两项权限分别授予，先读后写时请同时声明。

用 `get_conversation()` 查询单个对话，或用 `get_conversations()` 浏览对话列表。两者都只返回元数据。用 `get_events()` [分页查询对话事件](../capabilities-v1.md#分页读取对话事件)。

::: astrbot_plugin.services.contracts.ConversationService

::: astrbot_plugin.conversations.Conversation

::: astrbot_plugin.conversations.ConversationEventPage

::: astrbot_plugin.conversations.ConversationEvent
