BEGIN;

INSERT INTO customers (name, email)
VALUES
    ('Nia Vale', 'nia.vale@example.com'),
    ('Kofi Reed', 'kofi.reed@example.com'),
    ('Lina Moss', 'lina.moss@example.com');

INSERT INTO recipients (customer_id, name)
SELECT customers.id, sample.name
FROM (VALUES
    ('nia.vale@example.com', 'Milo Fern'),
    ('nia.vale@example.com', 'Ada Brook'),
    ('kofi.reed@example.com', 'Eli Birch'),
    ('lina.moss@example.com', 'Zara Lake')
) AS sample (email, name)
JOIN customers ON customers.email = sample.email;

-- Anchor some rows inside the current UTC month, even on its first day.
WITH seed_clock AS (
    SELECT date_trunc('month', CURRENT_TIMESTAMP, 'UTC') AS month_start
)
INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status, created_at)
SELECT customers.id, recipients.id, sample.amount, sample.fee,
       sample.amount + sample.fee, sample.status, sample.created_at
FROM seed_clock
CROSS JOIN LATERAL (VALUES
    ('nia.vale@example.com', 'Milo Fern',  10.00,  2.00, 'PAID',      month_start),
    ('nia.vale@example.com', 'Ada Brook', 125.50,  3.77, 'PAID',      month_start),
    ('nia.vale@example.com', 'Milo Fern',  50.00,  2.00, 'PENDING',   CURRENT_TIMESTAMP - INTERVAL '2 hours'),
    ('nia.vale@example.com', 'Ada Brook',  75.00,  2.25, 'FAILED',    CURRENT_TIMESTAMP - INTERVAL '3 days'),
    ('nia.vale@example.com', 'Milo Fern', 200.00,  6.00, 'CANCELLED', CURRENT_TIMESTAMP - INTERVAL '4 days'),
    ('kofi.reed@example.com', 'Eli Birch', 1000.00, 30.00, 'PAID',    month_start),
    ('kofi.reed@example.com', 'Eli Birch',   25.00,  2.00, 'PENDING', CURRENT_TIMESTAMP - INTERVAL '15 minutes'),
    ('kofi.reed@example.com', 'Eli Birch',   67.00,  2.01, 'PENDING', CURRENT_TIMESTAMP - INTERVAL '1 day'),
    ('kofi.reed@example.com', 'Eli Birch',  240.00,  7.20, 'FAILED',  CURRENT_TIMESTAMP - INTERVAL '5 days'),
    ('kofi.reed@example.com', 'Eli Birch',  400.00, 12.00, 'PAID',    month_start - INTERVAL '1 second')
) AS sample (email, recipient_name, amount, fee, status, created_at)
JOIN customers ON customers.email = sample.email
JOIN recipients ON recipients.customer_id = customers.id
               AND recipients.name = sample.recipient_name;

COMMIT;
