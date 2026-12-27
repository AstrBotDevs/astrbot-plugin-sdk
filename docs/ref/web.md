# Web 路由

在 [`@lifecycle.startup`](lifecycle.md) 方法中通过 `self.context.web` 注册路由，Runner 会在握手时上报。若 `web.route` 是可选权限，请先[检查授权](capabilities.md)，获准后再注册。

处理函数接收 [`WebRequest`](http.md)，路径中的 `<item_id>` 等参数会按名称传给处理函数。

::: astrbot_plugin.services.contracts.WebService
