"""The web app: one page and one endpoint. Nothing uploaded is written to disk or logged."""

import json
import os
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Annotated, Any

import anthropic
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.base import RequestResponseEndpoint

from id_checker import images, rules
from id_checker.models import Application, CheckReport
from id_checker.readers import (
    DEFAULT_MODEL,
    ClaudeReader,
    DocumentReader,
    ReadingError,
    SampleReader,
)

HERE = Path(__file__).parent
SAMPLES = HERE / "samples"


def reader_from_environment() -> DocumentReader:
    # ID_CHECKER_LIVE covers credentials the SDK finds by itself, such as `ant auth login`.
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ID_CHECKER_LIVE") == "1":
        client = anthropic.Anthropic(timeout=90.0)
        return ClaudeReader(client, os.environ.get("ID_CHECKER_MODEL", DEFAULT_MODEL))
    return SampleReader(SAMPLES / "readings.json")


def create_app(
    reader: DocumentReader | None = None, today: Callable[[], date] = date.today
) -> FastAPI:
    app = FastAPI(title="Mortgage ID checker")
    active_reader = reader or reader_from_environment()

    @app.middleware("http")
    async def protect(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Refuse an oversized body before it is parsed. prepare() checks the real size again.
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > images.MAX_UPLOAD_BYTES + 100_000:
            return JSONResponse({"detail": "The file is larger than 10 MB."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if not request.url.path.startswith("/docs"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'"
            )
        return response

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(HERE / "static" / "index.html")

    @app.get("/api/config")
    def config() -> dict[str, Any]:
        scenarios = json.loads((SAMPLES / "scenarios.json").read_text(encoding="utf-8"))
        return {
            "live": not isinstance(active_reader, SampleReader),
            "reader": active_reader.label,
            "scenarios": scenarios,
        }

    # A plain `def`, so FastAPI runs it in a worker thread while the model call blocks.
    @app.post("/api/check")
    def check(
        application: Annotated[str, Form()], document: Annotated[UploadFile, File()]
    ) -> CheckReport:
        try:
            details = Application.model_validate_json(application)
        except ValidationError as error:
            problems = [
                {"field": ".".join(map(str, e["loc"])), "message": e["msg"]}
                for e in error.errors(include_input=False, include_context=False)
            ]
            raise HTTPException(422, problems) from error
        try:
            image = images.prepare(document.file.read(images.MAX_UPLOAD_BYTES + 1))
        except images.ImageError as error:
            raise HTTPException(400, str(error)) from error
        try:
            reading = active_reader.read(image)
        except ReadingError as error:
            raise HTTPException(502, str(error)) from error
        return rules.evaluate(details, reading, today(), active_reader.label)

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.mount("/samples", StaticFiles(directory=SAMPLES), name="samples")
    return app
