"""End-to-end ritual for one GhostCorp seed (GEN-4.1).

    uv run python tools/exhume/resurrect_ghostcorp.py --seed 7 --i-own-this-device

Stages, each using the existing module of its spec, in order:

1. capture  : ``capture_ghostcorp.run_capture`` (drives the simulator over the network only)
2. decipher : ``necro.decipher.run`` -> Grave Model
3. epitaph  : ``necro.epitaph.write`` with the provider chosen by ``LLM_BACKEND``
4. codegen  : ``necro.codegen.recipe.package_recipe`` -> ``recipes/<vendor>-<model>/``
5. proof    : ``necro.proof.render`` + plain pytest with the ``necro.proof.plugin`` plugin

Stages 2 to 5 live in ``resurrect_capture`` and know nothing about where the capture came from:
``captures/ghostcorp/``, ``captures/real/`` and ``captures/community/`` all use it. A capture the
redaction verifier flags is refused before decipher (GRD-4).

A failing stage stops the ritual and is named in the error. There is no fallback: if the LLM
stage cannot run (missing replay fixture, prompt blocked by the redaction gate) the ritual
fails at ``epitaph`` instead of silently writing a different Epitaph. Nothing here reads
``devices/ghostcorp/sealed/``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess  # noqa: S404 - runs the generated proof with a fixed argv, no shell
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import capture_ghostcorp
from necro.capture.guard import CaptureRefused, confirm_owner_interactively
from necro.capture.io import CaptureError, read_rvc
from necro.capture.verify import scan_file
from necro.codegen.recipe import package_recipe, render_readme
from necro.contracts.grave import GraveModel
from necro.contracts.proof import Proof
from necro.decipher import run as decipher
from necro.decipher.split import split
from necro.epitaph import write as write_epitaph
from necro.llm import LlmProvider, LlmRequest, LlmResult, get_provider
from necro.proof import render as render_proof

SLOTS = ("ghostcorp", "real", "community")
STAGES = ("capture", "decipher", "epitaph", "codegen", "proof")
_HEADING = re.compile(r"^## (REQ-[A-Z0-9]+-\d+)\s+\(grave: rule (\S+) \S+ (\S+)\)\s*$")
_REQ_HEADING = re.compile(r"^## (REQ-[A-Z0-9]+-\d+)\s")

#: Writes the Epitaph: returns (epitaph_md, llm_backend label for proof.json).
EpitaphWriter = Callable[[GraveModel], tuple[str, str]]


class StageError(RuntimeError):
    """A ritual stage failed; ``stage`` is one of ``STAGES``."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(f"stage '{stage}' failed: {message}")


@dataclass(frozen=True)
class ResurrectResult:
    recipe: Path
    llm_backend: str
    proof: Proof


class _Labelled:
    """Wraps a provider and remembers which backend produced the result."""

    def __init__(self, inner: LlmProvider) -> None:
        self.inner = inner
        self.backend: str | None = None

    def complete(self, request: LlmRequest) -> LlmResult:
        result = self.inner.complete(request)
        self.backend = result.backend
        return result


def llm_epitaph(grave: GraveModel) -> tuple[str, str]:
    """Epitaph via the provider named by LLM_BACKEND; the backend is read off the result."""
    provider = _Labelled(get_provider())
    text, _ = write_epitaph(grave, provider)
    if provider.backend is None:
        raise StageError("epitaph", "the provider returned no result to label")
    return text, provider.backend


def epitaph_requirements(epitaph: str) -> tuple[dict[str, str], dict[str, str]]:
    """(message type id -> REQ id, REQ id -> text) read from the rendered Epitaph."""
    by_type: dict[str, str] = {}
    texts: dict[str, str] = {}
    lines = epitaph.splitlines()
    for i, line in enumerate(lines):
        head = _REQ_HEADING.match(line)
        if head is None:
            continue
        req = head.group(1)
        texts[req] = lines[i + 1].strip() if i + 1 < len(lines) else req
        rule = _HEADING.match(line)
        if rule is not None:
            by_type[rule.group(2)] = req
    return by_type, texts


def resurrect(
    seed: int,
    *,
    out_dir: Path,
    recipes_root: Path,
    maps_dir: Path | None = None,
    owner_attested: bool = False,
    epitaph_writer: EpitaphWriter = llm_epitaph,
    profile: str | None = None,
) -> ResurrectResult:
    """Run the five stages for *seed* and return the recipe folder and its proof."""
    # 1. capture
    try:
        captured = capture_ghostcorp.run_capture(
            seed, out_dir, maps_dir, owner_attested=owner_attested
        )
    except CaptureRefused as exc:
        raise StageError("capture", f"refused: {exc}") from exc
    except RuntimeError as exc:
        raise StageError("capture", str(exc)) from exc
    return resurrect_capture(
        captured.path,
        recipes_root=recipes_root,
        epitaph_writer=epitaph_writer,
        profile=profile,
    )


def discover_captures(root: Path) -> list[tuple[str, Path]]:
    """(slot, path) for every ``*.rvc.jsonl`` under the three capture slots, in slot order."""
    return [(slot, path) for slot in SLOTS for path in sorted((root / slot).glob("*.rvc.jsonl"))]


def resurrect_capture(
    capture: Path,
    *,
    recipes_root: Path,
    epitaph_writer: EpitaphWriter = llm_epitaph,
    profile: str | None = None,
) -> ResurrectResult:
    """Stages 2 to 5 for an existing redacted capture from any slot (ZOO-5.1)."""
    # 2. decipher
    try:
        hits = scan_file(capture)
        if hits:
            line, kind, _ = hits[0]
            raise ValueError(
                f"{capture.name} is not redacted ({len(hits)} finding(s), first: {kind} on "
                f"line {line}); redact it before it enters the pipeline"
            )
        header, events = read_rvc(capture)
        grave = decipher((header, events))
        heldout = list(split(events)[1].events)
    except (CaptureError, OSError, ValueError) as exc:
        raise StageError("decipher", str(exc)) from exc
    # 3. epitaph
    try:
        epitaph, backend = epitaph_writer(grave)
    except StageError:
        raise
    except Exception as exc:  # the provider/gate error is the diagnosis; no fallback
        raise StageError("epitaph", f"{type(exc).__name__}: {exc}") from exc
    # 4. codegen
    try:
        recipe = package_recipe(grave, recipes_root, epitaph=epitaph)
    except (OSError, ValueError) as exc:
        raise StageError("codegen", str(exc)) from exc
    # 5. proof
    try:
        proof_path = _run_proof_with(recipe, grave, epitaph, heldout, backend, profile)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise StageError("proof", str(exc)) from exc
    proof = Proof.model_validate_json(proof_path.read_text(encoding="utf-8"))
    note = f"{proof.summary.passed} of {proof.summary.total} properties passed ({proof.confidence})"
    (recipe / "README.md").write_text(render_readme(grave, note), encoding="utf-8", newline="\n")
    return ResurrectResult(recipe=recipe, llm_backend=backend, proof=proof)


def _run_proof_with(
    recipe: Path,
    grave: GraveModel,
    epitaph: str,
    heldout: list[object],
    backend: str,
    profile: str | None,
) -> Path:
    by_type, texts = epitaph_requirements(epitaph)
    render_proof(grave, heldout, by_type, recipe / "proof")
    observed = {
        mt.id: sorted(mt.key_set)
        for mt in grave.message_types
        if mt.direction == "device->cloud" and mt.id in by_type
    }
    context = {"recipe_id": recipe.name, "requirements": texts, "observed": observed}
    with tempfile.TemporaryDirectory() as tmp:
        ctx = Path(tmp) / "context.json"
        ctx.write_text(json.dumps(context, sort_keys=True), encoding="utf-8")
        # Pin the rootdir to the recipe (as proof.mutate does). Otherwise pytest picks the first
        # ancestor with no ini file, e.g. the home folder, walks every sibling under the temp
        # folder (a sibling deleted mid-walk aborts collection) and writes machine-specific
        # paths into the property ids.
        ini = Path(tmp) / "pytest.ini"
        ini.write_text("[pytest]\n", encoding="utf-8")
        argv = [
            sys.executable,
            "-m",
            "pytest",
            str(recipe / "proof"),
            "-c",
            str(ini),
            "--rootdir",
            str(recipe),
            "-p",
            "necro.proof.plugin",
            "-p",
            "no:cacheprovider",
            "--proof-context",
            str(ctx),
            "--proof-out",
            str(recipe),
            "--proof-llm-backend",
            backend,
        ]
        env = {**os.environ, **({"HYPOTHESIS_PROFILE": profile} if profile else {})}
        done = subprocess.run(argv, env=env, capture_output=True, text=True, check=False)  # noqa: S603
    proof_path = recipe / "proof.json"
    if not proof_path.is_file():
        raise ValueError(
            f"pytest wrote no proof.json (exit {done.returncode}): {done.stdout[-500:]}"
        )
    return proof_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture, decipher, epitaph, codegen, proof.")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--capture",
        type=Path,
        default=None,
        help="run stages 2-5 on this redacted capture (real/community/ghostcorp slot)",
    )
    parser.add_argument("--out", type=Path, default=Path("captures/ghostcorp"))
    parser.add_argument("--recipes", type=Path, default=Path("recipes"))
    parser.add_argument("--maps-dir", type=Path, default=None)
    parser.add_argument("--i-own-this-device", action="store_true", dest="owner_attested")
    args = parser.parse_args(argv)
    attested = args.owner_attested
    # An existing capture carries its own attestation (owner_attested is const true in its header).
    if args.capture is None and not attested and sys.stdin.isatty():
        attested = confirm_owner_interactively()
    try:
        if args.capture is not None:
            result = resurrect_capture(args.capture, recipes_root=args.recipes)
        else:
            result = resurrect(
                args.seed,
                out_dir=args.out,
                recipes_root=args.recipes,
                maps_dir=args.maps_dir,
                owner_attested=attested,
            )
    except StageError as exc:
        print(f"resurrect: {exc}", file=sys.stderr)
        return 2
    s = result.proof.summary
    print(
        f"wrote {result.recipe} (LLM backend: {result.llm_backend}; "
        f"proof {s.passed}/{s.total} passed)"
    )
    return 0 if s.total > 0 and s.passed == s.total else 1


if __name__ == "__main__":
    sys.exit(main())
