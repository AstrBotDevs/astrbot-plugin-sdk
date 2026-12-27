# 消息发送

用 `self.context.messages` 向指定[会话地址（UMO）](../plugin-api-v1.md#umo)主动发送消息，需要 `message.send`。例如，可以在消息处理器里保存 `event.umo`，等后台任务完成后再向这个会话发送通知。

如果只需回复[当前消息](events.md)，可直接 `return` 或 `yield` 回复结果，无需申请这项权限。

::: astrbot_plugin.services.contracts.MessageService

::: astrbot_plugin.services.messages.SendReceipt
