"""FastAPI app implementing contracts/openapi.yaml (UI-1.1 .. UI-1.3).

Rituals are fixture-driven for now (see ``fixtures.py``): the events say so explicitly.
Only public interfaces are used; nothing here imports or reads the GhostCorp simulator.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from necro.contracts.api import RitualRequest, Tomb
from necro.contracts.capture import CaptureEvent, CaptureHeader
from necro.llm.selector import get_provider
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import demo, fixtures
from .rituals import Json, RitualManager, RitualRecord
from .settings import Settings, load_settings

PROBLEM = "application/problem+json"
MAX_UPLOAD_EVENTS = 20_000
MAX_UPLOADS = 50
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


class ApiError(Exception):
    def __init__(self, status: int, title: str, detail: str | None = None) -> None:
        self.status = status
        self.title = title
        self.detail = detail


def problem(status: int, title: str, detail: str | None = None, **extra: Any) -> JSONResponse:
    body: Json = {"type": "about:blank", "title": title, "status": status}
    if detail is not None:
        body["detail"] = detail
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM)


class BreakRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mutation: str = Field(default="drop-echo:payload.seq", pattern=r"^[A-Za-z0-9_.:\-]{1,64}$")


def _fixture_tomb_ids() -> set[str]:
    return {t["id"] for t in fixtures.tomb_fixtures()}


def create_app(
    settings: Settings | None = None,
    ui_dist: Path | None = None,
    captures_root: Path | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    backend = demo.effective_backend(cfg, os.environ)
    simulator = demo.load_simulator(os.environ) if cfg.demo_mode else None

    if ui_dist is None and os.environ.get("UI_DIST_DIR", "").strip():
        ui_dist = Path(os.environ["UI_DIST_DIR"])

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Pre-warm (UI-4.3): fixtures cached and the replay provider built before the first
        # request, so the first ritual starts without cold file reads.
        fixtures.prewarm()
        if backend == "replay":
            get_provider({"LLM_BACKEND": "replay", **os.environ})
        try:
            yield
        finally:
            if simulator is not None:
                simulator.close()

    app = FastAPI(title="REVENANT ritual API", version="0.0.0", lifespan=lifespan)
    rituals = RitualManager()
    tombs: dict[str, Json] = {t["id"]: deepcopy(t) for t in fixtures.tomb_fixtures()}
    uploads: dict[str, list[Json]] = {}
    resurrected_seeds: set[int] = set()
    broken_tombs: set[str] = set()  # Break it applied, not yet regenerated (POL-5.1, POL-5.3)
    tomb_adapter = TypeAdapter(Tomb)

    # ---- errors: RFC 9457 problem details ----
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return problem(exc.status, exc.title, exc.detail)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return problem(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": [str(p) for p in e["loc"]], "msg": str(e["msg"])} for e in exc.errors()]
        return problem(422, "Invalid request", "Request failed validation.", errors=errors)

    # ---- demo gate (GRD-6, UI-4.2): capture and proxy entry points are refused ----
    @app.middleware("http")
    async def demo_gate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if cfg.demo_mode and demo.is_capture_path(request.url.path):
            return problem(
                403,
                "Capture disabled",
                "Network capture and proxying are disabled in demo mode.",
            )
        return await call_next(request)

    # ---- helpers ----
    def tomb_or_404(tomb_id: str) -> Json:
        tomb = tombs.get(tomb_id)
        if tomb is None:
            raise ApiError(404, "No such tomb", f"Unknown tomb {tomb_id!r}.")
        return tomb

    def has_fixture_proof(tomb_id: str) -> bool:
        return tomb_id == fixtures.FIXTURE_TOMB_ID

    def seed_tomb_id(seed: int) -> str:
        return fixtures.FIXTURE_TOMB_ID if seed == 7 else f"ghostcorp-seed-{seed}"

    def ensure_seed_tomb(seed: int) -> Json:
        tid = seed_tomb_id(seed)
        if tid not in tombs:
            tombs[tid] = tomb_adapter.dump_python(
                tomb_adapter.validate_python(
                    {
                        "id": tid,
                        "label": f"Ghost Zoo seed {seed}",
                        "vendor": "GhostCorp",
                        "model": f"SpecterBulb (variant {seed})",
                        "source": "ghostcorp",
                        "state": "dead",
                        "seed": seed,
                    }
                ),
                mode="json",
            )
        return tombs[tid]

    def on_done(record: RitualRecord) -> None:
        tomb = tombs.get(record.tomb_id)
        if tomb is None or record.status == "running":
            return
        if record.status in ("alive", "seance", "sealed"):
            tomb["state"] = record.status
        if record.status == "alive" and record.seed is not None:
            resurrected_seeds.add(record.seed)

    # ---- health ----
    @app.get("/health")
    async def health() -> Json:
        return {
            "status": "ok",
            "demo_mode": cfg.demo_mode,
            "llm_backend": backend,
        }

    # ---- tombs ----
    @app.get("/api/tombs")
    async def list_tombs() -> list[Json]:
        return list(tombs.values())

    @app.get("/api/tombs/{tomb_id}")
    async def get_tomb(tomb_id: str) -> Json:
        return tomb_or_404(tomb_id)

    @app.get("/api/tombs/{tomb_id}/grave")
    async def get_grave(tomb_id: str) -> Json:
        tomb_or_404(tomb_id)
        if not has_fixture_proof(tomb_id):
            raise ApiError(404, "Not deciphered yet", "No Grave Model is available for this tomb.")
        return fixtures.grave_fixture()

    @app.get("/api/tombs/{tomb_id}/epitaph")
    async def get_epitaph(tomb_id: str) -> Response:
        tomb_or_404(tomb_id)
        if not has_fixture_proof(tomb_id):
            raise ApiError(404, "Not deciphered yet", "No Epitaph is available for this tomb.")
        return PlainTextResponse(fixtures.epitaph_markdown(), media_type="text/markdown")

    @app.get("/api/tombs/{tomb_id}/proof")
    async def get_proof(tomb_id: str) -> Json:
        tomb_or_404(tomb_id)
        if not has_fixture_proof(tomb_id):
            raise ApiError(404, "Not proven yet", "No Proof of Life exists for this tomb.")
        return fixtures.proof_fixture(broken=tomb_id in broken_tombs)

    def start_replay(
        tomb_id: str, script: list[Json], *, seed: int | None, stage: str | None = None
    ) -> JSONResponse:
        record = RitualRecord(rituals.next_id(), tomb_id, seed, "replay", stage)
        rituals.start(record, script, on_done)
        return JSONResponse(record.as_resource(), status_code=202)

    @app.post("/api/tombs/{tomb_id}/break", status_code=202)
    async def break_it(
        tomb_id: str, body: Annotated[BreakRequest | None, Body()] = None
    ) -> JSONResponse:
        tomb_or_404(tomb_id)
        if not has_fixture_proof(tomb_id):
            raise ApiError(409, "Nothing to break", "No generated server exists for this tomb.")
        mutation = (body or BreakRequest()).mutation
        broken_tombs.add(tomb_id)
        return start_replay(
            tomb_id, fixtures.break_script(mutation), seed=tombs[tomb_id].get("seed"), stage="prove"
        )

    @app.post("/api/tombs/{tomb_id}/regenerate", status_code=202)
    async def regenerate(tomb_id: str) -> JSONResponse:
        tomb_or_404(tomb_id)
        if not has_fixture_proof(tomb_id):
            raise ApiError(409, "Nothing to regenerate", "No Grave Model exists for this tomb.")
        broken_tombs.discard(tomb_id)
        return start_replay(
            tomb_id, fixtures.regenerate_script(), seed=tombs[tomb_id].get("seed"), stage="prove"
        )

    # ---- rituals ----
    @app.post("/api/rituals", status_code=202)
    async def start_ritual(req: RitualRequest) -> JSONResponse:
        if req.seed is None and req.tomb_id is None:
            raise ApiError(422, "Invalid request", "Provide either seed or tomb_id.")
        if req.seed is not None:
            tomb = ensure_seed_tomb(req.seed)
            if req.tomb_id is not None and req.tomb_id != tomb["id"]:
                raise ApiError(422, "Invalid request", "tomb_id does not match seed.")
            sealed = False
        else:
            assert req.tomb_id is not None
            tomb = tomb_or_404(req.tomb_id)
            sealed = tomb["state"] == "sealed"
            if not sealed and tomb.get("seed") is None:
                raise ApiError(
                    409,
                    "No capture available",
                    "This tomb has no capture to replay; upload a capture first.",
                )
        if not sealed:
            tomb["state"] = "resurrecting"
        return start_replay(
            tomb["id"], fixtures.full_ritual_script(sealed=sealed), seed=tomb.get("seed")
        )

    def ritual_or_404(ritual_id: str) -> RitualRecord:
        record = rituals.get(ritual_id)
        if record is None:
            raise ApiError(404, "No such ritual", f"Unknown ritual {ritual_id!r}.")
        return record

    @app.get("/api/rituals/{ritual_id}")
    async def get_ritual(ritual_id: str) -> Json:
        return ritual_or_404(ritual_id).as_resource()

    @app.get("/api/rituals/{ritual_id}/events")
    async def stream_events(
        ritual_id: str,
        last_event_id: Annotated[str | None, Header(alias="Last-Event-ID", max_length=20)] = None,
    ) -> StreamingResponse:
        record = ritual_or_404(ritual_id)
        after = -1
        if last_event_id is not None and last_event_id.strip():
            raw = last_event_id.strip()
            if not (raw.isascii() and raw.isdigit()):
                raise ApiError(
                    400, "Bad Last-Event-ID", "Last-Event-ID must be a non-negative integer."
                )
            after = int(raw)

        async def gen() -> AsyncIterator[str]:
            async for event in record.log.follow(after):
                if event is None:
                    yield ": keep-alive\n\n"
                    continue
                data = json.dumps(event, separators=(",", ":"), ensure_ascii=True)
                yield f"id: {event['seq']}\nevent: {event['type']}\ndata: {data}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)

    # ---- zoo score ----
    @app.get("/api/zoo/{seed}/score")
    async def zoo_score(seed: int) -> Json:
        if seed < 0:
            raise ApiError(422, "Invalid seed", "seed must be >= 0.")
        if seed not in resurrected_seeds:
            raise ApiError(404, "Seed not resurrected yet", f"No finished ritual for seed {seed}.")
        report = Path(__file__).resolve().parents[3] / "docs" / "benchmark.json"
        try:
            scores = json.loads(report.read_text("utf-8")).get("scores", [])
        except (OSError, ValueError):
            scores = []
        for score in scores:
            if score.get("seed") == seed:
                found: Json = score
                return found
        raise ApiError(404, "No score", f"The benchmark report has no score for seed {seed}.")

    # ---- capture upload (in memory, size-limited, schema-validated; never captures) ----
    @app.post("/api/captures", status_code=201)
    async def upload_capture(request: Request) -> Json:
        limit = cfg.max_upload_bytes
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            raise ApiError(413, "Upload too large", f"Limit is {limit} bytes.")
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise ApiError(413, "Upload too large", f"Limit is {limit} bytes.")
            chunks.append(chunk)
        header, events = parse_capture(b"".join(chunks))
        if len(uploads) >= MAX_UPLOADS:
            raise ApiError(429, "Too many uploads", "Upload store is full.")
        tomb_id = f"upload-{uuid.uuid4().hex[:8]}"
        tomb: Json = tomb_adapter.dump_python(
            tomb_adapter.validate_python(
                {
                    "id": tomb_id,
                    "label": header.device_label[:80],
                    "vendor": header.vendor[:80],
                    "model": header.model[:80],
                    "source": "community",
                    "state": "living" if header.mode == "pre-mortem" else "dead",
                }
            ),
            mode="json",
        )
        uploads[tomb_id] = events
        tombs[tomb_id] = tomb
        return tomb

    # ZOO-5.1: real and community slots are listed like GhostCorp tombs, in every mode.
    slots_root = captures_root or Path(__file__).resolve().parents[3] / "captures"
    for source, tomb_id, header in demo.preload_captures(slots_root, parse_capture):
        tombs.setdefault(
            tomb_id,
            tomb_adapter.dump_python(
                tomb_adapter.validate_python(
                    {
                        "id": tomb_id,
                        "label": header.device_label[:80],
                        "vendor": header.vendor[:80],
                        "model": header.model[:80],
                        "source": source,
                        "state": "living" if header.mode == "pre-mortem" else "dead",
                    }
                ),
                mode="json",
            ),
        )

    if ui_dist is not None and (ui_dist / "index.html").is_file():
        _mount_ui(app, ui_dist.resolve())

    return app


def _mount_ui(app: FastAPI, root: Path) -> None:
    """Serve the built UI from this process (single container). Registered last."""
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    async def ui(path: str) -> Response:
        if path == "health" or path == "api" or path.startswith("api/"):
            raise ApiError(404, "Not found")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)  # SPA fallback for client-side routes


_event_adapter: TypeAdapter[Any] = TypeAdapter(CaptureEvent)


def parse_capture(raw: bytes) -> tuple[CaptureHeader, list[Json]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(422, "Not a valid capture", "Upload is not UTF-8 text.") from exc
    lines = [(i, ln) for i, ln in enumerate(text.splitlines(), start=1) if ln.strip()]
    if not lines:
        raise ApiError(422, "Not a valid capture", "Upload is empty.")
    if len(lines) > MAX_UPLOAD_EVENTS + 1:
        raise ApiError(422, "Not a valid capture", "Too many events.")
    header: CaptureHeader | None = None
    events: list[Json] = []
    for n, (lineno, line) in enumerate(lines):
        try:
            obj = json.loads(line)
            if n == 0:
                header = CaptureHeader.model_validate(obj)
            else:
                events.append(_event_adapter.validate_python(obj).model_dump(mode="json"))
        except (ValueError, ValidationError) as exc:
            raise ApiError(
                422, "Not a valid capture", f"Line {lineno}: {type(exc).__name__}."
            ) from exc
    assert header is not None
    return header, events


app = create_app()
