"""GEN-1.3: an `unknown` rule becomes the most recent train value the Grave Model holds.

Decipher records train values as `enum` (sorted) and nests objects under `properties`, so the
fallback must read both. Found by the POL-3.1 device loop: the register token came back `null`.
"""

from typing import Any

from necro.codegen.server import _schema_last_value


def _schema(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": sorted(props)}


def test_enum_gives_its_last_entry() -> None:
    schema = _schema({"tok": {"type": "string", "enum": ["<TOKEN_1>", "<TOKEN_2>"]}})
    assert _schema_last_value(schema, ["tok"]) == "<TOKEN_2>"


def test_nested_object_is_built_from_its_properties() -> None:
    inner = _schema({"b": {"type": "integer", "enum": [3, 5]}, "a": {"const": "x"}})
    schema = _schema({"wrap": inner})
    assert _schema_last_value(schema, ["wrap"]) == {"a": "x", "b": 5}


def test_examples_and_const_keep_precedence_over_enum() -> None:
    schema = _schema(
        {
            "e": {"enum": [1, 2], "examples": [9, 7]},
            "c": {"enum": [1, 2], "const": 4},
        }
    )
    assert _schema_last_value(schema, ["e"]) == 7
    assert _schema_last_value(schema, ["c"]) == 4


def test_no_recorded_value_is_none() -> None:
    schema = _schema({"s": {"type": "string"}})
    assert _schema_last_value(schema, ["s"]) is None
    assert _schema_last_value(schema, ["missing"]) is None
