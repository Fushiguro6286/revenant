"""GEN-4.2 / GEN-2.3 / GRD-3: recipes are local-only. Spec: necromancer-codegen (task 6.1).

Assumed contract of the not-yet-written `necro.codegen.recipe` module:
`package_recipe(grave, recipes_root) -> Path` writes `<recipes_root>/<vendor>-<model>/` with
`docker-compose.yml` and `server/app.py` (the generated server). Compose is parsed as YAML and
never executed.

**Validates: Requirements GEN-2.3, GEN-4.2, GRD-3**
"""

import ast
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel

LOOPBACK = "127.0.0.1"


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}


def _grave(vendor: str, model: str, entity: str | None) -> GraveModel:
    schema = {"type": "object", "properties": {"power": {"type": "boolean"}}}
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": vendor, "model": model, "label": model.title()},
            "mode": "pre-mortem",
            "transports": ["mqtt"],
            "endpoints": [
                {
                    "id": "ep_up",
                    "transport": "mqtt",
                    "template": "gc/{serial}/up",
                    "params": ["serial"],
                    "provenance": _prov(),
                }
            ],
            "message_types": [
                {
                    "id": "mt_up",
                    "endpoint_id": "ep_up",
                    "direction": "device->cloud",
                    "key_set": ["power"],
                    "body_schema": schema,
                    "sample_count": 1,
                    "provenance": _prov(),
                }
            ],
            "response_rules": [],
            "state_vars": [
                {
                    "name": "power",
                    "json_type": "boolean",
                    "values_seen": [True, False],
                    "set_by": [{"message_type": "mt_up", "path": "payload.power"}],
                    "reported_by": [],
                    "provenance": _prov(),
                }
            ],
            "timing": {},
            "semantics": {"source": "user", "ha_entity": entity, "units": {}} if entity else None,
            "split": {
                "train_events": 1,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


def _port_host_ip(port: Any) -> str | None:
    """Host IP a compose port entry publishes on, or None when unspecified (= all interfaces)."""
    if isinstance(port, dict):
        host_ip = port.get("host_ip")
        return str(host_ip) if host_ip else None
    parts = str(port).split(":")
    # short syntax: [HOST_IP:]HOST_PORT:CONTAINER_PORT[/proto]; IP present only with 3 parts
    return parts[0] if len(parts) == 3 else None


def _default_bind_host(app_src: str) -> str:
    """Default of `os.environ.get("BIND_HOST", <default>)` found in the generated server."""
    for node in ast.walk(ast.parse(app_src)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and len(node.args) == 2
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "BIND_HOST"
            and isinstance(node.args[1], ast.Constant)
        ):
            return str(node.args[1].value)
    raise AssertionError("generated server has no BIND_HOST default")


names = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=10)


@pytest.mark.prop("PROP-GEN-4")
@settings(deadline=None, max_examples=15)
@given(
    vendor=names,
    model=names,
    entity=st.one_of(st.none(), st.sampled_from(["light", "switch", "sensor", "fan"])),
)
def test_compose_ports_and_default_bind_host_are_loopback(
    vendor: str, model: str, entity: str | None
) -> None:
    """For any Grave Model, default bind host and every compose port are on 127.0.0.1."""
    from necro.codegen.recipe import package_recipe

    with tempfile.TemporaryDirectory() as d:
        recipe = package_recipe(_grave(vendor, model, entity), Path(d))
        assert recipe.name == f"{vendor}-{model}"

        compose = yaml.safe_load((recipe / "docker-compose.yml").read_text(encoding="utf-8"))
        services = compose["services"]
        assert services, "compose file must define at least one service"
        published = 0
        for name, service in sorted(services.items()):
            for port in service.get("ports", []):
                published += 1
                assert _port_host_ip(port) == LOOPBACK, f"{name} publishes {port!r}"
        assert published > 0, "the server port must be published"

        app_src = (recipe / "server" / "app.py").read_text(encoding="utf-8")
        assert _default_bind_host(app_src) == LOOPBACK
