# 事件处理 · on

用 `on` 模块的装饰器将 `Star` 子类的异步方法注册为事件处理器。每个方法只注册一个入口。将 `from astrbot_plugin import MessageEvent, Star, on` 和示例中的其他导入放在模块顶部。

[命令](../plugin-api-v1.md#command)默认可用。需要读取[消息事件](events.md)时，将 `event: MessageEvent` 放在 `self` 和命令参数之间。监听普通消息需要 `message.receive`，注册模型工具需要 `llm.tool.register`。

::: astrbot_plugin.registration._OnNamespace
    options:
      show_root_heading: false
      show_root_toc_entry: false
