# 插件存储

`self.context.storage` 将 JSON 数据保存到 Host，所需的 `storage.kv` 默认授予。同一插件的所有会话共享键空间，按会话保存偏好时，可将 [`event.umo`](events.md) 放入键名。

文件可写入 Runner 本地的 `self.context.data_dir`。清空键值存储会删除该插件所有会话的条目，保留本地文件。

::: astrbot_plugin.services.contracts.PluginStorage
