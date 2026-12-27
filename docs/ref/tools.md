# 工具注册

用 `self.context.tools` 在运行时注册工具，并保存返回的 `ToolRef` 以便注销。固定工具也可以在 `Star` 子类的异步方法上用 [`@on.tool(...)`](on.md) 声明。两种方式都需要 `llm.tool.register`。

只供一个[独立智能体](agents.md)使用的异步函数可直接传给它的 `tools` 参数，无需申请工具注册权限。

::: astrbot_plugin.services.contracts.ToolService

::: astrbot_plugin.tools.Tool
