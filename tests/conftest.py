
import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def booking_factory(client):
    def create_context():
        users_response = client.get("/users?limit=100")
        assert users_response.status_code == 200

        events_response = client.get("/events?limit=100")
        assert events_response.status_code == 200

        users = users_response.json()
        events = events_response.json()

        assert users, "No users found in database"
        assert events, "No events found in database"

        for event in events:
            event_id = event["event_id"]

            seats_response = client.get(
                f"/events/{event_id}/seats?limit=200"
            )

            assert seats_response.status_code == 200

            seats = seats_response.json()

            if seats:
                return {
                    "user_ids": [u["user_id"] for u in users],
                    "event_id": event_id,
                    "seat_id": seats[0]["seat_id"],
                    "other_seat_id": (
                        seats[1]["seat_id"] if len(seats) > 1 else None
                    ),
                }

        raise AssertionError("No available seats found in database")

    return create_context
