import hashlib
import json
from contextlib import asynccontextmanager
from decimal import Decimal
from uuid import UUID

import psycopg
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app.db import get_stats, pool, run_tx


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open(wait=True, timeout=30)
    yield
    pool.close()


app = FastAPI(title="Ticket Booking API", lifespan=lifespan)


@app.exception_handler(psycopg.Error)
async def db_error_handler(request, exc):
    return JSONResponse(
        status_code=503,
        content={"error": "database temporarily unavailable, retry with the same Idempotency-Key"},
    )


class BookingIn(BaseModel):
    user_id: UUID
    event_id: UUID
    seat_ids: list[UUID] = Field(min_length=1, max_length=10)


class SeatsUnavailable(Exception):
    pass


@app.get("/health")
def health():
    row = run_tx(lambda c: c.execute("SELECT crdb_internal.node_id() AS node_id").fetchone())
    return {"status": "ok", "served_by_node": row["node_id"]}


@app.get("/stats")
def stats():
    return get_stats()


@app.get("/users")
def list_users(limit: int = Query(5, le=100)):
    return run_tx(lambda c: c.execute(
        "SELECT user_id, name FROM users LIMIT %s", (limit,)).fetchall())


@app.get("/events")
def list_events(limit: int = Query(20, le=100)):
    return run_tx(lambda c: c.execute(
        """SELECT e.event_id, e.title, e.category, e.start_time, v.city
           FROM events e JOIN venues v USING (venue_id)
           ORDER BY e.start_time LIMIT %s""", (limit,)).fetchall())


@app.get("/events/{event_id}/seats")
def available_seats(event_id: UUID, limit: int = Query(20, le=200)):
    return run_tx(lambda c: c.execute(
        """SELECT es.seat_id, s.section, s.row_number, s.seat_number, es.price
           FROM event_seats es JOIN seats s USING (seat_id)
           WHERE es.event_id = %s AND es.status = 'AVAILABLE'
           LIMIT %s""", (event_id, limit)).fetchall())


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: UUID):
    def fn(c):
        b = c.execute("SELECT * FROM bookings WHERE booking_id = %s", (booking_id,)).fetchone()
        if not b:
            return None
        b["items"] = c.execute(
            "SELECT event_id, seat_id, price FROM booking_items WHERE booking_id = %s",
            (booking_id,)).fetchall()
        return b
    result = run_tx(fn)
    if not result:
        raise HTTPException(404, "booking not found")
    return result


def _book(conn, key: UUID, req: BookingIn, seat_ids, req_hash):
    if not conn.execute("SELECT 1 FROM users WHERE user_id = %s", (req.user_id,)).fetchone():
        raise HTTPException(404, "user not found")

    inserted = conn.execute(
        """INSERT INTO idempotency_keys (key, user_id, req_hash)
           VALUES (%s, %s, %s) ON CONFLICT (key) DO NOTHING RETURNING key""",
        (key, req.user_id, req_hash),
    ).fetchone()

    if not inserted:
        row = conn.execute(
            "SELECT req_hash, status, res_body FROM idempotency_keys WHERE key = %s", (key,)
        ).fetchone()
        if row["req_hash"] != req_hash:
            raise HTTPException(422, "Idempotency-Key was already used with a different request")
        if row["status"] == "IN_PROGRESS":
            raise HTTPException(409, "request is still in progress")
        return row["res_body"]["http_status"], {**row["res_body"]["body"], "replayed": True}

    try:
        with conn.transaction():
            seats = conn.execute(
                """UPDATE event_seats SET status = 'BOOKED'
                   WHERE event_id = %s AND seat_id = ANY(%s::UUID[]) AND status = 'AVAILABLE'
                   RETURNING seat_id, price""",
                (req.event_id, seat_ids),
            ).fetchall()
            if len(seats) != len(seat_ids):
                raise SeatsUnavailable()

            total = sum((s["price"] for s in seats), Decimal("0"))
            booking_id = conn.execute(
                """INSERT INTO bookings (user_id, status, total_amount)
                   VALUES (%s, 'CONFIRMED', %s) RETURNING booking_id""",
                (req.user_id, total),
            ).fetchone()["booking_id"]
            for s in seats:
                conn.execute(
                    """INSERT INTO booking_items (booking_id, user_id, event_id, seat_id, price)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (booking_id, req.user_id, req.event_id, s["seat_id"], s["price"]),
                )
            conn.execute(
                "INSERT INTO payments (booking_id, amount, status) VALUES (%s, %s, 'COMPLETED')",
                (booking_id, total),
            )
        http_status, status = 201, "COMPLETED"
        body = {
            "booking_id": str(booking_id),
            "status": "CONFIRMED",
            "total_amount": str(total),
            "seat_ids": [str(s) for s in seat_ids],
        }
    except SeatsUnavailable:
        http_status, status = 409, "FAILED"
        body = {"error": "one or more seats are not available"}

    conn.execute(
        "UPDATE idempotency_keys SET status = %s, res_body = %s WHERE key = %s",
        (status, Jsonb({"http_status": http_status, "body": body}), key),
    )
    return http_status, body


@app.post("/bookings")
def create_booking(
    req: BookingIn,
    idempotency_key: UUID = Header(..., alias="Idempotency-Key"),
):
    seat_ids = sorted(set(req.seat_ids), key=str)
    if len(seat_ids) != len(req.seat_ids):
        raise HTTPException(422, "duplicate seat_ids")

    req_hash = hashlib.sha256(json.dumps(
        {"u": str(req.user_id), "e": str(req.event_id), "s": [str(s) for s in seat_ids]},
        sort_keys=True).encode()).hexdigest()

    http_status, body = run_tx(lambda c: _book(c, idempotency_key, req, seat_ids, req_hash))
    return JSONResponse(status_code=http_status, content=body)
