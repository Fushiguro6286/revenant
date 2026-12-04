"""Break it, mutation score and regenerate (POL-5.1, POL-5.2, POL-5.3).

Each catalogue mutation is an AST rewrite of the generated server source (`server/app.py`).
It is applied to a copy of the recipe in a temporary directory; the original is never touched.
The recipe's own `proof/` package is then run with plain pytest in a subprocess (fixed
argument list, no shell) and its `proof.json` is read back. Nothing here evaluates captured
data: the only code that is parsed is the generated server, and mutations only add fixed
snippets to it.

`regenerate` rebuilds the server from `grave.json` and re-runs the proof in place.
"""

import ast
import json
import os
import re
import shutil
import subprocess  # noqa: S404 - fixed argument list, never a shell  # nosec B404
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from necro.codegen.render import generate
from necro.contracts.grave import GraveModel
from necro.contracts.proof import Mutation, Proof, PropertyResult
from necro.seance.label import is_reconstructed

CATALOGUE: tuple[str, ...] = (
    "drop_field",
    "rename_field",
    "wrong_echo",
    "stale_state",
    "wrong_type",
    "off_by_one_counter",
)
DEFAULT_BREAK = "drop_field"  # prefers the heartbeat sequence echo (POL-5.1)
PROOF_TIMEOUT_S = 600
_IGNORE = shutil.ignore_patterns(".hypothesis", "__pycache__", ".pytest_cache", "proof.json")

_WRONG_TYPE = "(lambda v: 0 if isinstance(v, str) else str(v))(None)"
_OFF_BY_ONE = "(lambda v: v + 1 if isinstance(v, int) and not isinstance(v, bool) else v)(None)"


class MutationError(RuntimeError):
    """The proof could not be run (missing files, pytest produced no proof.json)."""


@dataclass(frozen=True)
class MutationRun:
    """Outcome of one mutation. `applied` is False when no observable field could change."""

    name: str
    applied: bool
    properties: list[PropertyResult] = field(default_factory=list)
    proof: Proof | None = None

    @property
    def killed(self) -> bool:
        return any(p.status in ("failed", "error") for p in self.properties)

    @property
    def failed(self) -> list[PropertyResult]:
        return [p for p in self.properties if p.status in ("failed", "error")]


@dataclass(frozen=True)
class ScoreReport:
    mutation: Mutation
    runs: list[MutationRun]

    @property
    def not_applicable(self) -> list[str]:
        return [r.name for r in self.runs if not r.applied]


# --- AST helpers ---------------------------------------------------------------------------


def _is_name(node: ast.AST, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _put_assigns(tree: ast.Module) -> list[ast.Assign]:
    """`body = _put(body, [path], expr)` statements, in source order."""
    found = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign)
        and isinstance(n.value, ast.Call)
        and _is_name(n.value.func, "_put")
        and len(n.value.args) == 3
        and _is_name(n.value.args[0], "body")
    ]
    return sorted(found, key=lambda n: n.lineno)


def _call(node: ast.Assign) -> ast.Call:
    assert isinstance(node.value, ast.Call)
    return node.value


def _path(node: ast.Assign) -> list[str]:
    arg = _call(node).args[1]
    if not isinstance(arg, ast.List):
        return []
    return [e.value for e in arg.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]


def _is_echo(node: ast.Assign) -> bool:
    expr = _call(node).args[2]
    return isinstance(expr, ast.Call) and _is_name(expr.func, "_get")


def _is_derived(node: ast.Assign) -> bool:
    expr = _call(node).args[2]
    return isinstance(expr, ast.Call) and isinstance(expr.func, ast.Lambda)


def _is_set_state(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and _is_name(stmt.value.func, "_set_state")
    )


def _reads_state(tree: ast.Module) -> bool:
    return any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "get"
        and _is_name(n.func.value, "state")
        for n in ast.walk(tree)
    )


def _snippet(source: str, inner: ast.expr) -> ast.expr:
    call = ast.parse(source, mode="eval").body
    assert isinstance(call, ast.Call)
    call.args = [inner]
    return call


def _replace_stmt(tree: ast.Module, old: ast.stmt, new: ast.stmt) -> None:
    for node in ast.walk(tree):
        for attr in ("body", "orelse", "finalbody"):
            stmts = getattr(node, attr, None)
            if isinstance(stmts, list) and any(s is old for s in stmts):
                stmts[:] = [new if s is old else s for s in stmts]
                return


# --- the catalogue -------------------------------------------------------------------------


def _drop_field(tree: ast.Module) -> bool:
    targets = _put_assigns(tree)
    # Prefer the heartbeat sequence echo; else the first response field in source order.
    targets.sort(key=lambda n: 0 if any("seq" in p.lower() for p in _path(n)[-1:]) else 1)
    if not targets:
        return False
    _replace_stmt(tree, targets[0], ast.Pass())
    return True


def _rename_field(tree: ast.Module) -> bool:
    for node in _put_assigns(tree):
        arg = _call(node).args[1]
        if isinstance(arg, ast.List) and arg.elts:
            last = arg.elts[-1]
            if isinstance(last, ast.Constant) and isinstance(last.value, str):
                last.value = f"{last.value}_x"
                return True
    return False


def _wrong_echo(tree: ast.Module) -> bool:
    for node in _put_assigns(tree):
        if _is_echo(node):
            call = _call(node)
            call.args[2] = ast.List(elts=[call.args[2]], ctx=ast.Load())
            return True
    return False


def _stale_state(tree: ast.Module) -> bool:
    if not _reads_state(tree):
        return False
    removed = False
    for node in list(ast.walk(tree)):
        for attr in ("body", "orelse", "finalbody"):
            stmts = getattr(node, attr, None)
            if isinstance(stmts, list) and any(_is_set_state(s) for s in stmts):
                stmts[:] = [ast.Pass() if _is_set_state(s) else s for s in stmts]
                removed = True
    return removed


def _wrong_type(tree: ast.Module) -> bool:
    for node in _put_assigns(tree):
        call = _call(node)
        call.args[2] = _snippet(_WRONG_TYPE, call.args[2])
        return True
    return False


def _off_by_one(tree: ast.Module) -> bool:
    for node in _put_assigns(tree):
        if _is_echo(node) or _is_derived(node):
            call = _call(node)
            call.args[2] = _snippet(_OFF_BY_ONE, call.args[2])
            return True
    return False


_MUTATIONS: dict[str, Callable[[ast.Module], bool]] = {
    "drop_field": _drop_field,
    "rename_field": _rename_field,
    "wrong_echo": _wrong_echo,
    "stale_state": _stale_state,
    "wrong_type": _wrong_type,
    "off_by_one_counter": _off_by_one,
}


def mutate_source(source: str, name: str) -> str | None:
    """Return the mutated server source, or None if the mutation changes no response field."""
    if name not in _MUTATIONS:
        raise ValueError(f"unknown mutation {name!r}; choose one of {', '.join(CATALOGUE)}")
    tree = ast.parse(source)
    if not _MUTATIONS[name](tree):
        return None
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n"


# --- running the proof ---------------------------------------------------------------------


def _requirement_text(recipe: Path, req_id: str) -> str:
    epitaph = recipe / "epitaph.md"
    if epitaph.is_file():
        for line in epitaph.read_text(encoding="utf-8").splitlines():
            if req_id in line:
                text = re.sub(r"[*`#>\-\s]+", " ", line.replace(req_id, "")).strip()
                if text:
                    return text[:300]
    return req_id


def _context(recipe: Path) -> dict[str, Any]:
    data_path = recipe / "proof" / "data.json"
    if not data_path.is_file():
        raise MutationError(f"{recipe}: no proof/data.json (render the proof first)")
    data: dict[str, Any] = json.loads(data_path.read_text(encoding="utf-8"))
    ids: set[str] = set()
    observed: dict[str, list[str]] = {}
    for cmd in data.get("commands", []):
        if cmd.get("requirement"):
            ids.add(cmd["requirement"])
        props = cmd.get("schema", {}).get("properties", {})
        observed[cmd["type"]] = sorted(props) if isinstance(props, dict) else []
    for typ in data.get("types", []):
        ids.add(typ["requirement"])
    return {
        "recipe_id": recipe.name,
        "requirements": {i: _requirement_text(recipe, i) for i in sorted(ids)},
        "observed": observed,
    }


def _confidence(recipe: Path) -> str:
    grave = recipe / "grave.json"
    if grave.is_file():
        try:
            model = GraveModel.model_validate_json(grave.read_text(encoding="utf-8"))
        except ValueError:
            model = None
        if model is not None and (is_reconstructed(model)):
            return "seance-reconstructed"
    return "replay-proven"


def run_proof(recipe: Path) -> Proof:
    """Run `recipe/proof` with plain pytest and return the `Proof` it wrote."""
    recipe = recipe.resolve()
    proof_dir = recipe / "proof"
    context = _context(recipe)
    with tempfile.TemporaryDirectory(prefix="necro-proof-") as tmp:
        work = Path(tmp)
        (work / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        (work / "context.json").write_text(json.dumps(context), encoding="utf-8")
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            str(proof_dir),
            "-c",
            str(work / "pytest.ini"),
            "--rootdir",
            str(work),
            "-p",
            "necro.proof.plugin",
            "-p",
            "no:cacheprovider",
            "-q",
            "--proof-context",
            str(work / "context.json"),
            "--proof-out",
            str(work / "out"),
            "--proof-confidence",
            _confidence(recipe),
        ]
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, no shell
            cmd,
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            timeout=PROOF_TIMEOUT_S,
            check=False,
        )
        out = work / "out" / "proof.json"
        if not out.is_file():
            tail = (done.stdout + done.stderr)[-800:]
            raise MutationError(f"pytest wrote no proof.json (exit {done.returncode}): {tail}")
        return Proof.model_validate_json(out.read_text(encoding="utf-8"))


def run_mutation(recipe: Path, name: str) -> MutationRun:
    """Apply one catalogue mutation to a copy of `recipe` and run its proof (POL-5.1)."""
    if name not in _MUTATIONS:
        raise ValueError(f"unknown mutation {name!r}; choose one of {', '.join(CATALOGUE)}")
    app = Path("server") / "app.py"
    if not (recipe / app).is_file():
        raise MutationError(f"{recipe}: no {app.as_posix()}")
    with tempfile.TemporaryDirectory(prefix="necro-mutant-") as tmp:
        copy = Path(tmp) / recipe.resolve().name
        shutil.copytree(recipe, copy, ignore=_IGNORE)
        mutated = mutate_source((copy / app).read_text(encoding="utf-8"), name)
        if mutated is None:
            return MutationRun(name=name, applied=False)
        (copy / app).write_text(mutated, encoding="utf-8", newline="\n")
        proof = run_proof(copy)
    return MutationRun(name=name, applied=True, properties=list(proof.properties), proof=proof)


def score_report(recipe: Path) -> ScoreReport:
    """Run every catalogue mutation. `total` counts mutants that changed a response field."""
    runs = [run_mutation(recipe, name) for name in CATALOGUE]
    applied = [r for r in runs if r.applied]
    survivors = [r.name for r in applied if not r.killed]
    mutation = Mutation(
        killed=len(applied) - len(survivors), total=len(applied), survivors=survivors
    )
    return ScoreReport(mutation=mutation, runs=runs)


def score(recipe: Path) -> Mutation:
    """Killed / total / survivors over the catalogue (POL-5.2)."""
    return score_report(recipe).mutation


def write_proof(recipe: Path, proof: Proof) -> Path:
    path = recipe / "proof.json"
    path.write_text(
        json.dumps(proof.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def record_score(recipe: Path, mutation: Mutation) -> bool:
    """Store the score in `recipe/proof.json` if it already holds a real proof."""
    path = recipe / "proof.json"
    if not path.is_file():
        return False
    try:
        proof = Proof.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError:
        return False  # placeholder "not-run" file: nothing to attach the score to
    write_proof(recipe, proof.model_copy(update={"mutation": mutation}))
    return True


def regenerate(recipe: Path) -> Proof:
    """Rebuild the server from the Grave Model and re-run the proof (POL-5.3)."""
    grave_path = recipe / "grave.json"
    if not grave_path.is_file():
        raise MutationError(f"{recipe}: no grave.json to regenerate from")
    grave = GraveModel.model_validate_json(grave_path.read_text(encoding="utf-8"))
    generate(grave, recipe / "server")
    proof = run_proof(recipe)
    write_proof(recipe, proof)
    return proof
