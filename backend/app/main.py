"""FastAPI entrypoint."""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import get_settings
from app.database.session import Base, engine
from app.models import entities  # noqa: F401
from experimentiq.exceptions import ExperimentIQError
from experimentiq.version import __version__

settings = get_settings()
logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("experimentiq").setLevel(settings.log_level.upper())
Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
if settings.auto_create_schema:
    Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="ExperimentIQ",
    version=__version__,
    description="A/B testing and statistical experimentation platform",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(ExperimentIQError)
async def engine_error_handler(_: Request, exc: ExperimentIQError) -> JSONResponse:
    """Scientific or input validation failures are client errors, not 500s."""
    return JSONResponse(status_code=400, content={"detail": str(exc), "error": type(exc).__name__})


app.include_router(router, prefix="/api/v1")
