CREATE DATABASE IF NOT EXISTS ticketing;
USE ticketing;

CREATE TABLE IF NOT EXISTS users (
    user_id       UUID    NOT NULL DEFAULT gen_random_uuid(),
    name          STRING  NOT NULL,
    phone_number  STRING  NOT NULL,
    CONSTRAINT pk_users PRIMARY KEY (user_id),
    CONSTRAINT uq_users_phone UNIQUE (phone_number)
);

CREATE TABLE IF NOT EXISTS venues (
    venue_id  UUID    NOT NULL DEFAULT gen_random_uuid(),
    city      STRING  NOT NULL,
    capacity  INT     NOT NULL,
    address   STRING  NOT NULL,
    CONSTRAINT pk_venues PRIMARY KEY (venue_id),
    CONSTRAINT ck_venues_capacity CHECK (capacity > 0)
);

CREATE TABLE IF NOT EXISTS seats (
    seat_id      UUID    NOT NULL DEFAULT gen_random_uuid(),
    venue_id     UUID    NOT NULL,
    section      STRING  NOT NULL,
    row_number   INT     NOT NULL,
    seat_number  INT     NOT NULL,
    CONSTRAINT pk_seats PRIMARY KEY (seat_id),
    CONSTRAINT fk_seats_venue FOREIGN KEY (venue_id) REFERENCES venues (venue_id),
    CONSTRAINT uq_seats_position UNIQUE (venue_id, section, row_number, seat_number)
);

CREATE TABLE IF NOT EXISTS events (
    event_id    UUID         NOT NULL DEFAULT gen_random_uuid(),
    venue_id    UUID         NOT NULL,
    category    STRING       NOT NULL,
    title       STRING       NOT NULL,
    start_time  TIMESTAMPTZ  NOT NULL,
    end_time    TIMESTAMPTZ  NOT NULL,
    CONSTRAINT pk_events PRIMARY KEY (event_id),
    CONSTRAINT fk_events_venue FOREIGN KEY (venue_id) REFERENCES venues (venue_id),
    CONSTRAINT uq_events_title UNIQUE (title),
    CONSTRAINT ck_events_time CHECK (end_time > start_time),
    INDEX idx_events_venue (venue_id)
);

CREATE TABLE IF NOT EXISTS event_seats (
    event_id  UUID           NOT NULL,
    seat_id   UUID           NOT NULL,
    price     DECIMAL(10,2)  NOT NULL,
    status    STRING         NOT NULL DEFAULT 'AVAILABLE',
    CONSTRAINT pk_event_seats PRIMARY KEY (event_id, seat_id),
    CONSTRAINT fk_event_seats_event FOREIGN KEY (event_id) REFERENCES events (event_id),
    CONSTRAINT fk_event_seats_seat FOREIGN KEY (seat_id) REFERENCES seats (seat_id),
    CONSTRAINT ck_event_seats_price CHECK (price >= 0),
    CONSTRAINT ck_event_seats_status CHECK (status IN ('AVAILABLE', 'BOOKED')),
    INDEX idx_event_seats_status (event_id, status),
    INDEX idx_event_seats_seat (seat_id)
);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id    UUID           NOT NULL DEFAULT gen_random_uuid(),
    user_id       UUID           NOT NULL,
    status        STRING         NOT NULL DEFAULT 'PENDING',
    total_amount  DECIMAL(10,2)  NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT pk_bookings PRIMARY KEY (booking_id),
    CONSTRAINT fk_bookings_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    -- needed so booking_items can reference (booking_id, user_id)
    CONSTRAINT uq_bookings_booking_user UNIQUE (booking_id, user_id),
    CONSTRAINT ck_bookings_status CHECK (status IN ('PENDING', 'CONFIRMED', 'CANCELLED')),
    CONSTRAINT ck_bookings_total CHECK (total_amount >= 0),
    INDEX idx_bookings_user (user_id)
);

CREATE TABLE IF NOT EXISTS booking_items (
    item_id     UUID           NOT NULL DEFAULT gen_random_uuid(),
    booking_id  UUID           NOT NULL,
    user_id     UUID           NOT NULL,
    event_id    UUID           NOT NULL,
    seat_id     UUID           NOT NULL,
    price       DECIMAL(10,2)  NOT NULL,
    CONSTRAINT pk_booking_items PRIMARY KEY (item_id),
    CONSTRAINT fk_booking_items_booking_user
        FOREIGN KEY (booking_id, user_id) REFERENCES bookings (booking_id, user_id),
    CONSTRAINT fk_booking_items_event_seat
        FOREIGN KEY (event_id, seat_id) REFERENCES event_seats (event_id, seat_id),
    -- same seat can't be sold twice for an event
    CONSTRAINT uq_booking_items_seat UNIQUE (event_id, seat_id),
    CONSTRAINT ck_booking_items_price CHECK (price >= 0),
    INDEX idx_booking_items_booking (booking_id)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id  UUID           NOT NULL DEFAULT gen_random_uuid(),
    booking_id  UUID           NOT NULL,
    amount      DECIMAL(10,2)  NOT NULL,
    status      STRING         NOT NULL DEFAULT 'COMPLETED',
    created_at  TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT pk_payments PRIMARY KEY (payment_id),
    CONSTRAINT fk_payments_booking FOREIGN KEY (booking_id) REFERENCES bookings (booking_id),
    CONSTRAINT uq_payments_booking UNIQUE (booking_id),
    CONSTRAINT ck_payments_amount CHECK (amount >= 0),
    CONSTRAINT ck_payments_status CHECK (status IN ('COMPLETED', 'FAILED', 'REFUNDED'))
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key         UUID         NOT NULL,
    user_id     UUID         NOT NULL,
    req_hash    STRING       NOT NULL,
    res_body    JSONB,
    status      STRING       NOT NULL DEFAULT 'IN_PROGRESS',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_idempotency_keys PRIMARY KEY (key),
    CONSTRAINT fk_idempotency_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    CONSTRAINT ck_idempotency_status CHECK (status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')),
    INDEX idx_idempotency_user (user_id)
);
