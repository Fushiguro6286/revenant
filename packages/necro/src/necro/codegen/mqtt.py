"""Plan for the generated MQTT component (GEN-1.2, GEN-1.3).

Same rules as the HTTP plan: every captured value goes through `lit()`, iteration is sorted,
derived expressions come from the parsed AST. Rule rendering is shared with `server.py`.
"""

import re
from dataclasses import dataclass, field

from necro.codegen.render import lit
from necro.codegen.server import ModelField, _rule_lines, _variant_fields
from necro.contracts.grave import GraveModel

_PARAM = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

Segments = list[list[object]]  # [[is_param, text], ...]


def topic_segments(template: str) -> Segments:
    """Split a topic template; a segment that is exactly `{name}` is a parameter."""
    out: Segments = []
    for seg in template.split("/"):
        m = _PARAM.fullmatch(seg)
        out.append([True, m.group(1)] if m else [False, seg])
    return out


def uses_mqtt(grave: GraveModel) -> bool:
    """True when the server needs the MQTT component: it handles device topics or relays."""
    return bool(build_mqtt_plan(grave).endpoints) or bool(grave.relays)


@dataclass
class MqttVariant:
    index: int
    extra: str
    fields: list[ModelField] = field(default_factory=list)
    state_sets: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    response_segments: Segments | None = None


@dataclass
class MqttEndpointPlan:
    index: int
    segments: Segments
    variants: list[MqttVariant] = field(default_factory=list)


@dataclass
class MqttPlan:
    device_label: str
    endpoints: list[MqttEndpointPlan] = field(default_factory=list)


def build_mqtt_plan(grave: GraveModel) -> MqttPlan:
    plan = MqttPlan(device_label=grave.device.label)
    mts = {m.id: m for m in sorted(grave.message_types, key=lambda m: m.id)}
    eps = {e.id: e for e in grave.endpoints}
    mqtt_eps = sorted((e for e in grave.endpoints if e.transport == "mqtt"), key=lambda e: e.id)
    for i, ep in enumerate(mqtt_eps):
        eplan = MqttEndpointPlan(index=i, segments=topic_segments(ep.template))
        requests = [
            m for m in mts.values() if m.endpoint_id == ep.id and m.direction == "device->cloud"
        ]
        if not requests:
            continue
        for j, mt in enumerate(requests):
            fields, strict_extra = _variant_fields(mt)
            extra = "forbid" if strict_extra else "allow"
            variant = MqttVariant(index=j, extra=extra, fields=fields)
            for var in sorted(grave.state_vars, key=lambda v: v.name):
                for ref in sorted(var.set_by, key=lambda r: (r.message_type, r.path)):
                    parts = ref.path.split(".")
                    if ref.message_type == mt.id and parts[0] in ("body", "payload") and parts[1:]:
                        variant.state_sets.append(
                            f"_set_state(state, {lit(var.name)}, req_body, {lit(parts[1:])})"
                        )
            rules = [r for r in grave.response_rules if r.request_type == mt.id]
            for rr in rules[:1]:
                response = mts.get(rr.response_type)
                target = eps.get(response.endpoint_id) if response is not None else None
                if target is not None and target.transport == "mqtt":
                    variant.response_segments = topic_segments(target.template)
                for k, rule in enumerate(sorted(rr.fields, key=lambda f: f.path)):
                    variant.rules.extend(_rule_lines(rule, k, response, "mqtt"))
            eplan.variants.append(variant)
        plan.endpoints.append(eplan)
    # Re-index so handler names are dense and stable.
    for n, e in enumerate(plan.endpoints):
        e.index = n
    return plan
