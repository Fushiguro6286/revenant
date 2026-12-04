"""Jinja2 environment, `lit()` filter and minimal deterministic generation."""

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import jinja2
from pydantic import BaseModel

from necro.contracts.grave import GraveModel


def lit(value: Any) -> str:
    """Return a Python literal for a JSON-decoded value (sorted dict keys, repr-based).

    Only None, bool, int, float, str, list/tuple and dict are accepted; anything else
    raises TypeError, so no object can smuggle code into the output.
    """
    if isinstance(value, BaseModel):
        return lit(value.model_dump(mode="json"))
    if value is None or isinstance(value, bool | int | float | str):
        return repr(value)
    if isinstance(value, list | tuple):
        return "[" + ", ".join(lit(v) for v in value) + "]"
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str):
                raise TypeError(f"lit(): dict keys must be str, got {type(k).__name__}")
        return "{" + ", ".join(f"{lit(k)}: {lit(value[k])}" for k in sorted(value)) + "}"
    raise TypeError(f"lit(): unsupported type {type(value).__name__}")


def _sort_by(items: Iterable[Any], attribute: str) -> list[Any]:
    """Deterministic iteration: sort objects or mappings by an attribute/key."""

    def key(item: Any) -> Any:
        return item[attribute] if isinstance(item, dict) else getattr(item, attribute)

    return sorted(items, key=key)


def _sorted_items(mapping: dict[str, Any]) -> list[tuple[str, Any]]:
    return [(k, mapping[k]) for k in sorted(mapping)]


def make_env() -> jinja2.Environment:
    """Environment for Python output: no autoescape, strict, `lit` filter, sorted helpers."""
    env = jinja2.Environment(  # nosec B701 - renders Python source, not HTML; values go through lit()
        loader=jinja2.PackageLoader("necro.codegen", "templates"),
        autoescape=False,  # noqa: S701 - Python source, not HTML; values go through lit()
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["lit"] = lit
    env.filters["sort_by"] = _sort_by
    env.filters["sorted_items"] = _sorted_items
    return env


def generate(grave: GraveModel, out_dir: Path) -> list[Path]:
    """Render the generated package into out_dir; returns files in sorted order."""
    from necro.codegen.mqtt import build_mqtt_plan  # late imports: plans use lit()
    from necro.codegen.server import build_server_plan

    env = make_env()
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "app.py": env.get_template("app.py.j2").render(plan=build_server_plan(grave)),
        "grave_data.py": env.get_template("grave_data.py.j2").render(grave=grave),
    }
    mqtt_plan = build_mqtt_plan(grave)
    if mqtt_plan.endpoints or grave.relays:  # relays need the shared connection (GEN-1.7)
        outputs["mqtt.py"] = env.get_template("mqtt.py.j2").render(plan=mqtt_plan)
    from necro.codegen.ha import build_ha_plan

    ha_plan = build_ha_plan(grave)
    if ha_plan is not None:
        outputs["ha_bridge.py"] = env.get_template("ha_bridge.py.j2").render(plan=ha_plan)
    written: list[Path] = []
    for name in sorted(outputs):
        target = out_dir / name
        target.write_bytes(outputs[name].encode("utf-8"))  # bytes: no newline translation
        written.append(target)
    return written
