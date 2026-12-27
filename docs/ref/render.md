# 图片渲染

通过 `self.context.t2i` 把纯文本或 Jinja2 HTML 模板渲染成图片，需要 `render.image`。模板中插入用户输入时，用 `| e` 转义。

渲染结果是 [`AssetRef`](assets.md)，可直接交给 `event.image_result(...)`。回复提交后，释放不再使用的图片资源。

::: astrbot_plugin.services.contracts.RenderService
