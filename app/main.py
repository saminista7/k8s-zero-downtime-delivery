"""Orders API. Small on purpose: the interesting part of this repo is how it is shipped."""

import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from .store import make_store



def app_version() -> str:
    return os.environ.get("APP_VERSION", "dev")


def fail_ready() -> bool:
    """FAIL_READY simulates a release that starts but can never serve traffic.
    The pipeline uses it to prove that a bad release is rolled back automatically."""
    return os.environ.get("FAIL_READY", "false").lower() == "true"


REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "path", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Request latency", ["path"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = make_store()
    yield
    app.state.store.close()


app = FastAPI(title="orders-api", lifespan=lifespan)


@app.middleware("http")
async def metrics(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = route.path if route else "unmatched"   # route template, so label cardinality stays bounded
    REQUESTS.labels(request.method, path, response.status_code).inc()
    LATENCY.labels(path).observe(time.perf_counter() - start)
    return response


class OrderIn(BaseModel):
    item: str = Field(min_length=1, max_length=100)
    quantity: int = Field(gt=0, le=1000)


@app.get("/healthz")
def healthz():
    """Liveness: the process is up. Never checks dependencies, or a database blip would restart every pod."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz(request: Request):
    """Readiness: can this pod serve a request right now?"""
    if fail_ready() or not request.app.state.store.ping():
        raise HTTPException(503, "not ready")
    return {"status": "ready"}


@app.get("/version")
def version():
    return {"version": app_version(), "pod": os.environ.get("HOSTNAME", "local")}


@app.post("/orders", status_code=201)
def create_order(order: OrderIn, request: Request):
    return request.app.state.store.create_order(order.item, order.quantity)


@app.get("/orders/{order_id}")
def get_order(order_id: int, request: Request):
    order = request.app.state.store.get_order(order_id)
    if not order:
        raise HTTPException(404, "order not found")
    return order


@app.get("/orders")
def list_orders(request: Request, limit: int = 20):
    return request.app.state.store.list_orders(max(1, min(limit, 100)))


@app.get("/metrics")
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
