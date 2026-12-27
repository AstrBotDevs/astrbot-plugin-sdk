# 生命周期 · lifecycle

在模块顶部写 `from astrbot_plugin import Star, lifecycle`。在 `Star` 子类中直接使用装饰器，无需加括号。每个阶段最多注册一个异步方法，返回 `None`，无需额外权限。

[启动回调](../plugin-api-v1.md#lifecycle)不接收事件。配置更新时，`self.config` 已指向新配置，可从 `lifecycle.ConfigChangedEvent` 的 `previous` 字段读取旧值。关闭时，`lifecycle.ShutdownEvent` 的 `deadline` 可能为 `None`。

::: astrbot_plugin.lifecycle.startup

::: astrbot_plugin.lifecycle.config_changed

::: astrbot_plugin.lifecycle.shutdown
