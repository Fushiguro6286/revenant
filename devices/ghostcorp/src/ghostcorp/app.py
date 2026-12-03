"""Scripted vendor app: drives commands via the GhostCorp cloud HTTP app API.

script(spec, actions, base_url) sends each action as a POST to the cloud's
command endpoint, deterministically, in order.  Returns the list of HTTP
response bodies for verification.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from ghostcorp.cloud import _build_nested
from ghostcorp.spec import ProtocolSpec

# Standard action names
_ACTION_TURN_ON = "turn_on"
_ACTION_TURN_OFF = "turn_off"
_ACTION_SET_BRIGHTNESS = "set_brightness"
_ACTION_SET_COLOR = "set_color"
_ACTION_SET_MODE = "set_mode"


def default_actions(spec: ProtocolSpec) -> list[dict[str, Any]]:
    """Return a small deterministic action list based on the spec's command fields."""
    actions: list[dict[str, Any]] = []
    for field in spec.command_fields:
        action: dict[str, Any] = {}
        ft = field.type
        if ft == "bool":
            action[field.name] = True
        elif ft == "int":
            lo = int(field.min_value or 0)
            hi = int(field.max_value or 10)
            action[field.name] = (lo + hi) // 2
        elif ft == "float":
            lo = float(field.min_value or 0.0)
            hi = float(field.max_value or 1.0)
            action[field.name] = round((lo + hi) / 2.0, 2)
        elif ft == "str":
            if field.choices:
                action[field.name] = field.choices[0]
            else:
                action[field.name] = "on"
        actions.append(action)
    return actions


def script(
    spec: ProtocolSpec,
    base_url: str,
    device_id: str,
    actions: list[dict[str, Any]] | None = None,
    token: str | None = None,
) -> list[dict[str, Any]]:
    """Drive the given actions against the cloud command endpoint.

    Returns a list of response bodies from the cloud, one per action.
    Skips actions silently if the cloud returns a non-2xx status.
    """
    if actions is None:
        actions = default_actions(spec)

    path = spec.command_endpoint.path.replace("{device_id}", device_id)
    url = f"{base_url.rstrip('/')}{path}"
    results: list[dict[str, Any]] = []

    for action in actions:
        payload = _build_nested(spec, action)
        body = json.dumps(payload).encode()
        headers = {"content-type": "application/json"}
        if token:
            headers["authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
                raw = resp.read()
                results.append(json.loads(raw))
        except (urllib.error.URLError, OSError):
            results.append({})
    return results
