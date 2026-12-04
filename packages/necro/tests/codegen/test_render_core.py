"""PROP-GEN-1 / PROP-GEN-2: safe, deterministic rendering core. Spec: necromancer-codegen.

Written ahead of the implementation (task 1.1): these fail until `necro.codegen` exists (1.2).
Assumed API: `necro.codegen.make_env()` -> jinja2.Environment with a `lit` filter,
`necro.codegen.lit(value) -> str`, and `necro.codegen.generate(grave, out_dir) -> list[Path]`.

**Validates: Requirements GEN-2.2, GEN-1.4**
"""

import ast
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel

FORBIDDEN_NAMES = {"eval", "exec", "compile", "__import__", "subprocess"}

ADVERSARIAL = [
    "'",
    '"',
    "'''",
    '"""',
    "\\",
    "a\nb",
    "a\r\nb",
    "{{ 7*7 }}",
    "{% for x in y %}{% endfor %}",
    "{# c #}",
    "{{ ''.__class__.__mro__ }}",
    "__import__('os').system('id')",
    "'); import os; os.system('x') #",
    '"""\nimport subprocess\n"""',
    "f'{1+1}'",
    "\x00",
    "\u2028",
    "%s %(x)s {0}",
]

adv_text = st.one_of(
    st.sampled_from(ADVERSARIAL),
    st.text(
        alphabet=st.characters(blacklist_categories=("Cs",)),  # type: ignore[arg-type]
        max_size=30,
    ),
    st.builds(
        lambda a, b, c: a + b + c,
        st.sampled_from(ADVERSARIAL),
        st.text(max_size=5),
        st.sampled_from(ADVERSARIAL),
    ),
)

json_values: st.SearchStrategy[Any] = st.recursive(
    st.one_of(
        st.none(),
        st.booleans(),
        st.integers(),
        st.floats(allow_nan=False, allow_infinity=False),
        adv_text,
    ),
    lambda inner: st.one_of(
        st.lists(inner, max_size=4),
        st.dictionaries(adv_text, inner, max_size=4),
    ),
    max_leaves=10,
)


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}


def _grave(path: str, key: str, topic: str, const: str) -> GraveModel:
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "ghostcorp", "model": "specterbulb", "label": "SpecterBulb"},
            "mode": "pre-mortem",
            "transports": ["mqtt"],
            "endpoints": [
                {
                    "id": "ep1",
                    "transport": "mqtt",
                    "template": topic,
                    "provenance": _prov(),
                }
            ],
            "message_types": [
                {
                    "id": "mt_req",
                    "endpoint_id": "ep1",
                    "direction": "device->cloud",
                    "key_set": [key],
                    "body_schema": {"type": "object"},
                    "sample_count": 1,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_resp",
                    "endpoint_id": "ep1",
                    "direction": "cloud->device",
                    "key_set": [key],
                    "body_schema": {"type": "object"},
                    "sample_count": 1,
                    "provenance": _prov(),
                },
            ],
            "response_rules": [
                {
                    "request_type": "mt_req",
                    "response_type": "mt_resp",
                    "fields": [
                        {
                            "kind": "constant",
                            "path": path,
                            "value": const,
                            "provenance": _prov(),
                        }
                    ],
                }
            ],
            "state_vars": [],
            "timing": {},
            "split": {
                "train_events": 1,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


def _forbidden_uses(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in FORBIDDEN_NAMES:
                found.append(f.id)
            if isinstance(f, ast.Attribute) and f.attr == "system":
                found.append("os.system")
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            found.append(node.id)
        if isinstance(node, ast.Import) and any(
            a.name.split(".")[0] == "subprocess" for a in node.names
        ):
            found.append("import subprocess")
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "subprocess":
            found.append("from subprocess")
    return found


def _str_constants(tree: ast.AST) -> set[str]:
    return {
        n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }


@pytest.mark.prop("PROP-GEN-1")
@given(value=json_values)
def test_lit_round_trips_and_is_inert(value: Any) -> None:
    """Any JSON value emitted by lit() round-trips through ast.literal_eval and calls nothing."""
    from necro.codegen import lit

    src = lit(value)
    assert ast.literal_eval(src) == value
    tree = ast.parse(src, mode="eval")
    assert _forbidden_uses(tree) == []


@pytest.mark.prop("PROP-GEN-1")
@given(value=json_values)
def test_lit_filter_in_env_round_trips_without_template_injection(value: Any) -> None:
    """Any value rendered through the env lit filter parses, is inert and round-trips."""
    from necro.codegen import make_env

    env = make_env()
    out = env.from_string("X = {{ v | lit }}\n").render(v=value)
    tree = ast.parse(out)
    assert _forbidden_uses(tree) == []
    assert ast.literal_eval(out.removeprefix("X = ")) == value


@pytest.mark.prop("PROP-GEN-1")
def test_rendered_values_are_not_re_evaluated_as_templates() -> None:
    """Jinja syntax inside a captured value is emitted verbatim, never evaluated."""
    from necro.codegen import make_env

    out = make_env().from_string("X = {{ v | lit }}").render(v="{{ 7*7 }}")
    assert ast.literal_eval(out.removeprefix("X = ")) == "{{ 7*7 }}"
    assert "49" not in out


@pytest.mark.prop("PROP-GEN-1")
@settings(deadline=None, max_examples=25)
@given(path=adv_text, key=adv_text, topic=adv_text, const=adv_text)
def test_generated_source_is_safe_and_values_round_trip(
    path: str, key: str, topic: str, const: str
) -> None:
    """Generated sources parse, call nothing dangerous, and hold every captured string verbatim."""
    from necro.codegen import generate

    grave = _grave(path, key, topic, const)
    with tempfile.TemporaryDirectory() as d:
        files = generate(grave, Path(d))
        py_files = [f for f in files if f.suffix == ".py"]
        assert py_files, "generate() must emit Python sources"
        consts: set[str] = set()
        for f in py_files:
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
            assert _forbidden_uses(tree) == [], f.name
            consts |= _str_constants(tree)
    for captured in (path, key, topic, const):
        assert captured in consts


def _snapshot(root: Path, files: list[Path]) -> dict[str, bytes]:
    return {str(f.relative_to(root)): f.read_bytes() for f in sorted(files)}


@pytest.mark.prop("PROP-GEN-2")
@settings(deadline=None, max_examples=25)
@given(path=adv_text, key=adv_text, topic=adv_text, const=adv_text)
def test_generate_twice_is_byte_identical(path: str, key: str, topic: str, const: str) -> None:
    """Generating twice from the same Grave Model yields byte-identical files."""
    from necro.codegen import generate

    grave = _grave(path, key, topic, const)
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        fa = generate(grave, Path(a))
        fb = generate(grave, Path(b))
        assert _snapshot(Path(a), fa) == _snapshot(Path(b), fb)


@pytest.mark.prop("PROP-GEN-2")
@given(value=json_values)
def test_lit_is_deterministic_and_key_order_independent(value: Any) -> None:
    """lit() output is a pure function of the value, independent of dict insertion order."""
    from necro.codegen import lit

    assert lit(value) == lit(value)
    if isinstance(value, dict):
        reordered = dict(reversed(list(value.items())))
        assert lit(reordered) == lit(value)


def _relay_grave(
    http_path: str, topic: str, param_key: str, param_val: str, field_path: str, const: str
) -> GraveModel:
    """A Grave Model whose relay carries hostile strings in every captured position."""

    def mt(mid: str, ep: str, direction: str) -> dict[str, Any]:
        return {
            "id": mid,
            "endpoint_id": ep,
            "direction": direction,
            "key_set": ["k"],
            "body_schema": {"type": "object"},
            "sample_count": 1,
            "provenance": _prov(),
        }

    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "ghostcorp", "model": "specterbulb", "label": "SpecterBulb"},
            "mode": "pre-mortem",
            "transports": ["http", "mqtt"],
            "endpoints": [
                {
                    "id": "ep_http",
                    "transport": "http",
                    "template": http_path,
                    "method": "POST",
                    "provenance": _prov(),
                },
                {"id": "ep_mqtt", "transport": "mqtt", "template": topic, "provenance": _prov()},
            ],
            "message_types": [
                mt("mt_http", "ep_http", "app->cloud"),
                mt("mt_mqtt", "ep_mqtt", "cloud->device"),
            ],
            "response_rules": [],
            "relays": [
                {
                    "id": "relay-1",
                    "http_type": "mt_http",
                    "mqtt_type": "mt_mqtt",
                    "param_map": {param_key: param_val},
                    "fields": [
                        {
                            "kind": "constant",
                            "path": field_path,
                            "value": const,
                            "provenance": _prov(),
                        },
                        {
                            "kind": "echo",
                            "path": "payload.echo",
                            "source": "request.path." + param_key,
                            "provenance": _prov(),
                        },
                    ],
                    "provenance": _prov(),
                }
            ],
            "state_vars": [],
            "timing": {},
            "split": {
                "train_events": 1,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


#: Templates that make the relay actually render: topic params covered by the param map.
_relay_args = st.tuples(
    st.one_of(adv_text, st.builds(lambda a: f"/{a}/{{serial}}/x", adv_text)),
    st.one_of(adv_text, st.builds(lambda a: f"{a}/{{serial}}/cmd", adv_text)),
    st.one_of(adv_text, st.just("serial")),
    st.one_of(adv_text, st.just("serial")),
    adv_text,
    adv_text,
)


@pytest.mark.prop("PROP-GEN-1")
@settings(deadline=None, max_examples=40)
@given(args=_relay_args)
def test_relay_sources_are_safe_and_captured_strings_round_trip(
    args: tuple[str, str, str, str, str, str],
) -> None:
    """Relay topics, param names, field paths and constants never become executable code."""
    from necro.codegen import generate

    http_path, topic, param_key, param_val, field_path, const = args
    with tempfile.TemporaryDirectory() as d:
        files = generate(_relay_grave(*args), Path(d))
        assert {f.name for f in files} >= {"app.py", "mqtt.py"}
        consts: set[str] = set()
        for f in files:
            if f.suffix != ".py":
                continue
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
            assert _forbidden_uses(tree) == [], f.name
            consts |= _str_constants(tree)
    assert const in consts
    # A relay renders only if param_map supplies every topic parameter; its literal segments
    # are then emitted one by one through lit().
    segments = topic.split("/")
    params = {s[1:-1] for s in segments if re.fullmatch(r"\{[A-Za-z_][A-Za-z0-9_]*\}", s)}
    if params <= {param_val}:
        for segment in segments:
            if segment[1:-1] not in params or not segment.startswith("{"):
                assert segment in consts


@pytest.mark.prop("PROP-GEN-2")
@settings(deadline=None, max_examples=25)
@given(args=_relay_args)
def test_relay_generation_is_byte_identical(args: tuple[str, str, str, str, str, str]) -> None:
    """Generating a Grave Model with relays twice yields byte-identical files."""
    from necro.codegen import generate

    grave = _relay_grave(*args)
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        fa = generate(grave, Path(a))
        fb = generate(grave, Path(b))
        assert _snapshot(Path(a), fa) == _snapshot(Path(b), fb)
