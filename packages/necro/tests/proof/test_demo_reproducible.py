"""PROP-POL-4: two runs under the demo profile give the same proof.json except time fields.

Each run is a real `pytest` subprocess that uses the Proof of Life plugin on a small
property suite (one passing and one failing property, so shrinking is exercised).

**Validates: Requirements POL-6.1, POL-6.2**
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

CONTEXT = {
    "recipe_id": "ghostcorp-specterbulb",
    "requirements": {"REQ-HB-1": "heartbeat", "REQ-CMD-1": "command"},
    "observed": {"heartbeat": ["seq", "rssi"]},
}

CONFTEST = """\
import os

from necro.proof.profiles import load_profile

load_profile(os.environ)
"""

SUITE = """\
import pytest
from hypothesis import given, strategies as st


@pytest.mark.requirement("REQ-HB-1")
@given(st.lists(st.integers(), max_size=20))
def test_passes(xs):
    assert len(xs) <= 20


@pytest.mark.requirement("REQ-CMD-1")
@given(st.integers(min_value=0, max_value=1000), st.text(max_size=5))
def test_fails(x, s):
    assert x < {threshold}
"""

VOLATILE = {"generated_at", "duration_ms"}


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in VOLATILE}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def _run_demo(threshold: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "conftest.py").write_text(CONFTEST, encoding="utf-8")
        (root / "test_suite.py").write_text(SUITE.format(threshold=threshold), encoding="utf-8")
        (root / "context.json").write_text(json.dumps(CONTEXT), encoding="utf-8")
        out = root / "out"
        env = {**os.environ, "HYPOTHESIS_PROFILE": "demo"}
        env.pop("PYTEST_ADDOPTS", None)
        subprocess.run(  # noqa: S603  (fixed argv, no captured data)
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "necro.proof.plugin",
                "-p",
                "no:cacheprovider",
                "--proof-context",
                str(root / "context.json"),
                "--proof-out",
                str(out),
                "-q",
                str(root / "test_suite.py"),
            ],
            cwd=root,
            env=env,
            check=False,  # the failing property makes pytest exit 1 by design
            capture_output=True,
        )
        data: dict[str, Any] = json.loads((out / "proof.json").read_text(encoding="utf-8"))
        return data


@pytest.mark.prop("PROP-POL-4")
@settings(max_examples=3, deadline=None)
@given(threshold=st.integers(min_value=1, max_value=500))
def test_demo_runs_are_reproducible(threshold: int) -> None:
    """Two demo-profile runs produce identical proof.json apart from timestamps and durations."""
    first = _run_demo(threshold)
    second = _run_demo(threshold)
    assert first["hypothesis_profile"] == "demo"
    assert first["summary"] == {"passed": 1, "total": 2}
    assert _strip(first) == _strip(second)
