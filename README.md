# AstrBot Plugin SDK

Use `astrbot-plugin-sdk` to build plugins that run in a local or remote AstrBot Runner.
Import the Python API from `astrbot_plugin`.

```python
from astrbot_plugin import MessageEvent, Star, on


class Hello(Star):
    @on.command("hello")
    async def hello(self, event: MessageEvent):
        yield event.plain_result("Hello!")
```

The package ships inline Python types. Select the interpreter that has the
SDK installed in your editor and annotate injected parameters to get member
completion inside handlers. This example uses the `llm.observe` capability.

```python
from astrbot_plugin import Star, hooks


class Inspector(Star):
    @hooks.llm_request()
    async def inspect_request(self, request: hooks.LLMRequest) -> None:
        message = request.input
        self.logger.debug("Received %s input", message.role)
        if isinstance(message.content, tuple):
            for part in message.content:
                if part.type == "text":
                    self.logger.debug("Received %d text characters", len(part.text))
```

Follow `self.context.models.chat` to the
[public service protocols](./src/astrbot_plugin/services/contracts.py) for
method signatures and documentation. You can also use these protocols to
[test a plugin helper with a local fake](./docs/capabilities-v1.md#在本地测试服务调用).

See [the plugin type checks](./tests/typing/plugin.py) for typed hook, tool,
streaming and Agent examples.

This alpha requires Python 3.12+. Local Runners use virtual environments that
do not inherit Core's site-packages. By default, Core installs its own version
of `astrbot-plugin-sdk` in each environment, including the one used by the
[Hello plugin](https://github.com/AstrBotDevs/astrbot-plugin-sdk/tree/main/examples/hello).

At startup, Core [automatically groups compatible local plugins](./docs/plugin-runtime-model.md#本地-runner-分组)
with basic capabilities into a shared process and virtual environment. Plugins
that declare special or unknown capabilities run separately. Each member retains
its own SDK session and grants. Members share Python state and the event loop,
so only run code you trust and test each plugin individually as well.

Declare the third-party packages your plugin imports in the `dependencies`
list under `[project]` in `pyproject.toml`. Core reads `requirements.txt`
only if that list is absent or empty. To select a specific SDK version,
include a requirement such as `astrbot-plugin-sdk==0.0.1a1`. The first installation
needs access to any packages missing from the local cache. External Runner
operators manage their own environments.

During the handshake, the Runner reports the SDK version it loaded. If the
version falls outside Core's supported range, Core logs a warning and continues
loading. The handshake requires valid version fields and a common RPC protocol
version.

The current minimum implementation includes:

- `metadata.yaml` v2 parsing;
- immutable message and event DTOs;
- `Star`, `on.command`, `on.message`, and lifecycle registration;
- plugin entrypoint loading;
- coroutine and async-generator handler invocation;
- protocol v1 frames and SDK DTO codecs;
- dedicated and shared stdio Runners with a Host client;
- bidirectional Peer requests with connection-bound capability grants;
- cross-process yield/ack flow control;
- `ctx.storage` (Host-held plugin KV) and `ctx.messages.send` services;
- `ctx.conversations` (conversation.read/write) with a generic dataclass
  protocol codec;
- `ctx.assets` (assets.transfer) with chunked upload/download and automatic
  upload of local media sources before results cross the protocol;
- a segment codec registry with forward-compatible downgrading of unknown
  segment types (Face and Forward included);
- `on.message` handlers (message.receive) with host-side filter compilation
  (message types, platforms, roles, regex);
- `ctx.plugins` (plugin.inspect) and `ctx.t2i` (render.image) services;
- `on.tool` static LLM tools and `ctx.tools` dynamic tool registration
  (llm.tool.register) with annotation-derived parameter schemas;
- [`await ctx.models.chat()`](./docs/capabilities-v1.md#模型调用) for a complete
  reply or an async stream (`streaming=True`). Both support tools and use the
  `models.chat` capability.
- `ctx.models.current_provider()` and `list_providers()` read public provider
  metadata with the default `models.inspect` grant. Inference requires its own
  [model capability](./docs/capabilities-v1.md#模型与-agent).
- `ctx.models` also handles embeddings, reranking, speech recognition and synthesis.
- `ctx.models.decision` offers `ask()` for batches of questions and
  `choose()` or `yes_no()` for a single question. All three use `models.decision`.
- `ctx.agent.run_turn()` for the configured chat Agent and
  [`ctx.agent.create()`](./docs/plugin-api-v1.md#独立-agent) for an independent
  Agent with its own provider, instructions, tools and optional saved history.
  Both use the `agent.run` capability;
- `hooks.*` Pipeline hooks with write-tracked in-place DTO modification and
  modify-capability-gated write application (12 stages including lifecycle
  and error notification hooks);
- command parameter schema in the Runner handshake;
- an AstrBot Core bridge (`astrbot.core.star.sdk_bridge`) that loads SDK
  plugins into the real Pipeline with command matching, typed arguments,
  yield/ack semantics, and Host capability dispatch.

The Runner supports local stdio and external WebSocket connections. SDK plugins
use metadata schema v2 and a `Star` entry point.

## SDK development

Run `uv run --locked pre-commit install` once per clone. On each commit, Ruff
fixes lint issues and formats staged Python files. Review and stage any changes
before retrying the commit. To run the hooks on all tracked files, use
`uv run --locked pre-commit run --all-files`.

Pyright checks the SDK and examples in standard mode and `tests/typing` in
strict mode. Run the same checks as CI from the repository root.

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pyright
uv run --locked pyright --verifytypes astrbot_plugin
uv run --locked --extra test pytest -q
```

### Publishing a release

Maintainers must configure the `PYPI_TOKEN` Actions secret for
`astrbot-plugin-sdk` before the first release. For custom release notes, include
`changelogs/vX.Y.Z.md` in the commit to release.

Push a new stable version tag on the intended commit. For example, to release
`0.12.3` from the current commit, run

```sh
git tag v0.12.3
git push origin v0.12.3
```

The [release workflow](.github/workflows/release.yml) sets both the package and
Runner versions from the tag in the build checkout, without committing changes.
It runs the tests, verifies the installed wheel, attaches the wheel and source
distribution to the GitHub Release, then uploads the same files to PyPI.
If an upload fails, rerun the failed job to reuse the original build.
