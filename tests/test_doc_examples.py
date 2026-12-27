"""Check the examples published from SDK docstrings without calling a Host."""

import ast
import inspect
import re
import textwrap
from pathlib import Path

from astrbot_plugin.services import contracts

_PYTHON_BLOCK = re.compile(r"^ *```python\n(.*?)^ *```$", re.MULTILINE | re.DOTALL)


def test_public_service_methods_have_examples() -> None:
    for service in contracts.__all__:
        for name, method in vars(getattr(contracts, service)).items():
            if name.startswith("_") or not inspect.isfunction(method):
                continue
            examples = (inspect.getdoc(method) or "").partition("Examples:\n")[2]
            assert _PYTHON_BLOCK.search(examples), f"{service}.{name}"


def test_python_examples_compile() -> None:
    root = Path(__file__).parents[1] / "src" / "astrbot_plugin"
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        # Include attribute docstrings such as lifecycle.startup.
        for node in ast.walk(tree):
            if not isinstance(node, ast.Expr) or not isinstance(
                node.value, ast.Constant
            ):
                continue
            doc = node.value.value
            if not isinstance(doc, str) or "Examples:\n" not in doc:
                continue
            location = f"{path.name}:{node.lineno}"
            blocks = _PYTHON_BLOCK.findall(doc)
            assert blocks and len(blocks) == doc.count("```python"), location
            for index, block in enumerate(blocks, 1):
                # Fragments may contain await, yield or return in a plugin handler.
                body = textwrap.indent(textwrap.dedent(block), "    ")
                compile(
                    f"async def example(self, event):\n{body}",
                    f"{location} example {index}",
                    "exec",
                )
