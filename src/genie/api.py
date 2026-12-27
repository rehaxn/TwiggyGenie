"""Run with python -m uvicorn genie.api:create_app --factory."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool

from . import auth, catalog_api, commerce, safebite, web
from .mcp_server import MCPTransport
from .storage import Catalog, _enable_foreign_keys


def migrate(engine):
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(72663318)")
        config.attributes["connection"] = conn
        command.upgrade(config, "head")


def create_app(database_url: str | None = None, data_dir: str | None = None):
    url = make_url(database_url or os.getenv("DATABASE_URL", "sqlite:///commerce.db"))
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    options = {}
    if url.get_backend_name() == "sqlite":
        options["connect_args"] = {"check_same_thread": False, "timeout": 15}
        if url.database in (None, "", ":memory:"):
            options["poolclass"] = StaticPool

    transport = MCPTransport()

    @asynccontextmanager
    async def lifespan(app):
        engine = create_engine(url, pool_pre_ping=True, **options)
        try:
            if engine.dialect.name == "sqlite":
                event.listen(engine, "connect", _enable_foreign_keys)
            migrate(engine)
            repo = Catalog(engine)
            repo.seed(data_dir or os.getenv("GENIE_DATA_DIR", "data"))
            app.state.engine = engine
            app.state.catalog = repo.catalog()
            async with transport.manager.run():
                yield
        finally:
            engine.dispose()

    app = FastAPI(title="Twiggy Commerce", version="0.5.0", lifespan=lifespan)
    app.add_route("/mcp", transport, methods=["POST", "GET", "DELETE"])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Validation errors may include the entire submitted signup payload.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": e["loc"], "type": e["type"], "msg": e["msg"]}
            for e in exc.errors()
        ]})

    @app.get("/health")
    def health():
        restaurants, dishes = app.state.catalog
        return {"status": "ok", "restaurants": len(restaurants), "dishes": len(dishes)}

    for module in (auth, catalog_api, commerce, safebite, web):
        app.include_router(module.router)
    return app
