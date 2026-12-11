-- 1. Pending transfers older than one hour, oldest first.
SELECT transfers.id AS transfer_id, customers.name AS customer_name,
       recipients.name AS recipient_name, transfers.amount, transfers.created_at
FROM transfers
JOIN customers ON customers.id = transfers.customer_id
JOIN recipients ON recipients.id = transfers.recipient_id
WHERE transfers.status = 'PENDING'
  AND transfers.created_at < CURRENT_TIMESTAMP - INTERVAL '1 hour'
ORDER BY transfers.created_at, transfers.id;

-- 2. Monthly amount and fee totals per customer, ranked by amount.
-- Count PAID transfers only, using the UTC calendar month of created_at.
WITH month_bounds AS (
    SELECT date_trunc('month', CURRENT_TIMESTAMP AT TIME ZONE 'UTC') AS month_start
)
SELECT customers.id AS customer_id, customers.name AS customer_name,
       SUM(transfers.amount) AS total_amount, SUM(transfers.fee) AS total_fees
FROM transfers
JOIN customers ON customers.id = transfers.customer_id
CROSS JOIN month_bounds
WHERE transfers.status = 'PAID'
  AND transfers.created_at >= (month_start AT TIME ZONE 'UTC')
  AND transfers.created_at < ((month_start + INTERVAL '1 month') AT TIME ZONE 'UTC')
GROUP BY customers.id, customers.name
ORDER BY total_amount DESC, customers.id;

-- 3. Customers with no transfer in any status.
SELECT customers.id AS customer_id, customers.name AS customer_name, customers.email
FROM customers
WHERE NOT EXISTS (
    SELECT 1
    FROM transfers
    WHERE transfers.customer_id = customers.id
)
ORDER BY customers.id;
