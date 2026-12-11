CREATE TABLE customers (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);

CREATE TABLE recipients (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id BIGINT NOT NULL REFERENCES customers (id),
    name TEXT NOT NULL,
    -- PostgreSQL needs a unique key on the full pair for the ownership FK.
    UNIQUE (customer_id, id)
);

CREATE TABLE transfers (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    recipient_id BIGINT NOT NULL,
    amount NUMERIC(6, 2) NOT NULL,
    fee NUMERIC(6, 2) NOT NULL,
    total NUMERIC(6, 2) NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- This also guarantees the customer exists through the recipient's FK.
    CONSTRAINT transfers_recipient_owner_fk
        FOREIGN KEY (customer_id, recipient_id) REFERENCES recipients (customer_id, id),
    CONSTRAINT transfers_amount_check CHECK (amount BETWEEN 10.00 AND 1000.00),
    CONSTRAINT transfers_fee_check CHECK (fee = GREATEST(2.00, ROUND(amount * 0.03, 2))),
    CONSTRAINT transfers_total_check CHECK (total = amount + fee),
    CONSTRAINT transfers_status_check CHECK (status IN ('PENDING', 'PAID', 'FAILED', 'CANCELLED'))
);

-- Supports recipient FK lookups and the search for customers without transfers.
CREATE INDEX transfers_customer_recipient_idx ON transfers (customer_id, recipient_id);

-- Each report scans by time within its own status.
CREATE INDEX transfers_status_created_at_idx ON transfers (status, created_at);
