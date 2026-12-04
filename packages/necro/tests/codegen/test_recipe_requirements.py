"""GEN-4.3: the recipe's requirements list covers every third-party import of the server.

The generated server's runtime dependencies are fastapi, uvicorn, aiomqtt and pydantic. The
workspace provides them (root `dev` group) so the proof harness can run the generated server.
**Validates: Requirements GEN-4.3, GEN-4.1**
"""

import ast
import importlib.metadata
import re
import sys
from pathlib import Path

from test_relay import relay_grave

REQUIRED = {"fastapi", "uvicorn", "pydantic", "aiomqtt"}
#: Generated modules that sit beside each other in the server folder.
LOCAL = {"app", "mqtt", "grave_data", "ha_bridge"}


def _names(requirements: str) -> set[str]:
    return {
        re.split(r"[<>=!~\[ ;]", line.strip(), maxsplit=1)[0].lower()
        for line in requirements.splitlines()
        if line.strip() and not line.startswith("#")
    }


def test_requirements_list_the_runtime_dependencies(tmp_path: Path) -> None:
    from necro.codegen.recipe import package_recipe

    root = package_recipe(relay_grave(), tmp_path)
    listed = _names((root / "server" / "requirements.txt").read_text("utf-8"))
    assert listed >= REQUIRED


def test_every_third_party_import_is_listed(tmp_path: Path) -> None:
    from necro.codegen.recipe import package_recipe

    root = package_recipe(relay_grave(), tmp_path)
    listed = _names((root / "server" / "requirements.txt").read_text("utf-8"))
    imported: set[str] = set()
    for source in sorted((root / "server").glob("*.py")):
        for node in ast.walk(ast.parse(source.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
    third_party = imported - set(sys.stdlib_module_names) - LOCAL
    assert third_party, "expected the generated server to import third-party packages"
    assert {n.lower() for n in third_party} <= listed


def test_workspace_provides_the_runtime_dependencies() -> None:
    """The proof harness runs the generated server, so each dependency must be installed."""
    for name in sorted(REQUIRED):
        assert importlib.metadata.version(name)
