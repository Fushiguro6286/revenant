"""Anti-rigging (ZOO-3.1, PROP-ZOO-3): inference code must never import from or read devices/.

Sealed ground truth lives in devices/ghostcorp/sealed and only the scoring harness may read it.
"""

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GUARDED = [ROOT / "packages" / "necro" / "src", ROOT / "services"]
FORBIDDEN_PATH = re.compile(r"""devices[/\\]|['"]devices['"]|ghostcorp[/\\]sealed|\bsealed[/\\]""")


def python_files() -> list[Path]:
    return [p for d in GUARDED if d.exists() for p in d.rglob("*.py") if ".venv" not in p.parts]


def offences(path: Path) -> list[str]:
    tree = ast.parse(path.read_text("utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [
                a.name for a in node.names if a.name.split(".")[0] in {"devices", "ghostcorp"}
            ]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in {"devices", "ghostcorp"}:
                found.append(node.module)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and FORBIDDEN_PATH.search(node.value)
        ):
            found.append(repr(node.value))
    return found


@pytest.mark.prop("PROP-ZOO-3")
def test_inference_never_touches_devices() -> None:
    bad = {str(p.relative_to(ROOT)): o for p in python_files() if (o := offences(p))}
    assert not bad, f"inference code references devices/: {bad}"


def test_detector_catches_violations(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text(
        "from devices.ghostcorp import truth\nopen('devices/ghostcorp/sealed/7.json')\n", "utf-8"
    )
    assert len(offences(sample)) == 2
