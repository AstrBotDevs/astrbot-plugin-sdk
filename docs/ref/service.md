# 插件间服务

通过 `self.context.service` 在插件之间共享异步接口。提供方在[启动阶段](lifecycle.md)发布服务，需要 `service.provide`。调用方用插件 ID 和服务 ID 定位服务，需要 `service.call`。

提供方停用或重启后，原有的服务句柄会失效。按需重新获取句柄，或在启动时订阅服务的可用状态。

::: astrbot_plugin.services.contracts.PluginServiceRegistry

::: astrbot_plugin.service_contract.service_contract

::: astrbot_plugin.ServiceRequirement

::: astrbot_plugin.requires_services
