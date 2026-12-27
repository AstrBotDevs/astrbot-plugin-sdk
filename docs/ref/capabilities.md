# 权限检查

`self.context.capabilities` 是 Host 授予当前插件的只读权限快照。先在 [`metadata.yaml` 中声明权限](../metadata-v2.md#capabilities)，再根据实际授权决定是否启用可选功能。

缺少必需权限时，插件无法加载。缺少可选权限时，Runner 会跳过依赖它的静态处理器，调用未授权的服务会抛出 `CapabilityDenied`。

::: astrbot_plugin.capabilities.CapabilitySet
