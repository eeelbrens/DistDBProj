
import threading
from concurrent.futures import ThreadPoolExecutor

from app.db import pool, run_tx, get_stats

TABLE = "serialization_retry_demo"
barrier = threading.Barrier(2)


def setup():
    with pool.connection() as conn:
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                id INT PRIMARY KEY,
                value INT NOT NULL
            )
        """)
        conn.execute(f"""
            UPSERT INTO {TABLE} (id, value)
            VALUES (1, 0), (2, 0)
        """)


def make_transaction(own_id):
    attempts = {"count": 0}

    def transaction(conn):
        attempts["count"] += 1

        rows = conn.execute(
            f"SELECT id, value FROM {TABLE} ORDER BY id"
        ).fetchall()

        print(
            f"Worker {own_id}: attempt {attempts['count']}, "
            f"read {len(rows)} rows"
        )

        if attempts["count"] == 1:
            barrier.wait(timeout=20)

        conn.execute(
            f"UPDATE {TABLE} SET value = value + 1 WHERE id = %s",
            (own_id,)
        )

        return own_id

    return transaction


def main():
    pool.open(wait=True)

    try:
        setup()

        before = get_stats()
        print("Stats before:", before)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(run_tx, make_transaction(1)),
                executor.submit(run_tx, make_transaction(2))
            ]

            for future in futures:
                print("Transaction result:", future.result())

        after = get_stats()

        with pool.connection() as conn:
            rows = conn.execute(
                f"SELECT id, value FROM {TABLE} ORDER BY id"
            ).fetchall()

        retries = (
            after["serialization_retries"]
            - before["serialization_retries"]
        )

        print("\nFinal rows:", rows)
        print("Stats after:", after)
        print("Serialization retries in this test:", retries)

        if retries > 0 and all(row["value"] == 1 for row in rows):
            print("PASS: Serialization retry worked!")
        else:
            print("NOT PROVEN: Serialization retry was not recorded.")

    finally:
        pool.close()


if __name__ == "__main__":
    main()
