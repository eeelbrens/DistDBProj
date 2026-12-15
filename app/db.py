
import os
import random
import threading
import time

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://root@localhost:26257/ticketing?sslmode=disable"
)

pool = ConnectionPool(
    DATABASE_URL,
    min_size=4,
    max_size=20,
    open=False,
    timeout=30,
    max_lifetime=300,
    check=ConnectionPool.check_connection,
    kwargs={"autocommit": True, "row_factory": dict_row},
)

RETRYABLE = (
    errors.TransactionRollback,
    psycopg.OperationalError,
    psycopg.InterfaceError,
)

_stats = {
    "transactions": 0,
    "serialization_retries": 0,
    "connection_retries": 0,
    "failed": 0,
}

_lock = threading.Lock()


def _bump(key):
    with _lock:
        _stats[key] += 1


def get_stats():
    with _lock:
        return dict(_stats)


def run_tx(fn, max_retries=12):
    last = None

    for attempt in range(1, max_retries + 1):
        try:
            with pool.connection() as conn:
                with conn.transaction():
                    result = fn(conn)

            _bump("transactions")
            return result

        except RETRYABLE as e:
            last = e

            print(
                f"[RETRY DEBUG] "
                f"Attempt={attempt}, "
                f"Type={type(e).__name__}, "
                f"SQLSTATE={getattr(e, 'sqlstate', None)}, "
                f"Message={e}"
            )

            if getattr(e, "sqlstate", None) == "40001":
                _bump("serialization_retries")
            else:
                _bump("connection_retries")

            if attempt == max_retries:
                break

            time.sleep(
                min(2.0, 0.05 * 2 ** attempt)
                * random.uniform(0.5, 1.5)
            )

    _bump("failed")
    raise last
