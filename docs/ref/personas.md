# 人格

通过 `self.context.personas` 查询已保存的人格，或确定当前会话实际使用的人格，需要 `persona.read`。

查询当前人格时，传入[消息事件](events.md)的会话地址 `event.umo` 和平台类型 `event.platform.type`。返回的人格字典可能为 `None`，可根据第三个返回值判断是否使用 WebChat 默认提示词。

::: astrbot_plugin.services.contracts.PersonaService
