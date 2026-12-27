# 资源传输

`self.context.assets` 在 Runner 与 Host 之间传输附件，所需的 `assets.transfer` 默认授予。`AssetRef` 指向 Host 保存的文件，可直接用于构造[消息段](components.md)。

收到的附件引用随事件结束而失效。需要稍后处理时，请在事件结束前用 `retain` 留存副本，并保存返回的新引用。

::: astrbot_plugin.services.contracts.AssetService

::: astrbot_plugin.assets.AssetRef
