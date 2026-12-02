import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .broadcast import Broadcaster
from .incidents import IncidentStore
from .live import LiveHub
from .routes import build_router
from .telemetry import TelemetryClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")

telemetry = TelemetryClient()
store = IncidentStore()
hub = LiveHub()
broadcaster = Broadcaster(store, hub, telemetry)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    tasks = [asyncio.create_task(telemetry.run()), asyncio.create_task(broadcaster.run())]
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Incident service", lifespan=lifespan)
# Browsers on these origins may call the HTTP API. CORS does not cover WebSockets.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["content-type"],
)
app.include_router(build_router(store, hub, broadcaster))


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "telemetry": "connected" if telemetry.connected else "disconnected",
        "connections": telemetry.connect_count,
        "devices": len(telemetry.devices),
        "subscribed_topics": len(telemetry.subscribed),
        "messages_received": telemetry.message_count,
        "last_message_at": telemetry.last_message_at,
    }


if config.DEBUG_ENDPOINTS:

    @app.get("/debug/latest")
    async def debug_latest() -> dict:
        return {"devices": telemetry.devices, "latest": telemetry.latest}
