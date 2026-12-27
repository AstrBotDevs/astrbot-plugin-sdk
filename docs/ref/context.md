# 插件上下文

Runner 为每个 [`Star` 实例](../plugin-api-v1.md#star)注入 `self.context`。在插件方法里，通过它调用服务，用 `self.config` 读取配置，用 `self.logger` 记录日志。

服务属性始终存在。调用可选功能前，先[检查权限](capabilities.md)。给辅助函数标注上下文类型时，用 `from astrbot_plugin import PluginContext`。

::: astrbot_plugin.PluginContext
    options:
      show_attribute_values: false
      filters: ["!^_", "!^dynamic_tools$"]
