"""Check that requirement and property ids are consistent across every Kiro spec.

Conventions (see .kiro/steering/structure.md):
  requirements.md   `### Requirement CAP-1: Title` then criteria `1. **CAP-1.1** WHEN ... SHALL ...`
  design.md         `### Property PROP-CAP-1: Title` ... `**Validates: Requirements CAP-1.1**`
  tasks.md          `- [ ] 1. Title` with `_Requirements: CAP-1.1_` and `_Properties: PROP-CAP-1_`
  guardrails        `**GRD-1**` in .kiro/steering/guardrails.md (may be cited by any spec)

Usage: uv run python tools/checks/check_specs.py   (exit 1 and list problems if inconsistent)
"""

import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQ_HEADING = re.compile(r"^### Requirement ([A-Z]+)-(\d+):", re.M)
CRITERION = re.compile(r"^\d+\.\s+\*\*([A-Z]+)-(\d+)\.(\d+)\*\*\s+(.*)$", re.M)
PROPERTY = re.compile(r"^### Property (PROP-[A-Z]+-\d+):", re.M)
VALIDATES = re.compile(r"\*\*Validates: Requirements ([^*]+)\*\*")
TASK_REQS = re.compile(r"_Requirements: ([^_]+)_")
TASK_PROPS = re.compile(r"_Properties: ([^_]+)_")
GUARDRAIL = re.compile(r"\*\*(GRD-\d+)\*\*")
EARS = re.compile(r"^(WHEN|WHILE|IF|WHERE|THE)\b.*\bSHALL\b")


def ids(text: str) -> list[str]:
    return [s.strip() for s in text.split(",") if s.strip()]


def check(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    spec_dirs = sorted(p for p in (root / ".kiro" / "specs").iterdir() if p.is_dir())
    if not spec_dirs:
        return ["no specs found in .kiro/specs"]
    guardrails = set(GUARDRAIL.findall((root / ".kiro/steering/guardrails.md").read_text("utf-8")))

    criteria: dict[str, str] = {}  # id -> spec
    properties: dict[str, str] = {}
    prefixes: dict[str, str] = {}
    cited_criteria: set[str] = set()
    cited_props: set[str] = set()
    all_props: list[str] = []
    refs: list[tuple[str, str, str]] = []  # (spec/file, kind, id)

    for spec in spec_dirs:
        name = spec.name
        files = {f: spec / f for f in ("requirements.md", "design.md", "tasks.md")}
        missing = [f for f, p in files.items() if not p.is_file()]
        if missing:
            errors.append(f"{name}: missing {missing}")
            continue
        req = files["requirements.md"].read_text("utf-8")
        design = files["design.md"].read_text("utf-8")
        tasks = files["tasks.md"].read_text("utf-8")

        heads = REQ_HEADING.findall(req)
        spec_prefixes = {p for p, _ in heads}
        if len(spec_prefixes) != 1:
            errors.append(
                f"{name}: requirements must use exactly one id prefix, found {spec_prefixes}"
            )
            continue
        prefix = spec_prefixes.pop()
        if prefix in prefixes:
            errors.append(f"{name}: prefix {prefix} already used by {prefixes[prefix]}")
        prefixes[prefix] = name

        # criteria must sit under the heading with the same requirement number
        current = None
        for line in req.splitlines():
            if m := REQ_HEADING.match(line):
                current = m.group(2)
            elif m := CRITERION.match(line):
                p, r, c, body = m.groups()
                cid = f"{p}-{r}.{c}"
                if p != prefix or r != current:
                    errors.append(f"{name}: {cid} is under Requirement {prefix}-{current}")
                if cid in criteria:
                    errors.append(f"{name}: duplicate criterion {cid}")
                criteria[cid] = name
                if not EARS.match(body):
                    errors.append(f"{name}: {cid} is not EARS (WHEN/WHILE/IF/WHERE/THE ... SHALL)")
        if not any(s == name for s in criteria.values()):
            errors.append(f"{name}: no acceptance criteria found")

        for pid in PROPERTY.findall(design):
            all_props.append(pid)
            properties[pid] = name
            if not pid.startswith(f"PROP-{prefix}-"):
                errors.append(f"{name}: property {pid} should use prefix PROP-{prefix}-")
        for block in re.split(r"^### Property ", design, flags=re.M)[1:]:
            pid = block.split(":", 1)[0]
            v = VALIDATES.search(block)
            if not v:
                errors.append(f"{name}: {pid} has no **Validates: Requirements ...** line")
                continue
            refs += [(f"{name}/design.md", "req", i) for i in ids(v.group(1))]

        for m in TASK_REQS.finditer(tasks):
            for i in ids(m.group(1)):
                refs.append((f"{name}/tasks.md", "req", i))
                cited_criteria.add(i)
        for m in TASK_PROPS.finditer(tasks):
            for i in ids(m.group(1)):
                refs.append((f"{name}/tasks.md", "prop", i))
                cited_props.add(i)

    for pid, n in Counter(all_props).items():
        if n > 1:
            errors.append(f"property {pid} defined {n} times")
    for where, kind, i in refs:
        known = (criteria.keys() | guardrails) if kind == "req" else properties.keys()
        if i not in known:
            errors.append(f"{where}: unknown {kind} id {i}")
    errors += [
        f"{criteria[c]}: criterion {c} is not covered by any task"
        for c in sorted(criteria.keys() - cited_criteria)
    ]
    errors += [
        f"{properties[p]}: property {p} is not implemented by any task"
        for p in sorted(properties.keys() - cited_props)
    ]
    return errors


def main() -> int:
    errors = check()
    for e in errors:
        print(f"spec check: {e}", file=sys.stderr)
    if not errors:
        print("spec check: ok")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
