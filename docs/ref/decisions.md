# 结构化决策

`self.context.models.decision` 让模型对 `state` 传入的材料做分类、判断或评分，需要 [`models.decision` 权限](../capabilities-v1.md#模型与-agent)。一次提交多个问题时，可按问题的键读取对应答案。

问题和答案类型从 `astrbot_plugin.decision` 导入。省略 `provider_id` 时使用 Host 配置的默认判断模型。

::: astrbot_plugin.services.contracts.DecisionService
