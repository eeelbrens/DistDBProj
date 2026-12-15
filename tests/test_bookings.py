
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4


def make_payload(context, user_id=None, seat_id=None):
    return {
        "user_id": user_id or context["user_ids"][0],
        "event_id": context["event_id"],
        "seat_ids": [seat_id or context["seat_id"]],
    }


def send_booking(client, payload, key):
    return client.post(
        "/bookings",
        json=payload,
        headers={"Idempotency-Key": str(key)},
    )


# Successful Booking

def test_successful_booking(client, booking_factory):
    context = booking_factory()
    payload = make_payload(context)

    response = send_booking(client, payload, uuid4())

    assert response.status_code == 201

    data = response.json()

    assert "booking_id" in data
    assert data["status"] == "CONFIRMED"
    assert data["seat_ids"] == payload["seat_ids"]

    print("Successful booking:", data["booking_id"])


# Idempotency

def test_idempotency(client, booking_factory):
    context = booking_factory()
    payload = make_payload(context)

    key = uuid4()

    first_response = send_booking(client, payload, key)
    second_response = send_booking(client, payload, key)

    assert first_response.status_code == 201
    assert second_response.status_code == 201

    first_data = first_response.json()
    second_data = second_response.json()

    assert first_data["booking_id"] == second_data["booking_id"]
    assert second_data["replayed"] is True

    print("Idempotency passed:", first_data["booking_id"])


# Same Key With Different Request

def test_idempotency_different_body(client, booking_factory):
    context = booking_factory()
    payload = make_payload(context)

    key = uuid4()

    first_response = send_booking(client, payload, key)

    assert first_response.status_code == 201

    changed_payload = payload.copy()

    changed_payload["seat_ids"] = [str(uuid4())]

    second_response = send_booking(
        client,
        changed_payload,
        key
    )

    assert second_response.status_code == 422

    print("Different request with same key rejected")


# Seat Already Booked

def test_unavailable_seat(client, booking_factory):
    context = booking_factory()
    payload = make_payload(context)

    first_response = send_booking(client, payload, uuid4())

    assert first_response.status_code == 201

    second_response = send_booking(client, payload, uuid4())

    assert second_response.status_code == 409

    assert second_response.json()["error"] == (
        "one or more seats are not available"
    )

    print("Unavailable seat correctly rejected")


# Concurrent Booking

def test_concurrent_booking(client, booking_factory):
    context = booking_factory()

    users = context["user_ids"]

    payload1 = make_payload(
        context,
        user_id=users[0]
    )

    payload2 = make_payload(
        context,
        user_id=users[1] if len(users) > 1 else users[0]
    )

    key1 = uuid4()
    key2 = uuid4()

    with ThreadPoolExecutor(max_workers=2) as executor:

        future1 = executor.submit(
            send_booking, client, payload1, key1
        )

        future2 = executor.submit(
            send_booking, client, payload2, key2
        )

        response1 = future1.result()
        response2 = future2.result()

    statuses = [
        response1.status_code,
        response2.status_code
    ]

    assert statuses.count(201) == 1
    assert statuses.count(409) == 1

    print("Concurrent booking passed:", statuses)
