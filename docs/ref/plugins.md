# 插件管理

通过 `self.context.plugins` 查询已安装插件的公开信息，需要 `plugin.inspect`。插件 ID 采用 `author/name` 格式。要调用其他插件提供的功能，请使用[插件间服务](service.md)。

重载需要 `plugin.reload`，管理员还须在 Host 上[授权具体目标](../capabilities-v1.md#host-扩展)。请在生命周期回调之外执行重载。

::: astrbot_plugin.services.contracts.PluginRegistryService
