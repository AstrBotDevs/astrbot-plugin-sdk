# HTTP 请求与响应

在 [Web 路由](web.md)的异步处理函数中，用 `request: WebRequest` 接收请求。查询参数可从 `request.query` 读取。处理大文件时可逐块读取请求体，避免一次将整个文件载入内存。

从 `astrbot_plugin.web` 导入请求和响应类型。返回字典即可响应 JSON，需要指定状态码或响应头时可返回 `WebResponse`。

::: astrbot_plugin.web.WebRequest

::: astrbot_plugin.web.WebResponse

::: astrbot_plugin.web.json_response

::: astrbot_plugin.web.error_response

::: astrbot_plugin.web.file_response

::: astrbot_plugin.web.stream_response
