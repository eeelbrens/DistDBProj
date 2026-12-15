
import random
from uuid import uuid4

from locust import HttpUser, task, between


class TicketBookingUser(HttpUser):

    wait_time = between(1, 3)

    def on_start(self):

        self.user_id = None
        self.event_ids = []

        users_response = self.client.get(
            "/users?limit=100",
            name="GET /users"
        )

        if users_response.status_code == 200:
            users = users_response.json()

            if users:
                self.user_id = random.choice(users)["user_id"]

        events_response = self.client.get(
            "/events?limit=100",
            name="GET /events"
        )

        if events_response.status_code == 200:
            events = events_response.json()
            self.event_ids = [
                event["event_id"] for event in events
            ]

    @task(3)
    def browse_events(self):

        self.client.get(
            "/events",
            name="GET /events"
        )

    @task(3)
    def browse_available_seats(self):

        if not self.event_ids:
            return

        event_id = random.choice(self.event_ids)

        self.client.get(
            f"/events/{event_id}/seats",
            name="GET /events/[id]/seats"
        )

    @task(1)
    def create_booking(self):

        if not self.user_id or not self.event_ids:
            return

        event_id = random.choice(self.event_ids)

        seats_response = self.client.get(
            f"/events/{event_id}/seats?limit=200",
            name="GET seats for booking"
        )

        if seats_response.status_code != 200:
            return

        seats = seats_response.json()

        if not seats:
            return

        selected_seat = random.choice(seats)

        payload = {
            "user_id": self.user_id,
            "event_id": event_id,
            "seat_ids": [selected_seat["seat_id"]]
        }

        idempotency_key = str(uuid4())

        with self.client.post(
            "/bookings",
            json=payload,
            headers={
                "Idempotency-Key": idempotency_key
            },
            name="POST /bookings",
            catch_response=True
        ) as response:

            if response.status_code == 201:
                response.success()

            elif response.status_code == 409:
                response.success()

            else:
                response.failure(
                    f"Unexpected response: {response.status_code}"
                )
