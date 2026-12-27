# 流程钩子 · hooks

在模块顶部写 `from astrbot_plugin import MessageEvent, Star, hooks`，并按示例导入各阶段用到的类型。把钩子写成 `Star` 子类的异步方法，返回 `None`，不能使用 `yield`。

需要读取触发消息时，在阶段参数前声明 `event: MessageEvent | None`。没有关联消息时，`event` 为 `None`。插件加载和卸载通知接收 `PluginInfo`。

各阶段的[注册与修改权限](../plugin-api-v1.md#hooks)分别授予。编辑 [LLM 请求](request.md)需要同时具备 `llm.observe` 和 `llm.modify`。

::: astrbot_plugin.registration._HooksNamespace
    options:
      show_root_heading: false
      show_root_toc_entry: false
