# AstrBot 新 SDK 测试环境搭建指南（内部测试版）

> 面向团队同步测试与交接。当前为开发分支状态，**不要用于生产环境**。
> 建议在独立的测试目录/测试机上进行，或先备份 `data/` 目录。

## 1. 架构一句话

Core 通过 **SDK Bridge** 与运行 SDK 插件的 **Runner** 进程通信。双方通过 stdio 或
WebSocket 传输[基于 JSON 的 RPC v1 协议帧](./protocol-v1.md)。
Core 会自动将符合条件的本地插件分到同一进程。
现有 `astrbot.api` 插件继续由 AstrBot 在进程内加载。

```
┌─────────────┐   stdio / WebSocket   ┌──────────────────┐
│  AstrBot    │ ◄──── SDK RPC ─────►  │  Plugin Runner    │
│  Core       │   (capabilities)      │  (可独占或共享)    │
└─────────────┘                       └──────────────────┘
```

## 2. 涉及仓库与分支

| 仓库 | 分支 | 说明 |
|---|---|---|
| [AstrBotDevs/AstrBot](https://github.com/AstrBotDevs/AstrBot) | `codex/sdk-plugin-bridge` | Core 侧：SDK Bridge |
| [AstrBotDevs/astrbot-plugin-sdk](https://github.com/AstrBotDevs/astrbot-plugin-sdk) | `main` | 新 SDK 包（`astrbot_plugin`） |

## 3. 环境要求

- Python **3.12+**（推荐用 [uv](https://docs.astral.sh/uv/) 管理）
- uv（`curl -LsSf https://astral.sh/uv/install.sh | sh`，或 `pip install uv`）
- 可选：Node.js 18+ 与 pnpm（需要开发 WebUI 时）

> Core 使用自身环境中的 `uv` 安装插件依赖。`uv` 模块不可用时，Core 会用自身的
> `pip` 将依赖安装到插件的虚拟环境中。系统 PATH 中无需额外安装 uv。

## 4. 搭建步骤

```bash
# 1) Core
git clone https://github.com/AstrBotDevs/AstrBot.git
cd AstrBot
git checkout codex/sdk-plugin-bridge

# 2) SDK 包（放到 packages/astrbot-plugin-sdk）
mkdir -p packages
git clone https://github.com/AstrBotDevs/astrbot-plugin-sdk.git packages/astrbot-plugin-sdk
# 默认 main 分支即可

# 3) 安装依赖 + 以 editable 方式安装 SDK
uv sync
uv pip install -e packages/astrbot-plugin-sdk

# 4) 启动
uv run --no-sync main.py
```

`--no-sync` 可防止启动时将本地 SDK 换回 Core 锁定的版本。加载示例插件后，在插件详情的“信息”页查看运行方式和 Runner 版本。插件代码可以通过 `ctx.plugin.runtime_kind` 检查运行时。

### 可选：WebUI

```bash
cd dashboard
pnpm install   # 首次
pnpm dev       # http://localhost:3000
```


## 5. 验证：跑通一个 SDK 插件

```bash
# 把示例插件复制到插件目录
cp -r packages/astrbot-plugin-sdk/examples/hello data/plugins/astrbot_plugin_hello
```

重启 Core（或在 WebUI 重载插件），WebChat 里发送：

```
/hello
```

默认应收到 `Hello, <你的名字>!`。使用支持 `config.schema.json` 的 Core 时，
在 WebUI 中将示例插件的 `greeting` 改为 `Hi` 并保存。再次发送 `/hello`，
应收到 `Hi, <你的名字>!`。

SDK 插件的判定依据是 `metadata.yaml`：

```yaml
schema_version: 2
runtime:
  api: sdk
  entrypoint: main:HelloPlugin
```

## 6. 本地 Runner 的依赖环境

Core 在启动或全量重载时为本地 SDK 插件[自动分组](./plugin-runtime-model.md#本地-runner-分组)。
同组插件共用 `data/sdk_runner_venvs/<指纹>` 下的虚拟环境。独立运行的插件使用
`data/plugin_venvs/<插件目录名>/<指纹>`。未指定 SDK 版本时，Core 默认安装与自身使用的版本一致的 SDK。
如需[指定 SDK 包版本](./metadata-v2.md#选择-sdk-包版本)，请在插件的依赖文件中声明。

插件环境不继承 Core 的 `site-packages`。如果旧版插件曾直接导入 Core 环境中的第三方包，
请先将这些包补到插件的依赖文件中，再重载插件。
首次安装时需要从可用包源获取缓存中缺少的依赖。需要镜像源时，设置 `UV_INDEX_URL` 或
`PIP_INDEX_URL` 环境变量后重启 Core。依赖指纹不变时会复用已有环境。

测试时比较各插件的进程号和 `sys.prefix`。同组成员应使用同一进程和环境。
单独重载其中一个插件后，它应在独立进程中运行，其他成员的进程号保持不变。

## 7. 外部 WebSocket Runner

这一步可选。先在同一台机器上用两个终端测试。若已执行第 5 节，请在停止 Core 后把
`data/plugins/astrbot_plugin_hello` 移到插件目录外，避免重复加载 Hello。

如果希望由 Core 主动连接 Runner，在 SDK 仓库根目录执行下方命令。然后在 Core 的**安装插件 → 远程插件**中输入 `ws://127.0.0.1:6196`，核对清单并确认授权。未设置令牌时仅限可信的本机环境使用。

```bash
uv run python -m astrbot_plugin.runtime --ws-listen 127.0.0.1:6196 --plugin-root examples/hello
```

如果希望由 Runner 主动连接 Core，可以在 WebUI 获取令牌并按提示启动 Runner，也可以手动配置。

1. 在 Core 的 `data/config/sdk_bridge_external.json` 中按
   [Hello 登记示例](./transport-websocket.md#host-wiring-core)配置外部插件。
   用 `openssl rand -hex 32` 生成独立令牌并替换示例中的占位值。
2. 在 AstrBot 根目录执行 `uv run --no-sync main.py`，等待日志出现
   `SDK bridge external listener on 127.0.0.1:6195`。
3. 在另一个 Bash 终端进入 SDK 仓库根目录，先执行 `read -rs TOKEN`，粘贴同一令牌并回车。
   再运行以下命令启动 Runner。

```bash
ASTRBOT_RUNNER_TOKEN="${TOKEN:?请先设置 TOKEN}" uv run python -m astrbot_plugin.runtime \
  --ws ws://127.0.0.1:6195 --plugin-root examples/hello
```

保持两个进程运行，在 WebChat 发送 `/hello`，应收到与第 5 节相同的问候。
若握手返回 HTTP 401，检查令牌是否与 Core 登记的值一致。

如需在 WebUI 编辑配置，可在启动 Core 前将 Hello 的 `config.schema.json` 复制到
Core 的 `data/config/` 下，并在登记项中填写相对该目录的 `config_schema_path`。
指定的文件必须存在。配置值保存在 `data/config/astrbot_plugin_hello_sdk_config.json`。
仅当该文件尚未建立时，Core 才会导入登记项的内联 `config`。

`127.0.0.1` 仅支持本机直连。跨机测试时，请设置令牌并在监听端用
[反向代理终止 TLS](./transport-websocket.md#authentication)，让发起连接的一方使用代理的 `wss://` 地址。

## 8. 常见问题

| 现象 | 排查 |
|---|---|
| SDK 包版本警告 | 系统会继续尝试加载。在插件详情中对照 Runner 实际版本和 Core 支持的 SDK 版本范围 |
| 握手版本校验失败 | 检查[必填版本字段](./protocol-v1.md#版本兼容性)及格式，并确认 Host 和 Runner 均支持 RPC v1 |
| `initialize plugin metadata is invalid` | 检查 Runner 返回的插件 ID、名称、版本和清单格式版本 |
| 插件加载后未出现在列表 | 在 Core 日志中搜索 `Failed to load plugin` 和插件目录名，查看对应的 traceback |
| 依赖装不上 / 建 venv 失败 | 检查网络与 `UV_INDEX_URL`，按第 6 节检查对应的虚拟环境后重载 |
| 禁用插件重启后又自动启用 | 早期 bug 已修；如复现请反馈 |

日志关键词：`sdk_bridge`、`Plugin Runner`。

## 9. 反馈方式

反馈时请带上：

1. 插件名 + 来源（链接）
2. Runner 连接方式（stdio / WebSocket）
3. Core 日志中相关 traceback（`Failed to load ...` 或 `Star sdk_bridge... handle error`）
4. 复现步骤（发了什么指令/点了什么）

## 10. 测试清单（建议）

- [ ] hello 示例插件：`/hello` 正常回复
- [ ] 插件禁用 → 重启 → 仍是禁用
- [ ] 插件卡片显示 icon / 描述 / tool 列表 / 配置页
- [ ] 有 views 的插件（如 meme_manager）：页面能打开、资源加载正常
- [ ] 未声明依赖的 Hello 插件所在的 Runner 上报的 SDK 版本与 Core 一致
- [ ] 仅在 Core 环境中安装的第三方包无法直接导入，插件声明依赖并重载后可用
- [ ] 组进程崩溃后，Core 与其他组仍可响应，同组插件自动重启
