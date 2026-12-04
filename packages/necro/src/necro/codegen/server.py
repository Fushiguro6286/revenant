"""Plan for the generated FastAPI server (GEN-1.1, GEN-1.3, GEN-2.1).

The plan holds pre-rendered, inert Python source fragments. Every captured value is emitted
through `lit()`; derived expressions come from the parsed `Expr` AST (never the raw text).
Iteration is sorted so output is deterministic (PROP-GEN-2).
"""

import keyword
import re
from dataclasses import dataclass, field
from typing import Any

from necro.codegen.expr import BinOp, Expr, ExprError, Field, Num, parse, to_python
from necro.codegen.render import lit
from necro.contracts.grave import (
    ConstantRule,
    DerivedRule,
    EchoRule,
    FieldRule,
    GraveModel,
    MessageType,
    Relay,
    StateRule,
    UnknownRule,
    VolatileRule,
)

_SCALAR_TYPES = {
    "boolean": "StrictBool",
    "integer": "StrictInt",
    "number": "StrictInt | StrictFloat",
    "string": "StrictStr",
    "array": "list[Any]",
    "object": "dict[str, Any]",
}


@dataclass
class ModelField:
    alias: str
    type: str
    required: bool


@dataclass
class RelayPlan:
    """One HTTP-to-MQTT relay of a request variant (GEN-1.5, GEN-1.6)."""

    segments: list[list[object]]  # topic template: [[is_param, text], ...]
    params: dict[str, str]  # topic parameter -> request path parameter
    rules: list[str] = field(default_factory=list)  # lines building `relay_body`


@dataclass
class Variant:
    index: int
    extra: str
    fields: list[ModelField] = field(default_factory=list)
    state_sets: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    relays: list[RelayPlan] = field(default_factory=list)


@dataclass
class EndpointPlan:
    index: int
    path: str
    method: str
    variants: list[Variant] = field(default_factory=list)


@dataclass
class ServerPlan:
    device_label: str
    mqtt: bool = False  # app.py shares the MQTT component's connection and state (GEN-1.7)
    endpoints: list[EndpointPlan] = field(default_factory=list)


def _py_type(schema: Any) -> str:
    """Map a JSON-Schema fragment to a fixed vocabulary of strict pydantic types."""
    if not isinstance(schema, dict):
        return "Any"
    t = schema.get("type")
    names = (
        [t]
        if isinstance(t, str)
        else sorted(x for x in t if isinstance(x, str))
        if isinstance(t, list)
        else []
    )
    parts: list[str] = []
    for n in names:
        if n == "null":
            continue
        mapped = _SCALAR_TYPES.get(n)
        if mapped is None:
            return "Any"
        parts.append(mapped)
    if not parts:
        return "Any"
    text = " | ".join(parts)
    if "null" in names:
        text += " | None"
    return text


def _variant_fields(mt: MessageType) -> tuple[list[ModelField], bool]:
    schema = mt.body_schema
    props = schema.get("properties")
    required = schema.get("required")
    req = {r for r in required if isinstance(r, str)} if isinstance(required, list) else set()
    fields: list[ModelField] = []
    if isinstance(props, dict):
        for key in sorted(k for k in props if isinstance(k, str)):
            fields.append(ModelField(key, _py_type(props[key]), key in req))
    return fields, bool(fields)


def _rename(expr: Expr) -> Expr:
    """Prefix field names so they can never be keywords or shadow builtins."""
    if isinstance(expr, Field):
        return Field(f"v_{expr.name}")
    if isinstance(expr, BinOp):
        return BinOp(expr.op, _rename(expr.left), _rename(expr.right))
    return expr


def _fields_of(expr: Expr) -> set[str]:
    if isinstance(expr, Field):
        return {expr.name}
    if isinstance(expr, BinOp):
        return _fields_of(expr.left) | _fields_of(expr.right)
    assert isinstance(expr, Num)
    return set()


def _source_expr(source: str) -> str:
    parts = source.split(".")
    if len(parts) < 3 or parts[0] != "request":
        return "None"
    kind, rest = parts[1], parts[2:]
    if kind in ("body", "payload"):  # mqtt payloads are exposed as req_body too
        return f"_get(req_body, {lit(rest)})"
    key = lit(".".join(rest))
    if kind == "headers":
        return f"req_headers.get({lit('.'.join(rest).lower())})"
    if kind == "path":
        return f"path_params.get({key})"
    if kind == "query":
        return f"query.get({key})"
    return "None"


def _schema_value(node: Any) -> Any:
    """Train value recorded at one schema node: examples[-1], const, enum[-1], then default.

    Decipher stores observed values as a sorted `enum`, so its last entry is the latest value
    the Grave Model keeps. Objects are rebuilt from their properties in sorted key order.
    """
    if not isinstance(node, dict):
        return None
    examples = node.get("examples")
    if isinstance(examples, list) and examples:
        return examples[-1]
    if "const" in node:
        return node["const"]
    enum = node.get("enum")
    if isinstance(enum, list) and enum:
        return enum[-1]
    props = node.get("properties")
    if isinstance(props, dict) and props:
        return {k: _schema_value(props[k]) for k in sorted(p for p in props if isinstance(p, str))}
    return node.get("default")


def _schema_last_value(schema: dict[str, Any], parts: list[str]) -> Any:
    """Most recent train value recorded in a response schema at the given property path."""
    node: Any = schema
    for part in parts:
        props = node.get("properties") if isinstance(node, dict) else None
        node = props.get(part) if isinstance(props, dict) else None
        if node is None:
            return None
    return _schema_value(node)


def _value_expr(rule: FieldRule, index: int, response: MessageType | None) -> tuple[str, str]:
    """Return (comment, expression source) for one rule; comment may be empty."""
    if isinstance(rule, ConstantRule):
        return "", lit(rule.value)
    if isinstance(rule, EchoRule):
        return "", _source_expr(rule.source)
    if isinstance(rule, StateRule):
        return "", f"state.get({lit(rule.var)})"
    if isinstance(rule, VolatileRule):
        return "", f"_volatile({lit(rule.format)})"
    if isinstance(rule, DerivedRule):
        try:
            tree = parse(rule.expr)
        except ExprError:
            tree = None
        if tree is not None:
            names = sorted(_fields_of(tree))
            if not any(keyword.iskeyword(n) for n in names):
                params = ", ".join(f"v_{n}" for n in names)
                args = "".join(f"_num(_get(req_body, [{lit(n)}])), " for n in names)
                body = to_python(_rename(tree))
                return "", f"(lambda {params}: {body})({args.rstrip(', ')})" if names else body
        return (
            f"# UNKNOWN: rule {index} derived expression is outside the grammar",
            "None",
        )
    assert isinstance(rule, UnknownRule)
    last = None
    if response is not None:
        parts = rule.path.split(".")
        if parts[0] in ("body", "payload"):
            last = _schema_last_value(response.body_schema, parts[1:])
    return f"# UNKNOWN: rule {index} has no inferred rule; using the last train value", lit(last)


def _rule_lines(
    rule: FieldRule,
    index: int,
    response: MessageType | None,
    transport: str = "http",
    target: str = "body",
) -> list[str]:
    """Source lines applying one rule; shared by the HTTP and MQTT templates.

    `target` names the variable that receives body fields (`relay_body` for relay payloads).
    """
    comment, expr = _value_expr(rule, index, response)
    parts = rule.path.split(".")
    head, rest = parts[0], parts[1:]
    lines = [comment] if comment else []
    if head == "body" or (transport == "mqtt" and head == "payload"):
        lines.append(f"{target} = _put({target}, {lit(rest)}, {expr})")
    elif transport == "http" and head == "headers" and rest:
        lines.append(f"headers[{lit('.'.join(rest))}] = str({expr})")
    elif transport == "http" and head == "status":
        lines.append(f"status = _status({expr})")
    else:
        lines.append(f"# skipped: rule {index} targets an unsupported part of a {transport} reply")
    return lines


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_BODY_METHODS = {"POST", "PUT", "PATCH"}


def _relay_plan(relay: Relay, grave: GraveModel, mts: dict[str, MessageType]) -> RelayPlan | None:
    """Plan one relay, or None when its topic cannot be built from the request path (GEN-1.5).

    A relay is skipped, never guessed at, if its MQTT message type has no MQTT endpoint or the
    topic has a parameter that `param_map` does not supply.
    """
    from necro.codegen.mqtt import topic_segments  # late: mqtt.py imports this module

    mqtt_type = mts.get(relay.mqtt_type)
    target = next((e for e in grave.endpoints if mqtt_type and e.id == mqtt_type.endpoint_id), None)
    if target is None or target.transport != "mqtt":
        return None
    segments = topic_segments(target.template)
    by_topic = {topic_param: path_param for path_param, topic_param in relay.param_map.items()}
    needed = {str(text) for is_param, text in segments if is_param}
    if not needed <= set(by_topic):
        return None
    plan = RelayPlan(segments=segments, params={n: by_topic[n] for n in sorted(needed)})
    for k, rule in enumerate(sorted(relay.fields, key=lambda f: f.path)):
        plan.rules.extend(_rule_lines(rule, k, mqtt_type, "mqtt", "relay_body"))
    return plan


def build_server_plan(grave: GraveModel) -> ServerPlan:
    from necro.codegen.mqtt import uses_mqtt  # late: mqtt.py imports this module

    plan = ServerPlan(device_label=grave.device.label, mqtt=uses_mqtt(grave))
    mts = {m.id: m for m in sorted(grave.message_types, key=lambda m: m.id)}
    eps = {e.id: e for e in grave.endpoints}
    http_eps = sorted((e for e in grave.endpoints if e.transport == "http"), key=lambda e: e.id)
    for i, ep in enumerate(http_eps):
        method = (ep.method or "POST").upper()
        eplan = EndpointPlan(index=i, path=ep.template, method=method)
        # Requests come from the device, or from the owner's app (commands) on body methods.
        directions = {"device->cloud"} | ({"app->cloud"} if method in _BODY_METHODS else set())
        requests = [m for m in mts.values() if m.endpoint_id == ep.id and m.direction in directions]
        relay_params: set[str] = set()
        for j, mt in enumerate(requests):
            fields, strict_extra = _variant_fields(mt)
            variant = Variant(index=j, extra="forbid" if strict_extra else "allow", fields=fields)
            for var in sorted(grave.state_vars, key=lambda v: v.name):
                for ref in sorted(var.set_by, key=lambda r: (r.message_type, r.path)):
                    parts = ref.path.split(".")
                    if ref.message_type == mt.id and parts[0] in ("body", "payload") and parts[1:]:
                        variant.state_sets.append(
                            f"_set_state(state, {lit(var.name)}, req_body, {lit(parts[1:])})"
                        )
            rules = [
                r
                for r in grave.response_rules
                if r.request_type == mt.id and not _is_mqtt(mts.get(r.response_type), eps)
            ]
            for rr in rules[:1]:
                response = mts.get(rr.response_type)
                for k, rule in enumerate(sorted(rr.fields, key=lambda f: f.path)):
                    variant.rules.extend(_rule_lines(rule, k, response))
            for relay in sorted(grave.relays, key=lambda r: r.id):
                if relay.http_type != mt.id:
                    continue
                rplan = _relay_plan(relay, grave, mts)
                if rplan is not None:
                    variant.relays.append(rplan)
                    relay_params |= set(rplan.params.values())
            eplan.variants.append(variant)
        # Relay path parameters use the `path` converter so a `/` reaches the validator and is
        # rejected with 422 (GEN-1.6) instead of silently failing to route.
        eplan.path = _path_converters(ep.template, relay_params)
        plan.endpoints.append(eplan)
    return plan


def _is_mqtt(response: MessageType | None, eps: dict[str, Any]) -> bool:
    target = eps.get(response.endpoint_id) if response is not None else None
    return target is not None and target.transport == "mqtt"


def _path_converters(template: str, names: set[str]) -> str:
    def swap(match: re.Match[str]) -> str:
        name = match.group(1)
        return "{" + name + ":path}" if name in names else match.group(0)

    return re.sub(r"\{(" + _IDENT.pattern + r")\}", swap, template)
