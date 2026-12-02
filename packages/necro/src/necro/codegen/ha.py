"""Plan for the generated Home Assistant discovery bridge (GEN-3.1, GEN-3.2).

Only runs when the Grave Model carries semantics with an entity type. Entity slugs and the
model slug are reduced to `[a-z0-9_]` here, so captured strings never become MQTT wildcards or
topic separators. Everything else reaches the template through `lit()`.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from necro.codegen.mqtt import topic_segments
from necro.contracts.grave import GraveModel

_CONTROLLABLE = {"light", "switch", "fan"}
_UNSAFE = re.compile(r"[^a-z0-9]+")


def slugify(text: str, fallback: str) -> str:
    slug = _UNSAFE.sub("_", text.lower()).strip("_")
    return slug or fallback


@dataclass
class HaPlan:
    device: dict[str, str]
    model_slug: str
    entities: list[dict[str, Any]] = field(default_factory=list)


def build_ha_plan(grave: GraveModel) -> HaPlan | None:
    sem = grave.semantics
    if sem is None or sem.ha_entity is None or not grave.state_vars:
        return None
    mts = {m.id: m for m in sorted(grave.message_types, key=lambda m: m.id)}
    eps = {e.id: e for e in grave.endpoints}
    commands = [
        m
        for m in mts.values()
        if m.direction == "cloud->device" and eps[m.endpoint_id].transport == "mqtt"
    ]
    plan = HaPlan(
        device={
            "name": grave.device.label,
            "model": grave.device.model,
            "manufacturer": grave.device.vendor,
        },
        model_slug=slugify(grave.device.model, "device"),
    )
    used: set[str] = set()
    for i, var in enumerate(sorted(grave.state_vars, key=lambda v: v.name)):
        slug = slugify(var.name, f"var{i}")
        if slug in used:
            slug = f"{slug}_{i}"
        used.add(slug)
        is_bool = var.json_type == "boolean"
        component: str
        if is_bool and sem.ha_entity in _CONTROLLABLE:
            component = sem.ha_entity
        elif is_bool:
            component = "binary_sensor"
        else:
            component = "sensor"
        command: dict[str, Any] | None = None
        if component in _CONTROLLABLE:
            keys = [var.name] + sorted({r.path.split(".")[-1] for r in var.set_by})
            for mt in commands:
                props = mt.body_schema.get("properties")
                key = next((k for k in keys if isinstance(props, dict) and k in props), None)
                if key is not None:
                    command = {
                        "segments": topic_segments(eps[mt.endpoint_id].template),
                        "field": key,
                    }
                    break
            if command is None:
                component = "sensor" if not is_bool else "binary_sensor"
        plan.entities.append(
            {
                "var": var.name,
                "slug": slug,
                "component": component,
                "json_type": var.json_type,
                "unit": sem.units.get(var.name),
                "command": command,
            }
        )
    return plan
