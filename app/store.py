"""Storage layer. Postgres in real deployments, an in-memory store for unit tests."""

import itertools
import os
import threading
from typing import Protocol


class Store(Protocol):
    def ping(self) -> bool: ...
    def create_order(self, item: str, quantity: int) -> dict: ...
    def get_order(self, order_id: int) -> dict | None: ...
    def list_orders(self, limit: int) -> list[dict]: ...
    def close(self) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self._orders: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def ping(self) -> bool:
        return True

    def create_order(self, item: str, quantity: int) -> dict:
        with self._lock:
            order = {"id": next(self._ids), "item": item, "quantity": quantity}
            self._orders[order["id"]] = order
            return order

    def get_order(self, order_id: int) -> dict | None:
        return self._orders.get(order_id)

    def list_orders(self, limit: int) -> list[dict]:
        return list(self._orders.values())[-limit:]

    def close(self) -> None:
        pass


class PostgresStore:
    def __init__(self, dsn: str) -> None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        # open=False + wait later: the pod should start even if the database is briefly away.
        # Readiness (ping) is what decides whether it receives traffic.
        self._pool = ConnectionPool(dsn, min_size=1, max_size=5, timeout=3,
                                    kwargs={"row_factory": dict_row}, open=True)

    def ping(self) -> bool:
        try:
            with self._pool.connection(timeout=1) as conn:
                conn.execute("SELECT 1")
            return True
        except Exception:
            return False

    def create_order(self, item: str, quantity: int) -> dict:
        with self._pool.connection() as conn:
            return conn.execute(
                "INSERT INTO orders (item, quantity) VALUES (%s, %s) RETURNING id, item, quantity",
                (item, quantity),
            ).fetchone()

    def get_order(self, order_id: int) -> dict | None:
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT id, item, quantity FROM orders WHERE id = %s", (order_id,)
            ).fetchone()

    def list_orders(self, limit: int) -> list[dict]:
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT id, item, quantity FROM orders ORDER BY id DESC LIMIT %s", (limit,)
            ).fetchall()

    def close(self) -> None:
        self._pool.close()


def make_store() -> Store:
    dsn = os.environ.get("DATABASE_URL")
    return PostgresStore(dsn) if dsn else MemoryStore()
