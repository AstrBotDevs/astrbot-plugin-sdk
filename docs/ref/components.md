# 消息与附件

`MessageChain` 按顺序保存[消息段](../message-components-v1.md)。遍历 `event.message.chain` 可以读取图片、文件和提及信息，`chain.text` 只拼接纯文本段。

发送本地文件或字节数据时，SDK 会自动上传。要在事件结束后继续使用收到的附件，请先[留存副本](assets.md)。

::: astrbot_plugin.messages.MessageChain

::: astrbot_plugin.messages.to_message_chain

::: astrbot_plugin.message_components.MediaSegment

::: astrbot_plugin.message_components.File
