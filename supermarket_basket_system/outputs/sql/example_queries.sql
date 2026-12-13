-- Example queries (all read-only SELECTs)

-- Row count of every table
SELECT 'members' AS table_name, COUNT(*) AS rows FROM members
UNION ALL SELECT 'items', COUNT(*) FROM items
UNION ALL SELECT 'transactions', COUNT(*) FROM transactions
UNION ALL SELECT 'basket_items', COUNT(*) FROM basket_items;

-- Ten most frequently purchased items (number of baskets containing the item)
SELECT i.item_name, COUNT(*) AS baskets, SUM(bi.quantity) AS units
FROM basket_items bi JOIN items i ON i.item_id = bi.item_id
GROUP BY i.item_id ORDER BY baskets DESC, i.item_name LIMIT 10;

-- Full purchase history of one member (JOIN across three tables)
SELECT t.txn_date, t.basket_ref, i.item_name, bi.quantity
FROM transactions t
JOIN basket_items bi ON bi.transaction_id = t.transaction_id
JOIN items i ON i.item_id = bi.item_id
WHERE t.member_id = 1808 ORDER BY t.txn_date, i.item_name;

-- Baskets with 6+ distinct items during Q1 2015 (date range + basket size filter)
SELECT basket_ref, txn_date, distinct_items, units, items
FROM v_basket_summary
WHERE txn_date BETWEEN '2015-01-01' AND '2015-03-31' AND distinct_items >= 6
ORDER BY distinct_items DESC, txn_date LIMIT 10;

-- Baskets per month with a running total (window function)
SELECT month, baskets, SUM(baskets) OVER (ORDER BY month) AS running_total
FROM (SELECT strftime('%Y-%m', txn_date) AS month, COUNT(*) AS baskets
      FROM transactions GROUP BY month) ORDER BY month LIMIT 12;

-- Ten most active members by number of baskets
SELECT member_id, COUNT(*) AS baskets, MIN(txn_date) AS first_visit, MAX(txn_date) AS last_visit
FROM transactions GROUP BY member_id ORDER BY baskets DESC, member_id LIMIT 10;

-- Ten most common item pairs (self-join on basket_items)
SELECT a.item_name AS item_a, b.item_name AS item_b, COUNT(*) AS baskets_together
FROM basket_items x
JOIN basket_items y ON y.transaction_id = x.transaction_id AND y.item_id > x.item_id
JOIN items a ON a.item_id = x.item_id JOIN items b ON b.item_id = y.item_id
GROUP BY x.item_id, y.item_id ORDER BY baskets_together DESC, item_a, item_b LIMIT 10;

-- Customers who bought 'yogurt' also bought... (subquery + confidence)
SELECT i.item_name, COUNT(*) AS baskets_together,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM basket_items
                                 WHERE item_id = (SELECT item_id FROM items WHERE item_name = 'yogurt')), 1)
         AS pct_of_yogurt_baskets
FROM basket_items other
JOIN items i ON i.item_id = other.item_id
WHERE other.transaction_id IN (SELECT transaction_id FROM basket_items
                               WHERE item_id = (SELECT item_id FROM items WHERE item_name = 'yogurt'))
  AND i.item_name <> 'yogurt'
GROUP BY i.item_id ORDER BY baskets_together DESC, i.item_name LIMIT 8;

-- Distribution of days between a member's consecutive baskets (LAG window function)
WITH gaps AS (
  SELECT julianday(txn_date) - julianday(LAG(txn_date) OVER (PARTITION BY member_id ORDER BY txn_date)) AS gap
  FROM transactions)
SELECT CASE WHEN gap <= 30 THEN '1) 1-30 days' WHEN gap <= 90 THEN '2) 31-90 days'
            WHEN gap <= 180 THEN '3) 91-180 days' ELSE '4) over 180 days' END AS gap_band,
       COUNT(*) AS visits
FROM gaps WHERE gap IS NOT NULL GROUP BY gap_band ORDER BY gap_band;

-- Query plan proving the item index is used
EXPLAIN QUERY PLAN SELECT transaction_id FROM basket_items
WHERE item_id = (SELECT item_id FROM items WHERE item_name = 'whole milk');
