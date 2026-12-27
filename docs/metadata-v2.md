# 插件元数据 v2

状态：草案。

新版插件继续使用仓库根目录的 `metadata.yaml`，不增加 `manifest.yaml`。v2 在现有插件元数据上增加运行时和 capability 声明。

## 完整示例

```yaml
schema_version: 2

name: astrbot_plugin_greeting
display_name: Greeting
desc: 回复问候并可选使用 LLM
author: Soulter
version: 1.0.0
repo: https://github.com/Soulter/astrbot_plugin_greeting
support_platforms:
  - aiocqhttp
  - telegram

runtime:
  api: sdk
  entrypoint: main:GreetingPlugin

capabilities:
  required:
    - id: message.receive
  optional:
    - id: models.chat
```

## 版本识别

Core 发现本地插件时，只有清单同时包含 `schema_version: 2` 和 `runtime.api: sdk`，才会选择 SDK Runner。
如果缺少其中一项或值不匹配，Core 会查找 `main.py` 或与插件目录同名的 Python 文件。
找到时可能按旧版插件在 Core 进程内导入，找不到则跳过该目录。

SDK Runner 会独立校验清单，缺少版本字段或版本不受支持时拒绝加载。
校验通过后，Runner 按 `runtime.entrypoint` 导入插件类。

`schema_version` 只表示 `metadata.yaml` 的结构版本，不是插件版本、SDK 版本或 RPC 协议版本。

## 现有字段

v2 保留当前字段及语义：

| 字段 | 必需 | 说明 |
| --- | --- | --- |
| `name` | 是 | 插件包名，必须是合法的 Python 标识符且不能是关键字 |
| `display_name` | 否 | 展示名称 |
| `desc` | 是 | 插件说明，省略此字段时读取 `description` |
| `short_desc` | 否 | 短说明 |
| `author` | 是 | 作者 |
| `version` | 是 | 插件版本 |
| `repo` | 否 | 仓库地址 |
| `astrbot_version` | 否 | 兼容的 AstrBot PEP 440 版本范围 |
| `support_platforms` | 否 | 支持的平台适配器 ID |
| `i18n` | 否 | 国际化元数据 |
| `views` | 否 | [插件视图](./plugin-api-v1.md#对话与交互)声明 |
| `pages` | 否 | 兼容旧版视图声明，同时提供时优先读取 `views` |
| `dependencies` | 否 | 插件依赖，键为 `author/name`，值为 PEP 440 版本范围，例如 `{"acme/search": ">=1.0"}` |

插件 ID 为 `author/name`。AstrBot 会把两个字段转为小写，并将各字段内的 `/` 替换为 `_`。

## `runtime`

| 字段 | 必需 | 说明 |
| --- | --- | --- |
| `api` | 是 | 第一阶段固定为 `sdk` |
| `entrypoint` | 是 | `<module>:<Star 子类>`，模块路径相对插件根目录 |
| `language` | 否 | 插件 Runner 的实现语言：`python`（默认）/ `java` / `go` / `rust` |

例如 `main:GreetingPlugin` 表示导入 `main` 模块中的 `GreetingPlugin`。

`language` 已进入契约以便后续多语言 SDK 横向扩展；当前仅 `python`
有 Runner 实现，声明其他语言的插件在启动时被 Host 以明确错误拒绝，
元数据本身仍可正常解析。

运行模式和 transport 不写入插件元数据：

- SDK 插件由 Core 进程外的 Runner 执行。
- stdio 或 WebSocket 由 Host 按部署方式选择。
- 同一插件代码不能依赖具体 transport。

### 选择 SDK 包版本

Core 为每个本地 Runner 准备 Python 虚拟环境。[自动分组](./plugin-runtime-model.md#本地-runner-分组)的插件共享同一个环境。
默认情况下，Core 在其中安装与自身使用的版本一致的 `astrbot-plugin-sdk`。
如需指定版本，请在插件根目录的 `pyproject.toml` 中将它加入 `[project]` 的 `dependencies` 列表。
例如，包源提供 `0.0.1a1` 时，可以这样固定版本。

```toml
[project]
name = "astrbot-plugin-greeting"
version = "1.0.0"
dependencies = ["astrbot-plugin-sdk==0.0.1a1"]
```

也可以在 `requirements.txt` 中单独写一行 `astrbot-plugin-sdk==0.0.1a1`。
Core 优先读取非空的静态 `project.dependencies` 列表。列表缺失或为空时，
才读取 `requirements.txt`。两份依赖不会合并，动态声明的依赖会被拒绝。
插件虚拟环境不继承 Core 的 `site-packages`。请声明插件直接使用的其他第三方包，
即使 Core 已经安装了它们。包管理器会一并解析并安装间接依赖。
首次创建环境时，请确保本地缓存或可访问的包源能提供所需的包。

外部 WebSocket Runner 由部署方在运行它的 Python 环境中安装所需的 SDK。

本地和外部 Runner 都会在[握手时](./protocol-v2.md#初始化)上报实际加载的 SDK 包版本。
超出 Core 支持的范围时，Core 会记录警告并继续尝试加载。
仅当插件依赖特定版本的 AstrBot 本体时，才需要在清单中填写 `astrbot_version`。

## `capabilities`

```yaml
capabilities:
  required:
    - id: message.send
  optional:
    - id: plugin.reload
      scope:
        targets:
          - acme/search
```

每一项使用统一的对象格式：

| 字段 | 必需 | 说明 |
| --- | --- | --- |
| `id` | 是 | [capabilities-v1.md](./capabilities-v1.md) 定义的 capability ID |
| `scope` | 否 | 请求的资源范围，支持哪些字段取决于 Host 对该权限的实现 |

本地插件填写 `scope.targets` 时，Core 取该列表与[管理员许可列表](./capabilities-v1.md#host-扩展)的交集。
上例中的插件只申请重载 `acme/search`，管理员允许后才能重载该插件。
外部 Runner 的重载目标由 Host 配置决定。当前 Core 不按 `scope` 限制 Web 路径或消息目标。

### 授权与注册

- 缺少 `required` 中的任一权限时，Runner 拒绝加载插件。
- 缺少 `optional` 中的权限时，Runner 跳过依赖该权限的静态 handler。调用未授权的服务会抛出 `CapabilityDenied`。
- 动态注册的 Web 路由会随握手上报。若 `web.route` 是可选权限，请先检查 `ctx.capabilities.has("web.route")` 再注册，否则 Host 可能拒绝启动插件。
- 同一个 capability ID 不能重复，也不能同时出现在两组中。
- `storage.kv`、`assets.transfer`、`session.locale` 和 `models.inspect` 默认授予，其他权限必须声明。

仅查询模型提供商和公开元数据时，保留默认权限即可。调用模型时，按需声明[对应权限](./capabilities-v1.md#模型与-agent)。

```yaml
capabilities: {}
```

## 不放入元数据的内容

- Python 依赖继续由 `requirements.txt` 或项目打包配置声明。
- Host 的授权策略和外部 Runner 的许可列表由管理员配置。
- RPC 协议版本在 Runner 与 Host 握手时协商。
- stdio、WebSocket、进程路径和认证信息属于部署配置。
